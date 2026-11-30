"""Generate SYNTHETIC Persian medicine-text images for OCR/normalization checks.

Rules (from the project spec):
  * synthetic images are NEVER used for the test split,
  * NEVER counted in reported accuracy, always reported separately,
  * they do not replace real photos.

Output:
    dataset/synthetic_fa/*.png
    dataset/synthetic_fa/manifest.csv  (image_name,medicine_label,persian_text,font,size,rotation)

The Persian transliterations here are machine-proposed (verified=no); they test
reading, not pharmacology.

    python scripts/make_synthetic_fa.py [--out dataset/synthetic_fa] [--count-per-name 2]
"""
from __future__ import annotations

import argparse
import csv
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]

# Persian transliterations (machine-proposed, verified=no) of a subset of labels.
SYNTHETIC_NAMES = [
    # (canonical English label, Persian text variants)
    ("AMOXICILLIN", ["آموکسی سیلین", "آموکسی‌سیلین", "اموکسی سیلین"]),
    ("METRONIDAZOLE", ["مترونیدازول", "مترونيدازول"]),
    ("ACETAMINOPHEN", ["استامینوفن"]),
    ("PARACETAMOL", ["پاراستامول", "استامینوفن"]),
    ("IBUPROFEN", ["ایبوپروفن", "إیبوبروفن"]),
    ("NAPROXEN", ["ناپروکسن"]),
    ("DICLOFENAC", ["دیکلوفناک"]),
    ("ASPIRIN", ["آسپرین", "اسپرین"]),
    ("AZITHROMYCIN", ["آزیترومایسین", "ازیترومیسین"]),
    ("CIPROFLOXACIN", ["سیپروفلوکساسین", "سیپروفلوکساسين"]),
    ("METFORMIN", ["متفورمین"]),
    ("ATORVASTATIN", ["آتورواستاتین", "اتورواستاتین"]),
    ("LOSARTAN", ["لوزارتان"]),
    ("AMLODIPINE", ["املاودیپین", "آملاودیپین"]),
    ("OMEPRAZOLE", ["اومپرازول", "امپرازول"]),
    ("PANTOPRAZOLE", ["پانتوپرازول"]),
    ("PROPRANOLOL", ["پروپرانولول"]),
    ("CHLORAMPHENICOL", ["کلرامفنیکول"]),
    ("MAGNESIUM OXIDE", ["منیزیم اکسید"]),
    ("GENTAMICIN", ["گنتامایسین"]),
    ("CEFIXIME", ["سفیکسیم"]),
    ("CLINDAMYCIN", ["کلیندامایسین"]),
    ("TRAMADOL", ["ترامادول"]),
    ("FUROSEMIDE", ["فوروزماید", "فوروسماید"]),
    ("LEVOTHYROXINE", ["لووتیروکسین", "لوتروکس"]),
    ("SILDENAFIL", ["سیلدنافیل"]),
    ("ALPRAZOLAM", ["آلپرازولام", "الپرازولام"]),
    ("SERTRALINE", ["سرترالین"]),
    ("MONTELUKAST", ["مونتلوکاست"]),
    ("LACTULOSE", ["لاکتولوز"]),
]

# Noise phrases that appear on real Iranian boxes (must be ignored by matching).
NOISE_PHRASES = [
    "۵۰۰ میلی گرم",
    "۲۵۰ میلی گرم",
    "قرص", "کپسول", "شربت", "قطره", "کرم", "پماد", "آمپول تزریقی",
    "دور از دسترس کودکان نگهداری شود",
    "فقط با نسخه پزشک",
    "تاریخ انقضا", "شماره ساخت",
    "شرکت داروسازی", "ساخت ایران",
]

FONTS = [
    "/usr/share/fonts/truetype/freefont/FreeSerif.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSerifBold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def _to_persian_digits(text: str) -> str:
    table = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
    return text.translate(table)


def render_image(text: str, font_path: str, size: int, rotation: float,
                 rng: random.Random) -> Image.Image:
    font = ImageFont.truetype(font_path, size)
    # raqm gives correct RTL shaping; without it Persian renders disconnected.
    try:
        probe = Image.new("L", (8, 8))
        draw = ImageDraw.Draw(probe)
        bbox = draw.textbbox((0, 0), text, font=font, layout_engine=ImageFont.Layout.RAQM)
        width = max(20, bbox[2] - bbox[0] + 40)
        height = max(20, bbox[3] - bbox[1] + 40)
        img = Image.new("L", (width, height), rng.randint(235, 255))
        draw = ImageDraw.Draw(img)
        offset = (20 - bbox[0], 20 - bbox[1])
        draw.text(offset, text, fill=rng.randint(5, 60), font=font,
                  layout_engine=ImageFont.Layout.RAQM)
    except TypeError:  # PIL without raqm: fall back to default layout
        bbox = ImageDraw.Draw(Image.new("L", (8, 8))).textbbox((0, 0), text, font=font)
        width = max(20, bbox[2] - bbox[0] + 40)
        height = max(20, bbox[3] - bbox[1] + 40)
        img = Image.new("L", (width, height), rng.randint(235, 255))
        ImageDraw.Draw(img).text((20 - bbox[0], 20 - bbox[1]), text,
                                 fill=rng.randint(5, 60), font=font)

    if rotation:
        img = img.rotate(rotation, expand=True, fillcolor=img.getpixel((0, 0)))
    # Pad to a realistic photo-crop size: validation requires >=120px per side.
    pad_w = max(img.width, rng.randint(160, 320))
    pad_h = max(img.height, rng.randint(140, 220))
    canvas = Image.new("L", (pad_w, pad_h), rng.randint(235, 255))
    canvas.paste(img, (rng.randint(8, max(8, pad_w - img.width - 8)),
                       rng.randint(8, max(8, pad_h - img.height - 8))))
    img = canvas
    # light gaussian-ish noise: salt & pepper specks
    pixels = img.load()
    for _ in range(int(img.width * img.height * 0.004)):
        x, y = rng.randrange(img.width), rng.randrange(img.height)
        pixels[x, y] = rng.randint(0, 255)
    return img


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate synthetic Persian text images")
    parser.add_argument("--out", default=str(ROOT / "dataset" / "synthetic_fa"))
    parser.add_argument("--count-per-name", type=int, default=2)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)

    rows = []
    counter = 0
    for label, variants in SYNTHETIC_NAMES:
        for variant_index in range(args.count_per_name):
            counter += 1
            text = variants[variant_index % len(variants)]
            if rng.random() < 0.4:
                text = f"{text} {rng.choice(NOISE_PHRASES)}"
            if rng.random() < 0.3:
                text = _to_persian_digits(text)
            font_path = rng.choice(FONTS)
            size = rng.randint(30, 60)
            rotation = rng.choice([0.0, 0.0, 2.0, -2.0, 3.0])
            image = render_image(text, font_path, size, rotation, rng)
            name = f"syn_fa_{counter:03d}.png"
            image.convert("RGB").save(out_dir / name)
            rows.append({
                "image_name": name,
                "medicine_label": label,
                "persian_text": text,
                "font": Path(font_path).name,
                "size": size,
                "rotation": rotation,
            })

    # a pure noise-pack image (packaging phrases only) and a mixed-script one
    for extra_label, text in [
        ("__NOISE__", "قرص ۵۰۰ میلی گرم تاریخ انقضا دور از دسترس کودکان"),
        ("__MIXED__", "Amoxcill 500 آموکسی سیلین کپسول"),
    ]:
        counter += 1
        name = f"syn_fa_{counter:03d}.png"
        image = render_image(text, FONTS[0], 44, 0.0, rng)
        image.convert("RGB").save(out_dir / name)
        rows.append({
            "image_name": name, "medicine_label": extra_label,
            "persian_text": text, "font": Path(FONTS[0]).name,
            "size": 44, "rotation": 0.0,
        })

    with open(out_dir / "manifest.csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["image_name", "medicine_label", "persian_text", "font", "size", "rotation"]
        )
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote {len(rows)} synthetic images + manifest to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
