from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps


# Locate the project and its template reference images.
BASE_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = BASE_DIR / "template_references"


# Each category has its own reference image.
TEMPLATES = {
    "category_a": {
        "reference": TEMPLATE_DIR / "category_a.png",
        "width": 2200,
        "height": 1700,
    },
    "category_b": {
        "reference": TEMPLATE_DIR / "category_b.png",
        "width": 1650,
        "height": 965,
    },
}

FIELD_COORDINATES = {
    "category_a": {
        "registration_number": (1270, 460, 1680, 525),
        "applicant_name": (500, 535, 1180, 635),
        "date_of_birth": (650, 675, 980, 795),
        "place_of_birth": (1310, 910, 1680, 1010),
        "residential_address": (310, 1110, 690, 1310),
        "registration_stamp": (1328, 1400, 1700, 1630),
    },

    "category_b": {
        "registration_number": (1000, 65, 1380, 145),
        "applicant_name": (290, 125, 1020, 225),
        "date_of_birth": (415, 215, 710, 290),
        "place_of_birth": (1080, 360, 1425, 458),
        "residential_address": (255, 476, 529, 563),
        "registration_stamp": (1075, 765, 1425, 900),
    },
}

# Matching settings. These will be tuned using our test records.
MIN_MATCHES = 12
MIN_INLIERS = 8
MIN_INLIER_RATIO = 0.25
RATIO_THRESHOLD = 0.75
RANSAC_THRESHOLD = 5.0


class TemplateError(Exception):
    """Raised when a document cannot be matched to a known template."""


def load_image(image_path):
    """Load an image and return it in OpenCV format."""
    image = cv2.imread(str(image_path))

    if image is None:
        raise TemplateError(f"Could not read image: {image_path}")

    return image


def match_template(document_image, reference_image):
    """Find matching visual features and calculate an alignment."""

    gray_document = cv2.cvtColor(
        document_image, cv2.COLOR_BGR2GRAY
    )

    gray_reference = cv2.cvtColor(
        reference_image, cv2.COLOR_BGR2GRAY
    )

    detector = cv2.ORB_create(nfeatures=5000)

    document_keypoints, document_descriptors = (
        detector.detectAndCompute(gray_document, None)
    )

    reference_keypoints, reference_descriptors = (
        detector.detectAndCompute(gray_reference, None)
    )

    if document_descriptors is None or reference_descriptors is None:
        return None

    matcher = cv2.BFMatcher(cv2.NORM_HAMMING)

    matches = matcher.knnMatch(
        document_descriptors,
        reference_descriptors,
        k=2,
    )

    good_matches = [
        first
        for pair in matches
        if len(pair) == 2
        for first, second in [pair]
        if first.distance < RATIO_THRESHOLD * second.distance
    ]

    if len(good_matches) < MIN_MATCHES:
        return None

    document_points = np.float32([
        document_keypoints[m.queryIdx].pt
        for m in good_matches
    ]).reshape(-1, 1, 2)

    reference_points = np.float32([
        reference_keypoints[m.trainIdx].pt
        for m in good_matches
    ]).reshape(-1, 1, 2)

    homography, mask = cv2.findHomography(
        document_points,
        reference_points,
        cv2.RANSAC,
        RANSAC_THRESHOLD,
    )

    if homography is None or mask is None:
        return None

    inliers = int(mask.sum())
    inlier_ratio = inliers / len(good_matches)

    if inliers < MIN_INLIERS:
        return None

    if inlier_ratio < MIN_INLIER_RATIO:
        return None

    return {
        "homography": homography,
        "matches": len(good_matches),
        "inliers": inliers,
        "inlier_ratio": inlier_ratio,
    }


def identify_and_align(image_path, output_path):
    """Identify a document category and align it to its reference."""

    document_image = load_image(image_path)

    candidates = []

    for category, settings in TEMPLATES.items():

        reference_image = load_image(settings["reference"])

        result = match_template(
            document_image,
            reference_image,
        )

        if result is not None:
            candidates.append({
                "category": category,
                **result,
            })

    if not candidates:
        raise TemplateError(
            "No reliable template match. Manual review is required."
        )

    candidates.sort(
        key=lambda item: (
            item["inliers"],
            item["inlier_ratio"],
        ),
        reverse=True,
    )

    best = candidates[0]

    # Reject close competing matches rather than guessing.
    if len(candidates) > 1:
        second = candidates[1]

        if best["inliers"] < second["inliers"] * 1.2:
            raise TemplateError(
                "Template match is ambiguous. Manual review is required."
            )

    settings = TEMPLATES[best["category"]]

    reference_image = load_image(settings["reference"])

    aligned_image = cv2.warpPerspective(
        document_image,
        best["homography"],
        (settings["width"], settings["height"]),
    )

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if not cv2.imwrite(str(output_path), aligned_image):
        raise TemplateError("Could not save aligned document.")

    return {
        "category": best["category"],
        "aligned_path": output_path,
        "matches": best["matches"],
        "inliers": best["inliers"],
        "inlier_ratio": best["inlier_ratio"],
    }

def extract_field_crops(aligned_path, category, output_dir):
    """Crop individual fields using the coordinates for the detected category."""

    if category not in FIELD_COORDINATES:
        raise TemplateError(f"Unknown template category: {category}")

    image = load_image(aligned_path)

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    crops = {}

    for field_name, coordinates in FIELD_COORDINATES[category].items():
        x1, y1, x2, y2 = coordinates

        crop = image[y1:y2, x1:x2]

        if crop.size == 0:
            raise TemplateError(f"Invalid crop coordinates for {field_name}")

        crop_path = output_dir / f"{field_name}.png"

        if not cv2.imwrite(str(crop_path), crop):
            raise TemplateError(f"Could not save crop: {field_name}")

        crops[field_name] = crop_path

    return crops
def prepare_document_image(source_path, output_path):
    """Convert an uploaded image or PDF page into an alignment-ready image."""

    source_path = Path(source_path)
    output_path = Path(output_path)

    output_path.parent.mkdir(parents=True, exist_ok=True)

    if source_path.suffix.lower() == ".pdf":
        import pypdfium2

        pdf = pypdfium2.PdfDocument(str(source_path))

        try:
            if len(pdf) == 0:
                raise TemplateError("PDF contains no pages.")

            page = pdf[0]

            try:
                image = page.render(scale=150 / 72).to_pil()
                image.save(output_path, format="PNG")
            finally:
                page.close()

        finally:
            pdf.close()

    else:
        with Image.open(source_path) as image:
            image = ImageOps.exif_transpose(image)
            image.convert("RGB").save(output_path, format="PNG")

    return output_path
