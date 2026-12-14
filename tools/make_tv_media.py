"""Draws the plain white shapes script.tunerbox.tv's screens tint with TunerBox's colours (Kodi's colordiffuse).

    python tools/make_tv_media.py     -> script.tunerbox.tv/resources/skins/Default/media/*.png
                                         and script.tunerbox.tv/resources/icon.png

Needs Pillow; the PNGs are committed, so only run it to change a shape."""
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "script.tunerbox.tv", "resources", "skins", "Default", "media")
ICON_FROM = os.path.join(ROOT, "plugin.video.tunerbox", "resources", "icon.png")
ICON = os.path.join(ROOT, "script.tunerbox.tv", "resources", "icon.png")
AMBER, INK = (255, 200, 61, 255), (20, 16, 6, 255)
S = 4   # drawn 4x and scaled down, for smooth corners


def rounded(name, size, radius, outline=0):
    big = Image.new("RGBA", (size * S, size * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    if outline:
        d.rounded_rectangle((0, 0, size * S - 1, size * S - 1), radius * S, outline=(255, 255, 255, 255), width=outline * S)
    else:
        d.rounded_rectangle((0, 0, size * S - 1, size * S - 1), radius * S, fill=(255, 255, 255, 255))
    big.resize((size, size), Image.LANCZOS).save(os.path.join(OUT, name))


def gradient(name, w, h, vertical, start, end):
    img = Image.new("RGBA", (w, h))
    n = h if vertical else w
    for i in range(n):
        a = int(start + (end - start) * i / (n - 1))
        box = (0, i, w, i + 1) if vertical else (i, 0, i + 1, h)
        img.paste((0, 0, 0, a), box)
    img.save(os.path.join(OUT, name))


def bold_font(size):
    for name in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def experimental_icon():
    """The TunerBox add-on's icon with an amber EXPERIMENTAL band, so the two tell apart in Kodi's lists."""
    img = Image.open(ICON_FROM).convert("RGBA")
    w, h = img.size
    band = int(h * 0.2)
    top = h - band - int(h * 0.06)
    d = ImageDraw.Draw(img)
    d.rectangle((0, top, w, top + band), fill=AMBER)
    font, size = None, band
    while size > 8:      # the biggest that fits across with a margin
        font = bold_font(int(size * 0.62))
        l, t, r, b = d.textbbox((0, 0), "EXPERIMENTAL", font=font)
        if r - l <= w * 0.9:
            break
        size -= 2
    d.text(((w - (r - l)) / 2 - l, top + (band - (b - t)) / 2 - t), "EXPERIMENTAL", font=font, fill=INK)
    img.save(ICON)


def main():
    os.makedirs(OUT, exist_ok=True)
    Image.new("RGBA", (8, 8), (255, 255, 255, 255)).save(os.path.join(OUT, "white.png"))
    rounded("round.png", 64, 12)           # tiles, panels, the highlight
    rounded("pill.png", 64, 32)            # chips, badges
    rounded("ring.png", 64, 12, outline=4)  # a focused tile's border
    gradient("shade-bottom.png", 8, 256, True, 0, 245)    # transparent -> black, top to bottom
    gradient("shade-left.png", 256, 8, False, 235, 0)     # black -> transparent, left to right
    gradient("shade-top.png", 8, 256, True, 220, 0)
    experimental_icon()


if __name__ == "__main__":
    main()
