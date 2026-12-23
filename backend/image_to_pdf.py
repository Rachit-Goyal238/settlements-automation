import io
import json
import re
import uuid
import zipfile
from pathlib import Path

import fitz  # PyMuPDF
from PIL import Image, ImageOps

from extractor import run_ocr_on_pil


ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif", ".webp"}


def _sanitize_name(name: str, fallback: str = "document") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', "_", (name or "").strip())
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._")
    return cleaned[:80] or fallback


def _extract_filename_base_and_page(filename: str) -> tuple[str, int | None]:
    """
    Strips trailing page/serial markers from a filename.
    Examples:
      'offer_letter_p2.jpg' -> ('offer_letter', 2)
      'doc-page-01.png'     -> ('doc', 1)
      'scan (3).jpeg'       -> ('scan', 3)
      'receipt_002.png'     -> ('receipt', 2)
    """
    stem = Path(filename).stem.strip()
    patterns = [
        r"^(.*?)[_\-\s]*(?:page|pg|part|p)[_\-\s]*0*(\d+)$",
        r"^(.*?)\s*\(\s*0*(\d+)\s*\)$",
        r"^(.*?)[_\-\s]+0*(\d{1,3})$",
    ]
    for pat in patterns:
        m = re.match(pat, stem, re.IGNORECASE)
        if m:
            base = m.group(1).strip(" _-.")
            num = int(m.group(2))
            if base:
                return base.lower(), num
    return stem.lower(), None


def _extract_ocr_page_info(text: str) -> tuple[int | None, int | None, str]:
    """
    Detects page numbers like 'Page 1 of 3', 'Pg. 2/4', 'Page 2' from OCR text.
    """
    if not text:
        return None, None, ""
    m = re.search(r"\b(?:page|pg\.?)\s*0*(\d{1,3})\s*(?:of|/)\s*0*(\d{1,3})\b", text, re.IGNORECASE)
    if m:
        p, t = int(m.group(1)), int(m.group(2))
        if 1 <= p <= t <= 200:
            return p, t, f"Page {p} of {t}"
    m = re.search(r"\b(?:page|pg\.?)\s*[:\-]?\s*0*(\d{1,3})\b", text, re.IGNORECASE)
    if m:
        p = int(m.group(1))
        if 1 <= p <= 200:
            return p, None, f"Page {p}"
    m = re.search(r"(?:^|\s)0*(\d{1,2})\s*/\s*0*(\d{1,2})(?:\s|$)", text)
    if m:
        p, t = int(m.group(1)), int(m.group(2))
        if 1 <= p <= t <= 50:
            return p, t, f"Page {p} of {t}"
    return None, None, ""


def _extract_reference_id(text: str) -> str:
    """
    Extracts strong document identifier (Loan No, Settlement ID, Receipt No, Account No, Regdnum)
    from OCR text to group multi-page scans of the same document.
    """
    if not text:
        return ""
    patterns = [
        r"(?:loan\s*(?:no\.?|number|id)|account\s*(?:no\.?|number))\s*[:\-#]?\s*([A-Z0-9][A-Z0-9\-/]{3,20})",
        r"(?:settlement\s*id|caps\s*id)\s*[:\-#]?\s*([A-Z0-9][A-Z0-9\-/]{3,20})",
        r"(?:receipt\s*(?:no\.?|number))\s*[:\-#]?\s*([A-Z0-9][A-Z0-9\-/]{3,20})",
        r"(?:reg(?:d\.?|istration)?\s*(?:no\.?|num(?:ber)?))\s*[:\-#]?\s*([A-Z]{2}\d{2}[A-Z]{1,3}\d{3,4})",
        r"(?:ref(?:erence)?\s*(?:no\.?|number|id))\s*[:\-#]?\s*([A-Z0-9][A-Z0-9\-/]{3,20})",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            token = m.group(1).strip().upper()
            # Avoid matching generic words like "NUMBER" or "DATE"
            if any(ch.isdigit() for ch in token):
                return token
    # Fallback: common YesBank-style codes anywhere in text
    m_code = re.search(r"\b((?:LN|SET|CVL|PLN|REC|RCPT)[A-Z0-9]{3,16})\b", text, re.IGNORECASE)
    if m_code and any(ch.isdigit() for ch in m_code.group(1)):
        return m_code.group(1).upper()
    return ""


def _natural_sort_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s or "")]


def analyze_and_group_images(session_dir: Path, saved_files: list[dict], run_ocr: bool = True) -> dict:
    """
    Runs OCR (optional) + smart grouping + serial page ordering on uploaded images.
    saved_files: list of dicts {image_id, file_name, path, file_size}
    """
    session_id = session_dir.name
    items = []

    for f in saved_files:
        img_path = Path(f["path"])
        ocr_text = ""
        width, height = 0, 0
        try:
            with Image.open(img_path) as img:
                img = ImageOps.exif_transpose(img)
                width, height = img.size
                if run_ocr:
                    ocr_text = run_ocr_on_pil(img)
        except Exception as e:
            ocr_text = ""

        ocr_page, ocr_total, page_label = _extract_ocr_page_info(ocr_text)
        fname_base, fname_page = _extract_filename_base_and_page(f["file_name"])
        detected_ref = _extract_reference_id(ocr_text)

        page_no = ocr_page if ocr_page is not None else fname_page
        if not page_label and fname_page is not None:
            page_label = f"Filename Page {fname_page}"

        items.append({
            "image_id": f["image_id"],
            "file_name": f["file_name"],
            "file_size": f["file_size"],
            "width": width,
            "height": height,
            "preview_url": f"/api/img2pdf/{session_id}/image/{f['image_id']}",
            "detected_ref": detected_ref,
            "fname_base": fname_base,
            "page_no": page_no,
            "detected_total_pages": ocr_total,
            "detected_page_label": page_label,
            "ocr_preview": (ocr_text or "")[:180].replace("\n", " ").strip(),
        })

    # Grouping strategy:
    # 1. Strong OCR Reference ID (Loan No / Settlement ID / Receipt No / Regdnum)
    # 2. Otherwise, filename base prefix (when >= 2 images share the same base)
    # 3. Otherwise, standalone group per image
    base_counts = {}
    for it in items:
        if not it["detected_ref"] and it["fname_base"]:
            base_counts[it["fname_base"]] = base_counts.get(it["fname_base"], 0) + 1

    grouped_map = {}
    order_keys = []

    for it in items:
        if it["detected_ref"]:
            gkey = f"ref::{it['detected_ref']}"
            label = it["detected_ref"]
            reason = f"Matched Ref: {it['detected_ref']}"
        elif it["fname_base"] and base_counts.get(it["fname_base"], 0) > 1:
            gkey = f"file::{it['fname_base']}"
            label = it["fname_base"]
            reason = f"Matched Filename: {it['fname_base']}"
        else:
            gkey = f"single::{it['image_id']}"
            label = Path(it["file_name"]).stem
            reason = "Single Image"

        if gkey not in grouped_map:
            grouped_map[gkey] = {
                "label": label,
                "reason": reason,
                "images": [],
            }
            order_keys.append(gkey)
        grouped_map[gkey]["images"].append(it)

    groups = []
    for idx, gkey in enumerate(order_keys, start=1):
        gdata = grouped_map[gkey]
        # Sort images inside group by detected page_no first, then natural filename order
        gdata["images"].sort(
            key=lambda x: (
                0 if x["page_no"] is not None else 1,
                x["page_no"] if x["page_no"] is not None else 999999,
                _natural_sort_key(x["file_name"]),
            )
        )
        # Assign clean sequential serial numbers within this PDF group
        for s_idx, img_item in enumerate(gdata["images"], start=1):
            img_item["serial_no"] = s_idx

        safe_label = _sanitize_name(gdata["label"], f"doc_{idx}")
        groups.append({
            "group_id": f"grp_{idx}_{uuid.uuid4().hex[:6]}",
            "serial_no": idx,
            "pdf_name": f"PDF-{idx:02d}_{safe_label}",
            "match_reason": gdata["reason"],
            "images": gdata["images"],
        })

    # Persist metadata manifest for safe file lookup on preview/export
    manifest = {
        "session_id": session_id,
        "files": {f["image_id"]: {"file_name": f["file_name"], "path": str(f["path"])} for f in saved_files},
        "groups": groups,
    }
    (session_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return {
        "session_id": session_id,
        "total_images": len(items),
        "total_pdfs": len(groups),
        "groups": groups,
    }


def _append_image_to_pdf(doc: fitz.Document, img_path: Path):
    """
    Opens any image cleanly via Pillow (EXIF auto-rotate, convert to RGB)
    and embeds it as a properly sized page in the PyMuPDF document.
    """
    with Image.open(img_path) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            if img.mode == "P":
                img = img.convert("RGBA")
            bg.paste(img, mask=img.split()[-1] if img.mode in ("RGBA", "LA") else None)
            img = bg
        elif img.mode != "RGB":
            img = img.convert("RGB")

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
        img_bytes = buf.getvalue()
        w, h = img.size

    # Scale image to fit cleanly onto PDF page (points) without distortion
    page = doc.new_page(width=w, height=h)
    page.insert_image(fitz.Rect(0, 0, w, h), stream=img_bytes)


def build_pdf_bytes_for_group(file_lookup: dict, image_ids: list[str]) -> bytes:
    doc = fitz.open()
    for img_id in image_ids:
        meta = file_lookup.get(img_id)
        if not meta:
            continue
        p = Path(meta["path"])
        if p.exists():
            _append_image_to_pdf(doc, p)
    if len(doc) == 0:
        page = doc.new_page()
        page.insert_text((50, 50), "No images found for this PDF group.")
    pdf_bytes = doc.tobytes(deflate=True)
    doc.close()
    return pdf_bytes


def export_groups_payload(session_dir: Path, groups: list[dict], mode: str = "zip") -> tuple[bytes, str, str]:
    """
    mode:
      - 'single'   -> returns a single PDF bytes for the first group in `groups`
      - 'combined' -> returns one combined master PDF with TOC bookmarks for every group
      - 'zip'      -> returns a ZIP containing each grouped PDF named with its serial number
    Returns: (bytes_content, download_filename, mimetype)
    """
    manifest_path = session_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError("Session expired or not found. Please re-upload images.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    file_lookup = manifest.get("files", {})

    if mode == "single":
        if not groups:
            raise ValueError("No PDF group provided.")
        grp = groups[0]
        img_ids = [im["image_id"] if isinstance(im, dict) else im for im in grp.get("images", [])]
        pdf_bytes = build_pdf_bytes_for_group(file_lookup, img_ids)
        fname = f"{_sanitize_name(grp.get('pdf_name', 'document'))}.pdf"
        return pdf_bytes, fname, "application/pdf"

    if mode == "combined":
        master = fitz.open()
        toc = []
        current_page = 1
        for idx, grp in enumerate(groups, start=1):
            img_ids = [im["image_id"] if isinstance(im, dict) else im for im in grp.get("images", [])]
            if not img_ids:
                continue
            title = grp.get("pdf_name") or f"PDF-{idx:02d}"
            toc.append([1, title, current_page])
            for img_id in img_ids:
                meta = file_lookup.get(img_id)
                if not meta:
                    continue
                p = Path(meta["path"])
                if p.exists():
                    _append_image_to_pdf(master, p)
                    current_page += 1
        if len(master) == 0:
            master.new_page().insert_text((50, 50), "No images found.")
        elif toc:
            master.set_toc(toc)
        pdf_bytes = master.tobytes(deflate=True)
        master.close()
        return pdf_bytes, "All_Grouped_Images_Combined.pdf", "application/pdf"

    # Default: 'zip'
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        used_names = set()
        for idx, grp in enumerate(groups, start=1):
            img_ids = [im["image_id"] if isinstance(im, dict) else im for im in grp.get("images", [])]
            if not img_ids:
                continue
            base_name = _sanitize_name(grp.get("pdf_name") or f"PDF-{idx:02d}")
            fname = f"{base_name}.pdf"
            counter = 2
            while fname in used_names:
                fname = f"{base_name}_{counter}.pdf"
                counter += 1
            used_names.add(fname)
            pdf_bytes = build_pdf_bytes_for_group(file_lookup, img_ids)
            zf.writestr(fname, pdf_bytes)
    zip_buf.seek(0)
    return zip_buf.getvalue(), "Grouped_PDFs.zip", "application/zip"
