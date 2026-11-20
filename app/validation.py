"""Decides what needs a human to check. Rule: we FLAG doubtful items, we never correct them."""
import re
from datetime import datetime

# The date shapes we accept, for example 12/03/1980 or 12 March 1980.
DATE_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d, %Y")


def find_review_items(words, threshold):
    """Flag every word that OCR was not sure about (this is the Clinic 1 rule, unchanged)."""
    items = [{"text": w["text"], "confidence": w["confidence"],
              "reason": f"OCR confidence below {int(threshold * 100)}%"}
             for w in words if w["confidence"] < threshold]
    if not words:
        items.append({"text": "(no text found)", "confidence": None,
                      "reason": "OCR found no readable text in this document"})
    return items


def _year_of(value):
    """Return the year inside a date written in one of our accepted shapes, or None."""
    if re.fullmatch(r"\d{4}", value):                      # a bare year such as 1980 is accepted
        return int(value)
    for shape in DATE_FORMATS:
        try:
            return datetime.strptime(value, shape).year
        except ValueError:
            continue
    return None


def check_field_format(field_name, value, nrc_pattern, year_range):
    """Return a reason (text) if the value has the wrong SHAPE, or None if the shape looks fine.
    This catches errors that OCR was confident about, such as a lost slash in an NRC number."""
    value = value.strip()
    if not value:
        return "format_mismatch: the value is empty"

    if field_name == "nrc_number":
        if not re.fullmatch(nrc_pattern, value):
            return "format_mismatch: this does not have the shape of an NRC number"

    elif field_name in ("date", "registration_date"):
        year = _year_of(value)
        if year is None:
            return "format_mismatch: this does not look like a date (for example 12/03/1980)"
        if not year_range[0] <= year <= year_range[1]:
            return f"format_mismatch: the year {year} is outside {year_range[0]} to {year_range[1]}"

    elif field_name in ("full_name", "place", "place_of_registration"):
        if not all(ch.isalpha() or ch in " '-." for ch in value):
            return "format_mismatch: contains characters that are not letters"
        if any(re.search(r"[a-z][A-Z]", word) for word in value.split()):
            return "format_mismatch: a capital letter in the middle of a word"
        if field_name == "full_name" and len(value.split()) < 2:
            return "format_mismatch: a full name usually has at least two words"

    return None