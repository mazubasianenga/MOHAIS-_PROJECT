import pytesseract
from PIL import Image

# Tell Python where Tesseract is installed
pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

# Open our handwritten test image
image = Image.open("scripts/test_document.png")

# Extract words and their confidence scores
results = pytesseract.image_to_data(
    image,
    output_type=pytesseract.Output.DICT
)

print("OCR RESULTS")
print("-" * 40)

# Examine each recognised word
for i, word in enumerate(results["text"]):
    word = word.strip()
    confidence = float(results["conf"][i])

    # Ignore empty entries and entries without a valid confidence score
    if word and confidence >= 0:
        print(f"Word: {word} | Confidence: {confidence}")

