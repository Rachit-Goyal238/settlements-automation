import os
import re
import csv
import email
import asyncio
from email import policy
from pathlib import Path
import time
import uuid
from PIL import Image
from bs4 import BeautifulSoup
import fitz  # PyMuPDF
import openpyxl
import extract_msg

try:
    import pytesseract
    HAS_TESSERACT = True
except ImportError:
    HAS_TESSERACT = False

try:
    import winocr
    HAS_WINOCR = True
except ImportError:
    HAS_WINOCR = False

def _run_winocr_pil(img: Image.Image, lang: str = "en") -> str:
    if not HAS_WINOCR:
        return ""
    try:
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    result = pool.submit(asyncio.run, winocr.recognize_pil(img, lang=lang)).result()
                    return result.text.strip()
            result = loop.run_until_complete(winocr.recognize_pil(img, lang=lang))
            return result.text.strip()
        except RuntimeError:
            result = asyncio.run(winocr.recognize_pil(img, lang=lang))
            return result.text.strip()
    except Exception as e:
        print(f"Windows OCR error: {e}")
        return ""

def run_ocr_on_pil(img: Image.Image, lang: str = "eng") -> str:
    """
    Runs cross-platform OCR on a PIL Image object:
      - Uses Tesseract OCR (pytesseract) when available (Linux/Render/macOS/Windows)
      - Automatically falls back to Windows Native OCR (winocr) on Windows 10/11
    """
    # Downscale very large photos to keep RAM low and OCR fast
    work_img = img
    try:
        max_dim = 1800
        if max(img.size) > max_dim:
            scale = max_dim / max(img.size)
            new_size = (max(1, int(img.width * scale)), max(1, int(img.height * scale)))
            work_img = img.resize(new_size, Image.Resampling.LANCZOS)
    except Exception:
        work_img = img

    if HAS_TESSERACT:
        try:
            text = pytesseract.image_to_string(work_img, lang=lang)
            if text and text.strip():
                return text.strip()
        except Exception as e:
            print(f"Tesseract OCR fallback: {e}")

    if HAS_WINOCR:
        return _run_winocr_pil(work_img, lang="en")

    return ""

class DocumentExtractor:
    def __init__(self, extracted_text_dir: Path, uploads_dir: Path):
        self.extracted_text_dir = Path(extracted_text_dir)
        self.uploads_dir = Path(uploads_dir)

    def process_file(self, file_path: Path, batch_id: str, parent_file_id: str = None) -> tuple:
        """
        Processes any file format.
        Returns:
            all_documents: list of document records (main file + unpacked attachments)
            all_sheet_rows: list of all tabular spreadsheet rows
        """
        start_time = time.time()
        file_path = Path(file_path)
        ext = file_path.suffix.lower().lstrip(".")
        file_id = str(uuid.uuid4())
        file_size = file_path.stat().st_size if file_path.exists() else 0

        extracted_text = ""
        metadata = {}
        child_docs = []
        sheet_rows = []

        if ext == "eml":
            extracted_text, metadata, child_docs, child_rows = self._parse_eml(file_path, batch_id, file_id)
            sheet_rows.extend(child_rows)
        elif ext == "msg":
            extracted_text, metadata, child_docs, child_rows = self._parse_msg(file_path, batch_id, file_id)
            sheet_rows.extend(child_rows)
        elif ext == "pdf":
            extracted_text, metadata = self._parse_pdf(file_path)
        elif ext in ["png", "jpg", "jpeg", "bmp", "tiff", "webp"]:
            extracted_text, metadata = self._parse_image(file_path)
        elif ext in ["xlsx", "xls", "csv"]:
            extracted_text, metadata, sheet_rows = self._parse_excel(file_path, batch_id, file_id)
        else:
            try:
                extracted_text = file_path.read_text(encoding="utf-8", errors="ignore")
                metadata["format"] = "raw_text"
            except Exception as e:
                extracted_text = f"[Error reading file: {str(e)}]"
                metadata["error"] = str(e)

        # Save human-readable text mirror
        batch_text_dir = self.extracted_text_dir / batch_id
        batch_text_dir.mkdir(parents=True, exist_ok=True)
        text_mirror_path = batch_text_dir / f"{file_path.stem}_{file_id[:8]}.txt"
        text_mirror_path.write_text(extracted_text, encoding="utf-8", errors="ignore")

        processing_time_ms = round((time.time() - start_time) * 1000, 2)

        main_doc = {
            "id": file_id,
            "batch_id": batch_id,
            "file_name": file_path.name,
            "file_type": ext,
            "file_size": file_size,
            "parent_file_id": parent_file_id,
            "raw_text_file": str(text_mirror_path.relative_to(self.extracted_text_dir.parent)),
            "raw_text_preview": extracted_text[:800] if extracted_text else "",
            "row_count": len(sheet_rows),
            "metadata": metadata,
            "processing_time_ms": processing_time_ms
        }

        all_documents = [main_doc] + child_docs
        return all_documents, sheet_rows

    def _parse_excel(self, file_path: Path, batch_id: str, doc_id: str):
        metadata = {}
        sheet_rows = []
        text_summary_lines = []
        ext = file_path.suffix.lower().lstrip(".")

        if ext == "csv":
            metadata["format"] = "csv"
            headers = []
            try:
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    reader = csv.reader(f)
                    for row_idx, row in enumerate(reader):
                        if not row or not any(c.strip() for c in row):
                            continue
                        if not headers:
                            headers = [c.strip() for c in row]
                            continue
                        row_dict = {headers[i] if i < len(headers) else f"Col_{i+1}": (row[i] if i < len(row) else "") for i in range(max(len(headers), len(row)))}
                        raw_text = " | ".join(f"{k}: {v}" for k, v in row_dict.items() if v)
                        sheet_rows.append({
                            "id": str(uuid.uuid4()),
                            "batch_id": batch_id,
                            "doc_id": doc_id,
                            "file_name": file_path.name,
                            "sheet_name": "CSV_Data",
                            "row_index": row_idx,
                            "row_data": row_dict,
                            "raw_text": raw_text
                        })
                metadata["total_rows"] = len(sheet_rows)
                text_summary_lines.append(f"CSV '{file_path.name}': {len(sheet_rows)} records extracted.")
            except Exception as e:
                metadata["error"] = str(e)
        else:
            try:
                wb = openpyxl.load_workbook(file_path, data_only=True, read_only=True)
                metadata["sheet_names"] = wb.sheetnames
                metadata["format"] = "excel"
                total_rows = 0

                for sheet_name in wb.sheetnames:
                    sheet = wb[sheet_name]
                    headers = []
                    sheet_row_count = 0

                    for row_idx, row in enumerate(sheet.iter_rows(values_only=True)):
                        if not row or not any(cell is not None and str(cell).strip() != "" for cell in row):
                            continue

                        # First non-empty row becomes header
                        if not headers:
                            headers = [str(cell).strip() if cell is not None else f"Column_{c_idx+1}" for c_idx, cell in enumerate(row)]
                            continue

                        # Extract row data
                        row_dict = {}
                        for c_idx, cell in enumerate(row):
                            h_name = headers[c_idx] if c_idx < len(headers) else f"Column_{c_idx+1}"
                            # Clean cell value
                            val = cell if cell is not None else ""
                            row_dict[h_name] = str(val).strip() if val != "" else ""

                        # Searchable representation
                        raw_text = " | ".join(f"{k}: {v}" for k, v in row_dict.items() if v)

                        sheet_rows.append({
                            "id": str(uuid.uuid4()),
                            "batch_id": batch_id,
                            "doc_id": doc_id,
                            "file_name": file_path.name,
                            "sheet_name": sheet_name,
                            "row_index": row_idx + 1,
                            "row_data": row_dict,
                            "raw_text": raw_text
                        })
                        total_rows += 1
                        sheet_row_count += 1

                    text_summary_lines.append(f"Sheet '{sheet_name}': {sheet_row_count} data rows extracted.")

                wb.close()
                metadata["total_rows"] = total_rows
            except Exception as e:
                metadata["error"] = str(e)
                text_summary_lines.append(f"[Excel extraction error: {str(e)}]")

        full_text = f"=== SPREADSHEET: {file_path.name} ===\n" + "\n".join(text_summary_lines)
        return full_text, metadata, sheet_rows

    def _parse_msg(self, file_path: Path, batch_id: str, parent_file_id: str):
        metadata = {}
        extracted_text_parts = []
        child_docs = []
        child_rows = []

        try:
            msg = extract_msg.Message(str(file_path))
            metadata["subject"] = msg.subject or ""
            metadata["from"] = msg.sender or ""
            metadata["to"] = msg.to or ""
            metadata["date"] = str(msg.date) if msg.date else ""
            metadata["format"] = "outlook_msg"

            header_block = (
                f"--- OUTLOOK EMAIL HEADERS ---\n"
                f"From: {metadata['from']}\n"
                f"To: {metadata['to']}\n"
                f"Date: {metadata['date']}\n"
                f"Subject: {metadata['subject']}\n"
                f"-----------------------------\n\n"
            )
            extracted_text_parts.append(header_block)

            body = msg.body or ""
            extracted_text_parts.append(body)

            # Unpack attachments recursively
            attachment_dir = self.uploads_dir / batch_id / "attachments" / parent_file_id[:8]
            for att in msg.attachments:
                att_name = att.longFilename or att.shortFilename
                if att_name and att.data:
                    # Ignore tiny decorative icons (< 1KB)
                    if len(att.data) < 1024 and att_name.lower().endswith(('.gif', '.png', '.jpg')):
                        continue
                    attachment_dir.mkdir(parents=True, exist_ok=True)
                    att_path = attachment_dir / att_name
                    att_path.write_bytes(att.data)

                    docs, rows = self.process_file(att_path, batch_id, parent_file_id=parent_file_id)
                    child_docs.extend(docs)
                    child_rows.extend(rows)

            msg.close()
        except Exception as e:
            metadata["error"] = str(e)
            extracted_text_parts.append(f"[Error reading .msg file: {str(e)}]")

        full_text = "\n".join(extracted_text_parts).strip()
        return full_text, metadata, child_docs, child_rows

    def _parse_eml(self, file_path: Path, batch_id: str, parent_file_id: str):
        metadata = {}
        extracted_text_parts = []
        child_docs = []
        child_rows = []

        with open(file_path, "rb") as f:
            msg = email.message_from_binary_file(f, policy=policy.default)

        metadata["subject"] = msg.get("Subject", "")
        metadata["from"] = msg.get("From", "")
        metadata["to"] = msg.get("To", "")
        metadata["date"] = msg.get("Date", "")
        metadata["message_id"] = msg.get("Message-ID", "")

        header_block = (
            f"--- EMAIL HEADERS ---\n"
            f"From: {metadata['from']}\n"
            f"To: {metadata['to']}\n"
            f"Date: {metadata['date']}\n"
            f"Subject: {metadata['subject']}\n"
            f"---------------------\n\n"
        )
        extracted_text_parts.append(header_block)

        attachment_dir = self.uploads_dir / batch_id / "attachments" / parent_file_id[:8]
        inline_idx = 0

        for part in msg.walk():
            content_type = part.get_content_type()
            content_disposition = str(part.get("Content-Disposition", ""))

            # Handle nested message/rfc822 (.eml attached inside .eml, with or without filename)
            if content_type == "message/rfc822":
                payload = part.get_payload()
                nested_msgs = payload if isinstance(payload, list) else [payload]
                for sub_msg in nested_msgs:
                    raw_eml_bytes = None
                    if hasattr(sub_msg, "is_multipart") and not sub_msg.is_multipart():
                        decoded = sub_msg.get_payload(decode=True)
                        if decoded and (b"From:" in decoded or b"Subject:" in decoded or b"Date:" in decoded):
                            raw_eml_bytes = decoded
                        elif isinstance(sub_msg.get_payload(), str) and not sub_msg.get("From") and not sub_msg.get("Subject"):
                            try:
                                import base64
                                b64_dec = base64.b64decode(sub_msg.get_payload())
                                if b"From:" in b64_dec or b"Subject:" in b64_dec or b"Date:" in b64_dec:
                                    raw_eml_bytes = b64_dec
                            except Exception:
                                pass
                    if not raw_eml_bytes and hasattr(sub_msg, "as_bytes"):
                        raw_eml_bytes = sub_msg.as_bytes()
                    if raw_eml_bytes:
                        inline_idx += 1
                        fname = part.get_filename() or f"nested_email_{inline_idx}.eml"
                        if not fname.lower().endswith(".eml"):
                            fname += ".eml"
                        attachment_dir.mkdir(parents=True, exist_ok=True)
                        att_path = attachment_dir / fname
                        att_path.write_bytes(raw_eml_bytes)
                        docs, rows = self.process_file(att_path, batch_id, parent_file_id=parent_file_id)
                        child_docs.extend(docs)
                        child_rows.extend(rows)
                continue

            filename = part.get_filename()
            if filename:
                payload = part.get_payload(decode=True)
                if payload:
                    # Skip tiny decorative icons (< 1KB)
                    if len(payload) < 1024 and filename.lower().endswith(('.gif', '.png', '.jpg', '.jpeg')):
                        continue
                    attachment_dir.mkdir(parents=True, exist_ok=True)
                    att_path = attachment_dir / filename
                    att_path.write_bytes(payload)
                    docs, rows = self.process_file(att_path, batch_id, parent_file_id=parent_file_id)
                    child_docs.extend(docs)
                    child_rows.extend(rows)
                continue

            # Handle inline images without a filename
            if part.get_content_maintype() == "image":
                payload = part.get_payload(decode=True)
                if payload and len(payload) >= 1024:
                    inline_idx += 1
                    sub_ext = content_type.split("/")[-1].split(";")[0].strip() or "png"
                    if sub_ext == "jpeg":
                        sub_ext = "jpg"
                    fname = f"inline_image_{inline_idx}.{sub_ext}"
                    attachment_dir.mkdir(parents=True, exist_ok=True)
                    att_path = attachment_dir / fname
                    att_path.write_bytes(payload)
                    docs, rows = self.process_file(att_path, batch_id, parent_file_id=parent_file_id)
                    child_docs.extend(docs)
                    child_rows.extend(rows)
                continue

            if "attachment" not in content_disposition:
                if content_type == "text/plain":
                    try:
                        extracted_text_parts.append(part.get_content())
                    except Exception:
                        pass
                elif content_type == "text/html":
                    try:
                        html = part.get_content()
                        soup = BeautifulSoup(html, "html.parser")
                        text = soup.get_text(separator="\n")
                        extracted_text_parts.append(text)
                    except Exception:
                        pass

        full_text = "\n".join(extracted_text_parts).strip()
        return full_text, metadata, child_docs, child_rows

    def _parse_pdf(self, file_path: Path):
        metadata = {"format": "pdf"}
        text_parts = []
        doc = fitz.open(file_path)
        metadata["page_count"] = len(doc)

        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text()

            # If digital text is missing or sparse (< 40 chars), run OCR on rendered page image
            if len(text.strip()) < 40 and (HAS_TESSERACT or HAS_WINOCR):
                try:
                    pix = page.get_pixmap(dpi=200)
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    ocr_text = run_ocr_on_pil(img)
                    if len(ocr_text.strip()) > len(text.strip()):
                        text = ocr_text
                        metadata[f"page_{page_num+1}_ocr"] = "Tesseract OCR" if HAS_TESSERACT else "Windows Native OCR"
                except Exception as e:
                    metadata[f"page_{page_num+1}_ocr_warning"] = f"OCR failed: {str(e)}"

            text_parts.append(f"--- PAGE {page_num + 1} ---\n{text}")

        doc.close()
        return "\n\n".join(text_parts).strip(), metadata

    def _parse_image(self, file_path: Path):
        metadata = {"format": "image"}
        text = ""
        try:
            img = Image.open(file_path)
            metadata["width"] = img.width
            metadata["height"] = img.height
            metadata["mode"] = img.mode

            # Run OCR (Tesseract or Windows Native OCR fallback)
            ocr_text = run_ocr_on_pil(img)
            if ocr_text:
                text = ocr_text
                metadata["ocr_engine"] = "Tesseract OCR (pytesseract)" if HAS_TESSERACT else "Windows Native OCR (winocr)"
                metadata["ocr_characters"] = len(ocr_text)
            else:
                text = f"[Image File: {file_path.name} | Resolution: {img.width}x{img.height} | No readable text detected]"
                metadata["ocr_warning"] = "No text detected by local OCR engine"
        except Exception as e:
            text = f"[Image read error: {str(e)}]"
            metadata["error"] = str(e)

        return text.strip(), metadata
