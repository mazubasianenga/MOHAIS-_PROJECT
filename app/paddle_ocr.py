
"""Local PaddleOCR processing for aligned NRC documents."""

import re
from pathlib import Path
from statistics import mean, median

from paddleocr import PaddleOCR

from . import template_manager
from .validation import check_field_format


# Load the OCR model only once.
_ocr_engine = None


def get_ocr_engine():
    global _ocr_engine

    if _ocr_engine is None:
        _ocr_engine = PaddleOCR(
            text_detection_model_name="PP-OCRv6_small_det",
            text_recognition_model_name="PP-OCRv6_small_rec",
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
        )

    return _ocr_engine


PRINTED_LABELS = {
    "day", "month", "mnth", "m0nth", "year",
    "sex", "male", "female", "name", "surname",
    "date", "birth", "place",
}


# Fields extracted from both NRC categories.
FIELD_NAMES = {
    "registration_number": "nrc_number",
    "applicant_name": "full_name",
    "date_of_birth": "date",
    "place_of_birth": "place",
    "residential_address": "residential_address",
}


def _get_result_data(result):
    """Extract recognition data from a PaddleOCR result."""

    data = getattr(result, "json", {})

    if callable(data):
        data = data()

    if not isinstance(data, dict):
        return {}

    return data.get("res", data)


def _read_predictions(image_path):
    """Run PaddleOCR and return text, confidence and position."""

    engine = get_ocr_engine()
    results = engine.predict(str(image_path))

    detections = []

    for result in results:
        data = _get_result_data(result)

        texts = data.get("rec_texts", [])
        scores = data.get("rec_scores", [])
        boxes = data.get("rec_boxes", [])

        for index, text in enumerate(texts):

            if not text or not str(text).strip():
                continue

            confidence = (
                float(scores[index])
                if index < len(scores)
                else 0.0
            )

            box = (
                boxes[index]
                if index < len(boxes)
                else None
            )

            detections.append({
                "text": str(text).strip(),
                "confidence": confidence,
                "box": box,
            })

    return detections


def _normalise_label(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _remove_printed_labels(detections, field_name=None):
    """Remove printed labels without deleting actual field values."""

    cleaned = []

    for detection in detections:

        text = detection["text"].strip()
        normalised = _normalise_label(text)

        if field_name == "registration_number":

            if normalised in {"no", "n", "n0", "nn"}:
                continue

            text = re.sub(
                r"^\s*N\s*(?:N\s*)?(?:[o0º°])?\s*(?=\d)",
                "",
                text,
                flags=re.IGNORECASE,
            )

        if normalised in PRINTED_LABELS:
            continue

        # Preserve address components such as village,
        # chief, district, province and country.
        if field_name not in {
            "place_of_birth",
            "residential_address",
        }:

            text = re.sub(
                r"^\s*(village|chief|district|province|country)"
                r"\s*[:.,-]?\s*",
                "",
                text,
                flags=re.IGNORECASE,
            )

        text = text.strip(" :.,-")

        if text:
            cleaned.append({
                **detection,
                "text": text,
            })

    return cleaned


def _sort_detections(detections):
    """Sort approximately from top to bottom, left to right."""

    def position(item):

        box = item.get("box")

        if box is None:
            return (0, 0)

        try:
            return (float(box[1]), float(box[0]))

        except (TypeError, IndexError, ValueError):
            return (0, 0)

    return sorted(detections, key=position)


def _get_box_coordinates(detection):

    box = detection.get("box")

    if box is None:
        return None

    try:
        return (
            float(box[0]),
            float(box[1]),
            float(box[2]),
            float(box[3]),
        )

    except (TypeError, IndexError, ValueError):
        return None


def _group_detections_into_lines(detections):
    """Group OCR detections appearing on approximately the same line."""

    if not detections:
        return []

    ordered = _sort_detections(detections)

    heights = []

    for item in ordered:

        coordinates = _get_box_coordinates(item)

        if coordinates:
            height = coordinates[3] - coordinates[1]

            if height > 0:
                heights.append(height)

    typical_height = median(heights) if heights else 20
    line_tolerance = max(10, typical_height * 0.65)

    lines = []

    for item in ordered:

        coordinates = _get_box_coordinates(item)

        if coordinates is None:
            lines.append([item])
            continue

        centre_y = (coordinates[1] + coordinates[3]) / 2

        matching_line = None

        for line in lines:

            line_coordinates = [
                _get_box_coordinates(entry)
                for entry in line
            ]

            line_coordinates = [
                box for box in line_coordinates
                if box is not None
            ]

            if not line_coordinates:
                continue

            centres = [
                (box[1] + box[3]) / 2
                for box in line_coordinates
            ]

            if abs(centre_y - mean(centres)) <= line_tolerance:
                matching_line = line
                break

        if matching_line is not None:
            matching_line.append(item)
        else:
            lines.append([item])

    for line in lines:
        line.sort(
            key=lambda item: (
                _get_box_coordinates(item)[0]
                if _get_box_coordinates(item)
                else 0
            )
        )

    return lines


def _clean_birthplace_line(line):
    """Classify one birthplace line."""

    text = " ".join(
        item["text"].strip()
        for item in line
        if item["text"].strip()
    ).strip(" :.,-")

    if not text:
        return "empty", ""

    chief_pattern = (
        r"^\s*(?:"
        r"senior\s+chief"
        r"|sub[\s-]chief"
        r"|chief"
        r")\b"
    )

    if re.match(chief_pattern, text, flags=re.IGNORECASE):
        return "chief", ""

    label_match = re.match(
        r"^\s*(village|district)\b\s*[:.,-]?\s*(.*)$",
        text,
        flags=re.IGNORECASE,
    )

    if label_match:

        label = label_match.group(1).lower()
        value = label_match.group(2).strip(" :.,-")

        if value:
            return label, value

        return "unknown", text

    suffix_match = re.match(
        r"^(.*?)\s+(village|district)\s*$",
        text,
        flags=re.IGNORECASE,
    )

    if suffix_match:

        value = suffix_match.group(1).strip(" :.,-")
        label = suffix_match.group(2).lower()

        if value:
            return label, value

    return "unknown", text


def _extract_birthplace_value(detections):
    """Extract village and district independently of entry order."""

    lines = _group_detections_into_lines(detections)

    villages = []
    districts = []
    unknown_entries = []

    retained_confidences = []
    uncertain = False

    for line in lines:

        classification, value = _clean_birthplace_line(line)

        if classification in {"chief", "empty"}:
            continue

        if classification == "village":
            villages.append(value)

        elif classification == "district":
            districts.append(value)

        else:
            unknown_entries.append(value)
            uncertain = True

        retained_confidences.extend(
            item["confidence"]
            for item in line
        )

    output_lines = []

    for village in villages:
        output_lines.append(f"{village} Village")

    for district in districts:
        output_lines.append(f"{district} District")

    output_lines.extend(unknown_entries)

    value = "\n".join(output_lines)

    confidence = (
        mean(retained_confidences)
        if retained_confidences
        else None
    )

    return value, confidence, uncertain


def _extract_date_value(detections):
    """Extract day, month and year from the date field."""

    cleaned = _remove_printed_labels(
        detections,
        "date_of_birth",
    )

    parts = []

    for item in cleaned:

        text = item["text"].strip()

        numbers = re.findall(r"\d+", text)

        for number in numbers:
            parts.append({
                "value": number,
                "confidence": item["confidence"],
                "box": item.get("box"),
            })

    years = [
        item for item in parts
        if len(item["value"]) == 4
    ]

    if not years:
        return "", None, True

    year = years[0]

    other_parts = [
        item for item in parts
        if item is not year and len(item["value"]) <= 2
    ]

    other_parts.sort(
        key=lambda item: (
            _get_box_coordinates(item)[0]
            if _get_box_coordinates(item)
            else 0
        )
    )

    if len(other_parts) < 2:
        return year["value"], year["confidence"], True

    day = other_parts[0]
    month = other_parts[1]

    value = (
        f"{day['value'].zfill(2)}/"
        f"{month['value'].zfill(2)}/"
        f"{year['value']}"
    )

    confidence = mean([
        day["confidence"],
        month["confidence"],
        year["confidence"],
    ])

    return value, confidence, False




def _extract_registration_stamp_values(detections):
    """Extract the registration date and nearby place from the stamp."""

    date_detections = [
        item for item in detections
        if re.search(r"\b\d{4}\b", item["text"])
    ]

    if not date_detections:
        return "", None, True, "", None, True

    date_item = date_detections[0]
    date_value = date_item["text"].strip()
    date_confidence = date_item["confidence"]

    date_box = date_item.get("box")

    if date_box is None or len(date_box) < 4:
        return date_value, date_confidence, False, "", None, True

    x1, y1, x2, y2 = map(float, date_box)
    date_center_x = (x1 + x2) / 2
    date_center_y = (y1 + y2) / 2
    horizontal_limit = max(50, (x2 - x1) * 0.75)

    location_detections = []

    for item in detections:
        if item in date_detections:
            continue

        box = item.get("box")

        if box is None or len(box) < 4:
            continue

        bx1, by1, bx2, by2 = map(float, box)
        center_x = (bx1 + bx2) / 2
        center_y = (by1 + by2) / 2

        if (
            center_y >= date_center_y
            and abs(center_x - date_center_x) <= horizontal_limit
        ):
            location_detections.append(item)

    location_detections = _sort_detections(location_detections)

    location_value = " ".join(
        item["text"] for item in location_detections
    ).strip()

    location_confidence = (
        mean(item["confidence"] for item in location_detections)
        if location_detections
        else None
    )

    return (
        date_value,
        date_confidence,
        False,
        location_value,
        location_confidence,
        not bool(location_detections),
    )


def _extract_field_value(field_name, detections):

    # Place of Birth retains its specialised extraction.
    if field_name == "place_of_birth":
        return _extract_birthplace_value(detections)

    if field_name == "date_of_birth":
        return _extract_date_value(detections)

    # Residential Address uses normal text extraction.
    # Its location descriptions must be preserved.
    cleaned = _remove_printed_labels(
        detections,
        field_name,
    )

    cleaned = _sort_detections(cleaned)

    value = " ".join(
        item["text"]
        for item in cleaned
    ).strip()

    confidence = (
        mean(item["confidence"] for item in cleaned)
        if cleaned
        else None
    )

    if field_name == "registration_number":

        value = re.sub(
            r"\s*/\s*",
            "/",
            value.strip(),
        )

        value = re.sub(r"\s+", " ", value)

        nrc_spacing_match = re.fullmatch(
            r"(\d{6})\s+(\d{2}/\d)",
            value,
        )

        if nrc_spacing_match:
            value = (
                f"{nrc_spacing_match.group(1)}/"
                f"{nrc_spacing_match.group(2)}"
            )

    return value, confidence, False


def _build_field_results(crops, config):

    fields = []

    threshold = config["CONFIDENCE_THRESHOLD"]

    for field_name, database_name in FIELD_NAMES.items():

        if field_name not in crops:
            raise ValueError(
                f"Missing crop for required field: {field_name}"
            )

        detections = _read_predictions(crops[field_name])

        value, confidence, uncertain = _extract_field_value(
            field_name,
            detections,
        )

        review_reasons = []

        if confidence is None:
            review_reasons.append("No readable field value detected.")

        elif confidence < threshold:
            review_reasons.append(
                f"Field confidence below {int(threshold * 100)}%."
            )

        if uncertain:
            review_reasons.append(
                "Some extracted information could not be classified confidently."
            )

        if value:

            format_reason = check_field_format(
                database_name,
                value,
                config["NRC_PATTERN"],
                config["DATE_YEAR_RANGE"],
            )

            if format_reason:
                review_reasons.append(format_reason)

        fields.append({
            "field_name": database_name,
            "value": value,
            "confidence": confidence,
            "needs_review": bool(review_reasons),
            "review_reason": "; ".join(review_reasons) or None,
        })

    # Extract registration date and place from the shared stamp crop.
    if "registration_stamp" not in crops:
        raise ValueError("Missing registration stamp crop.")

    stamp_detections = _read_predictions(
        crops["registration_stamp"]
    )

    (
        registration_date,
        date_confidence,
        date_uncertain,
        registration_place,
        place_confidence,
        place_uncertain,
    ) = _extract_registration_stamp_values(stamp_detections)

    stamp_fields = [
        (
            "registration_date",
            registration_date,
            date_confidence,
            date_uncertain,
        ),
        (
            "place_of_registration",
            registration_place,
            place_confidence,
            place_uncertain,
        ),
    ]

    for field_name, value, confidence, uncertain in stamp_fields:

        review_reasons = []

        if confidence is None:
            review_reasons.append("No readable field value detected.")

        elif confidence < threshold:
            review_reasons.append(
                f"Field confidence below {int(threshold * 100)}%."
            )

        if uncertain:
            review_reasons.append(
                "Some extracted information could not be classified confidently."
            )

        if value:
            format_reason = check_field_format(
                field_name,
                value,
                config["NRC_PATTERN"],
                config["DATE_YEAR_RANGE"],
            )

            if format_reason:
                review_reasons.append(format_reason)

        fields.append({
            "field_name": field_name,
            "value": value,
            "confidence": confidence,
            "needs_review": bool(review_reasons),
            "review_reason": "; ".join(review_reasons) or None,
        })

    return fields


def _extract_full_page_text(detections):
    """Build searchable text from full-page OCR detections."""

    lines = _group_detections_into_lines(detections)

    return "\n".join(
        " ".join(item["text"] for item in line)
        for line in lines
    )


def extract_document(source_path, temporary_directory, config):
    """
    Process a document using PaddleOCR.

    Steps:
    1. Prepare the uploaded image or PDF.
    2. Identify and align its template.
    3. Extract the five predefined fields.
    4. Run PaddleOCR on the full page and individual fields.
    5. Validate extracted fields.
    6. Return results to the Flask application.
    """

    temporary_directory = Path(temporary_directory)
    temporary_directory.mkdir(parents=True, exist_ok=True)

    prepared_path = temporary_directory / "prepared.png"
    aligned_path = temporary_directory / "aligned.png"
    crops_directory = temporary_directory / "field_crops"

    # Prepare the uploaded document.
    template_manager.prepare_document_image(
        source_path,
        prepared_path,
    )

    # Identify and align the document template.
    alignment = template_manager.identify_and_align(
        prepared_path,
        aligned_path,
    )

    category = alignment["category"]

    # Extract the five fields from the detected category.
    crops = template_manager.extract_field_crops(
        alignment["aligned_path"],
        category,
        crops_directory,
    )

    # Read the complete page for searchable text.
    full_page_detections = _read_predictions(
        alignment["aligned_path"]
    )

    full_text = _extract_full_page_text(
        full_page_detections
    )

    words = [
        {
            "text": item["text"],
            "confidence": item["confidence"],
        }
        for item in full_page_detections
    ]

    # Extract and validate individual fields.
    fields = _build_field_results(
        crops,
        config,
    )

    mean_confidence = (
        mean(item["confidence"] for item in words)
        if words
        else 0.0
    )

    return {
        "text": full_text,
        "words": words,
        "mean_confidence": mean_confidence,
        "fields": fields,
        "category": category,
        "alignment": alignment,
        "aligned_path": str(aligned_path),
    }