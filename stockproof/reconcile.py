"""Create a scoped stock report with signed contributions and review reasons."""

import csv
import hashlib
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import asdict

from .catalog import ItemMatcher, PACK_UNITS, load_catalog, unit_name
from .documents import DocumentError, normalize_indic_digits, parse_date, parse_document
from .gstr2b import cross_check_gstr2b, parse_gstr2b


DIRECTIONS = {"opening": 1, "invoice": 1, "sale": -1, "return": -1}
MAX_QUANTITY = 1_000_000


def source_fields(document, line=None):
    return {"file": document.name, "document_id": document.reference, "issuer": document.issuer,
            "document_hash": document.digest, **(asdict(line) if line else {})}


def review(reason, source=None, **details):
    return {"reason": reason, "source": source, **details}


def whole(value, *, maximum, allow_zero=False):
    value = normalize_indic_digits(value).strip()
    if not re.fullmatch(r"(?:\d{1,7}|\d{1,3}(?:,\d{3}){1,2}|\d{1,2}(?:,\d{2}){1,2},\d{3})(?:\.0{1,3})?", value, re.ASCII):
        raise DocumentError("This record needs a whole quantity.")
    number = int(value.split(".")[0].replace(",", ""))
    if not int(not allow_zero) <= number <= maximum:
        raise DocumentError(f"Quantity is outside the accepted range up to {maximum}.")
    return number


def units(row, product, kind):
    quantity = whole(row.quantity, maximum=MAX_QUANTITY, allow_zero=kind == "opening")
    unit = unit_name(row.unit)
    factor_text = row.factor.strip()
    if unit in PACK_UNITS:
        if not factor_text:
            raise DocumentError("This row needs its own units-per-pack value before it can be counted.")
        factor = whole(factor_text, maximum=10_000)
    elif unit in {product.base_unit, "unit"}:
        factor = whole(factor_text, maximum=10_000) if factor_text else 1
        if factor != 1:
            raise DocumentError("An individual retail unit cannot carry a pack multiplier.")
    else:
        raise DocumentError(f"The unit does not match the catalog base unit ({product.base_unit}).")
    return quantity, unit, factor


def classify_documents(uploads, allow_cloud_llm=False):
    candidates = []
    reviews = []
    summaries = []
    hashes = defaultdict(set)
    for name, kind, data in uploads:
        digest = hashlib.sha256(data).hexdigest()
        hashes[digest].add(kind)
    accepted_hashes = set()
    for name, kind, data in uploads:
        digest = hashlib.sha256(data).hexdigest()
        summary = {"name": name, "kind": kind, "hash": digest, "status": "read", "rows": 0}
        summaries.append(summary)
        if len(hashes[digest]) > 1:
            summary["status"] = "held"
            reviews.append(review("Identical source bytes were assigned different document types.", {"file": name, "document_hash": digest}))
            continue
        if digest in accepted_hashes:
            summary["status"] = "duplicate"
            continue
        accepted_hashes.add(digest)
        try:
            document = parse_document(name, kind, data, allow_cloud_llm=allow_cloud_llm)
        except (DocumentError, ImportError, OSError, RuntimeError) as exc:
            summary["status"] = "held"
            reason = str(exc) if isinstance(exc, DocumentError) else "This source could not be extracted. Try a clear image, text PDF, or CSV."
            reviews.append(review(reason, {"file": name, "document_hash": digest}))
            continue
        summary.update({"document_id": document.reference, "issuer": document.issuer, "rows": len(document.rows),
                        "einvoice": document.einvoice})
        candidates.append((document, summary))

    identities = Counter((doc.kind, doc.issuer.strip().casefold(), doc.reference.strip().casefold()) for doc, _ in candidates)
    documents = []
    for doc, summary in candidates:
        if identities[(doc.kind, doc.issuer.strip().casefold(), doc.reference.strip().casefold())] > 1:
            summary["status"] = "held"
            reviews.append(review("Different files share this issuer, document type and ID. Select one trusted version.", source_fields(doc)))
            continue
        documents.append(doc)
        if doc.issues:
            summary["status"] = "partial"
            reviews.extend(review(reason, source_fields(doc, line)) for reason, line in doc.issues)
    return documents, summaries, reviews


def row_key(document, row):
    return f"{document.digest}:{row.source.page}:{row.source.line}"


def resolve_row(matcher, document, row, overrides, used_overrides):
    key = row_key(document, row)
    sku, method, candidates, score = matcher.resolve(row.item, row.sku)
    decision = overrides.get(key)
    suggestion = {"sku": sku, "similarity": score} if method == "AI catalog match" else None
    applied = decision if sku is None or suggestion else None
    if applied:
        sku, method, score = applied["sku"], "User-confirmed catalog match", None
        used_overrides.add(key)
    source = source_fields(document, row.source)
    if sku is None:
        return None, review(method, source, id=key, item=row.item, quantity=row.quantity, unit=row.unit,
                            candidates=candidates, resolution="confirm_sku")
    product = matcher.products[sku]
    try:
        quantity, unit, factor = units(row, product, document.kind)
    except DocumentError as exc:
        return None, review(str(exc), source, id=key, sku=sku, item=row.item, quantity=row.quantity, unit=row.unit,
                            review_note=applied["note"].strip() if applied else None, ai_suggestion=suggestion)
    return {"id": key, "sku": sku, "item": row.item, "kind": document.kind, "date": row.day.isoformat(),
            "quantity": quantity, "unit": unit, "factor": factor, "contribution": DIRECTIONS[document.kind] * quantity * factor,
            "match": method, "similarity": score, "review_note": applied["note"].strip() if applied else None,
            "ai_suggestion": suggestion,
            "source": source}, None


def rollup(product, evidence, reviews):
    opening = [entry for entry in evidence if entry["kind"] == "opening"]
    if len(opening) > 1:
        reviews.extend(review("More than one opening count exists for this SKU and date.", entry["source"],
                              sku=product.sku, id=entry["id"], item=entry["item"],
                              review_note=entry["review_note"], ai_suggestion=entry["ai_suggestion"])
                       for entry in opening)
        evidence = [entry for entry in evidence if entry["kind"] != "opening"]
    values = {kind: sum(entry["contribution"] for entry in evidence if entry["kind"] == kind) for kind in DIRECTIONS}
    values["opening"] = values["opening"] if len(opening) == 1 else None
    net = values["invoice"] + values["sale"] + values["return"]
    balance = None if values["opening"] is None else values["opening"] + net
    if not opening:
        reviews.append(review("Opening count is missing for this SKU. Only net movement is shown.", sku=product.sku))
    if balance is not None and balance < 0:
        reviews.append(review("The supported balance is negative. Check missing or duplicated movements.", sku=product.sku))
    return {"sku": product.sku, "name": product.name, "base_unit": product.base_unit,
            "opening": values["opening"], "purchases": values["invoice"], "sales": -values["sale"],
            "returns": -values["return"], "net": net, "balance": balance, "evidence": evidence}


def build_readiness_checklist(summaries, stock, reviews, complete, gstr2b=None):
    """Build an ordered, actionable surveyor-readiness checklist from reconciled outputs."""
    items = []
    held_docs = [doc["name"] for doc in summaries if doc["status"] == "held"]
    dup_conflict_files = sorted({
        r["source"]["file"] for r in reviews
        if r.get("source") and r["source"].get("file")
        and ("share this issuer" in r["reason"] or "different document types" in r["reason"])
    })
    unreadable_files = [name for name in held_docs if name not in dup_conflict_files]
    if unreadable_files:
        items.append({
            "code": "unreadable_source", "severity": "blocker", "count": len(unreadable_files),
            "title": f"Replace or fix {len(unreadable_files)} unreadable source file(s)",
            "detail": ", ".join(unreadable_files[:6]),
        })
    if dup_conflict_files:
        items.append({
            "code": "duplicate_conflict", "severity": "blocker", "count": len(dup_conflict_files),
            "title": f"Resolve {len(dup_conflict_files)} conflicting duplicate file(s)",
            "detail": ", ".join(dup_conflict_files[:6]),
        })
    missing_openings = [row["sku"] for row in stock if row["opening"] is None]
    if missing_openings:
        items.append({
            "code": "missing_opening", "severity": "blocker", "count": len(missing_openings),
            "title": f"Add a dated opening count for {len(missing_openings)} product(s)",
            "detail": ", ".join(missing_openings[:8]),
        })
    low_ocr = [r for r in reviews if "Low OCR confidence" in r["reason"]]
    if low_ocr:
        files = sorted({r["source"]["file"] for r in low_ocr if r.get("source") and r["source"].get("file")})
        items.append({
            "code": "low_ocr", "severity": "blocker", "count": len(low_ocr),
            "title": f"Upload clearer scan for {len(low_ocr)} low-confidence OCR line(s)",
            "detail": ", ".join(files[:6]) or "Low-confidence OCR line held",
        })
    unmatched = [r for r in reviews if r.get("resolution") == "confirm_sku"]
    if unmatched:
        labels = [r.get("item") or "unlabelled item" for r in unmatched]
        items.append({
            "code": "unmatched_sku", "severity": "blocker", "count": len(unmatched),
            "title": f"Resolve {len(unmatched)} unmatched item shorthand(s) in Needs review",
            "detail": ", ".join(dict.fromkeys(labels))[:160],
        })
    missing_factors = [r for r in reviews if "units-per-pack" in r["reason"]]
    if missing_factors:
        labels = [r.get("item") or r.get("sku") or "row" for r in missing_factors]
        items.append({
            "code": "missing_pack_factor", "severity": "blocker", "count": len(missing_factors),
            "title": f"Supply units-per-pack multiplier for {len(missing_factors)} carton/box row(s)",
            "detail": ", ".join(dict.fromkeys(labels))[:160],
        })
    negatives = [row["sku"] for row in stock if row["balance"] is not None and row["balance"] < 0]
    if negatives:
        items.append({
            "code": "negative_balance", "severity": "blocker", "count": len(negatives),
            "title": f"Reconcile negative balance on {len(negatives)} product(s)",
            "detail": ", ".join(negatives[:8]),
        })
    if not complete:
        items.append({
            "code": "coverage_unconfirmed", "severity": "blocker", "count": 1,
            "title": "Confirm full-period movement coverage when all records are uploaded",
            "detail": "Tick the movement coverage attestation checkbox and reconcile again.",
        })
    einvoice_failed = sorted({doc["name"] for doc in summaries
                              if (doc.get("einvoice") or {}).get("status") in {"mismatch", "signature_invalid"}})
    if einvoice_failed:
        items.append({
            "code": "einvoice_mismatch", "severity": "blocker", "count": len(einvoice_failed),
            "title": f"Resolve {len(einvoice_failed)} invoice(s) whose GST e-invoice QR disagrees with the page",
            "detail": ", ".join(einvoice_failed[:6]),
        })
    disagreements = [r for r in reviews if "Two OCR reads of this line" in r["reason"]]
    if disagreements:
        files = sorted({r["source"]["file"] for r in disagreements if r.get("source") and r["source"].get("file")})
        items.append({
            "code": "ocr_disagreement", "severity": "blocker", "count": len(disagreements),
            "title": f"Recheck {len(disagreements)} line(s) where two OCR reads disagree",
            "detail": ", ".join(files[:6]) or "OCR disagreement held",
        })
    if reviews and not items:
        items.append({
            "code": "other_review", "severity": "blocker", "count": len(reviews),
            "title": f"Review {len(reviews)} remaining evidence issue(s)",
            "detail": reviews[0]["reason"],
        })
    if gstr2b and gstr2b.get("missing_from_uploads_count", 0) > 0:
        missing = gstr2b["missing_from_uploads"]
        labels = [item["invoice_number"] for item in missing[:6]]
        items.append({
            "code": "gstr2b_missing_invoice", "severity": "warning", "count": len(missing),
            "title": f"Check {len(missing)} GSTR-2B invoice(s) not uploaded in this pack",
            "detail": ", ".join(labels) + " (confirm whether non-stock expense or missing purchase bill)",
        })
    if not any(item["severity"] == "blocker" for item in items):
        items.append({
            "code": "ready", "severity": "ready", "count": 0,
            "title": "Ready for sealing and surveyor review",
            "detail": f"All {len(stock)} product(s) have opening counts, resolved SKUs and confirmed movement coverage.",
        })
    return items


def validate_salvage(salvage, products, stock):
    """Validate optional per-SKU damaged/salvageable/undamaged quantity splits against supported balances."""
    if not salvage:
        return {}, {"recorded_skus": 0, "total_skus": len(stock),
                    "damaged_units": 0, "salvageable_units": 0, "undamaged_units": 0}
    if not isinstance(salvage, dict) or len(salvage) > 200:
        raise DocumentError("Provide salvage splits as a SKU mapping with up to 200 entries.")
    stock_by_sku = {row["sku"]: row for row in stock}
    cleaned = {}
    for sku, entry in salvage.items():
        if not isinstance(sku, str) or sku not in products:
            raise DocumentError("Each salvage split must reference a catalog SKU.")
        if sku not in stock_by_sku:
            raise DocumentError(f"Salvage split for {sku} requires counted stock in this period.")
        balance = stock_by_sku[sku]["balance"]
        if balance is None or balance < 0:
            raise DocumentError(f"Salvage split for {sku} requires a supported non-negative closing balance.")
        if not isinstance(entry, dict):
            raise DocumentError(f"Salvage split for {sku} must specify damaged, salvageable and undamaged counts.")
        counts = {}
        for field in ("damaged", "salvageable", "undamaged"):
            value = entry.get(field)
            if type(value) is not int or not 0 <= value <= MAX_QUANTITY:
                raise DocumentError(f"Salvage {field} quantity for {sku} must be a non-negative whole number.")
            counts[field] = value
        if counts["damaged"] + counts["salvageable"] + counts["undamaged"] != balance:
            raise DocumentError(f"Salvage split for {sku} must add up to the supported balance ({balance}).")
        note = entry.get("note", "")
        if note is None:
            note = ""
        if (not isinstance(note, str) or len(note.strip()) > 200
                or any(ord(ch) < 32 or unicodedata.category(ch) in {"Cc", "Cf"} for ch in note)):
            raise DocumentError(f"Salvage note for {sku} must be plain single-line text up to 200 characters.")
        cleaned[sku] = {**counts, "note": " ".join(note.split())}
    summary = {
        "recorded_skus": len(cleaned),
        "total_skus": len(stock),
        "damaged_units": sum(v["damaged"] for v in cleaned.values()),
        "salvageable_units": sum(v["salvageable"] for v in cleaned.values()),
        "undamaged_units": sum(v["undamaged"] for v in cleaned.values()),
    }
    return cleaned, summary


def reconcile(uploads, catalog, start, end, complete, overrides=None, salvage=None, gstr2b=None, allow_cloud_llm=False):
    start, end = parse_date(start), parse_date(end)
    if start > end or (end - start).days > 365:
        raise DocumentError("Choose a start and cutoff date within a one-year period.")
    try:
        products = load_catalog(catalog)
    except csv.Error as exc:
        raise DocumentError("Could not read the catalog CSV.") from exc
    gstr2b_register = None
    if gstr2b is not None:
        if not isinstance(gstr2b, (tuple, list)) or len(gstr2b) != 2:
            raise DocumentError("Provide the GSTR-2B register as a (name, bytes) pair.")
        gstr2b_register = parse_gstr2b(gstr2b[0], gstr2b[1])
    overrides = overrides or {}
    for key, decision in overrides.items():
        if (not isinstance(decision, dict) or not isinstance(decision.get("sku"), str) or decision["sku"] not in products
                or not isinstance(decision.get("note"), str) or not 4 <= len(decision["note"].strip()) <= 250):
            raise DocumentError("Each manual match needs a catalog SKU and a short reason.")

    matcher = ItemMatcher(products)
    documents, summaries, reviews = classify_documents(uploads, allow_cloud_llm=allow_cloud_llm)
    included = defaultdict(list)
    excluded = []
    used_overrides = set()
    for document in documents:
        for row in document.rows:
            if not start <= row.day <= end or (document.kind == "opening" and row.day != start):
                excluded.append({"item": row.item, "date": row.day.isoformat(), "kind": document.kind,
                                 "quantity": row.quantity, "unit": row.unit, "source": source_fields(document, row.source),
                                 "reason": "Opening counts must be dated the start date." if document.kind == "opening"
                                 else "Movement is outside the selected dates."})
                continue
            entry, issue = resolve_row(matcher, document, row, overrides, used_overrides)
            if issue:
                reviews.append(issue)
            else:
                included[entry["sku"]].append(entry)
    if set(overrides) != used_overrides:
        raise DocumentError("A manual match no longer applies to these sources. Clear it and review again.")

    stock = [rollup(products[sku], rows, reviews) for sku, rows in sorted(included.items())]
    cleaned_salvage, salvage_summary = validate_salvage(salvage, products, stock)
    for row in stock:
        row["salvage"] = cleaned_salvage.get(row["sku"])
    if not stock:
        reviews.append(review("No rows could be reconciled for the selected dates."))
    gstr2b_result = cross_check_gstr2b(gstr2b_register, documents, start, end) if gstr2b_register is not None else None
    status = "provisional" if reviews or not complete else "reconciled"
    checklist = build_readiness_checklist(summaries, stock, reviews, complete, gstr2b=gstr2b_result)
    return {"version": 1, "status": status, "start": start.isoformat(), "end": end.isoformat(), "coverage_attested": complete,
            "documents": summaries, "stock": stock, "review": reviews, "excluded": excluded, "checklist": checklist,
            "salvage_summary": salvage_summary, "gstr2b": gstr2b_result,
            "catalog": [{"sku": p.sku, "name": p.name, "base_unit": p.base_unit} for p in products.values()],
            "counted_rows": sum(len(row["evidence"]) for row in stock)}
