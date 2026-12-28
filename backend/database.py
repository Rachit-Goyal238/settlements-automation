import sqlite3
import os
import sys
import json
from datetime import datetime
from pathlib import Path

# Paths (PyInstaller-safe: keep data/ next to the .exe when frozen)
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "settlements.db"
UPLOADS_DIR = DATA_DIR / "uploads"
EXTRACTED_TEXT_DIR = DATA_DIR / "extracted_text"

def init_db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    EXTRACTED_TEXT_DIR.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    cursor = conn.cursor()

    cursor.execute("PRAGMA journal_mode = WAL;")
    cursor.execute("PRAGMA foreign_keys = ON;")

    # Batches table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS batches (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        created_at TEXT NOT NULL,
        total_files INTEGER DEFAULT 0,
        total_documents INTEGER DEFAULT 0,
        total_rows INTEGER DEFAULT 0,
        status TEXT DEFAULT 'PENDING'
    );
    """)

    # Safe migrations for batches table
    for col, col_type in [("total_documents", "INTEGER DEFAULT 0"), ("total_rows", "INTEGER DEFAULT 0")]:
        try:
            cursor.execute(f"ALTER TABLE batches ADD COLUMN {col} {col_type};")
        except Exception:
            pass

    # Documents table (all uploaded files, PDFs, MSG, EML, Images, Spreadsheets, Attachments)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS documents (
        id TEXT PRIMARY KEY,
        batch_id TEXT NOT NULL,
        file_name TEXT NOT NULL,
        file_type TEXT NOT NULL,
        file_size INTEGER DEFAULT 0,
        parent_file_id TEXT,
        raw_text_file TEXT NOT NULL,
        raw_text_preview TEXT,
        row_count INTEGER DEFAULT 0,
        metadata TEXT,
        processing_time_ms REAL DEFAULT 0,
        created_at TEXT NOT NULL,
        FOREIGN KEY (batch_id) REFERENCES batches(id) ON DELETE CASCADE,
        FOREIGN KEY (parent_file_id) REFERENCES documents(id) ON DELETE SET NULL
    );
    """)

    # Spreadsheet Rows table (every single row of every sheet of every Excel/CSV)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS spreadsheet_rows (
        id TEXT PRIMARY KEY,
        batch_id TEXT NOT NULL,
        doc_id TEXT NOT NULL,
        file_name TEXT NOT NULL,
        sheet_name TEXT NOT NULL,
        row_index INTEGER NOT NULL,
        row_data TEXT NOT NULL,
        raw_text TEXT,
        created_at TEXT NOT NULL,
        FOREIGN KEY (batch_id) REFERENCES batches(id) ON DELETE CASCADE,
        FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
    );
    """)

    # Indexes
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_docs_batch ON documents (batch_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_docs_type ON documents (file_type);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_rows_batch ON spreadsheet_rows (batch_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_rows_doc ON spreadsheet_rows (doc_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_rows_sheet ON spreadsheet_rows (batch_id, sheet_name);")

    # Templates table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS templates (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        description TEXT,
        config TEXT NOT NULL,
        is_default INTEGER DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    """)

    # Seed default 'YesBank Settlement' template if missing
    cursor.execute("SELECT COUNT(*) FROM templates WHERE id = 'tpl_yesbank_settlement'")
    if cursor.fetchone()[0] == 0:
        default_yesbank_config = {
            "name": "YesBank Settlement",
            "description": "Standard YesBank quarterly M-CAPS receipt reconciliation against emails, scanned letters, and KYC documents.",
            "primary_keys": ["Account Number", "Receipt Number", "Customer Name"],
            "anchor_key": "Receipt Number",
            "source_sheet": "ALL",
            "output_columns": [
                "Actual Deposit Date",
                "Receipt Cancelled date",
                "Caps status",
                "NCH Approval",
                "Auditor's remarks"
            ],
            "rules": {
                "cancellation_check": {
                    "enabled": True,
                    "trigger_field": "Receipt Stage",
                    "trigger_values": ["CANCELLED", "RECEIPT RECORDED"],
                    "remarks_trigger": "receipt cancelled",
                    "require_customer_letter": True,
                    "require_kyc": True,
                    "require_nch_approval": True,
                    "default_caps_status": "Yes"
                },
                "deposit_delay_check": {
                    "enabled": True,
                    "receipt_date_field": "Receipt Date",
                    "deposit_date_field": "Deposit Date",
                    "max_allowed_days": 1,
                    "exclude_sundays": True,
                    "exclude_second_fourth_saturdays": True,
                    "state_holidays": {
                        "KERALA": ["2026-04-09", "2026-04-14", "2026-04-15", "2026-05-27", "2026-05-28"],
                        "WEST BENGAL": ["2026-04-14", "2026-04-29", "2026-05-28"],
                        "CHHATTISGARH": ["2026-04-14", "2026-05-28"],
                        "DELHI": ["2026-04-14", "2026-05-28"],
                        "TAMIL NADU": ["2026-04-14", "2026-05-28"],
                        "GUJARAT": ["2026-04-14", "2026-05-28"],
                        "UTTAR PRADESH": ["2026-04-14", "2026-05-28"]
                    }
                },
                "non_working_hours_check": {
                    "enabled": True,
                    "timestamp_field": "Receipt Recording Date & Time",
                    "start_time": "08:00",
                    "end_time": "19:00",
                    "flag_text": "M-CAPS Receipt created in Non-Working Hours"
                },
                "split_receipts_check": {
                    "enabled": True,
                    "group_by_fields": ["Account Number", "Receipt Date"],
                    "amount_threshold": 50000,
                    "flag_text": "Multiple receipt issued by FOS/agency on a single account for collection of less than or equal to 50K"
                },
                "agency_allocation_check": {
                    "enabled": True,
                    "actual_agency_field": "Agency Name",
                    "master_agency_field": "Agency Name (As per DPD Master)",
                    "flag_template": "As per the data allocation, it is showing under {master}, but the receipt was generated by {actual}"
                },
                "soa_updation_check": {
                    "enabled": True,
                    "status_field": "Receipt updated",
                    "expected_value": "Updated",
                    "flag_text": "Receipt Entry not updated in SOA"
                }
            }
        }
        cursor.execute("""
            INSERT INTO templates (id, name, description, config, is_default, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            "tpl_yesbank_settlement",
            "YesBank Settlement",
            "Standard YesBank quarterly M-CAPS receipt reconciliation against emails, scanned letters, and KYC documents.",
            json.dumps(default_yesbank_config),
            1,
            datetime.utcnow().isoformat(),
            datetime.utcnow().isoformat()
        ))

    # Seed 'YesBank Loan Settlement' template if missing
    cursor.execute("SELECT COUNT(*) FROM templates WHERE id = 'tpl_yesbank_loan_settlement'")
    if cursor.fetchone()[0] == 0:
        loan_settlement_config = {
            "name": "YesBank Loan Settlement",
            "engine_type": "loan_settlement",
            "description": "Quarterly Loan Settlement audit: Valuation/IDV PDFs, Final Offer Letter, DFA/CAPS/Email National Manager Approvals, and Collection Manager Declaration.",
            "primary_keys": ["Loan Number", "Regdnum", "Settlement ID"],
            "anchor_key": "Loan Number",
            "source_sheet": "ALL",
            "output_columns": [
                "Valuation Amount",
                "Final Offer Letter",
                "Approval Date - Approver wise",
                "Manager Declaration Status",
                "Declaration - Loan No.",
                "Declaration - Due Date",
                "Declaration - Instalment",
                "Declaration - Downgrade",
                "Final Observations"
            ],
            "rules": {
                "valuation_check": {
                    "enabled": True,
                    "check_pdf_valuation_and_idv": True,
                    "allow_link_loan_fallback": True
                },
                "offer_letter_check": {
                    "enabled": True,
                    "verify_settlement_amount": True,
                    "verify_total_outstanding": True,
                    "verify_instalments": True,
                    "require_letter_after_approval": True
                },
                "approval_check": {
                    "enabled": True,
                    "require_all_national_managers_per_dfa": True,
                    "require_before_end_of_start_month": True,
                    "check_caps_mis": True,
                    "check_eml_approvals": True
                },
                "manager_declaration_check": {
                    "enabled": True,
                    "require_loan_no": True,
                    "require_amount": True,
                    "require_instalments": True,
                    "require_due_date": True,
                    "require_downgrade_if_link_loan": True
                }
            },
            "custom_rules": []
        }
        cursor.execute("""
            INSERT INTO templates (id, name, description, config, is_default, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            "tpl_yesbank_loan_settlement",
            "YesBank Loan Settlement",
            "Quarterly Loan Settlement audit: Valuation/IDV PDFs, Final Offer Letter, DFA/CAPS/Email National Manager Approvals, and Collection Manager Declaration.",
            json.dumps(loan_settlement_config),
            1,
            datetime.utcnow().isoformat(),
            datetime.utcnow().isoformat()
        ))

    # Seed 'YesBank Repo Kit' template if missing
    cursor.execute("SELECT COUNT(*) FROM templates WHERE id = 'tpl_yesbank_repo_kit'")
    if cursor.fetchone()[0] == 0:
        repo_kit_config = {
            "name": "YesBank Repo Kit",
            "engine_type": "repo_kit",
            "description": "Monthly Repo Kit audit: Repo Tracker MIS, Repokits PDFs, Issuance Approval emails, LRN & Pre-Sale links, Release Docs, Indemnity Bond/BSR, and PAN-only KYC check.",
            "primary_keys": ["LAN No", "Customer Name", "Repokit No."],
            "anchor_key": "LAN No",
            "source_sheet": "ALL",
            "output_columns": [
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
                "Final Observations"
            ],
            "rules": {
                "repokit_pdf_check": {
                    "enabled": True,
                    "match_repokit_no": True,
                    "check_agency_stamps": True
                },
                "repo_timing_check": {
                    "enabled": True,
                    "start_time": "08:00",
                    "end_time": "19:00",
                    "require_yard_gap_hours": 1,
                    "check_identical_mileage": True
                },
                "issuance_approval_check": {
                    "enabled": True,
                    "require_repo_after_approval": True
                },
                "lrn_presale_check": {
                    "enabled": True,
                    "leave_blank_when_missing": True
                },
                "release_docs_check": {
                    "enabled": True,
                    "restrict_to_release_cases": True,
                    "require_indemnity_bond": True,
                    "require_bsr_approval": True
                },
                "kyc_check": {
                    "enabled": True,
                    "allow_pan": True,
                    "flag_aadhaar": True
                },
                "inventory_check": {
                    "enabled": True,
                    "exempt_surrender_person_blank": True,
                    "require_police_intimation_time": True
                }
            },
            "custom_rules": []
        }
        cursor.execute("""
            INSERT INTO templates (id, name, description, config, is_default, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            "tpl_yesbank_repo_kit",
            "YesBank Repo Kit",
            "Monthly Repo Kit audit: Repo Tracker MIS, Repokits PDFs, Issuance Approval emails, LRN & Pre-Sale links, Release Docs, Indemnity Bond/BSR, and PAN-only KYC check.",
            json.dumps(repo_kit_config),
            1,
            datetime.utcnow().isoformat(),
            datetime.utcnow().isoformat()
        ))

    # Reconciliation results table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS reconciliation_results (
        id TEXT PRIMARY KEY,
        batch_id TEXT NOT NULL,
        template_id TEXT NOT NULL,
        sheet_name TEXT,
        row_id TEXT NOT NULL,
        account_number TEXT,
        receipt_number TEXT,
        customer_name TEXT,
        amount REAL,
        receipt_date TEXT,
        deposit_date TEXT,
        actual_deposit_date TEXT,
        cancellation_date TEXT,
        caps_status TEXT,
        nch_approval TEXT,
        auditors_remarks TEXT,
        delay_days INTEGER DEFAULT 0,
        delay_reason TEXT,
        is_observation INTEGER DEFAULT 0,
        observation_type TEXT,
        evidence_docs TEXT,
        row_snapshot TEXT,
        created_at TEXT NOT NULL,
        FOREIGN KEY (batch_id) REFERENCES batches(id) ON DELETE CASCADE
    );
    """)

    # Safe migration for sheet_name column if table existed previously
    try:
        cursor.execute("ALTER TABLE reconciliation_results ADD COLUMN sheet_name TEXT;")
    except Exception:
        pass

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_recon_batch ON reconciliation_results (batch_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_recon_obs ON reconciliation_results (batch_id, is_observation);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_recon_sheet ON reconciliation_results (batch_id, sheet_name);")

    conn.commit()
    conn.close()

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    return conn

def create_batch(batch_id: str, name: str, total_files: int):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO batches (id, name, created_at, total_files, total_documents, total_rows, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (batch_id, name, datetime.utcnow().isoformat(), total_files, 0, 0, "PROCESSING")
    )
    conn.commit()
    conn.close()

def update_batch_counts(batch_id: str, total_documents: int, total_rows: int, status: str = "COMPLETED"):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE batches SET total_documents = ?, total_rows = ?, status = ? WHERE id = ?",
        (total_documents, total_rows, status, batch_id)
    )
    conn.commit()
    conn.close()

def insert_document(doc: dict):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO documents (
            id, batch_id, file_name, file_type, file_size, parent_file_id,
            raw_text_file, raw_text_preview, row_count, metadata,
            processing_time_ms, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        doc["id"],
        doc["batch_id"],
        doc["file_name"],
        doc["file_type"],
        doc.get("file_size", 0),
        doc.get("parent_file_id"),
        doc["raw_text_file"],
        doc.get("raw_text_preview", ""),
        doc.get("row_count", 0),
        json.dumps(doc.get("metadata", {})),
        doc.get("processing_time_ms", 0),
        doc.get("created_at", datetime.utcnow().isoformat())
    ))
    conn.commit()
    conn.close()

def bulk_insert_rows(rows: list):
    if not rows:
        return
    conn = get_db()
    cursor = conn.cursor()
    cursor.executemany("""
        INSERT INTO spreadsheet_rows (
            id, batch_id, doc_id, file_name, sheet_name, row_index,
            row_data, raw_text, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, [
        (
            r["id"],
            r["batch_id"],
            r["doc_id"],
            r["file_name"],
            r["sheet_name"],
            r["row_index"],
            json.dumps(r["row_data"], default=str),
            r.get("raw_text", ""),
            r.get("created_at", datetime.utcnow().isoformat())
        ) for r in rows
    ])
    conn.commit()
    conn.close()

def list_batches():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM batches ORDER BY created_at DESC")
    batches = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return batches

def get_batch(batch_id: str):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM batches WHERE id = ?", (batch_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def get_batch_documents(batch_id: str):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM documents WHERE batch_id = ? ORDER BY created_at ASC", (batch_id,))
    rows = cursor.fetchall()
    conn.close()
    results = []
    for r in rows:
        d = dict(r)
        d["metadata"] = json.loads(d["metadata"]) if d["metadata"] else {}
        results.append(d)
    return results

def get_batch_rows(batch_id: str, search: str = None, sheet: str = None, limit: int = 100, offset: int = 0):
    conn = get_db()
    cursor = conn.cursor()

    query = "SELECT * FROM spreadsheet_rows WHERE batch_id = ?"
    params = [batch_id]

    if sheet and sheet != "ALL":
        query += " AND sheet_name = ?"
        params.append(sheet)

    if search:
        query += " AND raw_text LIKE ?"
        params.append(f"%{search}%")

    # Count total matching
    count_query = query.replace("SELECT *", "SELECT COUNT(*)")
    cursor.execute(count_query, params)
    total_matching = cursor.fetchone()[0]

    query += " ORDER BY row_index ASC LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    cursor.execute(query, params)
    rows = cursor.fetchall()

    # Get list of unique sheet names for this batch
    cursor.execute("SELECT DISTINCT sheet_name, COUNT(*) as cnt FROM spreadsheet_rows WHERE batch_id = ? GROUP BY sheet_name", (batch_id,))
    sheets = [{"sheet_name": r["sheet_name"], "count": r["cnt"]} for r in cursor.fetchall()]

    conn.close()

    results = []
    for r in rows:
        d = dict(r)
        d["row_data"] = json.loads(d["row_data"]) if d["row_data"] else {}
        results.append(d)

    return {
        "total": total_matching,
        "limit": limit,
        "offset": offset,
        "sheets": sheets,
        "rows": results
    }

def get_document(doc_id: str):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM documents WHERE id = ?", (doc_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    d["metadata"] = json.loads(d["metadata"]) if d["metadata"] else {}
    return d

def delete_batch(batch_id: str):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM batches WHERE id = ?", (batch_id,))
    cursor.execute("DELETE FROM reconciliation_results WHERE batch_id = ?", (batch_id,))
    conn.commit()
    conn.close()

# --- Template Management ---

def list_templates():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, description, is_default, created_at, updated_at FROM templates ORDER BY is_default DESC, name ASC")
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows

def get_template(template_id: str):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM templates WHERE id = ? OR name = ?", (template_id, template_id))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    d["config"] = json.loads(d["config"]) if d["config"] else {}
    return d

def save_template(template_id: str, name: str, description: str, config: dict, is_default: int = 0):
    conn = get_db()
    cursor = conn.cursor()
    now = datetime.utcnow().isoformat()
    cursor.execute("SELECT id FROM templates WHERE id = ?", (template_id,))
    exists = cursor.fetchone()

    if exists:
        cursor.execute("""
            UPDATE templates SET name = ?, description = ?, config = ?, is_default = ?, updated_at = ?
            WHERE id = ?
        """, (name, description, json.dumps(config), is_default, now, template_id))
    else:
        cursor.execute("""
            INSERT INTO templates (id, name, description, config, is_default, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (template_id, name, description, json.dumps(config), is_default, now, now))

    conn.commit()
    conn.close()
    return get_template(template_id)

def delete_template(template_id: str):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM templates WHERE id = ? AND is_default = 0", (template_id,))
    affected = cursor.rowcount
    conn.commit()
    conn.close()
    return affected > 0

# --- Reconciliation Results Storage ---

def save_reconciliation_results(batch_id: str, template_id: str, results: list):
    if not results:
        return
    conn = get_db()
    cursor = conn.cursor()

    # Clear previous run for this batch
    cursor.execute("DELETE FROM reconciliation_results WHERE batch_id = ?", (batch_id,))

    cursor.executemany("""
        INSERT INTO reconciliation_results (
            id, batch_id, template_id, sheet_name, row_id, account_number, receipt_number,
            customer_name, amount, receipt_date, deposit_date, actual_deposit_date,
            cancellation_date, caps_status, nch_approval, auditors_remarks,
            delay_days, delay_reason, is_observation, observation_type,
            evidence_docs, row_snapshot, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, [
        (
            r.get("id") or str(uuid.uuid4()),
            batch_id,
            template_id,
            r.get("sheet_name", ""),
            r.get("row_id", ""),
            r.get("account_number", ""),
            r.get("receipt_number", ""),
            r.get("customer_name", ""),
            r.get("amount", 0.0),
            r.get("receipt_date", ""),
            r.get("deposit_date", ""),
            r.get("actual_deposit_date", ""),
            r.get("cancellation_date", ""),
            r.get("caps_status", ""),
            r.get("nch_approval", ""),
            r.get("auditors_remarks", ""),
            r.get("delay_days", 0),
            r.get("delay_reason", ""),
            1 if r.get("is_observation") else 0,
            r.get("observation_type", "CLEAN"),
            json.dumps(r.get("evidence_docs", [])),
            json.dumps(r.get("row_snapshot", {}), default=str),
            datetime.utcnow().isoformat()
        ) for r in results
    ])

    conn.commit()
    conn.close()

def get_reconciliation_summary(batch_id: str):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM reconciliation_results WHERE batch_id = ?", (batch_id,))
    total = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM reconciliation_results WHERE batch_id = ? AND is_observation = 0", (batch_id,))
    clean_passes = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM reconciliation_results WHERE batch_id = ? AND is_observation = 1", (batch_id,))
    observations = cursor.fetchone()[0]

    # Breakdown by observation type
    cursor.execute("""
        SELECT observation_type, COUNT(*) as cnt
        FROM reconciliation_results
        WHERE batch_id = ?
        GROUP BY observation_type
    """, (batch_id,))
    breakdown = {r["observation_type"]: r["cnt"] for r in cursor.fetchall()}

    # Breakdown by sheet_name
    cursor.execute("""
        SELECT sheet_name, COUNT(*) as cnt,
               SUM(CASE WHEN is_observation = 0 THEN 1 ELSE 0 END) as clean_cnt,
               SUM(CASE WHEN is_observation = 1 THEN 1 ELSE 0 END) as obs_cnt
        FROM reconciliation_results
        WHERE batch_id = ?
        GROUP BY sheet_name
        ORDER BY sheet_name ASC
    """, (batch_id,))
    sheets_breakdown = {}
    for r in cursor.fetchall():
        sname = r["sheet_name"] or "Default"
        sheets_breakdown[sname] = {
            "total": r["cnt"],
            "clean": r["clean_cnt"] or 0,
            "observations": r["obs_cnt"] or 0
        }

    conn.close()
    return {
        "total_records": total,
        "clean_passes": clean_passes,
        "total_observations": observations,
        "breakdown": breakdown,
        "sheets_breakdown": sheets_breakdown,
        "sheets": list(sheets_breakdown.keys())
    }

def get_reconciliation_rows(batch_id: str, search: str = None, obs_filter: str = "ALL", sheet_name: str = "ALL", limit: int = 50, offset: int = 0):
    conn = get_db()
    cursor = conn.cursor()

    query = "SELECT * FROM reconciliation_results WHERE batch_id = ?"
    params = [batch_id]

    if sheet_name and sheet_name != "ALL":
        query += " AND sheet_name = ?"
        params.append(sheet_name)

    if obs_filter == "OBSERVATIONS":
        query += " AND is_observation = 1"
    elif obs_filter == "CLEAN":
        query += " AND is_observation = 0"
    elif obs_filter != "ALL":
        query += " AND observation_type = ?"
        params.append(obs_filter)

    if search:
        query += " AND (account_number LIKE ? OR receipt_number LIKE ? OR customer_name LIKE ? OR auditors_remarks LIKE ?)"
        s = f"%{search}%"
        params.extend([s, s, s, s])

    # Count matching
    count_query = query.replace("SELECT *", "SELECT COUNT(*)")
    cursor.execute(count_query, params)
    total_matching = cursor.fetchone()[0]

    query += " ORDER BY is_observation DESC, receipt_number ASC LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    cursor.execute(query, params)
    rows = cursor.fetchall()

    # Get list of sheets
    cursor.execute("""
        SELECT DISTINCT sheet_name FROM reconciliation_results
        WHERE batch_id = ? AND sheet_name IS NOT NULL AND sheet_name != ''
        ORDER BY sheet_name ASC
    """, (batch_id,))
    available_sheets = [r[0] for r in cursor.fetchall()]

    conn.close()

    results = []
    for r in rows:
        d = dict(r)
        d["evidence_docs"] = json.loads(d["evidence_docs"]) if d["evidence_docs"] else []
        d["row_snapshot"] = json.loads(d["row_snapshot"]) if d["row_snapshot"] else {}
        results.append(d)

    return {
        "total": total_matching,
        "limit": limit,
        "offset": offset,
        "rows": results,
        "sheets": available_sheets
    }

def get_all_reconciliation_rows(batch_id: str):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM reconciliation_results WHERE batch_id = ? ORDER BY receipt_number ASC", (batch_id,))
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    for r in rows:
        r["evidence_docs"] = json.loads(r["evidence_docs"]) if r["evidence_docs"] else []
        r["row_snapshot"] = json.loads(r["row_snapshot"]) if r["row_snapshot"] else {}
    return rows
