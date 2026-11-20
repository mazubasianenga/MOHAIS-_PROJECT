
from PIL import Image, ImageDraw, ImageFont

# Create a blank white image
image = Image.new("RGB", (800, 300), "white")

# Prepare to draw text on the image
draw = ImageDraw.Draw(image)

# Text that Tesseract will attempt to read
text = """
REPUBLIC OF ZAMBIA
TEST REGISTRATION RECORD

Name: John Banda
District: Mkushi
Date: 15 January 2000
"""

# Draw the text onto the image
draw.text((40, 40), text, fill="black")

# Save the image in our project folder
image.save("test_document.png")

print("Test image created successfully.")

