import hashlib
import io
import uuid
import tempfile

from pathlib import Path

from flask import (
    Blueprint,
    abort,
    current_app,
    g,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    url_for,
)

from PIL import Image

from . import ocr
from .audit import record
from .auth import permission_required
from .fields import extract_fields
from .model import get_db
from .validation import find_review_items


bp = Blueprint("documents", __name__)


# Accepted file signatures.
SIGNATURES = [
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"II*\x00", "image/tiff", ".tif"),
    (b"MM\x00*", "image/tiff", ".tif"),
]

SOURCES = {
    "fictional": "Fictional test document",
    "pilot": "Approved pilot dataset",
}

OCR_ENGINES = {
    "paddleocr",
    "tesseract",
}


def allowed_sources():
    """Return the data sources currently approved for uploading."""

    allowed = {"fictional"}

    if current_app.config["PILOT_DATA_APPROVED"]:
        allowed.add("pilot")

    return allowed


def _is_real_pdf(data):
    """Check that a PDF can actually be opened."""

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

    if data.startswith(b"%PDF-"):
        return (
            ("application/pdf", ".pdf")
            if _is_real_pdf(data)
            else None
        )

    for signature, mime, ext in SIGNATURES:

        if data.startswith(signature):

            try:
                Image.open(io.BytesIO(data)).verify()

            except Exception:
                return None

            return mime, ext

    return None

def _page(error=None, status=200, view="dashboard"):

    db = get_db()

    # Get accurate statistics for the entire database.
    stats = db.execute(
        """
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN status = 'confirmed' THEN 1 ELSE 0 END) AS processed,
            SUM(CASE WHEN status = 'awaiting_confirmation' THEN 1 ELSE 0 END) AS needs_review,
            SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed
        FROM documents
        """
    ).fetchone()

    # Select the records appropriate for the requested page.
    if view == "dashboard":

        rows = db.execute(
            """
            SELECT id, source, original_name, status, created_at
            FROM documents
            ORDER BY id DESC
            LIMIT 5
            """
        ).fetchall()

    elif view == "needs_verification":

        rows = db.execute(
            """
            SELECT id, source, original_name, status, created_at
            FROM documents
            WHERE status = 'awaiting_confirmation'
            ORDER BY id DESC
            """
        ).fetchall()

    else:

        rows = db.execute(
            """
            SELECT id, source, original_name, status, created_at
            FROM documents
            ORDER BY id DESC
            """
        ).fetchall()

    return render_template(
        "documents.html",
        documents=rows,
        sources=SOURCES,
        allowed=allowed_sources(),
        error=error,
        stats=stats,
        view=view,
    ), status


@bp.get("/documents")
@permission_required("view_documents")
def list_documents():

    return _page()


@bp.get("/documents/all")
@permission_required("view_documents")
def all_documents():

    return _page(view="all")


@bp.get("/documents/needs-verification")
@permission_required("view_documents")
def needs_verification():

    return _page(view="needs_verification")


@bp.post("/documents/upload")
@permission_required("upload")
def upload():

    source = request.form.get("source", "")

    if source not in allowed_sources():

        record(
            "upload_rejected",
            detail=f"source not approved: {source[:30]}",
        )

        return _page(
            "That data source is not approved yet.",
            403,
        )

    # Read and validate the selected OCR engine.
    engine = request.form.get(
        "ocr_engine",
        "paddleocr",
    ).strip().lower()

    if engine not in OCR_ENGINES:

        return _page(
            "Please select a valid OCR engine.",
            400,
        )

    file = request.files.get("scan")

    if file is None or file.filename == "":

        return _page(
            "Please choose a file.",
            400,
        )

    data = file.read()

    kind = _identify(data)

    if kind is None:

        record(
            "upload_rejected",
            detail="not a valid PNG, JPEG, TIFF or PDF file",
        )

        return _page(
            "Only PNG, JPEG, TIFF or PDF files are accepted for now.",
            415,
        )

    mime, ext = kind

    stored_name = uuid.uuid4().hex + ext

    upload_path = (
        Path(current_app.config["UPLOAD_DIR"])
        / stored_name
    )

    with open(upload_path, "xb") as out:
        out.write(data)

    digest = hashlib.sha256(data).hexdigest()

    db = get_db()

    doc_id = db.execute(
        """
        INSERT INTO documents (
            source,
            original_name,
            stored_name,
            content_type,
            size_bytes,
            sha256,
            uploaded_by,
            ocr_engine
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            source,
            Path(file.filename).name[:200],
            stored_name,
            mime,
            len(data),
            digest,
            g.user["id"],
            engine,
        ),
    ).lastrowid

    db.commit()

    record(
        "upload",
        target=f"document:{doc_id}",
        detail=f"sha256={digest}, engine={engine}",
    )

    # Select the correct OCR processing function.
    if engine == "paddleocr":

        _process_paddle(doc_id, upload_path)

    else:

        _process(doc_id, upload_path)

    return redirect(
        url_for(
            "documents.show",
            doc_id=doc_id,
        ),
        303,
    )


def _process(doc_id, path):
    """
    Existing Tesseract processing.

    This function is intentionally preserved.
    """

    db = get_db()

    try:

        result = ocr.extract(path)

    except ocr.OcrError as exc:

        db.execute(
            """
            UPDATE documents
            SET status = 'failed', error = ?
            WHERE id = ?
            """,
            (str(exc)[:300], doc_id),
        )

        db.commit()

        record(
            "ocr_failed",
            target=f"document:{doc_id}",
            detail=str(exc)[:300],
            system=True,
        )

        return

    items = find_review_items(
        result["words"],
        current_app.config["CONFIDENCE_THRESHOLD"],
    )

    fields = extract_fields(
        result["text"],
        result["words"],
        current_app.config,
    )

    needs_check = (
        bool(items)
        or any(field["needs_review"] for field in fields)
    )

    _save_results(
        doc_id,
        result,
        fields,
        items,
        needs_check,
    )


def _process_paddle(doc_id, path):
    """
    PaddleOCR processing.

    Uses local template alignment and individual field crops.
    Temporary processing images are deleted afterwards.
    """

    db = get_db()

    try:

        # Import only when PaddleOCR is selected.
        from . import paddle_ocr

        with tempfile.TemporaryDirectory(
            prefix="recordlink-paddle-"
        ) as temporary_directory:

            result = paddle_ocr.extract_document(
                path,
                temporary_directory,
                current_app.config,
            )

            items = find_review_items(
                result["words"],
                current_app.config["CONFIDENCE_THRESHOLD"],
            )

            fields = result["fields"]

            needs_check = (
                bool(items)
                or any(
                    field["needs_review"]
                    for field in fields
                )
            )

            _save_results(
                doc_id,
                result,
                fields,
                items,
                needs_check,
            )

            record(
                "paddle_alignment",
                target=f"document:{doc_id}",
                detail=(
                    f"category={result['category']}, "
                    f"inliers={result['alignment']['inliers']}"
                ),
                system=True,
            )

    except Exception as exc:

        db.execute(
            """
            UPDATE documents
            SET status = 'failed', error = ?
            WHERE id = ?
            """,
            (str(exc)[:300], doc_id),
        )

        db.commit()

        record(
            "ocr_failed",
            target=f"document:{doc_id}",
            detail=f"PaddleOCR: {str(exc)[:250]}",
            system=True,
        )


def _save_results(
    doc_id,
    result,
    fields,
    items,
    needs_check,
):
    """Save OCR text, extracted fields and review information."""

    db = get_db()

    db.execute(
        """
        INSERT INTO ocr_results (document_id, text)
        VALUES (?, ?)
        """,
        (doc_id, result["text"]),
    )

    db.executemany(
        """
        INSERT INTO flagged_items (
            document_id,
            text,
            confidence,
            reason
        )
        VALUES (?, ?, ?, ?)
        """,
        [
            (
                doc_id,
                item["text"],
                item["confidence"],
                item["reason"],
            )
            for item in items
        ],
    )

    db.executemany(
        """
        INSERT INTO document_fields (
            document_id,
            field_name,
            value,
            original_value,
            confidence,
            needs_review,
            review_reason
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                doc_id,
                field["field_name"],
                field["value"],
                field["value"],
                field["confidence"],
                field["needs_review"],
                field["review_reason"],
            )
            for field in fields
        ],
    )

    index_content = "\n".join(
        [result["text"]]
        + [
            field["value"]
            for field in fields
            if field.get("value")
        ]
    )

    db.execute(
        """
        INSERT INTO search_index (document_id, content)
        VALUES (?, ?)
        """,
        (doc_id, index_content),
    )

    db.execute(
        """
        UPDATE documents
        SET status = ?, mean_confidence = ?
        WHERE id = ?
        """,
        (
            "awaiting_confirmation",
            result["mean_confidence"],
            doc_id,
        ),
    )

    db.commit()

    record(
        "ocr_complete",
        target=f"document:{doc_id}",
        detail=(
            f"words={len(result['words'])}, "
            f"flagged={len(items)}"
        ),
        system=True,
    )

    record(
        "fields_extracted",
        target=f"document:{doc_id}",
        detail=(
            f"fields={len(fields)}, "
            f"need_review={sum(field['needs_review'] for field in fields)}"
        ),
        system=True,
    )


def _get_document(doc_id):

    doc = get_db().execute(
        "SELECT * FROM documents WHERE id = ?",
        (doc_id,),
    ).fetchone()

    if doc is None:
        abort(404)

    return doc


@bp.get("/documents/<int:doc_id>")
@permission_required("view_documents")
def show(doc_id):

    doc = _get_document(doc_id)

    db = get_db()

    text = db.execute(
        """
        SELECT text FROM ocr_results
        WHERE document_id = ?
        """,
        (doc_id,),
    ).fetchone()

    flagged = db.execute(
        """
        SELECT text, confidence, reason
        FROM flagged_items
        WHERE document_id = ?
        """,
        (doc_id,),
    ).fetchall()

    fields = db.execute(
        """
        SELECT
            id,
            field_name,
            value,
            original_value,
            confidence,
            needs_review,
            review_reason
        FROM document_fields
        WHERE document_id = ?
        ORDER BY id
        """,
        (doc_id,),
    ).fetchall()

    record(
        "view_document",
        target=f"document:{doc_id}",
    )

    return render_template(
        "document.html",
        doc=doc,
        text=text["text"] if text else None,
        flagged=flagged,
        fields=fields,
    )


@bp.post("/documents/<int:doc_id>/edit")
@permission_required("confirm_documents")
def edit_confirmed(doc_id):
    """Reopen a confirmed record for controlled correction."""

    db = get_db()

    try:
        db.execute("BEGIN IMMEDIATE")

        doc = db.execute(
            "SELECT status FROM documents WHERE id = ?",
            (doc_id,),
        ).fetchone()

        if doc is None:
            abort(404)

        if doc["status"] != "confirmed":
            abort(409, "Only confirmed records can be reopened for correction.")

        db.execute(
            """
            UPDATE documents
            SET status = 'awaiting_confirmation',
                confirmed_by = NULL,
                confirmed_at = NULL
            WHERE id = ?
            """,
            (doc_id,),
        )

        record(
            "document_reopened_for_correction",
            target=f"document:{doc_id}",
            detail="Previous confirmation retained in audit history.",
            commit=False,
        )

        db.commit()

    except Exception:
        db.rollback()
        raise

    return redirect(
        url_for("documents.show", doc_id=doc_id),
        303,
    )


@bp.post("/documents/<int:doc_id>/confirm")
@permission_required("confirm_documents")
def confirm(doc_id):
    """Save any corrections and confirm the complete record atomically."""

    db = get_db()

    try:
        db.execute("BEGIN IMMEDIATE")

        doc = db.execute(
            "SELECT * FROM documents WHERE id = ?",
            (doc_id,),
        ).fetchone()

        if doc is None:
            abort(404)

        if doc["status"] != "awaiting_confirmation":
            abort(409, "This document is not awaiting confirmation.")

        fields = db.execute(
            """
            SELECT id, field_name, value
            FROM document_fields
            WHERE document_id = ?
            ORDER BY id
            """,
            (doc_id,),
        ).fetchall()

        if not fields:
            abort(409, "This document has no extracted fields to confirm.")

        submitted_ids = {
            key[len("field_"):]
            for key in request.form
            if key.startswith("field_")
        }

        expected_ids = {str(field["id"]) for field in fields}

        if submitted_ids != expected_ids:
            abort(400, "The submitted fields do not match this document.")

        changes = []

        for field in fields:
            field_id = field["id"]
            new_value = request.form.get(
                f"field_{field_id}", ""
            ).strip()

            if len(new_value) > 500:
                abort(400, "A field value is too long.")

            old_value = field["value"]

            if new_value != old_value:
                changes.append(
                    (field, old_value, new_value)
                )

        # Use a system-generated note; officers do not need
        # to provide a correction reason.
        correction_note = "Corrected during record confirmation"

        for field, old_value, new_value in changes:
            db.execute(
                """
                UPDATE document_fields
                SET value = ?
                WHERE id = ? AND document_id = ?
                """,
                (new_value, field["id"], doc_id),
            )

            db.execute(
                """
                INSERT INTO field_corrections (
                    document_id,
                    field_id,
                    field_name,
                    old_value,
                    new_value,
                    reason,
                    changed_by
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_id,
                    field["id"],
                    field["field_name"],
                    old_value,
                    new_value,
                    correction_note,
                    g.user["id"],
                ),
            )

        # Keep the original OCR text, but add the corrected field values
        # to the searchable content.
        ocr_result = db.execute(
            """
            SELECT text FROM ocr_results
            WHERE document_id = ?
            """,
            (doc_id,),
        ).fetchone()

        corrected_fields = db.execute(
            """
            SELECT value FROM document_fields
            WHERE document_id = ?
            """,
            (doc_id,),
        ).fetchall()

        index_content = "\n".join(
            ([ocr_result["text"]] if ocr_result else [])
            + [
                field["value"]
                for field in corrected_fields
                if field["value"]
            ]
        )

        db.execute(
            "DELETE FROM search_index WHERE document_id = ?",
            (doc_id,),
        )

        db.execute(
            """
            INSERT INTO search_index (document_id, content)
            VALUES (?, ?)
            """,
            (doc_id, index_content),
        )

        db.execute(
            """
            UPDATE documents
            SET status = 'confirmed',
                confirmed_by = ?,
                confirmed_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (g.user["id"], doc_id),
        )

        changed_names = ", ".join(
            field["field_name"]
            for field, _, _ in changes
        )

        record(
            "document_confirmed",
            target=f"document:{doc_id}",
            detail=(
                f"corrections={len(changes)}; "
                f"fields={len(fields)}; "
                f"changed={changed_names or 'none'}"
            ),
            commit=False,
        )

        db.commit()

    except Exception:
        db.rollback()
        raise

    return redirect(
        url_for("documents.show", doc_id=doc_id),
        303,
    )


@bp.get("/documents/<int:doc_id>/preview")
@permission_required("view_original")
def preview(doc_id):
    """Generate a local image preview without changing the original file."""

    doc = _get_document(doc_id)

    original_path = Path(current_app.config["UPLOAD_DIR"]) / doc["stored_name"]
    output = io.BytesIO()

    try:
        if doc["content_type"] == "image/tiff":
            with Image.open(original_path) as image:
                image.seek(0)
                image.convert("RGB").save(
                    output, format="JPEG", quality=90
                )

        elif doc["content_type"] == "application/pdf":
            import pypdfium2

            pdf = pypdfium2.PdfDocument(str(original_path))

            try:
                if len(pdf) == 0:
                    abort(415, "The PDF contains no pages.")

                page = pdf[0]

                try:
                    bitmap = page.render(scale=1.5)

                    try:
                        bitmap.to_pil().convert("RGB").save(
                            output, format="JPEG", quality=90
                        )
                    finally:
                        bitmap.close()
                finally:
                    page.close()
            finally:
                pdf.close()

        else:
            abort(404)

        output.seek(0)

    except Exception:
        current_app.logger.exception(
            "Could not generate document preview."
        )
        abort(415, "This document could not be previewed.")

    return send_file(
        output,
        mimetype="image/jpeg",
        download_name=f"document-{doc_id}-preview.jpg",
        max_age=0,
    )


@bp.get("/documents/<int:doc_id>/original")
@permission_required("view_original")
def original(doc_id):

    doc = _get_document(doc_id)

    record(
        "view_original",
        target=f"document:{doc_id}",
    )

    return send_from_directory(
        current_app.config["UPLOAD_DIR"],
        doc["stored_name"],
        mimetype=doc["content_type"],
        max_age=0,
    )