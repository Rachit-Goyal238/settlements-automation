import calendar
import json
import re
import uuid
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from custom_rules_engine import build_batch_excel_index, evaluate_custom_rules
from database import get_db, get_template, save_reconciliation_results


def _clean_num(val) -> float | None:
    if val is None:
        return None
    s = str(val).replace(",", "").replace("₹", "").replace("INR", "").replace("Rs.", "").replace("Rs", "").strip()
    if not s or s.lower() in ("na", "nan", "none", "null", "-"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _month_end_date(val, parse_date_fn, ws=None, row_idx=None) -> date | None:
    """
    Parses 'Start Month of Settlement' (e.g. 'Apr-2026', 'April 2026', '2026-04-01', datetime)
    and returns the last calendar day of that month.
    """
    if val is None:
        return None
    d = parse_date_fn(val, ws=ws, row_idx=row_idx)
    if not d:
        s = str(val).strip()
        for fmt in ("%b-%Y", "%B-%Y", "%b %Y", "%B %Y", "%Y-%m", "%m/%Y", "%m-%Y", "%b-%y", "%b %y"):
            try:
                d = datetime.strptime(s, fmt).date()
                break
            except ValueError:
                pass
    if not d:
        return None
    last_day = calendar.monthrange(d.year, d.month)[1]
    return date(d.year, d.month, last_day)


def _extract_email_header_date(text: str, parse_date_fn) -> date | None:
    m = re.search(r'^Date:\s*(.+)$', text, re.MULTILINE | re.IGNORECASE)
    if m:
        raw = m.group(1).strip()
        try:
            dt = parsedate_to_datetime(raw)
            return dt.date()
        except Exception:
            d = parse_date_fn(raw)
            if d:
                return d
    return None


def _extract_email_sender(text: str) -> str:
    m = re.search(r'^From:\s*(.+)$', text, re.MULTILINE | re.IGNORECASE)
    return m.group(1).strip() if m else ""


def _extract_labeled_amount(text: str, labels: list[str]) -> float | None:
    for lbl in labels:
        pat = rf'(?:{lbl})\s*[:\-=]?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+(?:\.\d{{1,2}})?)'
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            val = _clean_num(m.group(1))
            if val is not None:
                return val
    return None


def _extract_labeled_int(text: str, labels: list[str]) -> int | None:
    for lbl in labels:
        pat = rf'(?:{lbl})\s*[:\-=]?\s*(\d+)'
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            try:
                return int(m.group(1))
            except ValueError:
                pass
    return None


def _load_reference_excels(batch_id: str) -> dict:
    """
    Loads CAPS MIS, Name and Role of Approver, and DFA spreadsheets from the batch.
    """
    excel_rows = build_batch_excel_index(batch_id, get_db)

    caps_by_sid = {}
    caps_by_loan = {}
    approvers = []  # list of dicts: {name, email, role}
    dfa_rules = []  # list of dicts from DFA Excel

    for erow in excel_rows:
        fname = erow["file_name"].lower()
        rd = erow["row_data_lower"]

        if "caps" in fname:
            sid = ""
            loan = ""
            for k, v in rd.items():
                if "settlement id" in k or "settlement_id" in k or "caps id" in k:
                    sid = str(v).strip().upper()
                elif "loan" in k and ("no" in k or "num" in k):
                    loan = str(v).strip().upper()
            if sid:
                caps_by_sid[sid] = rd
            if loan:
                caps_by_loan[loan] = rd

        elif "approver" in fname or "role" in fname:
            name = ""
            email_addr = ""
            role = ""
            for k, v in rd.items():
                sv = str(v).strip()
                if not sv:
                    continue
                if "role" in k or "designation" in k:
                    role = sv
                elif "email" in k or "mail" in k:
                    email_addr = sv.lower()
                elif "name" in k or "approver" in k or "manager" in k:
                    if not name:
                        name = sv
            if name or email_addr:
                approvers.append({
                    "name": name,
                    "email": email_addr,
                    "role": role
                })

        elif "dfa" in fname:
            dfa_rules.append(rd)

    return {
        "excel_rows": excel_rows,
        "caps_by_sid": caps_by_sid,
        "caps_by_loan": caps_by_loan,
        "approvers": approvers,
        "dfa_rules": dfa_rules
    }


def _get_required_national_managers(settlement_amt: float | None, approvers: list, dfa_rules: list) -> list[dict]:
    """
    Determines required National Managers based on DFA and Name & Role of Approver.
    """
    nm_list = [a for a in approvers if "national" in a.get("role", "").lower() or a.get("role", "").strip().upper() == "NM"]

    # Check if DFA specifies specific manager names or min/max amount thresholds
    if dfa_rules and settlement_amt is not None:
        matched_names = set()
        for rule in dfa_rules:
            min_amt = None
            max_amt = None
            req_role = ""
            req_names = ""
            for k, v in rule.items():
                if "min" in k and ("amt" in k or "amount" in k):
                    min_amt = _clean_num(v)
                elif "max" in k and ("amt" in k or "amount" in k):
                    max_amt = _clean_num(v)
                elif "role" in k:
                    req_role = str(v).lower()
                elif "approver" in k or "manager" in k or "name" in k:
                    req_names = str(v)

            in_range = True
            if min_amt is not None and settlement_amt < min_amt:
                in_range = False
            if max_amt is not None and settlement_amt > max_amt:
                in_range = False

            if in_range and ("national" in req_role or not req_role):
                if req_names:
                    for part in re.split(r'[,;/|]+', req_names):
                        p = part.strip().lower()
                        if p:
                            matched_names.add(p)

        if matched_names:
            filtered = [
                nm for nm in nm_list
                if nm["name"].lower() in matched_names or any(m in nm["name"].lower() for m in matched_names)
            ]
            if filtered:
                return filtered

    return nm_list


def populate_loan_settlement_workbook(
    target_wb_path: Path,
    batch_id: str,
    template_id: str,
    reconciler,
    docs: list,
    parse_to_date,
    format_date_clean,
    extract_date_from_text,
    sheet_name: str = None,
    output_path: Path = None
) -> dict:
    """
    Executes the YesBank Loan Settlement audit rules across all sheets of the target MIS workbook
    while keeping all original columns untouched and appending the audit output columns at the end.
    """
    tpl = get_template(template_id)
    config = tpl.get("config", {})
    rules = config.get("rules", {})
    custom_rules = config.get("custom_rules", [])

    val_rule = rules.get("valuation_check", {})
    offer_rule = rules.get("offer_letter_check", {})
    appr_rule = rules.get("approval_check", {})
    decl_rule = rules.get("manager_declaration_check", {})

    ref_data = _load_reference_excels(batch_id)
    caps_by_sid = ref_data["caps_by_sid"]
    caps_by_loan = ref_data["caps_by_loan"]
    approvers = ref_data["approvers"]
    dfa_rules = ref_data["dfa_rules"]
    batch_excel_rows = ref_data["excel_rows"]

    wb = openpyxl.load_workbook(target_wb_path)

    # Detect target sheets containing Loan Number / Settlement ID
    target_sheets = []
    if sheet_name and sheet_name != "ALL" and sheet_name in wb.sheetnames:
        target_sheets = [wb[sheet_name]]
    else:
        for sname in wb.sheetnames:
            candidate = wb[sname]
            first_row = [str(candidate.cell(row=1, column=c).value or "").strip().lower() for c in range(1, candidate.max_column + 1)]
            if any("loan" in h or "settlement id" in h or "regd" in h for h in first_row):
                target_sheets.append(candidate)
        if not target_sheets:
            target_sheets = [wb.active]

    audit_header_fill = PatternFill(start_color="065F46", end_color="065F46", fill_type="solid")
    audit_header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")

    # Collect any extra output columns defined by custom rules
    custom_out_cols = []
    for cr in custom_rules:
        if cr.get("enabled", True) and (cr.get("output_column") or "").strip():
            cname = cr["output_column"].strip()
            if cname not in custom_out_cols:
                custom_out_cols.append(cname)

    standard_out_cols = [
        "Valuation Amount",
        "Final Offer Letter",
        "Approval Date - Approver wise",
        "Manager Declaration Status",
        "Declaration - Loan No.",
        "Declaration - Due Date",
        "Declaration - Instalment",
        "Declaration - Downgrade",
        "Final Observations"
    ]
    all_out_cols = standard_out_cols + [c for c in custom_out_cols if c not in standard_out_cols]

    total_processed_all = 0
    clean_passes_all = 0
    observations_all = 0
    breakdown_all = {}
    sheets_breakdown = {}
    all_reconciled_results = []
    preview_rows = []

    for ws in target_sheets:
        curr_sheet_name = ws.title

        header_map = {}
        header_map_lower = {}
        for col_idx in range(1, ws.max_column + 1):
            val = ws.cell(row=1, column=col_idx).value
            if val is not None:
                clean_val = str(val).strip()
                if clean_val not in header_map:
                    header_map[clean_val] = col_idx
                if clean_val.lower() not in header_map_lower:
                    header_map_lower[clean_val.lower()] = col_idx

        def find_col(aliases):
            for a in aliases:
                if a in header_map:
                    return header_map[a]
                if a.lower() in header_map_lower:
                    return header_map_lower[a.lower()]
            return None

        def get_val(row_num, aliases, default=""):
            if isinstance(aliases, str):
                aliases = [aliases]
            col_idx = find_col(aliases)
            if not col_idx:
                return default
            v = ws.cell(row=row_num, column=col_idx).value
            return str(v).strip() if v is not None else default

        def get_raw_val(row_num, aliases):
            if isinstance(aliases, str):
                aliases = [aliases]
            col_idx = find_col(aliases)
            if not col_idx:
                return None
            return ws.cell(row=row_num, column=col_idx).value

        # Append or reuse output columns strictly at the end
        out_col_indices = {}
        for cname in all_out_cols:
            existing_idx = header_map_lower.get(cname.lower())
            if existing_idx:
                out_col_indices[cname] = existing_idx
            else:
                new_idx = ws.max_column + 1
                cell = ws.cell(row=1, column=new_idx, value=cname)
                cell.fill = audit_header_fill
                cell.font = audit_header_font
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                ws.column_dimensions[get_column_letter(new_idx)].width = 26
                out_col_indices[cname] = new_idx
                header_map[cname] = new_idx
                header_map_lower[cname.lower()] = new_idx

        def find_docs_by_keys(keys: list[str]) -> list:
            clean_keys = [k.strip().lower() for k in keys if k and len(k.strip()) >= 3]
            if not clean_keys:
                return []
            matched = []
            for d in docs:
                # Skip spreadsheets as unstructured evidence
                if d.get("file_type") in ("xlsx", "xls", "csv"):
                    continue
                txt_l = d.get("full_text_lower", "")
                fname_l = d.get("file_name", "").lower()
                if any(k in txt_l or k in fname_l for k in clean_keys):
                    matched.append(d)
            return matched

        sheet_processed = 0
        sheet_clean = 0
        sheet_obs = 0
        sheet_breakdown = {}

        for row_idx in range(2, ws.max_row + 1):
            loan_no = get_val(row_idx, ["Loan Number", "Loan No.", "Loan No", "Loan_No", "Account Number", "Account No"])
            regdnum = get_val(row_idx, ["Regdnum", "Regdum", "Reg No", "Regd No", "Registration No", "Registration Number"])
            chassis_no = get_val(row_idx, ["Chassis No.", "Chassis No", "Chassis Number", "Chassis_No"])
            settlement_id = get_val(row_idx, ["Settlement ID", "Settlement Id", "Settlement_ID", "CAPS ID"])
            cust_name = get_val(row_idx, ["Customer Name", "Customer_Name", "Name", "Borrower Name"])

            if not loan_no and not settlement_id and not regdnum:
                continue

            sheet_processed += 1
            total_processed_all += 1

            settlement_amt = _clean_num(get_val(row_idx, ["Settlement Amount", "Settlement Amt", "Settlement_Amount", "Request Amount"]))
            total_os = _clean_num(get_val(row_idx, ["Total Outstanding", "Total Outstanding Amount", "Total O/S", "POS", "Total Dues"]))
            instalments = _clean_num(get_val(row_idx, ["No. of Instalment", "No of Instalment", "No. of Installment", "Instalments", "Installments", "Tenure"]))
            instalments_int = int(instalments) if instalments is not None else None

            start_month_raw = get_raw_val(row_idx, ["Start Month of Settlement", "Start Month", "Settlement Start Month", "Settlement Month"])
            start_month_end_dt = _month_end_date(start_month_raw, parse_to_date, ws=ws, row_idx=row_idx)
            due_date_raw = get_raw_val(row_idx, ["Due Date", "Settlement Due Date", "First Due Date"])
            due_date_dt = parse_to_date(due_date_raw, ws=ws, row_idx=row_idx)
            link_loan = get_val(row_idx, ["Link Loan", "Linked Loan", "Link Loan No", "Linked Loan No", "Link Loan Available"])
            has_link_loan = bool(link_loan and link_loan.lower() not in ("na", "nan", "none", "no", "-", "0", ""))

            row_keys = [loan_no, regdnum, chassis_no, settlement_id]
            if has_link_loan and val_rule.get("allow_link_loan_fallback", True):
                row_keys.append(link_loan)

            matched_docs = find_docs_by_keys(row_keys)
            evidence_file_names = [d["file_name"] for d in matched_docs]

            observations = []
            obs_types = []

            # ------------------------------------------------------------------
            # 1. VALIDATE VALUATION AMOUNT (Loan No. X Regdnum X Chassis No.)
            # ------------------------------------------------------------------
            valuation_val = None
            if val_rule.get("enabled", True):
                val_keys = [loan_no, regdnum, chassis_no]
                if has_link_loan and val_rule.get("allow_link_loan_fallback", True):
                    val_keys.append(link_loan)
                val_docs = [
                    d for d in find_docs_by_keys(val_keys)
                    if d.get("file_type") in ("pdf", "png", "jpg", "jpeg", "tiff", "bmp")
                    and (
                        "valuation" in d.get("file_name", "").lower()
                        or "idv" in d.get("file_name", "").lower()
                        or "insurance" in d.get("file_name", "").lower()
                        or "valuation" in d.get("full_text_lower", "")
                        or "idv" in d.get("full_text_lower", "")
                        or "insured declared value" in d.get("full_text_lower", "")
                    )
                ]
                for vd in val_docs:
                    extracted_val = _extract_labeled_amount(
                        vd.get("full_text", ""),
                        [
                            r"Valuation\s*Amount",
                            r"Assessed\s*Value",
                            r"Market\s*Value",
                            r"IDV\s*Value",
                            r"Insured\s*Declared\s*Value\s*(?:\(IDV\))?",
                            r"Total\s*IDV",
                            r"\bIDV\b"
                        ]
                    )
                    if extracted_val is not None:
                        valuation_val = extracted_val
                        break

                if valuation_val is None:
                    observations.append("Valuation / IDV PDF missing or amount not found")
                    obs_types.append("VALUATION_MISSING")

            # ------------------------------------------------------------------
            # 2. VALIDATE APPROVAL (CAPS MIS + EML + DFA + Name/Role of Approver)
            # ------------------------------------------------------------------
            approval_summary_parts = []
            all_approval_dates = []

            if appr_rule.get("enabled", True):
                req_nms = _get_required_national_managers(settlement_amt, approvers, dfa_rules)

                # Check CAPS MIS by Settlement ID (or Loan No fallback)
                caps_rec = caps_by_sid.get(settlement_id.upper()) or caps_by_loan.get(loan_no.upper())
                caps_approved = False
                caps_appr_date = None
                if caps_rec and appr_rule.get("check_caps_mis", True):
                    caps_status_str = ""
                    for k, v in caps_rec.items():
                        if "status" in k:
                            caps_status_str = str(v).lower()
                        elif "approval date" in k or "approved date" in k or "date" in k:
                            d_parsed = parse_to_date(v)
                            if d_parsed and not caps_appr_date:
                                caps_appr_date = d_parsed
                    if "approved" in caps_status_str or "approve" in caps_status_str or caps_appr_date:
                        caps_approved = True
                        if caps_appr_date:
                            all_approval_dates.append(caps_appr_date)
                            approval_summary_parts.append(f"CAPS: {format_date_clean(caps_appr_date)}")
                        else:
                            approval_summary_parts.append("CAPS: Approved")

                # Check Email Approvals (.eml / .msg / images)
                nm_approvals_found = {}  # nm_name -> date
                if appr_rule.get("check_eml_approvals", True):
                    eml_docs = [
                        d for d in matched_docs
                        if d.get("file_type") in ("eml", "msg", "png", "jpg", "jpeg", "txt")
                        and any(kw in d.get("full_text_lower", "") for kw in ("approved", "approval", "approve", "ok to proceed", "recommended"))
                    ]
                    for ed in eml_docs:
                        txt = ed.get("full_text", "")
                        txt_l = ed.get("full_text_lower", "")
                        sender_l = _extract_email_sender(txt).lower()
                        edate = _extract_email_header_date(txt, parse_to_date) or extract_date_from_text(txt)

                        # Match against required National Managers
                        for nm in req_nms:
                            nm_name_l = nm["name"].lower()
                            nm_email_l = nm["email"].lower()
                            if (
                                (nm_email_l and (nm_email_l in sender_l or nm_email_l in txt_l))
                                or (nm_name_l and (nm_name_l in sender_l or nm_name_l in txt_l))
                            ):
                                if nm["name"] not in nm_approvals_found or (edate and nm_approvals_found[nm["name"]] is None):
                                    nm_approvals_found[nm["name"]] = edate

                        # Also capture generic approval date if no NM list exists
                        if not req_nms and edate:
                            all_approval_dates.append(edate)
                            approval_summary_parts.append(f"Email: {format_date_clean(edate)}")

                for nm in req_nms:
                    if nm["name"] in nm_approvals_found:
                        dt_val = nm_approvals_found[nm["name"]]
                        if dt_val:
                            all_approval_dates.append(dt_val)
                            approval_summary_parts.append(f"{nm['name']}: {format_date_clean(dt_val)}")
                        else:
                            approval_summary_parts.append(f"{nm['name']}: Approved")

                # Validate all National Managers approved (unless CAPS approved covers it)
                if req_nms and appr_rule.get("require_all_national_managers_per_dfa", True) and not caps_approved:
                    missing_nms = [nm["name"] for nm in req_nms if nm["name"] not in nm_approvals_found]
                    if missing_nms:
                        observations.append(f"Missing National Manager Approval(s): {', '.join(missing_nms)}")
                        obs_types.append("APPROVAL_MISSING")
                elif not req_nms and not caps_approved and not all_approval_dates:
                    observations.append("No CAPS or Email Approval found")
                    obs_types.append("APPROVAL_MISSING")

                # Validate approval on or before end of Start Month of Settlement
                if appr_rule.get("require_before_end_of_start_month", True) and start_month_end_dt and all_approval_dates:
                    late_dates = [d for d in all_approval_dates if d > start_month_end_dt]
                    if late_dates:
                        observations.append(
                            f"Approval dated {format_date_clean(max(late_dates))} is after Start Month end ({format_date_clean(start_month_end_dt)})"
                        )
                        obs_types.append("APPROVAL_LATE")

            approval_cell_str = " | ".join(approval_summary_parts) if approval_summary_parts else "Pending / Not Found"

            # ------------------------------------------------------------------
            # 3. VALIDATE FINAL OFFER LETTER STATUS (Loan No.)
            # ------------------------------------------------------------------
            offer_letter_status = "Not Checked"
            if offer_rule.get("enabled", True):
                offer_docs = [
                    d for d in find_docs_by_keys([loan_no, settlement_id])
                    if d.get("file_type") in ("pdf", "png", "jpg", "jpeg")
                    and ("offer" in d.get("file_name", "").lower() or "offer letter" in d.get("full_text_lower", "") or "settlement letter" in d.get("full_text_lower", ""))
                ]
                if not offer_docs:
                    offer_letter_status = "Offer Letter PDF Missing"
                    observations.append("Final Offer Letter PDF missing")
                    obs_types.append("OFFER_LETTER_MISSING")
                else:
                    od = offer_docs[0]
                    otxt = od.get("full_text", "")
                    mismatches = []

                    if offer_rule.get("verify_settlement_amount", True) and settlement_amt is not None:
                        let_amt = _extract_labeled_amount(otxt, [r"Settlement\s*Amount", r"Agreed\s*Settlement\s*Amount", r"Offer\s*Amount"])
                        if let_amt is None or abs(let_amt - settlement_amt) > 1.0:
                            mismatches.append(f"Settlement Amt mismatch (Letter: {let_amt} vs MIS: {settlement_amt})")

                    if offer_rule.get("verify_total_outstanding", True) and total_os is not None:
                        let_os = _extract_labeled_amount(otxt, [r"Total\s*Outstanding\s*(?:Amount)?", r"Outstanding\s*Amount", r"Total\s*Dues"])
                        if let_os is None or abs(let_os - total_os) > 1.0:
                            mismatches.append(f"Total O/S mismatch (Letter: {let_os} vs MIS: {total_os})")

                    if offer_rule.get("verify_instalments", True) and instalments_int is not None:
                        let_inst = _extract_labeled_int(otxt, [r"No\.?\s*of\s*Instal?ments?", r"Instal?ments?", r"Number\s*of\s*Instal?ments?"])
                        if let_inst is None or let_inst != instalments_int:
                            mismatches.append(f"Instalment mismatch (Letter: {let_inst} vs MIS: {instalments_int})")

                    letter_dt = extract_date_from_text(otxt)
                    if offer_rule.get("require_letter_after_approval", True) and letter_dt and all_approval_dates:
                        latest_appr = max(all_approval_dates)
                        if letter_dt < latest_appr:
                            mismatches.append(
                                f"Letter Date ({format_date_clean(letter_dt)}) is before Approval Date ({format_date_clean(latest_appr)})"
                            )

                    if mismatches:
                        offer_letter_status = "; ".join(mismatches)
                        observations.append(f"Offer Letter: {offer_letter_status}")
                        obs_types.append("OFFER_LETTER_MISMATCH")
                    else:
                        offer_letter_status = f"Matched ({format_date_clean(letter_dt)})" if letter_dt else "Matched"

            # ------------------------------------------------------------------
            # 4. VALIDATE MANAGER DECLARATION (Loan No. X Settlement ID)
            # ------------------------------------------------------------------
            decl_status = "Not Checked"
            decl_loan_col = ""
            decl_due_col = ""
            decl_inst_col = ""
            decl_down_col = ""

            if decl_rule.get("enabled", True):
                decl_docs = [
                    d for d in find_docs_by_keys([loan_no, settlement_id])
                    if d.get("file_type") in ("eml", "msg", "png", "jpg", "jpeg", "pdf", "txt")
                    and ("hereby confirm" in d.get("full_text_lower", "") or "personally discussed" in d.get("full_text_lower", "") or "declaration" in d.get("file_name", "").lower())
                ]
                if not decl_docs:
                    decl_status = "Declaration Missing"
                    decl_loan_col = "Missing"
                    decl_due_col = "Missing"
                    decl_inst_col = "Missing"
                    decl_down_col = "Missing (Link Loan Exists)" if has_link_loan else "Not Required"
                    observations.append("Collection Manager Declaration missing")
                    obs_types.append("DECLARATION_MISSING")
                else:
                    dtxt = "\n".join(d.get("full_text", "") for d in decl_docs)
                    dtxt_l = dtxt.lower()
                    decl_issues = []

                    # a. Loan No.
                    if loan_no and loan_no.lower() in dtxt_l:
                        decl_loan_col = "Matched"
                    else:
                        decl_loan_col = "Mismatch / Missing"
                        decl_issues.append("Loan No. missing in declaration")

                    # b. Due Date
                    m_due = re.search(r'payable\s+by\s+([0-9]{1,2}[-/.][A-Za-z0-9]{2,3}[-/.][0-9]{2,4})', dtxt, re.IGNORECASE)
                    decl_due_parsed = parse_to_date(m_due.group(1)) if m_due else None
                    if decl_due_parsed:
                        if due_date_dt and decl_due_parsed != due_date_dt:
                            decl_due_col = f"Mismatch ({format_date_clean(decl_due_parsed)})"
                            decl_issues.append("Due Date mismatch in declaration")
                        else:
                            decl_due_col = format_date_clean(decl_due_parsed)
                    else:
                        decl_due_col = "Missing"
                        decl_issues.append("Due Date missing in declaration")

                    # c. Instalment (& Amount)
                    m_inst = re.search(r'in\s+(\d+)\s+instal?ments?', dtxt, re.IGNORECASE)
                    decl_inst_val = int(m_inst.group(1)) if m_inst else None
                    if decl_inst_val is not None and (instalments_int is None or decl_inst_val == instalments_int):
                        decl_inst_col = f"Matched ({decl_inst_val})"
                    else:
                        decl_inst_col = f"Mismatch ({decl_inst_val})" if decl_inst_val is not None else "Missing"
                        decl_issues.append("Instalment count missing/mismatch in declaration")

                    # d. Downgrade (only required if link loan is available)
                    has_downgrade_line = "downgrade" in dtxt_l or "linked account" in dtxt_l
                    if has_link_loan and decl_rule.get("require_downgrade_if_link_loan", True):
                        if has_downgrade_line:
                            decl_down_col = "Present"
                        else:
                            decl_down_col = "Missing (Link Loan Exists)"
                            decl_issues.append("Downgrade clause missing in declaration for Link Loan")
                    else:
                        decl_down_col = "Present" if has_downgrade_line else "Not Required"

                    if decl_issues:
                        decl_status = "Invalid / Incomplete"
                        observations.extend(decl_issues)
                        obs_types.append("DECLARATION_INVALID")
                    else:
                        decl_status = "Valid"

            # ------------------------------------------------------------------
            # 5. CUSTOM USER-DEFINED RULES
            # ------------------------------------------------------------------
            custom_obs, custom_out_vals = evaluate_custom_rules(
                custom_rules=custom_rules,
                get_val_fn=get_val,
                get_raw_val_fn=get_raw_val,
                parse_date_fn=parse_to_date,
                matched_docs_fn=find_docs_by_keys,
                batch_excel_rows=batch_excel_rows,
                ws=ws,
                row_idx=row_idx
            )
            if custom_obs:
                observations.extend(custom_obs)
                obs_types.append("CUSTOM_RULE_FLAG")

            final_obs_str = " | ".join(observations) if observations else "No observation"
            is_observation = len(observations) > 0
            primary_obs_type = obs_types[0] if obs_types else "CLEAN"

            # Write cells strictly in appended columns
            c_val = ws.cell(row=row_idx, column=out_col_indices["Valuation Amount"])
            if valuation_val is not None:
                c_val.value = valuation_val
                c_val.number_format = "#,##0"
                c_val.alignment = Alignment(horizontal="right", vertical="center")
            else:
                c_val.value = "Not Found"
                c_val.alignment = Alignment(horizontal="center", vertical="center")

            c_off = ws.cell(row=row_idx, column=out_col_indices["Final Offer Letter"], value=offer_letter_status)
            c_off.alignment = Alignment(horizontal="left", vertical="center")

            c_app = ws.cell(row=row_idx, column=out_col_indices["Approval Date - Approver wise"], value=approval_cell_str)
            c_app.alignment = Alignment(horizontal="left", vertical="center")

            ws.cell(row=row_idx, column=out_col_indices["Manager Declaration Status"], value=decl_status).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row_idx, column=out_col_indices["Declaration - Loan No."], value=decl_loan_col).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row_idx, column=out_col_indices["Declaration - Due Date"], value=decl_due_col).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row_idx, column=out_col_indices["Declaration - Instalment"], value=decl_inst_col).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row_idx, column=out_col_indices["Declaration - Downgrade"], value=decl_down_col).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row_idx, column=out_col_indices["Final Observations"], value=final_obs_str).alignment = Alignment(horizontal="left", vertical="center")

            for cname, cval in custom_out_vals.items():
                if cname in out_col_indices:
                    ws.cell(row=row_idx, column=out_col_indices[cname], value=cval).alignment = Alignment(horizontal="left", vertical="center")

            if is_observation:
                sheet_obs += 1
                observations_all += 1
            else:
                sheet_clean += 1
                clean_passes_all += 1

            sheet_breakdown[primary_obs_type] = sheet_breakdown.get(primary_obs_type, 0) + 1
            breakdown_all[primary_obs_type] = breakdown_all.get(primary_obs_type, 0) + 1

            row_item = {
                "row_index": row_idx,
                "sheet_name": curr_sheet_name,
                "receipt_number": settlement_id,
                "account_number": loan_no,
                "customer_name": cust_name,
                "amount": settlement_amt or 0.0,
                "actual_deposit_date": format_date_clean(max(all_approval_dates)) if all_approval_dates else "",
                "cancellation_date": str(int(valuation_val)) if valuation_val is not None else "Not Found",
                "caps_status": offer_letter_status,
                "nch_approval": decl_status,
                "auditors_remarks": final_obs_str,
                "observation_type": primary_obs_type,
                "is_observation": 1 if is_observation else 0,
                "evidence_docs": evidence_file_names
            }
            if len(preview_rows) < 100:
                preview_rows.append(row_item)

            all_reconciled_results.append({
                "id": str(uuid.uuid4()),
                "batch_id": batch_id,
                "template_id": template_id,
                "sheet_name": curr_sheet_name,
                "row_id": f"{target_wb_path.stem}_{curr_sheet_name}_{row_idx}",
                "account_number": loan_no,
                "receipt_number": settlement_id,
                "customer_name": cust_name,
                "amount": settlement_amt or 0.0,
                "receipt_date": format_date_clean(start_month_end_dt),
                "deposit_date": format_date_clean(due_date_dt),
                "actual_deposit_date": approval_cell_str,
                "cancellation_date": str(int(valuation_val)) if valuation_val is not None else "Not Found",
                "caps_status": offer_letter_status,
                "nch_approval": decl_status,
                "auditors_remarks": final_obs_str,
                "delay_days": 0,
                "delay_reason": "",
                "is_observation": 1 if is_observation else 0,
                "observation_type": primary_obs_type,
                "evidence_docs": evidence_file_names,
                "row_snapshot": {
                    col_name: get_val(row_idx, [col_name])
                    for col_name in list(header_map.keys())[:30]
                }
            })

        sheets_breakdown[curr_sheet_name] = {
            "total": sheet_processed,
            "total_records": sheet_processed,
            "clean": sheet_clean,
            "clean_passes": sheet_clean,
            "observations": sheet_obs,
            "total_observations": sheet_obs,
            "breakdown": sheet_breakdown
        }

    try:
        save_reconciliation_results(batch_id, template_id, all_reconciled_results)
    except Exception as e:
        print("Warning: could not save loan settlement results to DB:", e)

    if not output_path:
        exports_dir = Path("data/exports")
        exports_dir.mkdir(parents=True, exist_ok=True)
        output_path = exports_dir / f"Validated_{target_wb_path.name}"
    else:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

    wb.save(output_path)

    processed_sheet_names = [ws.title for ws in target_sheets]
    primary_sheet_name = (
        processed_sheet_names[0]
        if len(processed_sheet_names) == 1
        else f"All ({len(processed_sheet_names)} Sheets: {', '.join(processed_sheet_names)})"
    )

    return {
        "success": True,
        "target_file_name": target_wb_path.name,
        "sheet_name": primary_sheet_name,
        "sheets_processed": processed_sheet_names,
        "output_path": str(output_path),
        "output_file_name": output_path.name,
        "summary": {
            "total_records": total_processed_all,
            "clean_passes": clean_passes_all,
            "total_observations": observations_all,
            "breakdown": breakdown_all,
            "sheets_breakdown": sheets_breakdown
        },
        "preview_rows": preview_rows
    }
