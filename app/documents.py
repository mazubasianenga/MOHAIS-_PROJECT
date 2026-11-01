import hashlib
import io
import uuid
from pathlib import Path
from flask import Blueprint, abort, current_app, g, redirect, render_template, request, send_from_directory, url_for
from PIL import Image
from . import ocr
from .audit import record
from .auth import permission_required
from .fields import extract_fields
from .model import get_db
from .validation import find_review_items

bp = Blueprint("documents", __name__)

# The first bytes of a real PNG / JPEG / TIFF file. We check these instead of trusting the file name.
SIGNATURES = [(b"\x89PNG\r\n\x1a\n", "image/png", ".png"), (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
              (b"II*\x00", "image/tiff", ".tif"), (b"MM\x00*", "image/tiff", ".tif")]
SOURCES = {"fictional": "Fictional test document", "pilot": "Approved pilot dataset"}


def allowed_sources():
    """Pilot data is blocked until PILOT_DATA_APPROVED is switched on in config.py."""
    allowed = {"fictional"}
    if current_app.config["PILOT_DATA_APPROVED"]:
        allowed.add("pilot")
    return allowed


def _is_real_pdf(data):
    """A PDF must be openable and have at least one page. Needs the pypdfium2 library."""
    try:
        import pypdfium2
        pdf = pypdfium2.PdfDocument(data)
        try:
            return len(pdf) > 0
        finally:
            pdf.close()
    except Exception:
        return False


def _identify(data):
    if data.startswith(b"%PDF-"):                             # PDF files start with these five characters
        return ("application/pdf", ".pdf") if _is_real_pdf(data) else None
    for signature, mime, ext in SIGNATURES:
        if data.startswith(signature):
            try:
                Image.open(io.BytesIO(data)).verify()   # confirms it is a real, undamaged image
            except Exception:
                return None
            return mime, ext
    return None


def _page(error=None, status=200):
    rows = get_db().execute(
        "SELECT id, source, original_name, status, created_at FROM documents ORDER BY id DESC LIMIT 100").fetchall()
    return render_template("documents.html", documents=rows, sources=SOURCES, allowed=allowed_sources(), error=error), status


@bp.get("/documents")
@permission_required("view_documents")
def list_documents():
    return _page()


@bp.post("/documents/upload")
@permission_required("upload")
def upload():
    source = request.form.get("source", "")
    if source not in allowed_sources():
        record("upload_rejected", detail=f"source not approved: {source[:30]}")
        return _page("That data source is not approved yet.", 403)
    file = request.files.get("scan")
    if file is None or file.filename == "":
        return _page("Please choose a file.", 400)
    data = file.read()
    kind = _identify(data)
    if kind is None:
        record("upload_rejected", detail="not a valid PNG, JPEG, TIFF or PDF file")
        return _page("Only PNG, JPEG, TIFF or PDF files are accepted for now.", 415)
    mime, ext = kind

    stored_name = uuid.uuid4().hex + ext                    # random name: the user cannot choose where it goes
    with open(Path(current_app.config["UPLOAD_DIR"]) / stored_name, "xb") as out:
        out.write(data)
    digest = hashlib.sha256(data).hexdigest()

    db = get_db()
    doc_id = db.execute(
        "INSERT INTO documents (source, original_name, stored_name, content_type, size_bytes, sha256, uploaded_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (source, Path(file.filename).name[:200], stored_name, mime, len(data), digest, g.user["id"])).lastrowid
    record("upload", target=f"document:{doc_id}", detail=f"sha256={digest}")
    _process(doc_id, Path(current_app.config["UPLOAD_DIR"]) / stored_name)
    return redirect(url_for("documents.show", doc_id=doc_id), 303)


def _process(doc_id, path):
    """Run OCR, flag doubtful words, pick out the fields, and save everything."""
    db = get_db()
    try:
        result = ocr.extract(path)
    except ocr.OcrError as exc:
        db.execute("UPDATE documents SET status = 'failed', error = ? WHERE id = ?", (str(exc)[:300], doc_id))
        db.commit()
        record("ocr_failed", target=f"document:{doc_id}", detail=str(exc)[:300], system=True)
        return
    items = find_review_items(result["words"], current_app.config["CONFIDENCE_THRESHOLD"])
    fields = extract_fields(result["text"], result["words"], current_app.config)
    needs_check = bool(items) or any(f["needs_review"] for f in fields)

    db.execute("INSERT INTO ocr_results (document_id, text) VALUES (?, ?)", (doc_id, result["text"]))
    db.executemany("INSERT INTO flagged_items (document_id, text, confidence, reason) VALUES (?, ?, ?, ?)",
                   [(doc_id, i["text"], i["confidence"], i["reason"]) for i in items])
    db.executemany("INSERT INTO document_fields (document_id, field_name, value, confidence, needs_review, review_reason)"
                   " VALUES (?, ?, ?, ?, ?, ?)",
                   [(doc_id, f["field_name"], f["value"], f["confidence"], f["needs_review"], f["review_reason"])
                    for f in fields])
    db.execute("INSERT INTO search_index (document_id, content) VALUES (?, ?)", (doc_id, result["text"]))
    db.execute("UPDATE documents SET status = ?, mean_confidence = ? WHERE id = ?",
               ("needs_review" if needs_check else "processed", result["mean_confidence"], doc_id))
    db.commit()
    record("ocr_complete", target=f"document:{doc_id}", detail=f"words={len(result['words'])}, flagged={len(items)}", system=True)
    record("fields_extracted", target=f"document:{doc_id}",
           detail=f"fields={len(fields)}, need_review={sum(f['needs_review'] for f in fields)}", system=True)


def _get_document(doc_id):
    doc = get_db().execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if doc is None:
        abort(404)
    return doc


@bp.get("/documents/<int:doc_id>")
@permission_required("view_documents")
def show(doc_id):
    doc = _get_document(doc_id)
    db = get_db()
    text = db.execute("SELECT text FROM ocr_results WHERE document_id = ?", (doc_id,)).fetchone()
    flagged = db.execute("SELECT text, confidence, reason FROM flagged_items WHERE document_id = ?", (doc_id,)).fetchall()
    fields = db.execute("SELECT field_name, value, confidence, needs_review, review_reason FROM document_fields"
                        " WHERE document_id = ? ORDER BY id", (doc_id,)).fetchall()
    record("view_document", target=f"document:{doc_id}")
    return render_template("document.html", doc=doc, text=text["text"] if text else None, flagged=flagged, fields=fields)


@bp.get("/documents/<int:doc_id>/original")
@permission_required("view_original")
def original(doc_id):
    doc = _get_document(doc_id)
    record("view_original", target=f"document:{doc_id}")
    return send_from_directory(current_app.config["UPLOAD_DIR"], doc["stored_name"],
                               mimetype=doc["content_type"], max_age=0)