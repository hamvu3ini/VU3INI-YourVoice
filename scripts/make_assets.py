"""Build every branded image the app and installer need from the logo source.

Run with:  python scripts/make_assets.py
Inputs : assets/logo_source.(png|webp|jpg)   (the attached VU3INI logo)
         assets/cover.png (optional)          (splash background, used as-is)
Outputs: assets/logo.png, assets/logo_round.png, assets/app.ico,
         installer/wizard_small*.bmp, installer/wizard_large*.bmp
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
INSTALLER = ROOT / "installer"

# Light-mode palette (keep in sync with app/theme.py)
WHITE = (255, 255, 255)
SKY = (56, 189, 248)
DEEP = (2, 132, 199)
SLATE = (15, 23, 42)

# Portrait region of the 2000x2000 source: the blue disc, face and thumb,
# without the "VU3INI" word mark underneath.
PORTRAIT_BOX_FRACTION = (0.145, 0.06, 0.955, 0.80)


def find_source() -> Path:
    for name in ("logo_source.png", "logo_source.webp", "logo_source.jpg", "logo.png"):
        p = ASSETS / name
        if p.exists():
            return p
    sys.exit("No logo source found in assets/ (logo_source.png|webp|jpg)")


def square_portrait(src: Image.Image) -> Image.Image:
    w, h = src.size
    l, t, r, b = PORTRAIT_BOX_FRACTION
    box = (int(l * w), int(t * h), int(r * w), int(b * h))
    crop = src.crop(box)
    side = max(crop.size)
    canvas = Image.new("RGB", (side, side), WHITE)
    canvas.paste(crop, ((side - crop.width) // 2, (side - crop.height) // 2))
    return canvas


def circular(img: Image.Image, size: int, ring: int = 0) -> Image.Image:
    """RGBA circle of `size` px with an optional light-blue ring."""
    scale = 4  # supersample for smooth edges
    big = size * scale
    base = img.resize((big, big), Image.LANCZOS).convert("RGBA")
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
    out = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    out.paste(base, (0, 0), mask)
    if ring:
        d = ImageDraw.Draw(out)
        w = ring * scale
        d.ellipse((w // 2, w // 2, big - 1 - w // 2, big - 1 - w // 2), outline=SKY + (255,), width=w)
    return out.resize((size, size), Image.LANCZOS)


def on_background(rgba: Image.Image, size: tuple[int, int], bg=WHITE, offset=None) -> Image.Image:
    canvas = Image.new("RGB", size, bg)
    if offset is None:
        offset = ((size[0] - rgba.width) // 2, (size[1] - rgba.height) // 2)
    canvas.paste(rgba, offset, rgba)
    return canvas


def wizard_large(portrait: Image.Image, w: int, h: int) -> Image.Image:
    """Tall left-hand wizard panel: soft blue gradient + circular logo."""
    grad = Image.new("RGB", (w, h), WHITE)
    px = grad.load()
    for y in range(h):
        t = y / max(1, h - 1)
        c = tuple(int(WHITE[i] * (1 - t) + (224, 242, 254)[i] * t) for i in range(3))
        for x in range(w):
            px[x, y] = c
    logo = circular(portrait, int(w * 0.78), ring=max(2, w // 60))
    shadow = Image.new("RGBA", (logo.width + 16, logo.height + 16), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse((8, 10, logo.width + 8, logo.height + 10), fill=(2, 132, 199, 70))
    shadow = shadow.filter(ImageFilter.GaussianBlur(6))
    x = (w - logo.width) // 2
    y = int(h * 0.12)
    grad.paste(shadow, (x - 8, y - 8), shadow)
    grad.paste(logo, (x, y), logo)
    return grad


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    INSTALLER.mkdir(exist_ok=True)
    src = Image.open(find_source()).convert("RGB")

    src.resize((512, 512), Image.LANCZOS).save(ASSETS / "logo.png", optimize=True)
    portrait = square_portrait(src)
    circular(portrait, 512, ring=10).save(ASSETS / "logo_round.png", optimize=True)

    ico_src = circular(portrait, 256, ring=6)
    ico_src.save(ASSETS / "app.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

    # Inno Setup 6 picks the best fit from comma-separated lists (100%..200% DPI).
    for scale, suffix in ((1, ""), (2, "_200")):
        small = circular(portrait, 52 * scale, ring=2 * scale)
        on_background(small, (55 * scale, 58 * scale)).save(INSTALLER / f"wizard_small{suffix}.bmp")
        wizard_large(portrait, 164 * scale, 314 * scale).save(INSTALLER / f"wizard_large{suffix}.bmp")
    print("assets written:", ", ".join(sorted(p.name for p in ASSETS.glob("*.*"))))


if __name__ == "__main__":
    main()
