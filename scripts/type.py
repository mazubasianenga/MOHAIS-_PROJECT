from PIL import Image, ImageDraw, ImageFont, ImageFilter
import numpy as np
import random


# 1. Image dimensions
WIDTH = 1400
HEIGHT = 900


# 2. Create an old-looking paper background
image = Image.new("RGB", (WIDTH, HEIGHT), (225, 218, 195))
draw = ImageDraw.Draw(image)


# 3. Load a typewriter-style font
# Windows usually has Courier New installed.
try:
    font = ImageFont.truetype("cour.ttf", 32)
    small_font = ImageFont.truetype("cour.ttf", 25)
    title_font = ImageFont.truetype("courbd.ttf", 38)
except OSError:
    font = ImageFont.load_default()
    small_font = ImageFont.load_default()
    title_font = ImageFont.load_default()


# 4. Add the document heading
draw.text(
    (100, 70),
    "SYNTHETIC TEST RECORD",
    fill=(40, 40, 40),
    font=title_font
)

draw.text(
    (100, 125),
    "NOT A REAL NATIONAL IDENTITY DOCUMENT",
    fill=(70, 40, 40),
    font=small_font
)


# 5. Add fake, fictional information
records = [
    "RECORD TYPE: OCR TEST SAMPLE",
    "REFERENCE: TEST-000-000",
    "SURNAME: SAMPLE",
    "GIVEN NAMES: CHOLA DEMO",
    "DATE OF BIRTH: 01 JAN 1990",
    "PLACE OF BIRTH: MOCK DISTRICT",
    "SEX: X",
    "DATE ISSUED: 01 JAN 2020",
]

y_position = 230

for record in records:
    draw.text(
        (100, y_position),
        record,
        fill=(45, 45, 45),
        font=font
    )

    y_position += 65


# 6. Add a large, visible test watermark
watermark = Image.new("RGBA", image.size, (255, 255, 255, 0))
watermark_draw = ImageDraw.Draw(watermark)

watermark_draw.text(
    (270, 720),
    "FAKE DATA - OCR TEST ONLY",
    fill=(150, 30, 30, 180),
    font=title_font
)

image = Image.alpha_composite(
    image.convert("RGBA"),
    watermark
).convert("RGB")


# 7. Save a clean reference image
image.save("test_record_clean.png")


# 8. Convert the image into a NumPy array
pixels = np.array(image)


# 9. Add random noise
noise = np.random.normal(
    loc=0,
    scale=22,
    size=pixels.shape
)

noisy_pixels = pixels.astype(float) + noise

noisy_pixels = np.clip(
    noisy_pixels,
    0,
    255
).astype(np.uint8)


# 10. Convert the noisy array back into an image
noisy_image = Image.fromarray(noisy_pixels)


# 11. Make the image blurry
blurry_image = noisy_image.filter(
    ImageFilter.GaussianBlur(radius=1.5)
)


# 12. Slightly rotate the image
blurry_image = blurry_image.rotate(
    1.5,
    resample=Image.Resampling.BICUBIC,
    fillcolor=(225, 218, 195)
)


# 13. Save the difficult OCR test image
blurry_image.save("test_record_blurry_noisy.png")


print("Test records generated successfully!")
print("1. test_record_clean.png")
print("2. test_record_blurry_noisy.png")