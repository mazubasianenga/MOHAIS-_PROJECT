import pytesseract
from PIL import Image

# Tell Python where the Tesseract OCR engine is installed
pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

# Open the image containing our test text
image = Image.open("test_document.png")

# Extract the text from the image
extracted_text = pytesseract.image_to_string(image)

# Display the extracted text
print("Text extracted by Tesseract:")
print(extracted_text)

