import re
import uuid
from datetime import datetime, time as dtime
from email.utils import parsedate_to_datetime
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from custom_rules_engine import build_batch_excel_index, evaluate_custom_rules
from database import get_db, get_template, save_reconciliation_results


def _norm_key(val) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", "", str(val)).strip().upper()


def _load_repo_reference_excels(batch_id: str) -> dict:
    """
    Indexes LRN Data, Presale Data, and Repokit Status workbooks from the batch.
    """
    excel_rows = build_batch_excel_index(batch_id, get_db)

    lrn_by_loan = {}
    presale_by_loan = {}
    repokit_status_by_loan = {}

    for erow in excel_rows:
        fname = erow["file_name"].lower()
        rd = erow["row_data_lower"]

        loan_val = ""
        for k, v in rd.items():
            if any(alias in k for alias in ("lan no", "lan", "loan number", "loan no", "agreement")):
                if v and str(v).strip():
                    loan_val = _norm_key(v)
                    break
        if not loan_val:
            continue

        if "lrn" in fname:
            link = ""
            for k, v in rd.items():
                if "link" in k or "url" in k:
                    sv = str(v or "").strip()
                    if sv and sv.lower() not in ("na", "nan", "none", "-"):
                        link = sv
                        break
            lrn_by_loan[loan_val] = link
        elif "presale" in fname or "pre-sale" in fname:
            link = ""
            for k, v in rd.items():
                if "link" in k or "url" in k:
                    sv = str(v or "").strip()
                    if sv and sv.lower() not in ("na", "nan", "none", "-"):
                        link = sv
                        break
            presale_by_loan[loan_val] = link
        elif "repokit status" in fname or "repo kit status" in fname:
            status_val = ""
            for k, v in rd.items():
                if "status" in k:
                    status_val = str(v or "").strip()
                    break
            repokit_status_by_loan[loan_val] = status_val

    return {
        "excel_rows": excel_rows,
        "lrn_by_loan": lrn_by_loan,
        "presale_by_loan": presale_by_loan,
        "repokit_status_by_loan": repokit_status_by_loan,
    }


def _extract_msg_datetime(text: str, parse_to_date):
    m = re.search(r"^Date:\s*(.+)$", text, re.MULTILINE | re.IGNORECASE)
    if not m:
        return None
    raw = m.group(1).strip()
    try:
        dt = parsedate_to_datetime(raw)
        return dt.date()
    except Exception:
        return parse_to_date(raw)


def _extract_time_from_val(val) -> dtime | None:
    if isinstance(val, datetime):
        # Excel date-only cells load as 00:00:00 — treat midnight as "no time recorded"
        if val.hour == 0 and val.minute == 0 and val.second == 0:
            return None
        return val.time()
    if isinstance(val, dtime):
        if val.hour == 0 and val.minute == 0 and val.second == 0:
            return None
        return val
    s = str(val or "").strip()
    if not s:
        return None
    m = re.search(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(AM|PM)?\b", s, re.IGNORECASE)
    if not m:
        return None
    hh = int(m.group(1))
    mm = int(m.group(2))
    ampm = (m.group(4) or "").upper()
    if ampm == "PM" and hh < 12:
        hh += 12
    elif ampm == "AM" and hh == 12:
        hh = 0
    if 0 <= hh <= 23 and 0 <= mm <= 59:
        return dtime(hh, mm)
    return None


def populate_repo_kit_workbook(
    target_wb_path: Path,
    batch_id: str,
    template_id: str,
    reconciler,
    docs: list,
    parse_to_date,
    format_date_clean,
    extract_date_from_text,
    sheet_name: str = None,
    output_path: Path = None,
) -> dict:
    """
    Executes YesBank Repo Kit audit rules across the target Repo Tracker MIS workbook.
    Leaves all original columns untouched and appends the 11 audit output columns at the end.
    """
    tpl = get_template(template_id)
    config = tpl.get("config", {})
    rules = config.get("rules", {})
    custom_rules = config.get("custom_rules", [])

    rk_pdf_rule = rules.get("repokit_pdf_check", {})
    timing_rule = rules.get("repo_timing_check", {})
    appr_rule = rules.get("issuance_approval_check", {})
    lrn_rule = rules.get("lrn_presale_check", {})
    rel_rule = rules.get("release_docs_check", {})
    kyc_rule = rules.get("kyc_check", {})
    inv_rule = rules.get("inventory_check", {})

    ref_data = _load_repo_reference_excels(batch_id)
    lrn_by_loan = ref_data["lrn_by_loan"]
    presale_by_loan = ref_data["presale_by_loan"]
    repokit_status_by_loan = ref_data["repokit_status_by_loan"]
    batch_excel_rows = ref_data["excel_rows"]

    wb = openpyxl.load_workbook(target_wb_path)

    # Detect target sheets containing LAN No / Repokit No. / Loan Number
    target_sheets = []
    if sheet_name and sheet_name != "ALL" and sheet_name in wb.sheetnames:
        target_sheets = [wb[sheet_name]]
    else:
        for sname in wb.sheetnames:
            candidate = wb[sname]
            first_row = [
                str(candidate.cell(row=1, column=c).value or "").strip().lower().replace("\n", " ")
                for c in range(1, candidate.max_column + 1)
            ]
            if any("lan" in h or "repokit" in h or "loan" in h for h in first_row):
                target_sheets.append(candidate)
        if not target_sheets:
            target_sheets = [wb.active]

    audit_header_fill = PatternFill(start_color="065F46", end_color="065F46", fill_type="solid")
    audit_header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")

    custom_out_cols = []
    for cr in custom_rules:
        if cr.get("enabled", True) and (cr.get("output_column") or "").strip():
            cname = cr["output_column"].strip()
            if cname not in custom_out_cols:
                custom_out_cols.append(cname)

    standard_out_cols = [
        "Repokit PDF Status",
        "Repokit No. Match",
        "Issuance Approval Status",
        "Repo Timing Check",
        "LRN File / Link Status",
        "Pre-Sale File / Link Status",
        "Release Docs Status",
        "KYC Check",
        "Indemnity Bond / BSR Check",
        "Inventory / Stamp / Signature Check",
        "Final Observations",
    ]
    all_out_cols = standard_out_cols + [c for c in custom_out_cols if c not in standard_out_cols]

    # Pre-index unstructured docs by lowercase filename & text
    unstruct_docs = [d for d in docs if d.get("file_type") not in ("xlsx", "xls", "csv")]

    def find_docs(loan_no: str, cust_name: str, repokit_no: str, reg_no: str = "") -> list:
        # Composite Primary Key Hierarchy:
        # 1. Loan Number (incl. AGR / Agreement aliases)
        # 2. Customer Name (fallback)
        # 3. Repokit / Replicate No. (fallback)
        l_clean = loan_no.strip().lower() if loan_no else ""
        c_clean = cust_name.strip().lower() if cust_name else ""
        r_clean = repokit_no.strip().lower() if repokit_no else ""
        reg_clean = reg_no.strip().lower() if reg_no else ""

        matched = []
        for d in unstruct_docs:
            fn = d.get("file_name", "").lower()
            txt = d.get("full_text_lower", "")
            hay = fn + " " + txt
            if l_clean and len(l_clean) >= 6 and l_clean in hay:
                matched.append(d)
            elif r_clean and len(r_clean) >= 6 and r_clean in hay:
                matched.append(d)
            elif reg_clean and len(reg_clean) >= 6 and reg_clean in hay:
                matched.append(d)
            elif not l_clean and c_clean and len(c_clean) >= 5 and c_clean in hay:
                matched.append(d)
        return matched

    total_processed_all = 0
    clean_passes_all = 0
    observations_all = 0
    breakdown_all = {}
    sheets_breakdown = {}
    all_reconciled_results = []
    preview_rows = []

    start_win = dtime(8, 0)
    end_win = dtime(19, 0)
    try:
        st_str = timing_rule.get("start_time", "08:00")
        en_str = timing_rule.get("end_time", "19:00")
        start_win = dtime(int(st_str.split(":")[0]), int(st_str.split(":")[1]))
        end_win = dtime(int(en_str.split(":")[0]), int(en_str.split(":")[1]))
    except Exception:
        pass

    for ws in target_sheets:
        curr_sheet_name = ws.title

        header_map = {}
        header_map_lower = {}
        for col_idx in range(1, ws.max_column + 1):
            val = ws.cell(row=1, column=col_idx).value
            if val is not None:
                clean_val = str(val).strip().replace("\n", " ")
                clean_val = re.sub(r"\s+", " ", clean_val)
                if clean_val not in header_map:
                    header_map[clean_val] = col_idx
                if clean_val.lower() not in header_map_lower:
                    header_map_lower[clean_val.lower()] = col_idx

        def find_col(aliases):
            for a in aliases:
                al = re.sub(r"\s+", " ", a.strip().lower())
                if al in header_map_lower:
                    return header_map_lower[al]
            # Soft substring fallback
            for a in aliases:
                al = re.sub(r"\s+", " ", a.strip().lower())
                for hk, col_i in header_map_lower.items():
                    if al == hk or (len(al) >= 5 and al in hk):
                        return col_i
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
                ws.column_dimensions[get_column_letter(new_idx)].width = 25
                out_col_indices[cname] = new_idx
                header_map[cname] = new_idx
                header_map_lower[cname.lower()] = new_idx

        sheet_processed = 0
        sheet_clean = 0
        sheet_obs = 0
        sheet_breakdown = {}

        for row_idx in range(2, ws.max_row + 1):
            lan_no = get_val(row_idx, ["LAN No", "Loan Number", "Loan No", "Agreement Number", "AGR"])
            repokit_no = get_val(row_idx, ["Repokit No.", "Repokit No", "Replicate Number", "Repo Kit No"])
            cust_name = get_val(row_idx, ["Customer Name", "Borrower Name", "Name"])
            if not lan_no and not repokit_no and not cust_name:
                continue

            sheet_processed += 1
            total_processed_all += 1

            reg_no = get_val(row_idx, ["Registration No", "Regdnum", "Reg No"])
            repo_or_surr = get_val(row_idx, ["Repo/ Surrender", "Repo / Surrender", "Repo/Surrender"]).lower()
            is_surrender = "surrender" in repo_or_surr
            curr_status = get_val(row_idx, ["Current Status of Vehicle", "Current Status"]).lower()
            is_release = "release" in curr_status
            is_sale = "sale" in curr_status

            repo_date_raw = get_raw_val(row_idx, ["Repo Date", "Possession Date"])
            repo_dt = parse_to_date(repo_date_raw, ws=ws, row_idx=row_idx)
            repo_time = _extract_time_from_val(repo_date_raw)

            lan_key = _norm_key(lan_no)
            matched_docs = find_docs(lan_no, cust_name, repokit_no, reg_no)
            evidence_names = [d["file_name"] for d in matched_docs]

            pdf_docs = [
                d for d in matched_docs
                if d.get("file_type") == "pdf"
                and "bond" not in d.get("file_name", "").lower()
                and "release" not in d.get("file_name", "").lower()
                and "kyc" not in d.get("file_name", "").lower()
            ]
            email_docs = [d for d in matched_docs if d.get("file_type") in ("msg", "eml")]
            release_docs = [
                d for d in matched_docs
                if any(kw in (d.get("file_name", "").lower() + " " + d.get("full_text_lower", "")[:300]) for kw in ("release", "bond", "agr", "witn", "bsr", "kyc", "pan", "aadhaar", "indemnity"))
                or (d.get("file_type") in ("jpg", "jpeg", "png", "tif", "tiff") and lan_no.lower() in d.get("full_text_lower", ""))
            ]

            observations = []
            obs_types = []

            # 1. Repokit PDF & Replicate/Repokit No. Match
            rk_pdf_status = "Not Found"
            rk_no_match = "Not Found"
            if rk_pdf_rule.get("enabled", True):
                if pdf_docs:
                    rk_pdf_status = "Yes"
                    combined_pdf_txt = "\n".join(d.get("full_text_lower", "") for d in pdf_docs)
                    is_meta_only = all(
                        d.get("full_text_lower", "").startswith("repokit pdf:")
                        and len(d.get("full_text_lower", "")) < 120
                        for d in pdf_docs
                    )
                    if repokit_no and repokit_no.lower() in combined_pdf_txt:
                        rk_no_match = "Matched"
                    elif is_meta_only or not combined_pdf_txt.strip():
                        rk_no_match = "OCR Pending"
                    else:
                        rk_no_match = "Mismatch / Verify"
                        observations.append(f"Repokit No. ({repokit_no}) not matched in PDF")
                        obs_types.append("REPOKIT_NO_MISMATCH")
                else:
                    # Fallback check against Repokit Status master Excel
                    excel_status = repokit_status_by_loan.get(lan_key, "")
                    if excel_status.lower() == "yes":
                        rk_pdf_status = "Yes (Tracker)"
                        rk_no_match = "Verify PDF"
                    else:
                        rk_pdf_status = "Not Found"
                        rk_no_match = "Not Found"
                        observations.append("Repokit PDF Not Found")
                        obs_types.append("REPOKIT_MISSING")

            # 2. Issuance Approval Email Check
            issuance_appr_status = "Not Found"
            if appr_rule.get("enabled", True):
                appr_emails = [
                    d for d in email_docs
                    if any(kw in (d.get("file_name", "").lower() + " " + d.get("full_text_lower", "")) for kw in ("approval", "approve", "repo kit", "repokit", "pls share"))
                ]
                if appr_emails:
                    appr_dates = [dt for dt in (_extract_msg_datetime(d.get("full_text", ""), parse_to_date) for d in appr_emails) if dt]
                    if appr_dates:
                        latest_appr = max(appr_dates)
                        issuance_appr_status = f"Yes ({format_date_clean(latest_appr)})"
                        if repo_dt and repo_dt < latest_appr:
                            observations.append(
                                f"Repo Date ({format_date_clean(repo_dt)}) is before Approval ({format_date_clean(latest_appr)})"
                            )
                            obs_types.append("REPO_BEFORE_APPROVAL")
                    else:
                        issuance_appr_status = "Yes"
                else:
                    issuance_appr_status = "Not Found"
                    observations.append("Issuance Approval Mail Not Found")
                    obs_types.append("APPROVAL_MISSING")

            # 3. Repo Timing Check (08:00 AM - 07:00 PM)
            timing_status = "Not Checked"
            if timing_rule.get("enabled", True):
                # Check Excel Repo Date time first, then PDF OCR text
                eff_time = repo_time
                if not eff_time and pdf_docs:
                    for pd in pdf_docs:
                        eff_time = _extract_time_from_val(pd.get("full_text", ""))
                        if eff_time:
                            break
                if eff_time:
                    if start_win <= eff_time <= end_win:
                        timing_status = f"OK ({eff_time.strftime('%H:%M')})"
                    else:
                        timing_status = f"Outside Hours ({eff_time.strftime('%H:%M')})"
                        observations.append(f"Repo timing {eff_time.strftime('%H:%M')} outside 08:00-19:00 window")
                        obs_types.append("TIMING_VIOLATION")
                else:
                    timing_status = "Time Missing"

            # 4. LRN & Pre-Sale Links (Present -> populate; Missing -> leave BLANK for manual update!)
            lrn_val = ""
            presale_val = ""
            if lrn_rule.get("enabled", True):
                lrn_val = lrn_by_loan.get(lan_key, "") or ""
                presale_val = presale_by_loan.get(lan_key, "") or ""

            # 5. Release Documentation, KYC & Indemnity Bond / BSR (RESTRICTED to Repo Release cases!)
            rel_docs_status = "Not Applicable"
            kyc_status = "Not Applicable"
            bond_bsr_status = "Not Applicable"
            if is_release and rel_rule.get("enabled", True):
                if release_docs:
                    rel_docs_status = "Yes"
                    rel_text = " ".join(d.get("file_name", "").lower() + " " + d.get("full_text_lower", "") for d in release_docs)

                    # KYC Rule: PAN allowed, Aadhaar triggers observation
                    if kyc_rule.get("enabled", True):
                        has_aadhaar = any(w in rel_text for w in ("aadhaar", "aadhar", "uidai"))
                        has_pan = any(w in rel_text for w in ("pan card", "permanent account", "pan no", "pan_")) or bool(
                            get_val(row_idx, ["Buyer KYC", "PAN"]) and re.match(r"^[A-Z]{5}\d{4}[A-Z]$", get_val(row_idx, ["Buyer KYC", "PAN"]).upper())
                        )
                        if has_aadhaar:
                            kyc_status = "Aadhaar Found (Observation)"
                            observations.append("Aadhaar card used in KYC (Only PAN permitted)")
                            obs_types.append("KYC_AADHAAR")
                        elif has_pan:
                            kyc_status = "PAN (Allowed)"
                        else:
                            kyc_status = "Not Found"
                            observations.append("Buyer/Customer KYC Not Found")
                            obs_types.append("KYC_MISSING")

                    # Indemnity Bond & BSR Approval
                    has_bond = any(w in rel_text for w in ("bond", "indemnity", "witn", "stamp duty", "first party"))
                    has_bsr = any(w in rel_text for w in ("bsr", "release approval", "repo release", "javeid"))
                    if has_bond and has_bsr:
                        bond_bsr_status = "Yes"
                    elif has_bond:
                        bond_bsr_status = "Bond Yes / BSR Verify"
                    elif has_bsr:
                        bond_bsr_status = "BSR Yes / Bond Missing"
                        observations.append("Indemnity Bond Not Found")
                        obs_types.append("BOND_MISSING")
                    else:
                        bond_bsr_status = "Not Found"
                        observations.append("Indemnity Bond / BSR Not Found")
                        obs_types.append("BOND_MISSING")
                else:
                    if rk_pdf_status == "Not Found":
                        rel_docs_status = "Release Document Not Available"
                        observations.append("Release Document Not Available")
                    else:
                        rel_docs_status = "Not Found"
                        observations.append("Release Documents Not Found")
                    kyc_status = "Not Found"
                    bond_bsr_status = "Not Found"
                    obs_types.append("RELEASE_DOCS_MISSING")

            # 6. Inventory / Stamp / Signature Check (with blank-field exception for surrendering person!)
            inv_status = "Not Checked"
            if inv_rule.get("enabled", True):
                if pdf_docs:
                    inv_txt = " ".join(d.get("full_text_lower", "") for d in pdf_docs)
                    flags = []
                    if is_surrender and "surrender" in inv_txt:
                        flags.append("Surrender case (Customer sign required)")
                    elif not is_surrender and inv_rule.get("exempt_surrender_person_blank", True):
                        # Explicitly exempt blank name/signature of person surrendering asset
                        pass
                    if "police" in inv_txt and "intimation" in inv_txt and not re.search(r"\d{1,2}:\d{2}", inv_txt):
                        flags.append("Police intimation time missing")
                        observations.append("Police intimation time missing")
                        obs_types.append("INTIMATION_TIME_MISSING")
                    inv_status = "; ".join(flags) if flags else "Verify Stamps/Sign"
                else:
                    inv_status = "Not Found"

            # 7. User-defined Declarative Custom Rules
            custom_obs, custom_out_vals = evaluate_custom_rules(
                custom_rules=custom_rules,
                get_val_fn=get_val,
                get_raw_val_fn=get_raw_val,
                parse_date_fn=parse_to_date,
                matched_docs_fn=lambda kvs: find_docs(
                    kvs[0] if kvs else lan_no,
                    cust_name,
                    repokit_no,
                    reg_no,
                ),
                batch_excel_rows=batch_excel_rows,
                ws=ws,
                row_idx=row_idx,
            )
            if custom_obs:
                observations.extend(custom_obs)
                obs_types.append("CUSTOM_RULE_FLAG")

            final_obs = " | ".join(observations) if observations else "No observation"
            is_obs = len(observations) > 0
            primary_obs_type = obs_types[0] if obs_types else "CLEAN"

            # Write strictly appended output columns (original MIS columns untouched!)
            ws.cell(row=row_idx, column=out_col_indices["Repokit PDF Status"], value=rk_pdf_status).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row_idx, column=out_col_indices["Repokit No. Match"], value=rk_no_match).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row_idx, column=out_col_indices["Issuance Approval Status"], value=issuance_appr_status).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row_idx, column=out_col_indices["Repo Timing Check"], value=timing_status).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row_idx, column=out_col_indices["LRN File / Link Status"], value=lrn_val or None).alignment = Alignment(horizontal="left", vertical="center")
            ws.cell(row=row_idx, column=out_col_indices["Pre-Sale File / Link Status"], value=presale_val or None).alignment = Alignment(horizontal="left", vertical="center")
            ws.cell(row=row_idx, column=out_col_indices["Release Docs Status"], value=rel_docs_status).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row_idx, column=out_col_indices["KYC Check"], value=kyc_status).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row_idx, column=out_col_indices["Indemnity Bond / BSR Check"], value=bond_bsr_status).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row_idx, column=out_col_indices["Inventory / Stamp / Signature Check"], value=inv_status).alignment = Alignment(horizontal="left", vertical="center")
            ws.cell(row=row_idx, column=out_col_indices["Final Observations"], value=final_obs).alignment = Alignment(horizontal="left", vertical="center")

            for cname, cval in custom_out_vals.items():
                if cname in out_col_indices:
                    ws.cell(row=row_idx, column=out_col_indices[cname], value=cval).alignment = Alignment(horizontal="left", vertical="center")

            if is_obs:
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
                "receipt_number": repokit_no,
                "account_number": lan_no,
                "customer_name": cust_name,
                "amount": 0.0,
                "actual_deposit_date": issuance_appr_status,
                "cancellation_date": rk_pdf_status,
                "caps_status": rel_docs_status,
                "nch_approval": kyc_status,
                "auditors_remarks": final_obs,
                "observation_type": primary_obs_type,
                "is_observation": 1 if is_obs else 0,
                "evidence_docs": evidence_names[:10],
            }
            if len(preview_rows) < 100:
                preview_rows.append(row_item)

            all_reconciled_results.append({
                "id": str(uuid.uuid4()),
                "batch_id": batch_id,
                "template_id": template_id,
                "sheet_name": curr_sheet_name,
                "row_id": f"{target_wb_path.stem}_{curr_sheet_name}_{row_idx}",
                "account_number": lan_no,
                "receipt_number": repokit_no,
                "customer_name": cust_name,
                "amount": 0.0,
                "receipt_date": format_date_clean(repo_dt),
                "deposit_date": "",
                "actual_deposit_date": issuance_appr_status,
                "cancellation_date": rk_pdf_status,
                "caps_status": rel_docs_status,
                "nch_approval": kyc_status,
                "auditors_remarks": final_obs,
                "delay_days": 0,
                "delay_reason": curr_status,
                "is_observation": 1 if is_obs else 0,
                "observation_type": primary_obs_type,
                "evidence_docs": evidence_names[:10],
                "row_snapshot": {
                    "LAN No": lan_no,
                    "Repokit No.": repokit_no,
                    "Customer Name": cust_name,
                    "Status": curr_status,
                    "LRN Link": lrn_val,
                    "Pre-Sale Link": presale_val,
                },
            })

        sheets_breakdown[curr_sheet_name] = {
            "total": sheet_processed,
            "total_records": sheet_processed,
            "clean": sheet_clean,
            "clean_passes": sheet_clean,
            "observations": sheet_obs,
            "total_observations": sheet_obs,
            "breakdown": sheet_breakdown,
        }

    try:
        save_reconciliation_results(batch_id, template_id, all_reconciled_results)
    except Exception as e:
        print("Warning: could not save repo kit results to DB:", e)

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
            "sheets_breakdown": sheets_breakdown,
        },
        "preview_rows": preview_rows,
    }
