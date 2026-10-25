"""The ONLY file that talks to Tesseract. If we change OCR engine later, only this file changes."""
import shutil
from pathlib import Path
import pytesseract
from flask import current_app
from PIL import Image
from pytesseract import Output


class OcrError(Exception):
    """Something went wrong while reading the document."""


def extract(path):
    """Read an image and return {'text': ..., 'words': [{'text','confidence'}...], 'mean_confidence': ...}.
    Confidence is a number between 0 and 1 (1 = Tesseract is fully sure)."""
    configured = current_app.config["TESSERACT_CMD"]
    pytesseract.pytesseract.tesseract_cmd = configured if Path(configured).exists() else (shutil.which("tesseract") or configured)
    try:
        with Image.open(path) as img:
            gray = img.convert("L")              # black-and-white is easier for OCR
            data = pytesseract.image_to_data(gray, output_type=Output.DICT)
    except (OSError, pytesseract.TesseractError, pytesseract.TesseractNotFoundError, Image.DecompressionBombError) as exc:
        raise OcrError(f"OCR failed: {type(exc).__name__}") from exc

    words, lines = [], {}
    for i, raw in enumerate(data["text"]):
        text = raw.strip()
        conf = float(data["conf"][i])
        if not text or conf < 0:                 # Tesseract uses -1 for "not a word"
            continue
        words.append({"text": text, "confidence": conf / 100})
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(text)   # group words into lines

    full_text = "\n".join(" ".join(ws) for ws in lines.values())
    mean = sum(w["confidence"] for w in words) / len(words) if words else None
    return {"text": full_text, "words": words, "mean_confidence": mean}
