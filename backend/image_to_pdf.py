import io
import json
import re
import uuid
import zipfile
from datetime import datetime
from pathlib import Path

import fitz  # PyMuPDF
from PIL import Image, ImageOps

from extractor import run_ocr_on_pil


ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif", ".webp"}


def _sanitize_name(name: str, fallback: str = "document") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', "_", (name or "").strip())
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._")
    return cleaned[:80] or fallback


DOC_NOISE_WORDS = {
    "agr", "agrmnt", "agreement", "bond", "indemnity", "witn", "witness",
    "kyc", "pan", "aadhaar", "aadhar", "page", "pg", "part", "img", "image",
    "scan", "photo", "pic", "copy", "front", "back", "release", "letter",
    "inv", "inventory", "repokit", "repo", "kit", "receipt", "whatsapp",
    "doc", "document", "pdf", "signed", "sign", "stamp", "authority",
    "surrender", "police", "intimation", "bsr", "final", "offer", "valuation",
    "insurance", "idv", "declaration", "mail", "email", "approval", "file",
}


def _normalize_id_token(token: str) -> str:
    """
    Normalizes common OCR lookalikes in the numeric tail of a loan/ref ID.
    Example: 'ALNOO0101349868' -> 'ALN000101349868'
    """
    t = re.sub(r"[^A-Z0-9]", "", (token or "").upper())
    # Match known bank prefixes first so an OCR'd 'O' right after ALN isn't swallowed into the prefix
    m = re.match(r"^(ALN|FMA|UCL|UCV|CVL|PLN|INE|YBL|LAN|SET|REC|RCPT|LN)([A-Z0-9]{5,})$", t)
    if not m:
        m = re.match(r"^([A-Z]{2,3})([0-9OIQl][A-Z0-9]{5,})$", t)
    if m:
        prefix, tail = m.group(1), m.group(2)
        tail = tail.replace("O", "0").replace("Q", "0").replace("I", "1").replace("L", "1")
        return prefix + tail
    return t


def _ids_similar(a: str, b: str) -> bool:
    """Returns True if two long normalized IDs are equal or differ by at most 1 char."""
    if not a or not b:
        return False
    if a == b:
        return True
    if len(a) == len(b) and len(a) >= 10:
        diffs = sum(1 for x, y in zip(a, b) if x != y)
        return diffs <= 1
    return False


def _extract_filename_base_and_page(filename: str) -> tuple[str, int | None]:
    """
    Extracts a clean grouping key (e.g. customer/case name) and page number from a filename.
    Examples:
      'offer_letter_p2.jpg'            -> ('offer letter', 2)
      'doc-page-01.png'                -> ('doc', 1)
      'suresh purohit agr3.jpg'        -> ('suresh purohit', 3)
      'Suresh purohit witn1 bond 2.jpg'-> ('suresh purohit', 2)
      'scan (3).jpeg'                  -> ('scan', 3)
    """
    stem = Path(filename).stem.strip()
    page_num = None

    # Capture trailing page number if present
    for pat in (
        r"(?:page|pg|part|p|agr|bond|witn)[_\-\s]*0*(\d{1,3})$",
        r"\(\s*0*(\d{1,3})\s*\)$",
        r"[_\-\s]+0*(\d{1,3})$",
    ):
        m = re.search(pat, stem, re.IGNORECASE)
        if m:
            page_num = int(m.group(1))
            break

    # Tokenize and strip noise words & pure numbers to uncover shared case/customer name
    tokens = re.split(r"[\s_\-\.()]+", stem.lower())
    clean_tokens = []
    for tok in tokens:
        if not tok:
            continue
        # Strip trailing digits from doc-type tokens like 'agr3', 'witn1', 'p2'
        alpha_only = re.sub(r"\d+$", "", tok)
        if tok.isdigit() or (alpha_only in DOC_NOISE_WORDS):
            continue
        clean_tokens.append(tok)

    if clean_tokens:
        # Reject generic camera / WhatsApp prefixes so unrelated photos rely on OCR instead
        joined = " ".join(clean_tokens)
        if re.match(r"^(?:img|dsc|cam|pic|pxl|wa\d+|screenshot|image|\d{8})$", joined) or all(
            re.match(r"^(?:img|wa\d+|\d{6,8}|dsc\d*|cam\d*|pxl|screenshot)$", t) for t in clean_tokens
        ):
            return "", page_num
        return joined, page_num
    return "", page_num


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


NAME_STOPWORDS = {
    "yes", "bank", "limited", "ltd", "govt", "government", "india", "income",
    "tax", "department", "permanent", "account", "number", "card", "date",
    "birth", "father", "fathers", "mother", "name", "address", "signature",
    "authorized", "authorised", "signatory", "indian", "non", "judicial",
    "stamp", "paper", "certificate", "first", "party", "second", "detail",
    "details", "seller", "buyer", "dear", "sir", "madam", "agreement",
    "release", "letter", "part", "payment", "model", "total", "amount",
    "state", "district", "village", "city", "phone", "mobile", "haryana",
    "maharashtra", "telangana", "karnataka", "gujarat", "delhi", "mumbai",
    "rupees", "hundred", "five", "thousand", "only", "this", "that", "with",
    "from", "your", "have", "been", "towards", "overdue", "loan", "above",
    "notarial", "affidavit", "witness", "annexure", "copy", "scan", "camera",
    "scanner", "short", "time", "try", "generative", "summary", "for",
}


def _extract_capture_timestamp(filename: str, img_path: Path | None = None) -> datetime | None:
    """
    Extracts photo capture timestamp from phone camera filenames like:
      - IMG_20261215_105656788_HDR.jpg
      - 20261215_123139PMByGPSMapCamera.jpg
      - 20261215_105656.jpg
    Falls back to image EXIF DateTimeOriginal if present.
    """
    m = re.search(r"(\d{4})(\d{2})(\d{2})[_\-]?(\d{2})(\d{2})(\d{2})(?:\d{0,3})(AM|PM)?", filename or "", re.IGNORECASE)
    if m:
        yyyy, mo, dd, hh, mi, ss, ampm = m.groups()
        hh_i = int(hh)
        if ampm:
            ap = ampm.upper()
            if ap == "PM" and hh_i < 12:
                hh_i += 12
            elif ap == "AM" and hh_i == 12:
                hh_i = 0
        try:
            return datetime(int(yyyy), int(mo), int(dd), hh_i, int(mi), int(ss))
        except ValueError:
            pass
    if img_path and img_path.exists():
        try:
            with Image.open(img_path) as im:
                exif = im.getexif()
                raw_dt = exif.get(36867) or exif.get(306)  # DateTimeOriginal / DateTime
                if raw_dt:
                    return datetime.strptime(str(raw_dt).strip()[:19], "%Y:%m:%d %H:%M:%S")
        except Exception:
            pass
    return None


def _extract_reference_id(text: str, filename: str = "") -> str:
    """
    Extracts strong document identifier (LAN / Loan No, Contract No, Agreement/AGR No,
    Repokit/Sr. No., Settlement ID, Receipt No, Regdnum, Chassis No)
    from BOTH filename and OCR text, normalizing OCR lookalikes (O->0, I/l->1)
    and never swallowing trailing words like 'DATED'.
    """
    sources = [filename or "", text or ""]
    exact_bank_pat = r"(?:ALN|FMA|UCL|UCV|CVL|PLN|INE|YBL|LAN|TCF|LN)[A-Z0-9]{0,2}[0-9OIQl]{6,14}"
    labeled_patterns = [
        rf"(?:lan\s*(?:no\.?|number)?|loan\s*(?:no\.?|number|id)|account\s*(?:no\.?|number)|contract\s*(?:no\.?|number)|agr(?:eement)?(?:\s*mnt)?\s*(?:no\.?|number)?)\s*[:\-#]?\s*({exact_bank_pat})",
        r"(?:sr\.?\s*no\.?)\s*[:\-#]?\s*([0-9]{8,14})",
        r"(?:lan\s*(?:no\.?|number)?|loan\s*(?:no\.?|number|id)|account\s*(?:no\.?|number)|contract\s*(?:no\.?|number))\s*[:\-#]?\s*([A-Z0-9]{6,18})(?=\b|dated|for|reg)",
        r"(?:agr(?:eement)?(?:\s*mnt)?\s*(?:no\.?|number)?)\s*[:\-#]?\s*([A-Z0-9]{6,18})(?=\b|dated|for|reg)",
        r"(?:repo\s*kit\s*(?:no\.?|number)?|replicate\s*(?:no\.?|number)?)\s*[:\-#]?\s*([A-Z0-9]{6,18})",
        r"(?:settlement\s*id|caps\s*id)\s*[:\-#]?\s*([A-Z0-9]{5,18})",
        r"(?:receipt\s*(?:no\.?|number))\s*[:\-#]?\s*([A-Z0-9]{5,18})",
        r"(?:reg(?:d\.?|istration)?\s*(?:no\.?|num(?:ber)?))\s*[:\-#]?\s*([A-Z]{2}\d{2}[A-Z]{1,3}\d{3,4})",
        r"(?:chassis\s*(?:no\.?|number)?)\s*[:\-#]?\s*([A-Z0-9]{10,20})",
        r"(?:ref(?:erence)?\s*(?:no\.?|number|id))\s*[:\-#]?\s*([A-Z0-9]{6,18})",
    ]
    code_patterns = [
        rf"\b({exact_bank_pat})(?:dated|for|reg)?\b",
        r"\b((?:SET|REC|RCPT)[0-9OIQl]{4,14})\b",
        r"\b([A-Z]{2}\d{2}[A-Z]{1,2}\d{4})\b",  # Vehicle Reg No e.g. HR26FM5644, AS01TC0868
    ]

    for src in sources:
        if not src:
            continue
        for pat in labeled_patterns:
            m = re.search(pat, src, re.IGNORECASE)
            if m:
                raw = re.sub(r"(?:DATED|FOR|REG|MODEL)$", "", m.group(1).strip().upper())
                norm = _normalize_id_token(raw)
                if len(norm) >= 6 and sum(ch.isdigit() for ch in norm) >= 4:
                    return norm
        for pat in code_patterns:
            for m in re.finditer(pat, src, re.IGNORECASE):
                raw = re.sub(r"(?:DATED|FOR|REG|MODEL)$", "", m.group(1).strip().upper())
                norm = _normalize_id_token(raw)
                if len(norm) >= 8 and sum(ch.isdigit() for ch in norm) >= 6:
                    return norm
    return ""


def _extract_loan_only_id(text: str, filename: str = "") -> str:
    """Extracts Loan/Contract/Sr.No./Receipt/Settlement ID (NOT Vehicle Reg No)."""
    sources = [filename or "", text or ""]
    exact_bank_pat = r"(?:ALN|FMA|UCL|UCV|CVL|PLN|INE|YBL|LAN|TCF|LN)[A-Z0-9]{0,2}[0-9OIQl]{6,14}"
    for src in sources:
        if not src:
            continue
        for pat in (
            rf"(?:lan\s*(?:no\.?|number)?|loan\s*(?:no\.?|number|id)|account\s*(?:no\.?|number)|contract\s*(?:no\.?|number)|agr(?:eement)?(?:\s*mnt)?\s*(?:no\.?|number)?)\s*[:\-#]?\s*({exact_bank_pat})",
            r"(?:sr\.?\s*no\.?)\s*[:\-#]?\s*([0-9]{8,14})",
            rf"\b({exact_bank_pat})(?:dated|for|reg)?\b",
            r"\b((?:SET|REC|RCPT)[0-9OIQl]{4,14})\b",
        ):
            m = re.search(pat, src, re.IGNORECASE)
            if m:
                raw = re.sub(r"(?:DATED|FOR|REG|MODEL)$", "", m.group(1).strip().upper())
                norm = _normalize_id_token(raw)
                if len(norm) >= 6 and sum(ch.isdigit() for ch in norm) >= 4:
                    return norm
    return ""


def _extract_vehicle_reg_no(text: str) -> str:
    if not text:
        return ""
    m = re.search(r"\b([A-Z]{2}\d{2}[A-Z]{1,2}\d{4})\b", text.upper())
    return m.group(1) if m else ""


def _clean_person_phrase(raw: str) -> str:
    words = re.findall(r"[A-Za-z]{2,}", raw or "")
    kept = [w.lower() for w in words if w.lower() not in NAME_STOPWORDS]
    if 2 <= len(kept) <= 4:
        return " ".join(kept)
    return ""


def _extract_customer_names(text: str, fname_base: str = "") -> list[str]:
    """
    Extracts candidate 2-4 word customer names from OCR text labels (Name:, First Party:,
    PAN Card Name, Borrower:) and cleaned filename base.
    """
    names = []
    if fname_base:
        cp = _clean_person_phrase(fname_base)
        if cp:
            names.append(cp)

    if text:
        label_pats = [
            r"(?:first\s*party(?:\s*detail)?|customer\s*name|borrower\s*name|account\s*holder|name)\s*[:\-]?\s*([A-Za-z][A-Za-z\s]{4,38})",
            r"(?:permanent\s*account\s*number\s*card|income\s*tax\s*department)[^\n]{0,60}?([A-Z]{2,}(?:\s+[A-Z]{2,}){1,3})",
        ]
        for pat in label_pats:
            for m in re.finditer(pat, text, re.IGNORECASE):
                cand = _clean_person_phrase(m.group(1))
                if cand and cand not in names:
                    names.append(cand)
        # Also catch standalone Title/UPPER person names before "oo" / "S/O" / "W/O" / "D/O" / "Father"
        for m in re.finditer(r"\b([A-Za-z]{3,}\s+[A-Za-z]{3,}(?:\s+[A-Za-z]{3,})?)\s+(?:s/o|d/o|w/o|oo|father)", text, re.IGNORECASE):
            cand = _clean_person_phrase(m.group(1))
            if cand and cand not in names:
                names.append(cand)
    return names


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
        detected_loan = _extract_loan_only_id(ocr_text, f["file_name"])
        detected_ref = detected_loan or _extract_reference_id(ocr_text, f["file_name"])
        detected_reg = _extract_vehicle_reg_no(ocr_text)
        candidate_names = _extract_customer_names(ocr_text, fname_base)
        capture_dt = _extract_capture_timestamp(f["file_name"], img_path)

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
            "detected_loan": detected_loan,
            "detected_ref": detected_ref,
            "detected_reg": detected_reg,
            "candidate_names": candidate_names,
            "fname_base": fname_base,
            "page_no": page_no,
            "detected_total_pages": ocr_total,
            "detected_page_label": page_label,
            "ocr_preview": (ocr_text or "")[:180].replace("\n", " ").strip(),
            "_ocr_lower": (ocr_text or "").lower(),
            "_capture_dt": capture_dt,
        })

    # Pre-check: Are most images sequential camera-burst phone shots (e.g. IMG_20261215_105656...)?
    # Split a burst whenever:
    #   (a) time gap > 30s, OR
    #   (b) a DIFFERENT Loan/Contract/Sr.No. appears, OR
    #   (c) a DIFFERENT Vehicle Reg No. appears!
    # That way two back-to-back files photographed within 30s NEVER merge into one PDF.
    ts_items = sorted([it for it in items if it["_capture_dt"] is not None], key=lambda x: x["_capture_dt"])
    burst_id_by_img = {}
    if len(ts_items) >= 4:
        b_idx = 0
        prev_dt = None
        curr_loan = ""
        curr_reg = ""
        for it in ts_items:
            dt = it["_capture_dt"]
            loan = it.get("detected_loan", "")
            reg = it.get("detected_reg", "")

            gap_split = prev_dt is None or (dt - prev_dt).total_seconds() > 30
            same_reg = bool(reg and curr_reg and _ids_similar(reg, curr_reg))
            both_numeric = bool(loan and curr_loan and loan.isdigit() and curr_loan.isdigit())
            both_alpha = bool(loan and curr_loan and not loan.isdigit() and not curr_loan.isdigit())
            # Never split when both pages share the same Vehicle Reg No., or when comparing a numeric Sr. No.
            # against an alphanumeric Loan Contract No. (e.g. '06202500890' vs 'TCFTW05360000125908')!
            loan_conflict = bool(not same_reg and (both_numeric or both_alpha) and not _ids_similar(loan, curr_loan))
            reg_conflict = bool(reg and curr_reg and not _ids_similar(reg, curr_reg))

            if gap_split or loan_conflict or reg_conflict:
                b_idx += 1
                curr_loan = loan
                curr_reg = reg
            else:
                # Prefer keeping an alphanumeric Loan Contract No. over a pure numeric Sr. No.
                if loan and (not curr_loan or (curr_loan.isdigit() and not loan.isdigit())):
                    curr_loan = loan
                if reg and not curr_reg:
                    curr_reg = reg

            burst_id_by_img[it["image_id"]] = b_idx
            prev_dt = dt
        # Only activate burst mode if it actually forms multi-page bursts (not 1 image per burst)
        burst_counts = {}
        for bid in burst_id_by_img.values():
            burst_counts[bid] = burst_counts.get(bid, 0) + 1
        if sum(1 for c in burst_counts.values() if c >= 2) == 0:
            burst_id_by_img = {}

    # If burst mode is active, assign each burst a clean label from the best Loan/Sr.No./Reg/Time inside it!
    burst_meta = {}
    if burst_id_by_img:
        for it in ts_items:
            bid = burst_id_by_img[it["image_id"]]
            if bid not in burst_meta:
                burst_meta[bid] = {"loans": [], "refs": [], "regs": [], "start_dt": it["_capture_dt"], "end_dt": it["_capture_dt"], "count": 0}
            bm = burst_meta[bid]
            bm["end_dt"] = it["_capture_dt"]
            bm["count"] += 1
            if it.get("detected_loan"):
                bm["loans"].append(it["detected_loan"])
            if it["detected_ref"]:
                bm["refs"].append(it["detected_ref"])
            if it["detected_reg"]:
                bm["regs"].append(it["detected_reg"])
        for bid, bm in burst_meta.items():
            # Prefer alphanumeric Loan/Contract ID over pure numeric Sr. No. for the PDF filename
            alpha_loans = [l for l in bm["loans"] if not l.isdigit()]
            num_loans = [l for l in bm["loans"] if l.isdigit()]
            best_loan = (
                max(set(alpha_loans), key=alpha_loans.count) if alpha_loans
                else (max(set(num_loans), key=num_loans.count) if num_loans else "")
            )
            best_ref = best_loan or (max(set(bm["refs"]), key=bm["refs"].count) if bm["refs"] else "")
            best_reg = max(set(bm["regs"]), key=bm["regs"].count) if bm["regs"] else ""
            t_range = f"{bm['start_dt'].strftime('%H:%M:%S')}–{bm['end_dt'].strftime('%H:%M:%S')}"
            if best_ref:
                bm["label"] = best_ref
                bm["reason"] = f"Matched Burst + Ref: {best_ref} ({t_range})"
            elif best_reg:
                bm["label"] = best_reg
                bm["reason"] = f"Matched Burst + Reg: {best_reg} ({t_range})"
            else:
                bm["label"] = f"Scan_{bm['start_dt'].strftime('%H%M%S')}"
                bm["reason"] = f"Camera Burst ({t_range})"

    # Grouping strategy (Union-Find style multi-pass linker):
    # 1. Strong Reference ID (Loan / LAN / AGR / Repokit / Settlement / Receipt No) with fuzzy 1-char OCR merge
    # 2. Shared Vehicle Registration No. (e.g. HR26FM5644)
    # 3. Shared cleaned filename / customer name tokens (e.g. 'suresh purohit agr3' + 'Suresh purohit witn 2')
    # 4. OCR Customer Name cross-link: if an unmatched page (Stamp Paper, PAN Card, Affidavit) contains
    #    a 2+ word customer name belonging to another image/group in the batch, merge them!
    canonical_refs = []
    for it in items:
        ref = it["detected_ref"]
        if not ref:
            continue
        matched_canon = None
        for cref in canonical_refs:
            if _ids_similar(ref, cref):
                matched_canon = cref
                break
        if matched_canon:
            it["detected_ref"] = matched_canon
        else:
            canonical_refs.append(ref)

    # Build map of customer name phrase -> anchor ref (for pages with Loan ID + Customer Name)
    name_to_group = {}
    name_counts = {}
    for it in items:
        for nm in it["candidate_names"]:
            if len(nm.split()) >= 2:
                name_counts[nm] = name_counts.get(nm, 0) + 1
                if it["detected_ref"]:
                    name_to_group[nm] = (f"ref::{it['detected_ref']}", it["detected_ref"], f"Matched Ref + Name: {it['detected_ref']} ({nm.title()})")
                elif nm not in name_to_group:
                    name_to_group[nm] = (f"name::{nm}", nm.title(), f"Matched OCR Name: {nm.title()}")

    # Also match unmatched images whose raw OCR text contains a known 2+ word name from the batch
    def _ocr_contains_name(ocr_l: str, name_phrase: str) -> bool:
        if not ocr_l or not name_phrase:
            return False
        if name_phrase in ocr_l:
            return True
        words = name_phrase.split()
        if len(words) >= 2 and all(len(w) >= 3 and w in ocr_l for w in words):
            return True
        return False

    # Pre-scan raw OCR occurrences so even a name appearing in 1 anchored doc + 1 stamp paper links!
    all_known_names = sorted(name_to_group.keys(), key=len, reverse=True)
    for it in items:
        if it["detected_ref"] or it["fname_base"]:
            continue
        ocr_l = it["_ocr_lower"]
        if not ocr_l:
            continue
        for nm in all_known_names:
            if _ocr_contains_name(ocr_l, nm):
                it["candidate_names"].insert(0, nm)
                name_counts[nm] = name_counts.get(nm, 0) + 1
                break

    base_counts = {}
    for it in items:
        if not it["detected_ref"] and it["fname_base"]:
            base_counts[it["fname_base"]] = base_counts.get(it["fname_base"], 0) + 1

    reg_counts = {}
    for it in items:
        if it["detected_reg"]:
            reg_counts[it["detected_reg"]] = reg_counts.get(it["detected_reg"], 0) + 1

    grouped_map = {}
    order_keys = []

    for it in items:
        ref = it["detected_ref"]
        reg = it["detected_reg"]
        fbase = it["fname_base"]

        # Priority 0: Camera-burst session (keeps all pages of a flipped physical file together in chronological order!)
        bid = burst_id_by_img.get(it["image_id"])
        if bid and burst_meta.get(bid, {}).get("count", 0) >= 2:
            bm = burst_meta[bid]
            gkey = f"burst::{bid}"
            label = bm["label"]
            reason = bm["reason"]
        # Priority 1: Loan / Ref ID
        elif ref:
            gkey = f"ref::{ref}"
            label = ref
            reason = f"Matched Ref: {ref}"
        # Priority 2: Filename customer/case base shared by 2+ images
        elif fbase and base_counts.get(fbase, 0) > 1:
            gkey = f"file::{fbase}"
            label = fbase
            reason = f"Matched Name/File: {fbase}"
        # Priority 3: Vehicle Reg No. shared by 2+ images
        elif reg and reg_counts.get(reg, 0) > 1:
            gkey = f"reg::{reg}"
            label = reg
            reason = f"Matched Reg No: {reg}"
        # Priority 4: OCR Customer Name matching an anchored ref group or another page in the batch
        else:
            linked = None
            for nm in it["candidate_names"]:
                if nm in name_to_group and (name_to_group[nm][0].startswith("ref::") or name_counts.get(nm, 0) > 1):
                    linked = name_to_group[nm]
                    break
            if linked:
                gkey, label, reason = linked
            else:
                gkey = f"single::{it['image_id']}"
                label = Path(it["file_name"]).stem
                reason = "Single Image"

        if gkey not in grouped_map:
            grouped_map[gkey] = {
                "label": label,
                "reason": reason,
                "images": [],
                "_ocr_joined": "",
            }
            order_keys.append(gkey)
        grouped_map[gkey]["images"].append(it)
        grouped_map[gkey]["_ocr_joined"] += " " + (it.get("_ocr_lower") or "")

    # Strip internal helper keys now that _ocr_joined is collected
    for it in items:
        it.pop("_ocr_lower", None)
        it.pop("_capture_dt", None)

    # Final merge pass: if a 'name::' or 'file::' group's label appears inside a 'ref::' group's OCR or filename,
    # merge that continuation-page group right into the 'ref::' group!
    ref_keys = [k for k in order_keys if k.startswith("ref::")]
    non_ref_keys = [k for k in order_keys if k.startswith("name::") or k.startswith("file::")]
    merged_away = set()
    for nk in non_ref_keys:
        phrase = nk.split("::", 1)[1].strip().lower()
        words = phrase.split()
        if len(words) < 2:
            continue
        for rk in ref_keys:
            rdata = grouped_map[rk]
            ocr_hay = rdata["_ocr_joined"]
            fname_hay = " ".join(im["fname_base"] for im in rdata["images"])
            if phrase in ocr_hay or phrase in fname_hay or all(len(w) >= 3 and w in ocr_hay for w in words):
                rdata["images"].extend(grouped_map[nk]["images"])
                rdata["reason"] = f"Matched Ref + Name: {rdata['label']} ({phrase.title()})"
                merged_away.add(nk)
                break
    order_keys = [k for k in order_keys if k not in merged_away]
    for k in order_keys:
        grouped_map[k].pop("_ocr_joined", None)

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
