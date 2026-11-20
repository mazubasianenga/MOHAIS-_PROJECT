
from PIL import Image, ImageDraw, ImageFont

# Create a slightly off-white page
image = Image.new("RGB", (1000, 600), "#F8F5EB")

# Prepare to draw on the page
draw = ImageDraw.Draw(image)

# Load a monospaced font that resembles typewritten text
font_path = r"C:\Windows\Fonts\cour.ttf"
font = ImageFont.truetype(font_path, 28)

# Sample information for our test document
text = """REPUBLIC OF ZAMBIA

REGISTRATION RECORD

Name:       JOHN BANDA
District:   MKUSHI
Date:       15 JANUARY 2000
Reference:  TEST-001

END OF RECORD
"""

# Print the text onto the page
draw.multiline_text(
    (70, 60),
    text,
    fill="#292929",
    font=font,
    spacing=18
)

# Save the generated document
image.save("typewritten_test.png")

print("Typewritten test document created successfully.")

