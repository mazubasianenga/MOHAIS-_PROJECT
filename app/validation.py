"""Decides what needs a human to check. Rule: we FLAG doubtful items, we never correct them."""


def find_review_items(words, threshold):
    items = [{"text": w["text"], "confidence": w["confidence"],
              "reason": f"OCR confidence below {int(threshold * 100)}%"}
             for w in words if w["confidence"] < threshold]
    if not words:
        items.append({"text": "(no text found)", "confidence": None,
                      "reason": "OCR found no readable text in this document"})
    return items
