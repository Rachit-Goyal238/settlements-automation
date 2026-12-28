import sys
from pathlib import Path

# Ensure backend directory is in python search path
sys.path.insert(0, str(Path(__file__).parent.resolve()))

from flask import Flask, request, jsonify, send_file
import io
import json
import uuid
import os
import re
import shutil
import time
import traceback
import openpyxl

def sanitize_filename_part(part: str) -> str:
    """Strip Windows illegal filename characters: < > : " / \\ | ? *"""
    sanitized = re.sub(r'[<>:"/\\|?*]', '_', part).strip()
    return sanitized or "file"

from database import (
    init_db, create_batch, update_batch_counts, insert_document, bulk_insert_rows,
    list_batches, get_batch, get_batch_documents, get_batch_rows, get_document,
    delete_batch, list_templates, get_template, save_template, delete_template,
    get_reconciliation_summary, get_reconciliation_rows,
    BASE_DIR, DATA_DIR, UPLOADS_DIR, EXTRACTED_TEXT_DIR
)
from extractor import DocumentExtractor
from reconciler import SettlementReconciler
from image_to_pdf import (
    ALLOWED_IMAGE_EXTS,
    analyze_and_group_images,
    export_groups_payload,
)

app = Flask(__name__)

# Remove restrictive upload limits so large local batches (1,000+ photos/PDFs) never hit HTTP 413
app.config["MAX_CONTENT_LENGTH"] = None
app.config["MAX_FORM_MEMORY_SIZE"] = 50 * 1024 * 1024  # 50 MB
app.config["MAX_FORM_PARTS"] = 10000
app.request_class.max_content_length = None
app.request_class.max_form_memory_size = 50 * 1024 * 1024
app.request_class.max_form_parts = 10000

# Ensure DB and directories exist
init_db()
extractor = DocumentExtractor(EXTRACTED_TEXT_DIR, UPLOADS_DIR)

# Local CORS support
@app.after_request
def add_cors_headers(response):
    response.headers['Access-Control-Allow-Origin'] = '*'
    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
    return response

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "status": "online",
        "service": "Settlements Local Backend",
        "database": "SQLite (Local & Offline)",
        "db_path": str(DATA_DIR / "settlements.db")
    })

@app.route("/api/batches", methods=["GET"])
def get_batches():
    batches = list_batches()
    return jsonify({"batches": batches})

@app.route("/api/batches/<batch_id>", methods=["GET"])
def get_batch_detail(batch_id):
    batch = get_batch(batch_id)
    if not batch:
        return jsonify({"error": "Batch not found"}), 404
    docs = get_batch_documents(batch_id)
    return jsonify({
        "batch": batch,
        "documents": docs,
        "total_documents": len(docs),
        "total_rows": batch.get("total_rows", 0)
    })

@app.route("/api/batches/<batch_id>/rows", methods=["GET"])
def get_batch_rows_endpoint(batch_id):
    search = request.args.get("search", "").strip() or None
    sheet = request.args.get("sheet", "ALL").strip()
    limit = int(request.args.get("limit", 100))
    offset = int(request.args.get("offset", 0))

    result = get_batch_rows(batch_id, search=search, sheet=sheet, limit=limit, offset=offset)
    return jsonify(result)

@app.route("/api/upload", methods=["POST"])
def upload_files():
    try:
        if "files" not in request.files:
            return jsonify({"error": "No files provided in 'files' parameter"}), 400

        files = request.files.getlist("files")
        if not files or len(files) == 0:
            return jsonify({"error": "Empty file list"}), 400

        batch_name = request.form.get("batch_name") or f"Batch_{time.strftime('%Y%m%d_%H%M%S')}"
        batch_id = str(uuid.uuid4())

        batch_upload_dir = UPLOADS_DIR / batch_id
        batch_upload_dir.mkdir(parents=True, exist_ok=True)

        create_batch(batch_id, batch_name, len(files))

        total_docs_count = 0
        total_rows_count = 0

        for f in files:
            if not f.filename:
                continue

            try:
                clean_rel_path = f.filename.replace("\\", "/").strip("/")
                clean_parts = [sanitize_filename_part(p) for p in clean_rel_path.split("/") if p and p != ".."]
                save_rel_path = Path(*clean_parts) if clean_parts else Path(sanitize_filename_part(f.filename))

                save_path = batch_upload_dir / save_rel_path
                save_path.parent.mkdir(parents=True, exist_ok=True)
                f.save(save_path)

                # Process file, extract documents and all spreadsheet rows
                docs, rows = extractor.process_file(save_path, batch_id)

                for doc in docs:
                    insert_document(doc)
                    total_docs_count += 1

                if rows:
                    bulk_insert_rows(rows)
                    total_rows_count += len(rows)

            except Exception as file_err:
                print(f"Error processing file '{f.filename}': {file_err}")
                traceback.print_exc()

                err_doc = {
                    "id": str(uuid.uuid4()),
                    "batch_id": batch_id,
                    "file_name": Path(f.filename).name,
                    "file_type": Path(f.filename).suffix.lstrip(".").lower() or "unknown",
                    "file_size": 0,
                    "parent_file_id": None,
                    "raw_text_file": "",
                    "raw_text_preview": f"Error: {str(file_err)}",
                    "row_count": 0,
                    "metadata": {"error": str(file_err), "filename": f.filename},
                    "processing_time_ms": 0
                }
                insert_document(err_doc)
                total_docs_count += 1

        update_batch_counts(batch_id, total_docs_count, total_rows_count, "COMPLETED")

        return jsonify({
            "success": True,
            "batch_id": batch_id,
            "batch_name": batch_name,
            "total_files_uploaded": len(files),
            "total_documents": total_docs_count,
            "total_rows": total_rows_count
        })

    except Exception as top_err:
        print("Top-level upload exception:", top_err)
        traceback.print_exc()
        return jsonify({
            "error": f"Internal server error: {str(top_err)}",
            "traceback": traceback.format_exc()
        }), 500

@app.route("/api/documents/<doc_id>", methods=["GET"])
@app.route("/api/records/<doc_id>", methods=["GET"])
def get_doc_detail(doc_id):
    doc = get_document(doc_id)
    if not doc:
        return jsonify({"error": "Document not found"}), 404

    raw_text = ""
    if doc.get("raw_text_file"):
        text_path = DATA_DIR / doc["raw_text_file"].replace("data/", "").replace("data\\", "")
        if text_path.exists():
            raw_text = text_path.read_text(encoding="utf-8", errors="ignore")
        elif (BASE_DIR / doc["raw_text_file"]).exists():
            raw_text = (BASE_DIR / doc["raw_text_file"]).read_text(encoding="utf-8", errors="ignore")

    doc["full_raw_text"] = raw_text
    return jsonify({"document": doc, "record": doc})

@app.route("/api/batches/<batch_id>", methods=["DELETE"])
def delete_batch_endpoint(batch_id):
    delete_batch(batch_id)
    upload_path = UPLOADS_DIR / batch_id
    text_path = EXTRACTED_TEXT_DIR / batch_id
    if upload_path.exists():
        shutil.rmtree(upload_path, ignore_errors=True)
    if text_path.exists():
        shutil.rmtree(text_path, ignore_errors=True)
    return jsonify({"success": True, "deleted_batch_id": batch_id})

# --- Template Management Endpoints ---

@app.route("/api/templates", methods=["GET"])
def get_templates_endpoint():
    templates = list_templates()
    return jsonify({"templates": templates})

@app.route("/api/templates/<template_id>", methods=["GET"])
def get_template_detail_endpoint(template_id):
    tpl = get_template(template_id)
    if not tpl:
        return jsonify({"error": "Template not found"}), 404
    return jsonify({"template": tpl})

@app.route("/api/templates", methods=["POST"])
def create_template_endpoint():
    data = request.json or {}
    name = data.get("name", "").strip()
    if not name:
        return jsonify({"error": "Template name is required"}), 400

    template_id = f"tpl_{re.sub(r'[^a-zA-Z0-9_]', '', name.lower().replace(' ', '_'))}_{int(time.time())}"
    description = data.get("description", "")
    config = data.get("config", {})

    saved = save_template(template_id, name, description, config, is_default=0)
    return jsonify({"success": True, "template": saved})

@app.route("/api/templates/<template_id>", methods=["PUT"])
def update_template_endpoint(template_id):
    data = request.json or {}
    name = data.get("name", "").strip()
    description = data.get("description", "")
    config = data.get("config", {})
    is_default = 1 if data.get("is_default") else 0

    if not name:
        return jsonify({"error": "Template name is required"}), 400

    saved = save_template(template_id, name, description, config, is_default=is_default)
    return jsonify({"success": True, "template": saved})

@app.route("/api/templates/<template_id>", methods=["DELETE"])
def delete_template_endpoint(template_id):
    success = delete_template(template_id)
    if not success:
        return jsonify({"error": "Cannot delete template (either default or not found)"}), 400
    return jsonify({"success": True, "deleted_template_id": template_id})

# --- Reconciliation Engine Endpoints ---

@app.route("/api/batches/<batch_id>/reconcile", methods=["POST"])
def run_reconciliation_endpoint(batch_id):
    body = request.json or {}
    template_id = body.get("template_id", "tpl_yesbank_settlement")

    try:
        reconciler = SettlementReconciler(batch_id, template_id=template_id)
        result = reconciler.run()
        summary = get_reconciliation_summary(batch_id)
        return jsonify({
            "success": True,
            "result": result,
            "summary": summary
        })
    except Exception as e:
        print("Reconciliation failed:", e)
        traceback.print_exc()
        return jsonify({"error": f"Reconciliation failed: {str(e)}"}), 500

@app.route("/api/batches/<batch_id>/reconciliation", methods=["GET"])
def get_reconciliation_endpoint(batch_id):
    search = request.args.get("search", "").strip() or None
    obs_filter = request.args.get("filter", "ALL").strip()
    sheet = request.args.get("sheet", "ALL").strip()
    limit = int(request.args.get("limit", 50))
    offset = int(request.args.get("offset", 0))

    summary = get_reconciliation_summary(batch_id)
    rows_data = get_reconciliation_rows(batch_id, search=search, obs_filter=obs_filter, sheet_name=sheet, limit=limit, offset=offset)

    return jsonify({
        "summary": summary,
        "total": rows_data["total"],
        "limit": rows_data["limit"],
        "offset": rows_data["offset"],
        "rows": rows_data["rows"],
        "sheets": rows_data.get("sheets", summary.get("sheets", []))
    })

@app.route("/api/batches/<batch_id>/excel-files", methods=["GET"])
def get_batch_excel_files_endpoint(batch_id):
    """Lists all Excel workbooks present in this batch's uploads."""
    upload_dir = UPLOADS_DIR / batch_id
    if not upload_dir.exists():
        return jsonify({"excel_files": []})

    excel_files = []
    for f in upload_dir.rglob("*"):
        if f.is_file() and f.suffix.lower() in [".xlsx", ".xls", ".csv"] and "attachments" not in f.parts:
            excel_files.append({
                "file_name": f.name,
                "relative_path": str(f.relative_to(upload_dir)),
                "file_size": f.stat().st_size
            })
    return jsonify({"excel_files": excel_files})

@app.route("/api/batches/<batch_id>/validate-target-file", methods=["POST"])
def validate_target_file_endpoint(batch_id):
    """
    Validates and populates a user-provided Excel workbook against batch evidence.
    Accepts:
      - Multipart uploaded file 'target_file'
      - OR 'target_file_name' referencing an Excel file in the batch uploads
      - 'template_id' (default: tpl_yesbank_settlement)
      - 'sheet_name' (optional)
    """
    try:
        template_id = request.form.get("template_id", "tpl_yesbank_settlement")
        sheet_name = request.form.get("sheet_name") or None

        temp_target_dir = DATA_DIR / "target_files" / batch_id
        temp_target_dir.mkdir(parents=True, exist_ok=True)

        if "target_file" in request.files and request.files["target_file"].filename:
            f = request.files["target_file"]
            target_path = temp_target_dir / sanitize_filename_part(f.filename)
            f.save(target_path)
        else:
            rel_file_name = request.form.get("target_file_name")
            if not rel_file_name:
                return jsonify({"error": "No target file provided. Either upload a file or select one from the batch."}), 400

            upload_dir = UPLOADS_DIR / batch_id
            target_path = upload_dir / rel_file_name
            if not target_path.exists():
                matches = list(upload_dir.rglob(Path(rel_file_name).name))
                if matches:
                    target_path = matches[0]
                else:
                    return jsonify({"error": f"File '{rel_file_name}' not found in batch."}), 404

            # Copy to target_files for persistence across sessions
            dest_target = temp_target_dir / target_path.name
            if dest_target != target_path:
                shutil.copyfile(target_path, dest_target)
                target_path = dest_target

        # Run population & validation
        result = SettlementReconciler.populate_target_workbook(
            target_wb_path=target_path,
            batch_id=batch_id,
            template_id=template_id,
            sheet_name=sheet_name
        )

        result["download_url"] = f"/api/download-export/{result['output_file_name']}"
        return jsonify(result)

    except Exception as e:
        print("Error validating target file:", e)
        traceback.print_exc()
        return jsonify({"error": f"Failed to validate and populate target file: {str(e)}"}), 500

@app.route("/api/download-export/<filename>", methods=["GET"])
def download_export_file(filename):
    clean_name = sanitize_filename_part(filename)
    export_path = DATA_DIR / "exports" / clean_name
    if not export_path.exists():
        return jsonify({"error": "Exported file not found"}), 404
    return send_file(
        export_path,
        as_attachment=True,
        download_name=clean_name,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

@app.route("/api/batches/<batch_id>/export-reconciliation", methods=["GET"])
def export_reconciliation_endpoint(batch_id):
    try:
        export_dir = DATA_DIR / "exports"
        export_dir.mkdir(parents=True, exist_ok=True)

        # 1. Check for user-provided target validation template for this batch
        target_dir = DATA_DIR / "target_files" / batch_id
        target_file = None
        if target_dir.exists():
            target_candidates = [f for f in target_dir.glob("*.xlsx") if not f.name.startswith("~$")]
            if target_candidates:
                target_file = target_candidates[0]

        if target_file and target_file.exists():
            download_name = f"Validated_{target_file.name}"
            export_file = export_dir / download_name
            SettlementReconciler.populate_target_workbook(
                target_wb_path=target_file,
                batch_id=batch_id,
                output_path=export_file
            )
            return send_file(
                export_file,
                as_attachment=True,
                download_name=download_name,
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

        # 2. Check data/uploads/{batch_id} for a multi-sheet quarterly Excel file
        upload_dir = UPLOADS_DIR / batch_id
        if upload_dir.exists():
            for f in upload_dir.rglob("*.xlsx"):
                if f.name.startswith("~$"):
                    continue
                try:
                    wb_chk = openpyxl.load_workbook(f, read_only=True)
                    if len(wb_chk.sheetnames) >= 2 or any(m in [s.lower() for s in wb_chk.sheetnames] for m in ['apr', 'may', 'jun', 'jul', 'aug', 'sep', 'q1', 'q2', 'q3', 'q4']):
                        download_name = f"Validated_{f.name}"
                        export_file = export_dir / download_name
                        SettlementReconciler.populate_target_workbook(
                            target_wb_path=f,
                            batch_id=batch_id,
                            output_path=export_file
                        )
                        return send_file(
                            export_file,
                            as_attachment=True,
                            download_name=download_name,
                            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        )
                except Exception:
                    pass

        # 3. Fallback: multi-sheet export grouped strictly by sheet_name
        export_file = export_dir / f"Validated_Recon_{batch_id[:8]}_{int(time.time())}.xlsx"
        SettlementReconciler.export_excel(batch_id, export_file)
        return send_file(
            export_file,
            as_attachment=True,
            download_name=f"Validated_Settlement_Recon_{batch_id[:8]}.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
    except Exception as e:
        print("Export error:", e)
        traceback.print_exc()
        return jsonify({"error": f"Failed to export workbook: {str(e)}"}), 500

# --- Image to PDF Grouping & Conversion Endpoints ---

IMG2PDF_DIR = DATA_DIR / "img2pdf_sessions"

@app.route("/api/img2pdf/analyze", methods=["POST"])
def img2pdf_analyze_endpoint():
    """Accepts multiple uploaded images, groups them into logical PDFs with serial ordering."""
    files = request.files.getlist("files")
    if not files:
        return jsonify({"error": "No image files uploaded."}), 400

    run_ocr = request.form.get("run_ocr", "true").lower() != "false"
    session_id = uuid.uuid4().hex[:12]
    session_dir = IMG2PDF_DIR / session_id
    uploads_dir = session_dir / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    saved_files = []
    for f in files:
        if not f or not f.filename:
            continue
        orig_name = Path(f.filename).name
        ext = Path(orig_name).suffix.lower()
        if ext not in ALLOWED_IMAGE_EXTS:
            continue
        image_id = uuid.uuid4().hex[:10]
        safe_fname = sanitize_filename_part(orig_name)
        dest_path = uploads_dir / f"{image_id}_{safe_fname}"
        f.save(dest_path)
        saved_files.append({
            "image_id": image_id,
            "file_name": orig_name,
            "path": str(dest_path),
            "file_size": dest_path.stat().st_size,
        })

    if not saved_files:
        shutil.rmtree(session_dir, ignore_errors=True)
        return jsonify({"error": "No valid image files found (.png, .jpg, .jpeg, .bmp, .tiff, .webp)."}), 400

    try:
        result = analyze_and_group_images(session_dir, saved_files, run_ocr=run_ocr)
        return jsonify(result)
    except Exception as e:
        print("Image-to-PDF analyze error:", e)
        traceback.print_exc()
        return jsonify({"error": f"Failed to analyze images: {str(e)}"}), 500

@app.route("/api/img2pdf/<session_id>/image/<image_id>", methods=["GET"])
def img2pdf_preview_image_endpoint(session_id, image_id):
    safe_sid = re.sub(r"[^a-zA-Z0-9]", "", session_id)
    safe_iid = re.sub(r"[^a-zA-Z0-9]", "", image_id)
    manifest_path = IMG2PDF_DIR / safe_sid / "manifest.json"
    if not manifest_path.exists():
        return jsonify({"error": "Session not found"}), 404
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    meta = manifest.get("files", {}).get(safe_iid)
    if not meta or not Path(meta["path"]).exists():
        return jsonify({"error": "Image not found"}), 404
    return send_file(meta["path"])

@app.route("/api/img2pdf/<session_id>/export", methods=["POST"])
def img2pdf_export_endpoint(session_id):
    safe_sid = re.sub(r"[^a-zA-Z0-9]", "", session_id)
    session_dir = IMG2PDF_DIR / safe_sid
    if not session_dir.exists():
        return jsonify({"error": "Session expired or not found. Please re-upload images."}), 404

    payload = request.json or {}
    groups = payload.get("groups", [])
    mode = payload.get("mode", "zip")

    try:
        data_bytes, download_name, mimetype = export_groups_payload(session_dir, groups, mode=mode)
        return send_file(
            io.BytesIO(data_bytes),
            as_attachment=True,
            download_name=download_name,
            mimetype=mimetype,
        )
    except Exception as e:
        print("Image-to-PDF export error:", e)
        traceback.print_exc()
        return jsonify({"error": f"Failed to export PDF: {str(e)}"}), 500

# Serve compiled frontend from dist/ (PyInstaller-safe)
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    DIST_DIR = Path(sys._MEIPASS) / "dist"
else:
    DIST_DIR = BASE_DIR / "dist"

@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def serve_frontend(path):
    if path.startswith("api/"):
        return jsonify({"error": "Endpoint not found"}), 404
    file_path = DIST_DIR / path
    if path != "" and file_path.exists():
        return send_file(file_path)
    index_file = DIST_DIR / "index.html"
    if index_file.exists():
        return send_file(index_file)
    return jsonify({
        "service": "Settlements Local Backend",
        "status": "online",
        "frontend": "Run 'npm run build' to generate frontend"
    })

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5001))
    host = os.environ.get("HOST", "0.0.0.0")
    print(f"Starting Settlements Backend on http://{host}:{port}")
    app.run(host=host, port=port, debug=False)
