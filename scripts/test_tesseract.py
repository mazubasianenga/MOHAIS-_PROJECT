import pytesseract
from PIL import Image

# Explicitly point pytesseract to the Tesseract installation path on Windows
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

print('Pytesseract configured successfully!')
