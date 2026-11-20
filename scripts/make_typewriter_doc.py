"""Make a FICTIONAL typewriter-style scan with blur and noise, to test our OCR.
Usage (from the mohais-project folder):
    python scripts/make_typewriter_doc.py medium
    python scripts/make_typewriter_doc.py heavy 7        <- the 7 picks a different fictional person
Levels: clean, mild, medium, heavy.
Every name and number is invented. These are NOT real records.
It saves a .jpg and a matching _answers.txt (the correct values) in the test_documents folder."""
import random
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

OUT = Path(__file__).resolve().parent.parent / "test_documents"
# level: (blur radius, grain strength, speckle amount, JPEG quality). Higher blur/grain = harder to read.
LEVELS = {"clean": (0.0, 0.00, 0.00, 95), "mild": (0.8, 0.10, 0.10, 80),
          "medium": (1.4, 0.20, 0.25, 55), "heavy": (2.2, 0.35, 0.45, 35)}
NAMES = ["JANE MWANSA BANDA", "JOHN CHILUFYA PHIRI", "MARY NAMUKOLO TEMBO", "PETER LUNGU MULENGA", "ESTHER MUMBA ZULU"]
PLACES = ["NDOLA", "KITWE", "LUSAKA", "KABWE", "CHIPATA", "LIVINGSTONE"]
FONTS = ["cour.ttf", "Courier New.ttf", "couri.ttf", "DejaVuSansMono.ttf", "LiberationMono-Regular.ttf"]
W, H, PAPER = 1000, 1100, 238


def load_font(size):
    for name in FONTS:                       # Courier New is the typewriter look on Windows
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    print("Warning: no typewriter font found, using a tiny default font.")
    return ImageFont.load_default()


def make_record(rng):
    d = lambda: f"{rng.randint(1, 28):02d}/{rng.randint(1, 12):02d}/{rng.randint(1950, 2005)}"
    return [("FULL NAME", rng.choice(NAMES)), ("NRC NUMBER", f"{rng.randint(100000, 999999)}/{rng.randint(1, 10):02d}/{rng.randint(1, 3)}"),
            ("DATE OF BIRTH", d()), ("PLACE OF BIRTH", rng.choice(PLACES)), ("DISTRICT", rng.choice(PLACES)), ("DATE OF ISSUE", d())]


def type_line(draw, x, y, text, font, rng):
    """Draw one character at a time with small wobble and uneven ink, like a real typewriter."""
    for ch in text:
        if ch != " ":
            ink = rng.randint(15, 70) if rng.random() > 0.06 else rng.randint(110, 150)   # a few weak key strikes
            draw.text((x + rng.randint(-1, 1), y + rng.randint(-2, 2)), ch, font=font, fill=ink)
        x += font.getlength(ch)


def main():
    level = sys.argv[1] if len(sys.argv) > 1 else "medium"
    if level not in LEVELS:
        sys.exit(f"Choose a level: {', '.join(LEVELS)}")
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    rng = random.Random(seed)                # same seed = same fictional person
    blur, grain, specks, quality = LEVELS[level]

    page = Image.new("L", (W, H), PAPER)
    draw = ImageDraw.Draw(page)
    title, body = load_font(34), load_font(30)
    type_line(draw, 120, 90, "FICTIONAL REGISTRY OFFICE", title, rng)
    type_line(draw, 120, 140, "TEST RECORD - NOT A REAL DOCUMENT", body, rng)
    record = make_record(rng)
    y = 280
    for label, value in record:
        type_line(draw, 120, y, f"{label}:", body, rng)
        type_line(draw, 480, y, value, body, rng)
        y += 80

    page = page.rotate(rng.uniform(-1.5, 1.5), resample=Image.BICUBIC, fillcolor=PAPER)   # slightly crooked scan
    if grain:
        page = ImageOps.autocontrast(Image.blend(page, Image.effect_noise((W, H), 60), grain), cutoff=1)
    if specks:
        d2 = ImageDraw.Draw(page)
        for _ in range(int(specks * 9000)):                                  # dust and dirt
            x, yy, s = rng.randint(0, W), rng.randint(0, H), rng.choice([1, 1, 2])
            d2.ellipse((x, yy, x + s, yy + s), fill=rng.randint(0, 130))
    if blur:
        page = page.filter(ImageFilter.GaussianBlur(blur))

    OUT.mkdir(exist_ok=True)
    stem = f"typewriter_{level}_{seed}"
    page.save(OUT / f"{stem}.jpg", "JPEG", quality=quality)
    (OUT / f"{stem}_answers.txt").write_text("\n".join(f"{k}: {v}" for k, v in record) + "\n", encoding="utf-8")
    print(f"Saved {OUT / (stem + '.jpg')}\nAnswers in {stem}_answers.txt")


if __name__ == "__main__":
    main()