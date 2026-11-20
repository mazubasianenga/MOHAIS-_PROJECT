"""The ONLY file that talks to Tesseract. If we change OCR engine later, only this file changes.
It reads images (PNG, JPEG, TIFF) and PDFs. A PDF is first drawn page by page as pictures."""
import shutil
from pathlib import Path
import pytesseract
from flask import current_app
from PIL import Image
from pytesseract import Output

try:
    import pypdfium2                      # reads PDFs; installed with:  pip install pypdfium2
except ImportError:
    pypdfium2 = None                      # without it, PDFs are refused but everything else still works

MAX_PAGE_PIXELS = 40_000_000              # refuse a PDF page that would need too much memory when drawn


class OcrError(Exception):
    """Something went wrong while reading the document."""


def _find_tesseract():
    configured = current_app.config["TESSERACT_CMD"]
    pytesseract.pytesseract.tesseract_cmd = configured if Path(configured).exists() else (shutil.which("tesseract") or configured)


def _read_image(img):
    """OCR one picture. Returns (words, lines): words have text and confidence, lines are plain text."""
    gray = img.convert("L")                  # black-and-white is easier for OCR
    data = pytesseract.image_to_data(gray, output_type=Output.DICT)
    words, lines = [], {}
    for i, raw in enumerate(data["text"]):
        text = raw.strip()
        conf = float(data["conf"][i])
        if not text or conf < 0:             # Tesseract uses -1 for "not a word"
            continue
        words.append({"text": text, "confidence": conf / 100})
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(text)
    return words, [" ".join(ws) for ws in lines.values()]


def _read_pdf(path):
    """OCR every page of a PDF, one page at a time so memory stays small."""
    if pypdfium2 is None:
        raise OcrError("PDF support is not installed (run: pip install pypdfium2)")
    max_pages = current_app.config["MAX_PDF_PAGES"]
    scale = current_app.config["PDF_RENDER_SCALE"]
    words, page_texts = [], []
    pdf = pypdfium2.PdfDocument(str(path))
    try:
        if len(pdf) > max_pages:
            raise OcrError(f"PDF has {len(pdf)} pages; the limit is {max_pages}")
        for index in range(len(pdf)):
            page = pdf[index]
            try:
                width, height = page.get_size()
                if width * scale * height * scale > MAX_PAGE_PIXELS:
                    raise OcrError("PDF page is too large to read safely")
                page_words, page_lines = _read_image(page.render(scale=scale).to_pil())
            finally:
                page.close()
            words += page_words
            page_texts.append("\n".join(page_lines))
    finally:
        pdf.close()
    return words, "\n\n".join(page_texts)


def extract(path):
    """Read a document and return {'text': ..., 'words': [{'text','confidence'}...], 'mean_confidence': ...}.
    Confidence is a number between 0 and 1 (1 = Tesseract is fully sure)."""
    _find_tesseract()
    path = Path(path)
    try:
        if path.suffix.lower() == ".pdf":
            words, full_text = _read_pdf(path)
        else:
            with Image.open(path) as img:
                words, lines = _read_image(img)
            full_text = "\n".join(lines)
    except OcrError:
        raise
    except Exception as exc:                 # a damaged file can fail in many ways; we record it and carry on
        raise OcrError(f"OCR failed: {type(exc).__name__}") from exc

    mean = sum(w["confidence"] for w in words) / len(words) if words else None
    return {"text": full_text, "words": words, "mean_confidence": mean}