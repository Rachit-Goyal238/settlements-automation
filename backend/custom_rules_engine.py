import re
from datetime import date, datetime, timedelta


def _to_float(val):
    if val is None:
        return None
    s = str(val).replace(",", "").replace("₹", "").replace("INR", "").replace("Rs.", "").strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _norm_str(val) -> str:
    if val is None:
        return ""
    return str(val).strip()


def build_batch_excel_index(batch_id: str, get_db_fn) -> list:
    """
    Loads all Excel spreadsheet rows in the batch grouped by file_name
    for fast cross-file lookups in custom rules.
    """
    conn = get_db_fn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT file_name, sheet_name, row_data FROM spreadsheet_rows WHERE batch_id = ?",
        (batch_id,)
    )
    import json
    files_rows = []
    for r in cursor.fetchall():
        try:
            row_dict = json.loads(r["row_data"])
        except Exception:
            row_dict = {}
        files_rows.append({
            "file_name": r["file_name"],
            "sheet_name": r["sheet_name"],
            "row_data": row_dict,
            "row_data_lower": {str(k).strip().lower(): v for k, v in row_dict.items()}
        })
    conn.close()
    return files_rows


def evaluate_custom_rules(
    custom_rules: list,
    get_val_fn,
    get_raw_val_fn,
    parse_date_fn,
    matched_docs_fn,
    batch_excel_rows: list,
    ws=None,
    row_idx: int = None
) -> tuple[list[str], dict[str, str]]:
    """
    Evaluates a list of user-defined declarative custom rules on a single row.
    Returns:
      observations: list of observation strings for rules that failed
      output_values: dict mapping output_column -> value to write into Excel
    """
    observations = []
    output_values = {}

    if not custom_rules:
        return observations, output_values

    for rule in custom_rules:
        if not rule.get("enabled", True):
            continue

        rtype = rule.get("rule_type", "column_compare")
        rname = rule.get("name", "Custom Rule")
        out_col = (rule.get("output_column") or "").strip()
        flag_text = (rule.get("flag_text") or f"{rname} check failed").strip()

        if rtype == "column_compare":
            src_col = (rule.get("source_column") or "").strip()
            op = rule.get("operator", "is_not_empty")
            cmp_mode = rule.get("compare_mode", "static")
            tgt_raw = rule.get("target_value", "")

            src_val = get_val_fn(row_idx, [src_col]) if src_col else ""
            src_raw = get_raw_val_fn(row_idx, [src_col]) if src_col else None

            if cmp_mode == "column" and tgt_raw:
                tgt_val = get_val_fn(row_idx, [str(tgt_raw).strip()])
                tgt_raw_val = get_raw_val_fn(row_idx, [str(tgt_raw).strip()])
            else:
                tgt_val = str(tgt_raw).strip()
                tgt_raw_val = tgt_raw

            passed = True
            if op == "is_not_empty":
                passed = bool(_norm_str(src_val)) and _norm_str(src_val).lower() not in ("na", "nan", "none", "-")
            elif op == "is_empty":
                passed = not _norm_str(src_val) or _norm_str(src_val).lower() in ("na", "nan", "none", "-")
            elif op == "equals":
                f1, f2 = _to_float(src_val), _to_float(tgt_val)
                if f1 is not None and f2 is not None:
                    passed = abs(f1 - f2) < 0.01
                else:
                    passed = _norm_str(src_val).lower() == _norm_str(tgt_val).lower()
            elif op == "not_equals":
                f1, f2 = _to_float(src_val), _to_float(tgt_val)
                if f1 is not None and f2 is not None:
                    passed = abs(f1 - f2) >= 0.01
                else:
                    passed = _norm_str(src_val).lower() != _norm_str(tgt_val).lower()
            elif op in ("greater_than", "less_than", "greater_or_equal", "less_or_equal"):
                f1, f2 = _to_float(src_val), _to_float(tgt_val)
                if f1 is not None and f2 is not None:
                    if op == "greater_than":
                        passed = f1 > f2
                    elif op == "less_than":
                        passed = f1 < f2
                    elif op == "greater_or_equal":
                        passed = f1 >= f2
                    elif op == "less_or_equal":
                        passed = f1 <= f2
                else:
                    passed = False
            elif op in ("date_after", "date_before", "date_on_or_after", "date_on_or_before"):
                d1 = parse_date_fn(src_raw, ws=ws, row_idx=row_idx)
                d2 = parse_date_fn(tgt_raw_val, ws=ws, row_idx=row_idx)
                if d1 and d2:
                    if op == "date_after":
                        passed = d1 > d2
                    elif op == "date_before":
                        passed = d1 < d2
                    elif op == "date_on_or_after":
                        passed = d1 >= d2
                    elif op == "date_on_or_before":
                        passed = d1 <= d2
                else:
                    passed = False
            elif op == "contains":
                passed = _norm_str(tgt_val).lower() in _norm_str(src_val).lower()
            elif op == "not_contains":
                passed = _norm_str(tgt_val).lower() not in _norm_str(src_val).lower()

            if not passed:
                observations.append(flag_text)
                if out_col:
                    output_values[out_col] = rule.get("fail_value", "Mismatch")
            else:
                if out_col:
                    output_values[out_col] = rule.get("pass_value", "Matched")

        elif rtype == "excel_lookup":
            ref_kw = (rule.get("reference_file_keyword") or "").strip().lower()
            src_key_col = (rule.get("source_key_column") or "").strip()
            ref_key_col = (rule.get("reference_key_column") or src_key_col).strip().lower()
            ref_val_col = (rule.get("reference_value_column") or "").strip().lower()
            tgt_cmp_col = (rule.get("target_compare_column") or "").strip()

            src_key = _norm_str(get_val_fn(row_idx, [src_key_col])).lower() if src_key_col else ""
            if not src_key:
                observations.append(flag_text)
                if out_col:
                    output_values[out_col] = "Key Missing"
                continue

            matched_ref = None
            for erow in batch_excel_rows:
                if ref_kw and ref_kw not in erow["file_name"].lower():
                    continue
                rk = _norm_str(erow["row_data_lower"].get(ref_key_col, "")).lower()
                if rk and rk == src_key:
                    matched_ref = erow["row_data_lower"]
                    break

            if not matched_ref:
                observations.append(flag_text)
                if out_col:
                    output_values[out_col] = "Not Found"
            else:
                ref_val = _norm_str(matched_ref.get(ref_val_col, "")) if ref_val_col else "Found"
                if tgt_cmp_col:
                    tgt_val = _norm_str(get_val_fn(row_idx, [tgt_cmp_col]))
                    if ref_val.lower() != tgt_val.lower():
                        observations.append(flag_text)
                        if out_col:
                            output_values[out_col] = f"Mismatch ({ref_val})"
                    else:
                        if out_col:
                            output_values[out_col] = ref_val or "Matched"
                else:
                    if out_col:
                        output_values[out_col] = ref_val or "Found"

        elif rtype == "evidence_check":
            key_cols = rule.get("key_columns") or []
            if isinstance(key_cols, str):
                key_cols = [c.strip() for c in key_cols.split(",") if c.strip()]
            doc_kw = (rule.get("doc_filter_keyword") or "").strip().lower()
            req_kws = rule.get("required_keywords") or []
            if isinstance(req_kws, str):
                req_kws = [k.strip() for k in req_kws.split(",") if k.strip()]
            extract_regex = (rule.get("extract_regex") or "").strip()

            key_vals = [_norm_str(get_val_fn(row_idx, [kc])) for kc in key_cols if kc]
            key_vals = [kv for kv in key_vals if kv and len(kv) >= 3]

            docs = matched_docs_fn(key_vals)
            if doc_kw:
                docs = [
                    d for d in docs
                    if doc_kw in d.get("file_name", "").lower() or doc_kw in d.get("full_text", "").lower()
                ]

            if not docs:
                observations.append(flag_text)
                if out_col:
                    output_values[out_col] = "Evidence Missing"
                continue

            combined_text = "\n".join(d.get("full_text", "") for d in docs)
            combined_lower = combined_text.lower()

            missing_kws = [kw for kw in req_kws if kw.lower() not in combined_lower]
            extracted_val = ""
            if extract_regex:
                try:
                    m = re.search(extract_regex, combined_text, re.IGNORECASE)
                    if m:
                        extracted_val = m.group(1).strip() if m.groups() else m.group(0).strip()
                except Exception:
                    pass

            if missing_kws or (extract_regex and not extracted_val):
                observations.append(flag_text)
                if out_col:
                    output_values[out_col] = extracted_val or "Incomplete"
            else:
                if out_col:
                    output_values[out_col] = extracted_val or "Verified"

        elif rtype == "date_diff_check":
            s_col = (rule.get("start_date_column") or "").strip()
            e_col = (rule.get("end_date_column") or "").strip()
            max_days = int(rule.get("max_days", 1))
            excl_sun = bool(rule.get("exclude_sundays", True))

            d_start = parse_date_fn(get_raw_val_fn(row_idx, [s_col]), ws=ws, row_idx=row_idx) if s_col else None
            d_end = parse_date_fn(get_raw_val_fn(row_idx, [e_col]), ws=ws, row_idx=row_idx) if e_col else None

            if d_start and d_end:
                diff = (d_end - d_start).days
                if diff > max_days and excl_sun:
                    work_days = 0
                    curr = d_start + timedelta(days=1)
                    while curr <= d_end:
                        if curr.weekday() != 6:
                            work_days += 1
                        curr += timedelta(days=1)
                    eff_diff = work_days
                else:
                    eff_diff = diff

                if eff_diff > max_days:
                    observations.append(flag_text)
                    if out_col:
                        output_values[out_col] = f"{eff_diff} Days (Exceeded)"
                else:
                    if out_col:
                        output_values[out_col] = f"{eff_diff} Days (OK)"
            else:
                if out_col:
                    output_values[out_col] = "Date Missing"

    return observations, output_values
