"""Normalise NRC scan dimensions and extract field crops."""

from PIL import Image, ImageOps


# Dimensions of the reference NRC image.
REFERENCE_WIDTH = 2200
REFERENCE_HEIGHT = 1286


# Coordinates are measured against the reference image.
# Format: (x1, y1, x2, y2)
FIELD_COORDINATES = {
    "applicant_name": (435, 185, 1150, 285),
    "date_of_birth": (615, 315, 965, 375),
    "national_status": (440, 510, 1180, 570),
    "residential_address": (340, 635, 705, 750),
    "special_mark": (440, 795, 750, 865),
    "place_of_birth": (1410, 460, 1890, 620),
    "fathers_place_of_birth": (1410, 625, 1890, 785),
    "registration_number": (1450, 115, 1890, 185),
    "registrars_name": (1410, 885, 1890, 965),
}


def extract_field_crops(image_path):
    """Extract field images while adjusting coordinates to scan dimensions."""

    with Image.open(image_path) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")

    actual_width, actual_height = image.size

    scale_x = actual_width / REFERENCE_WIDTH
    scale_y = actual_height / REFERENCE_HEIGHT

    crops = {}

    for field_name, coordinates in FIELD_COORDINATES.items():
        x1, y1, x2, y2 = coordinates

        scaled_box = (
            round(x1 * scale_x),
            round(y1 * scale_y),
            round(x2 * scale_x),
            round(y2 * scale_y),
        )

        crops[field_name] = image.crop(scaled_box)

    return crops