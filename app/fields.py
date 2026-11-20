"""Picks name, NRC number, date and place out of the OCR text, and decides which ones a person must check.
Rule: we NEVER correct anything. A value is saved exactly as OCR read it."""
import re
from .validation import check_field_format


def _label_pattern(labels):
    """Build a pattern that finds a line like 'Name: Jane Banda' and captures the part after the label."""
    longest_first = sorted(labels, key=len, reverse=True)           # try 'nrc number' before 'nrc'
    options = "|".join(r"\s+".join(re.escape(word) for word in label.split()) for label in longest_first)
    return re.compile(rf"^\s*(?:{options})\b\.?\s*[:\-]?\s*([^\s:\-.].*?)\s*$", re.IGNORECASE)


def extract_fields(text, words, config):
    """Return one dictionary per field in config['FIELD_NAMES'].
    text  = the OCR text.  words = the OCR words with confidence.  config = the app settings."""
    threshold = config["CONFIDENCE_THRESHOLD"]
    patterns = {name: _label_pattern(labels) for name, labels in config["FIELD_LABELS"].items()}

    # 1. Find each field by its label at the start of a line.
    found = {}
    for line in text.splitlines():
        for name, pattern in patterns.items():
            if name not in found:
                match = pattern.match(line)
                if match:
                    found[name] = match.group(1)
                    break                                           # one field per line

    # 2. If no label was found for the NRC number, look for its shape anywhere in the text.
    if "nrc_number" not in found:
        match = re.search(config["NRC_PATTERN"], text)
        if match:
            found["nrc_number"] = match.group(0)

    # 3. Remember how sure OCR was about each word (the lowest score wins if a word repeats).
    confidence = {}
    for word in words:
        confidence[word["text"]] = min(word["confidence"], confidence.get(word["text"], 1.0))

    # 4. Build one row per field and decide whether a person must check it.
    rows = []
    for name in config["FIELD_NAMES"]:
        value = found.get(name)
        if value is None:
            rows.append({"field_name": name, "value": "", "confidence": None,
                         "needs_review": 1, "review_reason": "field not found in the text"})
            continue
        reasons = []
        problem = check_field_format(name, value, config["NRC_PATTERN"], config["DATE_YEAR_RANGE"])
        if problem:
            reasons.append(problem)
        tokens = value.split()
        unsure = [t for t in tokens if confidence.get(t, 1.0) < threshold]
        if unsure:
            reasons.append("OCR was unsure about: " + ", ".join(unsure))
        scores = [confidence[t] for t in tokens if t in confidence]
        rows.append({"field_name": name, "value": value,
                     "confidence": min(scores) if scores else None,
                     "needs_review": 1 if reasons else 0,
                     "review_reason": "; ".join(reasons) or None})
    return rows