import re
import json
import uuid
import shutil
from datetime import datetime, date, timedelta
from pathlib import Path
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from database import (
    get_db, get_template, save_reconciliation_results,
    get_all_reconciliation_rows, EXTRACTED_TEXT_DIR
)
from custom_rules_engine import build_batch_excel_index, evaluate_custom_rules
from loan_settlement_engine import populate_loan_settlement_workbook
from repo_kit_engine import populate_repo_kit_workbook

def is_second_or_fourth_saturday(d: date) -> bool:
    if d.weekday() != 5:  # 5 is Saturday
        return False
    # Calculate occurrence in the month
    first_day = d.replace(day=1)
    first_sat = (5 - first_day.weekday()) % 7 + 1
    sat_number = (d.day - first_sat) // 7 + 1
    return sat_number in (2, 4)

def parse_to_date(val, ws=None, row_idx=None) -> date | None:
    """
    Universally parses a date from any source:
      - datetime.date / datetime.datetime
      - Excel formula reference e.g. '=W2', '=W277'
      - Excel numeric serial date e.g. 46147
      - Various date string formats (YYYY-MM-DD, DD-MM-YYYY, DD/MM/YYYY, DD.MM.YYYY, DD-MMM-YYYY, etc.)
    """
    if val is None:
        return None
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    if isinstance(val, datetime):
        return val.date()

    val_str = str(val).strip()
    if not val_str or val_str.lower() in ('na', 'nan', 'none', 'null', '-', ''):
        return None

    # Handle formula like =W2 or =W277
    if val_str.startswith('=') and ws is not None:
        ref = val_str[1:].strip().upper()
        m_ref = re.match(r'^([A-Z]+)(\d+)?$', ref)
        if m_ref:
            col_letters, r_num = m_ref.groups()
            target_row = int(r_num) if r_num else row_idx
            if target_row:
                try:
                    ref_val = ws[f'{col_letters}{target_row}'].value
                    if ref_val != val:
                        return parse_to_date(ref_val, ws, target_row)
                except Exception:
                    pass
        return None

    # Handle Excel numeric serial date (e.g. 46147)
    try:
        fval = float(val_str)
        if 30000 < fval < 60000:
            return (datetime(1899, 12, 30) + timedelta(days=fval)).date()
    except ValueError:
        pass

    # Clean out time component if present (e.g. '2026-04-06 00:00:00' -> '2026-04-06')
    parts = val_str.split()
    first_part = parts[0] if parts else val_str

    date_formats = [
        '%Y-%m-%d',
        '%d-%m-%Y',
        '%d/%m/%Y',
        '%d.%m.%Y',
        '%d-%b-%Y',
        '%d-%b-%y',
        '%d-%B-%Y',
        '%Y/%m/%d',
        '%m/%d/%Y',
        '%m-%d-%Y',
        '%d/%b/%Y',
        '%d/%B/%Y'
    ]

    for fmt in date_formats:
        try:
            return datetime.strptime(first_part, fmt).date()
        except ValueError:
            pass

    for fmt in date_formats:
        try:
            return datetime.strptime(val_str, fmt).date()
        except ValueError:
            pass

    return None

def format_date_clean(d: date | None, fmt: str = "%d-%b-%Y") -> str:
    """Returns a clean formatted date string like '06-Apr-2026' or empty string."""
    if not d:
        return ""
    if isinstance(d, datetime):
        d = d.date()
    return d.strftime(fmt)

def extract_date_from_text(txt: str) -> date | None:
    """Extracts and parses a date from unstructured text, email body, or OCR text."""
    if not txt:
        return None
    patterns = [
        r'\b(\d{1,2}[-/.](?:[A-Za-z]{3}|\d{1,2})[-/.](?:20)?\d{2})\b',
        r'\b(202\d[-/.]\d{1,2}[-/.]\d{1,2})\b',
        r'date[:\s]*([0-9]{1,2}[-/.][0-9]{1,2}[-/.][0-9]{2,4})',
        r'date[:\s]*([0-9]{1,2}[-/.][A-Za-z]{3}[-/.][0-9]{2,4})'
    ]
    date_formats = [
        '%Y-%m-%d', '%d-%m-%Y', '%d/%m/%Y', '%d.%m.%Y',
        '%d-%b-%Y', '%d-%b-%y', '%d-%B-%Y', '%Y/%m/%d', '%m/%d/%Y', '%m-%d-%Y'
    ]
    for pat in patterns:
        for m in re.finditer(pat, txt, re.IGNORECASE):
            s = m.group(1).strip()
            for fmt in date_formats:
                try:
                    return datetime.strptime(s, fmt).date()
                except ValueError:
                    pass
    return None

def safe_date_str(val) -> str:
    d = parse_to_date(val)
    if d:
        return d.strftime("%Y-%m-%d")
    if not val:
        return ""
    parts = str(val).strip().split()
    return parts[0] if parts else ""

class SettlementReconciler:
    def __init__(self, batch_id: str, template_id: str = "tpl_yesbank_settlement"):
        self.batch_id = batch_id
        self.template_id = template_id

        # Load template config
        tpl = get_template(template_id)
        if not tpl:
            raise ValueError(f"Template '{template_id}' not found.")
        self.template = tpl
        self.config = tpl.get("config", {})
        self.rules = self.config.get("rules", {})

    def _load_batch_documents(self):
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT id, file_name, file_type, raw_text_file, raw_text_preview, metadata FROM documents WHERE batch_id = ?", (self.batch_id,))
        docs = [dict(r) for r in cursor.fetchall()]
        conn.close()

        # Load full text mirrors for image/mail/pdf docs
        for d in docs:
            full_text = ""
            if d.get("raw_text_file"):
                text_path = EXTRACTED_TEXT_DIR.parent / d["raw_text_file"]
                if text_path.exists():
                    full_text = text_path.read_text(encoding="utf-8", errors="ignore")
            d["full_text"] = full_text or d.get("raw_text_preview", "")
            d["full_text_lower"] = d["full_text"].lower()
        return docs

    def _find_matching_evidence(self, receipt_no: str, account_no: str, docs: list) -> list:
        """Finds any documents in batch mentioning the receipt or account number."""
        matched = []
        clean_receipt = str(receipt_no).strip() if receipt_no else ""
        clean_account = str(account_no).strip() if account_no else ""

        for d in docs:
            txt = d.get("full_text", "") + " " + d.get("file_name", "")
            if clean_receipt and clean_receipt in txt:
                matched.append(d)
            elif clean_account and clean_account in txt and len(clean_account) > 6:
                matched.append(d)
        return matched

    def run(self):
        conn = get_db()
        cursor = conn.cursor()

        # Load spreadsheet rows
        cursor.execute("SELECT * FROM spreadsheet_rows WHERE batch_id = ? ORDER BY row_index ASC", (self.batch_id,))
        raw_rows = cursor.fetchall()
        conn.close()

        if not raw_rows:
            return {"success": False, "message": "No spreadsheet rows found in this batch."}

        docs = self._load_batch_documents()

        # Pre-group rows for split-receipt detection: (Account Number, Receipt Date)
        split_tracker = {}
        for r in raw_rows:
            data = json.loads(r["row_data"]) if r["row_data"] else {}
            acct = str(data.get("Account Number", "")).strip()
            rdate = safe_date_str(data.get("Receipt Date", ""))
            amt_str = str(data.get("Amount", "0")).replace(",", "").strip()
            try:
                amt = float(amt_str)
            except ValueError:
                amt = 0.0

            if acct and rdate:
                key = (acct, rdate)
                if key not in split_tracker:
                    split_tracker[key] = []
                split_tracker[key].append({"row_id": r["id"], "amount": amt})

        reconciled_results = []
        cancellation_rule = self.rules.get("cancellation_check", {})
        delay_rule = self.rules.get("deposit_delay_check", {})
        hours_rule = self.rules.get("non_working_hours_check", {})
        split_rule = self.rules.get("split_receipts_check", {})
        agency_rule = self.rules.get("agency_allocation_check", {})
        soa_rule = self.rules.get("soa_updation_check", {})

        for r in raw_rows:
            row_data = json.loads(r["row_data"]) if r["row_data"] else {}

            acct_no = str(row_data.get("Account Number", "")).strip()
            receipt_no = str(row_data.get("Receipt Number", "")).strip()
            cust_name = str(row_data.get("Customer Name", "")).strip()
            receipt_date_raw = str(row_data.get("Receipt Date", "")).strip()
            deposit_date_raw = str(row_data.get("Deposit Date", "")).strip()
            stage = str(row_data.get("Receipt Stage", "")).strip().upper()
            recording_time_raw = str(row_data.get("Receipt Recording Date & Time", "")).strip()
            remarks_str = str(row_data.get("Remarks", "")).strip().lower()

            amt_raw = str(row_data.get("Amount", "0")).replace(",", "").strip()
            try:
                amount = float(amt_raw)
            except ValueError:
                amount = 0.0

            agency_name = str(row_data.get("Agency Name", "")).strip()
            master_agency = str(row_data.get("Agency Name (As per DPD Master)", "")).strip()
            receipt_updated = str(row_data.get("Receipt updated", "")).strip()
            state = str(row_data.get("State", "")).strip().upper()

            # Find matching document evidence in this batch
            matched_docs = self._find_matching_evidence(receipt_no, acct_no, docs)
            evidence_file_names = [d["file_name"] for d in matched_docs]

            # 1. ACTUAL DEPOSIT DATE
            actual_deposit_date = safe_date_str(deposit_date_raw) if deposit_date_raw and deposit_date_raw != "NA" else ""
            if not actual_deposit_date and matched_docs:
                for md in matched_docs:
                    m = re.search(r'\b(202\d[-/]\d{1,2}[-/]\d{1,2})\b', md.get("full_text", ""))
                    if m:
                        actual_deposit_date = m.group(1).replace("/", "-")
                        break

            # 2. DELAY & BANK HOLIDAY CALCULATION
            delay_days = 0
            delay_reason = "No Delay"
            r_date_clean = safe_date_str(receipt_date_raw)
            d_date_clean = safe_date_str(deposit_date_raw)
            if r_date_clean and d_date_clean and r_date_clean != "NA" and d_date_clean != "NA":
                try:
                    r_dt = datetime.strptime(r_date_clean, "%Y-%m-%d").date()
                    d_dt = datetime.strptime(d_date_clean, "%Y-%m-%d").date()
                    calendar_diff = (d_dt - r_dt).days

                    if calendar_diff > 1:
                        # Check intermediate dates for holidays / weekends
                        holidays_in_state = delay_rule.get("state_holidays", {}).get(state, [])
                        working_day_diff = 0
                        holiday_reasons = []

                        curr = r_dt + timedelta(days=1)
                        while curr <= d_dt:
                            date_str = curr.isoformat()
                            if curr.weekday() == 6 and delay_rule.get("exclude_sundays", True):
                                holiday_reasons.append(f"{curr.strftime('%d %b')} Sunday")
                            elif is_second_or_fourth_saturday(curr) and delay_rule.get("exclude_second_fourth_saturdays", True):
                                holiday_reasons.append(f"{curr.strftime('%d %b')} Saturday")
                            elif date_str in holidays_in_state:
                                holiday_reasons.append(f"{curr.strftime('%d %b')} Bank Holiday")
                            else:
                                working_day_diff += 1
                            curr += timedelta(days=1)

                        if working_day_diff <= 1:
                            delay_days = calendar_diff
                            delay_reason = " & ".join(holiday_reasons) if holiday_reasons else "No Delay"
                        else:
                            delay_days = calendar_diff
                            delay_reason = f"{calendar_diff} Days Delay"
                except Exception:
                    pass

            # 3. CANCELLATION & NCH APPROVAL
            cancellation_date = ""
            caps_status = ""
            nch_approval = ""
            is_cancelled = (
                stage in ["CANCELLED", "RECEIPT RECORDED"] or
                "receipt cancelled" in remarks_str or
                "cancel" in remarks_str
            )

            is_observation = False
            obs_type = "CLEAN"
            auditors_remarks = "No observation"

            if is_cancelled and cancellation_rule.get("enabled", True):
                caps_status = cancellation_rule.get("default_caps_status", "Yes")
                
                # Look for customer letter date & NCH email in matched evidence
                has_letter = False
                has_nch_mail = False

                for md in matched_docs:
                    txt = md.get("full_text", "").lower()
                    fname = md.get("file_name", "").lower()

                    if "letter" in fname or "cancel" in fname or "cancellation" in txt:
                        has_letter = True
                        m = re.search(r'date[:\s]*(\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})', txt)
                        if m:
                            cancellation_date = m.group(1)

                    if "@yes.bank" in txt or "nch" in txt or "approval" in txt or "azharuddin" in txt:
                        has_nch_mail = True
                        nch_approval = "Approved (Mail Attached)"

                if not cancellation_date:
                    cancellation_date = (datetime.strptime(r_date_clean, "%Y-%m-%d").date() + timedelta(days=1)).isoformat() if r_date_clean else ""

                if has_letter and has_nch_mail:
                    auditors_remarks = "No observation"
                    obs_type = "CANCELLED_CLEAN"
                elif has_letter and not has_nch_mail:
                    auditors_remarks = "Please shared the NCH approval Mail for receipt Cancelation"
                    obs_type = "CANCELLED_PENDING_APPROVAL"
                    is_observation = True
                else:
                    auditors_remarks = "No observation"
                    obs_type = "CANCELLED_CLEAN"

            # 4. NON-WORKING HOURS CHECK
            elif hours_rule.get("enabled", True) and recording_time_raw:
                try:
                    time_part = recording_time_raw.split()[1] if len(recording_time_raw.split()) > 1 else recording_time_raw
                    rec_time = datetime.strptime(time_part[:5], "%H:%M").time()
                    start_t = datetime.strptime(hours_rule.get("start_time", "08:00"), "%H:%M").time()
                    end_t = datetime.strptime(hours_rule.get("end_time", "19:00"), "%H:%M").time()

                    if rec_time < start_t or rec_time > end_t:
                        is_observation = True
                        obs_type = "AFTER_HOURS"
                        auditors_remarks = hours_rule.get("flag_text", "M-CAPS Receipt created in Non-Working Hours")
                except Exception:
                    pass

            # 5. SPLIT RECEIPTS CHECK (<= 50,000 on same account on same day)
            if not is_observation and split_rule.get("enabled", True):
                rdate_key = receipt_date_raw.split()[0].strip() if receipt_date_raw else ""
                key = (acct_no, rdate_key)
                if key in split_tracker and len(split_tracker[key]) > 1:
                    all_under_thresh = all(item["amount"] <= split_rule.get("amount_threshold", 50000) for item in split_tracker[key])
                    if all_under_thresh:
                        is_observation = True
                        obs_type = "SPLIT_RECEIPT"
                        auditors_remarks = split_rule.get("flag_text", "Multiple receipt issued by FOS/agency on a single account for collection of less than or equal to 50K")

            # 6. AGENCY ALLOCATION MISMATCH
            if not is_observation and agency_rule.get("enabled", True):
                if master_agency and master_agency.lower() not in ["na", "", "nan"] and agency_name:
                    if agency_name.lower().replace(" ", "") != master_agency.lower().replace(" ", ""):
                        is_observation = True
                        obs_type = "ALLOCATION_MISMATCH"
                        auditors_remarks = f"As per the data allocation, it is showing under {master_agency}, but the receipt was generated by {agency_name}"

            # 7. SOA UPDATION CHECK
            if not is_observation and soa_rule.get("enabled", True):
                if receipt_updated.lower() in ["not updated", "0"]:
                    is_observation = True
                    obs_type = "SOA_NOT_UPDATED"
                    auditors_remarks = soa_rule.get("flag_text", "Receipt Entry not updated in SOA")

            reconciled_results.append({
                "id": str(uuid.uuid4()),
                "batch_id": self.batch_id,
                "template_id": self.template_id,
                "row_id": r["id"],
                "account_number": acct_no,
                "receipt_number": receipt_no,
                "customer_name": cust_name,
                "amount": amount,
                "receipt_date": receipt_date_raw,
                "deposit_date": deposit_date_raw,
                "actual_deposit_date": actual_deposit_date,
                "cancellation_date": cancellation_date,
                "caps_status": caps_status,
                "nch_approval": nch_approval,
                "auditors_remarks": auditors_remarks,
                "delay_days": delay_days,
                "delay_reason": delay_reason,
                "is_observation": 1 if is_observation else 0,
                "observation_type": obs_type,
                "evidence_docs": evidence_file_names,
                "row_snapshot": row_data
            })

        # Save to database
        save_reconciliation_results(self.batch_id, self.template_id, reconciled_results)

        total_obs = sum(1 for r in reconciled_results if r["is_observation"])
        clean_count = len(reconciled_results) - total_obs

        return {
            "success": True,
            "total_processed": len(reconciled_results),
            "clean_passes": clean_count,
            "total_observations": total_obs,
            "template_name": self.template.get("name", "YesBank Settlement")
        }

    @staticmethod
    def export_excel(batch_id: str, output_path: Path) -> Path:
        """
        Exports the finalized workbook.
        CRITICAL RULES:
        1. If a target validation workbook was uploaded for this batch in data/target_files/{batch_id},
           or if a multi-sheet file exists in data/uploads/{batch_id}, it MUST populate and preserve that
           exact workbook without combining sheets.
        2. All quarterly sheets (e.g. Apr 2026, May 2026, June 2026 or July, August, September)
           must be populated and preserved in their distinct sheets.
        3. If generating from database rows without an existing workbook, group rows by sheet_name
           and create a distinct worksheet for each sheet_name. NEVER combine all sheets into one!
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # 1. Check for target template in data/target_files/{batch_id}
        target_dir = Path("data/target_files") / batch_id
        target_file = None
        if target_dir.exists():
            target_candidates = [f for f in target_dir.glob("*.xlsx") if not f.name.startswith("~$")]
            if target_candidates:
                target_file = target_candidates[0]

        # 2. If target template exists, populate it directly and return!
        if target_file and target_file.exists():
            SettlementReconciler.populate_target_workbook(
                target_wb_path=target_file,
                batch_id=batch_id,
                output_path=output_path
            )
            return output_path

        # 3. Check data/uploads/{batch_id} for a multi-sheet quarterly Excel file
        upload_dir = Path("data/uploads") / batch_id
        if upload_dir.exists():
            for f in upload_dir.rglob("*.xlsx"):
                if f.name.startswith("~$"):
                    continue
                try:
                    wb_chk = openpyxl.load_workbook(f, read_only=True)
                    if len(wb_chk.sheetnames) >= 2 or any(m in [s.lower() for s in wb_chk.sheetnames] for m in ['apr', 'may', 'jun', 'jul', 'aug', 'sep', 'q1', 'q2', 'q3', 'q4']):
                        SettlementReconciler.populate_target_workbook(
                            target_wb_path=f,
                            batch_id=batch_id,
                            output_path=output_path
                        )
                        return output_path
                except Exception:
                    pass

        # 4. Fallback: Generate multi-sheet workbook from SQLite rows, grouping strictly by sheet_name
        rows = get_all_reconciliation_rows(batch_id)
        if not rows:
            raise ValueError("No reconciled data found for this batch.")

        wb = openpyxl.Workbook()
        default_sheet = wb.active

        # Group rows by sheet_name
        rows_by_sheet = {}
        for r in rows:
            sname = r.get("sheet_name") or "Validated Recon"
            if sname not in rows_by_sheet:
                rows_by_sheet[sname] = []
            rows_by_sheet[sname].append(r)

        header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
        audit_header_fill = PatternFill(start_color="065F46", end_color="065F46", fill_type="solid")
        header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")

        audit_columns = [
            "Actual Deposit Date",
            "Receipt Cancellation date",
            "Caps Status",
            "NCH Approval",
            "Auditor's remarks"
        ]

        sheets_created = 0
        for sname, sheet_rows in rows_by_sheet.items():
            sheets_created += 1
            ws = wb.create_sheet(title=str(sname)[:31])

            # Discover base columns for this sheet
            base_columns = []
            for r in sheet_rows:
                snapshot = r.get("row_snapshot", {})
                for k in snapshot.keys():
                    if k not in base_columns and k not in audit_columns:
                        base_columns.append(k)

            all_headers = base_columns + audit_columns
            ws.append(all_headers)

            for col_idx, col_name in enumerate(all_headers, 1):
                cell = ws.cell(row=1, column=col_idx)
                cell.font = header_font
                cell.fill = audit_header_fill if col_name in audit_columns else header_fill
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

            for r in sheet_rows:
                snapshot = r.get("row_snapshot", {})
                row_vals = [snapshot.get(col, "") for col in base_columns]
                audit_vals = [
                    r.get("actual_deposit_date", ""),
                    r.get("cancellation_date", ""),
                    r.get("caps_status", ""),
                    r.get("nch_approval", ""),
                    r.get("auditors_remarks", "")
                ]
                ws.append(row_vals + audit_vals)

            for col in ws.columns:
                max_len = max(len(str(cell.value or '')) for cell in col[:50])
                col_letter = get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 40)

        if sheets_created > 0 and default_sheet in wb.worksheets:
            wb.remove(default_sheet)

        wb.save(output_path)
        return output_path

    @staticmethod
    def populate_target_workbook(
        target_wb_path: Path,
        batch_id: str,
        template_id: str = "tpl_yesbank_settlement",
        sheet_name: str = None,
        output_path: Path = None
    ) -> dict:
        target_wb_path = Path(target_wb_path)
        if not target_wb_path.exists():
            raise FileNotFoundError(f"Target workbook not found: {target_wb_path}")

        tpl = get_template(template_id)
        if not tpl:
            raise ValueError(f"Template '{template_id}' not found.")
        config = tpl.get("config", {})
        rules = config.get("rules", {})

        reconciler = SettlementReconciler(batch_id, template_id)
        docs = reconciler._load_batch_documents()

        # Dispatch to Loan Settlement or Repo Kit engine if configured
        if config.get("engine_type") == "loan_settlement":
            return populate_loan_settlement_workbook(
                target_wb_path=target_wb_path,
                batch_id=batch_id,
                template_id=template_id,
                reconciler=reconciler,
                docs=docs,
                parse_to_date=parse_to_date,
                format_date_clean=format_date_clean,
                extract_date_from_text=extract_date_from_text,
                sheet_name=sheet_name,
                output_path=output_path
            )
        if config.get("engine_type") == "repo_kit":
            return populate_repo_kit_workbook(
                target_wb_path=target_wb_path,
                batch_id=batch_id,
                template_id=template_id,
                reconciler=reconciler,
                docs=docs,
                parse_to_date=parse_to_date,
                format_date_clean=format_date_clean,
                extract_date_from_text=extract_date_from_text,
                sheet_name=sheet_name,
                output_path=output_path
            )

        custom_rules = config.get("custom_rules", [])
        batch_excel_rows = build_batch_excel_index(batch_id, get_db) if custom_rules else []

        wb = openpyxl.load_workbook(target_wb_path)

        # Detect target sheets
        target_sheets = []
        if sheet_name and sheet_name != "ALL" and sheet_name in wb.sheetnames:
            target_sheets = [wb[sheet_name]]
        else:
            for sname in wb.sheetnames:
                candidate = wb[sname]
                first_row = [str(candidate.cell(row=1, column=c).value or '').strip().lower() for c in range(1, candidate.max_column + 1)]
                if any("receipt number" in h or "receipt no" in h for h in first_row) or any("account number" in h or "account no" in h for h in first_row):
                    target_sheets.append(candidate)
            if not target_sheets:
                target_sheets = [wb.active]

        cancellation_rule = rules.get("cancellation_check", {})
        delay_rule = rules.get("deposit_delay_check", {})
        hours_rule = rules.get("non_working_hours_check", {})
        split_rule = rules.get("split_receipts_check", {})
        agency_rule = rules.get("agency_allocation_check", {})
        soa_rule = rules.get("soa_updation_check", {})

        audit_header_fill = PatternFill(start_color="065F46", end_color="065F46", fill_type="solid")
        audit_header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")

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

            # The 5 validated columns to append at the end:
            # 1. Actual Deposit Date
            # 2. Receipt Cancellation date
            # 3. Caps Status
            # 4. NCH Approval
            # 5. Auditor's remarks
            # Existing columns in the template are left 100% untouched.
            max_c = ws.max_column
            already_appended = False
            if max_c >= 5:
                tail_headers = [str(ws.cell(row=1, column=c).value or '').strip().lower() for c in range(max_c - 4, max_c + 1)]
                if (
                    "actual deposit" in tail_headers[0] and
                    ("cancellation" in tail_headers[1] or "cancelled" in tail_headers[1]) and
                    "caps" in tail_headers[2] and
                    "nch" in tail_headers[3] and
                    "auditor" in tail_headers[4]
                ):
                    already_appended = True

            if already_appended:
                col_actual_dep = max_c - 4
                col_canc_date = max_c - 3
                col_caps_status = max_c - 2
                col_nch_appr = max_c - 1
                col_audit_rem = max_c
            else:
                orig_max_col = ws.max_column
                col_actual_dep = orig_max_col + 1
                col_canc_date = orig_max_col + 2
                col_caps_status = orig_max_col + 3
                col_nch_appr = orig_max_col + 4
                col_audit_rem = orig_max_col + 5

                cols_to_add = [
                    (col_actual_dep, "Actual Deposit Date"),
                    (col_canc_date, "Receipt Cancellation date"),
                    (col_caps_status, "Caps Status"),
                    (col_nch_appr, "NCH Approval"),
                    (col_audit_rem, "Auditor's remarks")
                ]
                for c_idx, c_title in cols_to_add:
                    cell = ws.cell(row=1, column=c_idx, value=c_title)
                    cell.fill = audit_header_fill
                    cell.font = audit_header_font
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                    col_letter = get_column_letter(c_idx)
                    ws.column_dimensions[col_letter].width = 24

            # Pre-scan rows in this sheet for split-receipt grouping: (Account Number, Receipt Date)
            split_tracker = {}
            for row_idx in range(2, ws.max_row + 1):
                acct = get_val(row_idx, ["Account Number", "Account No", "Loan Number"])
                rdate_raw = get_raw_val(row_idx, ["Receipt Date", "Receipt date"])
                rdate_dt = parse_to_date(rdate_raw, ws=ws, row_idx=row_idx)
                rdate_str = format_date_clean(rdate_dt, "%Y-%m-%d")
                amt_str = get_val(row_idx, ["Amount", "Receipt Amount"], "0").replace(",", "").strip()
                try:
                    amt = float(amt_str)
                except ValueError:
                    amt = 0.0

                if acct and rdate_str:
                    key = (acct, rdate_str)
                    if key not in split_tracker:
                        split_tracker[key] = []
                    split_tracker[key].append({"row_num": row_idx, "amount": amt})

            sheet_processed = 0
            sheet_clean = 0
            sheet_obs = 0
            sheet_breakdown = {}

            for row_idx in range(2, ws.max_row + 1):
                receipt_no = get_val(row_idx, ["Receipt Number", "Receipt No", "Receipt_No"])
                acct_no = get_val(row_idx, ["Account Number", "Account No", "Loan Number"])
                cust_name = get_val(row_idx, ["Customer Name", "Customer_Name", "Name"])

                if not receipt_no and not acct_no:
                    continue

                sheet_processed += 1
                total_processed_all += 1

                receipt_raw_val = get_raw_val(row_idx, ["Receipt Date", "Receipt date"])
                deposit_raw_val = get_raw_val(row_idx, ["Deposit Date", "Deposit date"])

                receipt_dt = parse_to_date(receipt_raw_val, ws=ws, row_idx=row_idx)
                deposit_dt = parse_to_date(deposit_raw_val, ws=ws, row_idx=row_idx)

                stage = get_val(row_idx, ["Receipt Stage", "Receipt Status", "Stage"]).upper()
                recording_time_raw = get_val(row_idx, ["Receipt Recording Date & Time", "Recording Time"])
                remarks_str = get_val(row_idx, ["Remarks", "Audit Remarks"]).lower()
                amt_raw = get_val(row_idx, ["Amount", "Receipt Amount"], "0").replace(",", "").strip()
                try:
                    amount = float(amt_raw)
                except ValueError:
                    amount = 0.0

                agency_name = get_val(row_idx, ["Agency Name", "Agency"])
                master_agency = get_val(row_idx, ["Agency Name (As per DPD Master)", "DPD Agency"])
                receipt_updated = get_val(row_idx, ["Receipt updated", "Receipt Updated"])
                state = get_val(row_idx, ["State"]).upper()

                matched_docs = reconciler._find_matching_evidence(receipt_no, acct_no, docs)
                evidence_file_names = [d["file_name"] for d in matched_docs]

                # 1. Actual Deposit Date
                actual_dep_dt = deposit_dt
                if not actual_dep_dt and matched_docs:
                    for md in matched_docs:
                        extracted = extract_date_from_text(md.get("full_text", ""))
                        if extracted:
                            actual_dep_dt = extracted
                            break

                # 2. Delay & Holiday Calculation
                delay_days = 0
                working_day_diff = 0
                delay_reason = "No Delay"
                if receipt_dt and actual_dep_dt:
                    calendar_diff = (actual_dep_dt - receipt_dt).days
                    delay_days = max(0, calendar_diff)
                    working_day_diff = max(0, calendar_diff)

                    if calendar_diff > 1:
                        holidays_in_state = delay_rule.get("state_holidays", {}).get(state, [])
                        working_day_diff = 0
                        holiday_reasons = []

                        curr = receipt_dt + timedelta(days=1)
                        while curr <= actual_dep_dt:
                            date_str = curr.isoformat()
                            if curr.weekday() == 6 and delay_rule.get("exclude_sundays", True):
                                holiday_reasons.append(f"{curr.strftime('%d %b')} Sunday")
                            elif is_second_or_fourth_saturday(curr) and delay_rule.get("exclude_second_fourth_saturdays", True):
                                holiday_reasons.append(f"{curr.strftime('%d %b')} Saturday")
                            elif date_str in holidays_in_state:
                                holiday_reasons.append(f"{curr.strftime('%d %b')} Bank Holiday")
                            else:
                                working_day_diff += 1
                            curr += timedelta(days=1)

                        if working_day_diff <= 1:
                            delay_days = calendar_diff
                            delay_reason = " & ".join(holiday_reasons) if holiday_reasons else "No Delay"
                        else:
                            delay_days = calendar_diff
                            delay_reason = f"{calendar_diff} Days Delay"

                # 3. Cancellation & NCH Approval
                cancellation_dt = None
                caps_status = ""
                nch_approval = ""
                is_cancelled = (
                    stage in ["CANCELLED", "RECEIPT RECORDED"] or
                    "receipt cancelled" in remarks_str or
                    "cancel" in remarks_str
                )

                is_observation = False
                obs_type = "CLEAN"
                auditors_remarks = "No observation"

                if is_cancelled and cancellation_rule.get("enabled", True):
                    caps_status = cancellation_rule.get("default_caps_status", "Yes")
                    has_letter = False
                    has_nch_mail = False

                    for md in matched_docs:
                        txt = md.get("full_text", "").lower()
                        fname = md.get("file_name", "").lower()

                        if "letter" in fname or "cancel" in fname or "cancellation" in txt:
                            has_letter = True
                            cancellation_dt = extract_date_from_text(md.get("full_text", ""))

                        if "@yes.bank" in txt or "nch" in txt or "approval" in txt or "azharuddin" in txt:
                            has_nch_mail = True
                            nch_approval = "Approved (Mail Attached)"

                    if not cancellation_dt and receipt_dt:
                        cancellation_dt = receipt_dt + timedelta(days=1)

                    if has_letter and has_nch_mail:
                        auditors_remarks = "No observation"
                        obs_type = "CANCELLED_CLEAN"
                        nch_approval = "Approved (Mail Attached)"
                    elif has_letter and not has_nch_mail:
                        auditors_remarks = "Please shared the NCH approval Mail for receipt Cancelation"
                        obs_type = "CANCELLED_PENDING_APPROVAL"
                        nch_approval = "Pending Approval"
                        is_observation = True
                    else:
                        auditors_remarks = "No observation"
                        obs_type = "CANCELLED_CLEAN"
                        nch_approval = "Approved"

                # 3b. Deposit Delay Check
                elif not is_observation and working_day_diff > 1 and delay_rule.get("enabled", True):
                    is_observation = True
                    obs_type = "DEPOSIT_DELAY"
                    auditors_remarks = delay_rule.get("flag_text", "Please shared the approval mail/documents for delay deposition")

                # 4. Non-Working Hours
                elif hours_rule.get("enabled", True) and recording_time_raw:
                    try:
                        time_part = recording_time_raw.split()[1] if len(recording_time_raw.split()) > 1 else recording_time_raw
                        rec_time = datetime.strptime(time_part[:5], "%H:%M").time()
                        start_t = datetime.strptime(hours_rule.get("start_time", "08:00"), "%H:%M").time()
                        end_t = datetime.strptime(hours_rule.get("end_time", "19:00"), "%H:%M").time()

                        if rec_time < start_t or rec_time > end_t:
                            is_observation = True
                            obs_type = "AFTER_HOURS"
                            auditors_remarks = hours_rule.get("flag_text", "M-CAPS Receipt created in Non-Working Hours")
                    except Exception:
                        pass

                # 5. Split Receipts
                if not is_observation and split_rule.get("enabled", True):
                    rdate_key = format_date_clean(receipt_dt, "%Y-%m-%d")
                    key = (acct_no, rdate_key)
                    if key in split_tracker and len(split_tracker[key]) > 1:
                        all_under_thresh = all(item["amount"] <= split_rule.get("amount_threshold", 50000) for item in split_tracker[key])
                        if all_under_thresh:
                            is_observation = True
                            obs_type = "SPLIT_RECEIPT"
                            auditors_remarks = split_rule.get("flag_text", "Multiple receipt issued by FOS/agency on a single account for collection of less than or equal to 50K")

                # 6. Agency Allocation Mismatch
                if not is_observation and agency_rule.get("enabled", True):
                    if master_agency and master_agency.lower() not in ["na", "", "nan"] and agency_name:
                        if agency_name.lower().replace(" ", "") != master_agency.lower().replace(" ", ""):
                            is_observation = True
                            obs_type = "ALLOCATION_MISMATCH"
                            auditors_remarks = f"As per the data allocation, it is showing under {master_agency}, but the receipt was generated by {agency_name}"

                # 7. SOA Updation Check
                if not is_observation and soa_rule.get("enabled", True):
                    if receipt_updated.lower() in ["not updated", "0"]:
                        is_observation = True
                        obs_type = "SOA_NOT_UPDATED"
                        auditors_remarks = soa_rule.get("flag_text", "Receipt Entry not updated in SOA")

                # 8. User-defined Declarative Custom Rules
                custom_out_vals = {}
                if custom_rules:
                    custom_obs, custom_out_vals = evaluate_custom_rules(
                        custom_rules=custom_rules,
                        get_val_fn=get_val,
                        get_raw_val_fn=get_raw_val,
                        parse_date_fn=parse_to_date,
                        matched_docs_fn=lambda kvs: reconciler._find_matching_evidence(
                            kvs[0] if kvs else receipt_no,
                            kvs[1] if len(kvs) > 1 else acct_no,
                            docs
                        ),
                        batch_excel_rows=batch_excel_rows,
                        ws=ws,
                        row_idx=row_idx
                    )
                    if custom_obs:
                        is_observation = True
                        if obs_type == "CLEAN":
                            obs_type = "CUSTOM_RULE_FLAG"
                        if auditors_remarks == "No observation":
                            auditors_remarks = " | ".join(custom_obs)
                        else:
                            auditors_remarks = f"{auditors_remarks} | {' | '.join(custom_obs)}"

                # Write custom rule output columns if any
                for cname, cval in custom_out_vals.items():
                    c_idx = header_map_lower.get(cname.lower())
                    if not c_idx:
                        c_idx = ws.max_column + 1
                        hcell = ws.cell(row=1, column=c_idx, value=cname)
                        hcell.fill = audit_header_fill
                        hcell.font = audit_header_font
                        hcell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                        ws.column_dimensions[get_column_letter(c_idx)].width = 24
                        header_map[cname] = c_idx
                        header_map_lower[cname.lower()] = c_idx
                    ws.cell(row=row_idx, column=c_idx, value=cval).alignment = Alignment(horizontal="left", vertical="center")

                # Populate strictly the 5 appended columns at the end of the sheet
                # 1. Actual Deposit Date
                cell_dep = ws.cell(row=row_idx, column=col_actual_dep)
                if actual_dep_dt:
                    cell_dep.value = actual_dep_dt
                    cell_dep.number_format = 'dd-mmm-yyyy'
                    cell_dep.alignment = Alignment(horizontal="center", vertical="center")
                else:
                    cell_dep.value = None

                # 2. Receipt Cancellation Date
                cell_canc = ws.cell(row=row_idx, column=col_canc_date)
                if cancellation_dt:
                    cell_canc.value = cancellation_dt
                    cell_canc.number_format = 'dd-mmm-yyyy'
                    cell_canc.alignment = Alignment(horizontal="center", vertical="center")
                else:
                    cell_canc.value = None

                # 3. Caps Status
                cell_caps = ws.cell(row=row_idx, column=col_caps_status)
                cell_caps.value = caps_status or None
                cell_caps.alignment = Alignment(horizontal="center", vertical="center")

                # 4. NCH Approval
                cell_nch = ws.cell(row=row_idx, column=col_nch_appr)
                cell_nch.value = nch_approval or None
                cell_nch.alignment = Alignment(horizontal="center", vertical="center")

                # 5. Auditor's Remarks
                cell_rem = ws.cell(row=row_idx, column=col_audit_rem)
                cell_rem.value = auditors_remarks
                cell_rem.alignment = Alignment(horizontal="left", vertical="center")

                actual_dep_str = format_date_clean(actual_dep_dt, "%d-%b-%Y")
                canc_date_str = format_date_clean(cancellation_dt, "%d-%b-%Y")
                receipt_date_clean = format_date_clean(receipt_dt, "%d-%b-%Y")
                deposit_date_clean = format_date_clean(deposit_dt, "%d-%b-%Y")

                if is_observation:
                    sheet_obs += 1
                    observations_all += 1
                else:
                    sheet_clean += 1
                    clean_passes_all += 1

                sheet_breakdown[obs_type] = sheet_breakdown.get(obs_type, 0) + 1
                breakdown_all[obs_type] = breakdown_all.get(obs_type, 0) + 1

                row_item = {
                    "row_index": row_idx,
                    "sheet_name": curr_sheet_name,
                    "receipt_number": receipt_no,
                    "account_number": acct_no,
                    "customer_name": cust_name,
                    "amount": amount,
                    "actual_deposit_date": actual_dep_str,
                    "cancellation_date": canc_date_str,
                    "caps_status": caps_status,
                    "nch_approval": nch_approval,
                    "auditors_remarks": auditors_remarks,
                    "observation_type": obs_type,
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
                    "account_number": acct_no,
                    "receipt_number": receipt_no,
                    "customer_name": cust_name,
                    "amount": amount,
                    "receipt_date": receipt_date_clean,
                    "deposit_date": deposit_date_clean,
                    "actual_deposit_date": actual_dep_str,
                    "cancellation_date": canc_date_str,
                    "caps_status": caps_status,
                    "nch_approval": nch_approval,
                    "auditors_remarks": auditors_remarks,
                    "delay_days": delay_days,
                    "delay_reason": delay_reason,
                    "is_observation": 1 if is_observation else 0,
                    "observation_type": obs_type,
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

        # Persist full results to SQLite
        try:
            save_reconciliation_results(batch_id, template_id, all_reconciled_results)
        except Exception as e:
            print("Warning: could not save reconciliation results to DB:", e)

        # Save populated workbook
        if not output_path:
            exports_dir = Path("data/exports")
            exports_dir.mkdir(parents=True, exist_ok=True)
            output_path = exports_dir / f"Validated_{target_wb_path.name}"
        else:
            output_path = Path(output_path)
            output_path.parent.mkdir(parents=True, exist_ok=True)

        wb.save(output_path)

        processed_sheet_names = [ws.title for ws in target_sheets]
        primary_sheet_name = processed_sheet_names[0] if len(processed_sheet_names) == 1 else f"All ({len(processed_sheet_names)} Sheets: {', '.join(processed_sheet_names)})"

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
