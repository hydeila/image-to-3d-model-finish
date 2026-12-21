"""Drawing helpers for decals (fonts, text with tracking, skew, icons)."""
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

FONTS = {
    "arial": "C:/Windows/Fonts/arial.ttf",
    "arialbd": "C:/Windows/Fonts/arialbd.ttf",
    "ariali": "C:/Windows/Fonts/ariali.ttf",
    "arialbi": "C:/Windows/Fonts/arialbi.ttf",
    "ariblk": "C:/Windows/Fonts/ariblk.ttf",
    "impact": "C:/Windows/Fonts/impact.ttf",
    "bahn": "C:/Windows/Fonts/bahnschrift.ttf",
    "segoeuib": "C:/Windows/Fonts/segoeuib.ttf",
    "segoeuii": "C:/Windows/Fonts/segoeuii.ttf",
    "segoeuiz": "C:/Windows/Fonts/segoeuiz.ttf",
    "verdanab": "C:/Windows/Fonts/verdanab.ttf",
    "trebucbd": "C:/Windows/Fonts/trebucbd.ttf",
    "trebucbi": "C:/Windows/Fonts/trebucbi.ttf",
    "tahomabd": "C:/Windows/Fonts/tahomabd.ttf",
    "calibrib": "C:/Windows/Fonts/calibrib.ttf",
    "calibriz": "C:/Windows/Fonts/calibriz.ttf",
    "consolab": "C:/Windows/Fonts/consolab.ttf",
    "gothicb": "C:/Windows/Fonts/GOTHICB.TTF",
    "gothic": "C:/Windows/Fonts/GOTHIC.TTF",
    "georgiab": "C:/Windows/Fonts/georgiab.ttf",
    "georgiai": "C:/Windows/Fonts/georgiai.ttf",
}


def font(name, px):
    return ImageFont.truetype(FONTS.get(name, name), int(round(px)))


def text_img(s, fnt_name, px, color, track=0.0, skew=0.0, sx=1.0, ss=1):
    """Render a single line of text into a tight RGBA image.
    track: extra letter spacing in px. skew: horizontal shear factor (positive leans right at top).
    sx: horizontal scale. ss: supersample factor."""
    px = px * ss
    track = track * ss
    f = font(fnt_name, px)
    # measure
    ascent, descent = f.getmetrics()
    h = int((ascent + descent) * 1.25) + 8
    # widths per char
    widths = []
    for ch in s:
        widths.append(f.getlength(ch))
    total = sum(widths) + track * max(0, len(s) - 1)
    w = int(total + abs(skew) * h + px * 0.6) + 12
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    x = 6 + (abs(skew) * h if skew < 0 else 0)
    for ch, cw in zip(s, widths):
        dr.text((x, 4), ch, font=f, fill=color)
        x += cw + track
    if skew != 0:
        # shear around baseline center
        im = im.transform(im.size, Image.AFFINE, (1, skew, -skew * h / 2, 0, 1, 0), resample=Image.BICUBIC)
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    if sx != 1.0:
        im = im.resize((max(1, int(im.size[0] * sx)), im.size[1]), Image.LANCZOS)
    if ss != 1:
        im = im.resize((max(1, int(im.size[0] / ss)), max(1, int(im.size[1] / ss))), Image.LANCZOS)
    return im


def paste(canvas, layer, cx, cy, anchor="mm", opacity=1.0):
    """alpha-composite layer onto canvas RGBA. anchor: m(iddle)/l(eft)/r(ight) + m/t/b"""
    lw, lh = layer.size
    if anchor[0] == "l":
        x = cx
    elif anchor[0] == "r":
        x = cx - lw
    else:
        x = cx - lw / 2
    if anchor[1] == "t":
        y = cy
    elif anchor[1] == "b":
        y = cy - lh
    else:
        y = cy - lh / 2
    if opacity < 1.0:
        a = layer.getchannel("A").point(lambda v: int(v * opacity))
        layer = layer.copy()
        layer.putalpha(a)
    # pad canvas if needed
    canvas.alpha_composite(layer, (int(round(x)), int(round(y))))


def new_canvas(w, h):
    return Image.new("RGBA", (int(w), int(h)), (0, 0, 0, 0))


def finish(canvas, w, h):
    return canvas.resize((int(w), int(h)), Image.LANCZOS)


def fill_all(w, h, color):
    return Image.new("RGBA", (int(w), int(h)), color)


# ---------------------------------------------------------------- icons
def star4(dr, cx, cy, r, colors, waist=0.28):
    """4-point star (Gemini-like sparkle) built from 4 colored petals.
    colors: (top,right,bottom,left) or single color tuple."""
    if isinstance(colors[0], (int, float)):
        colors = [colors] * 4
    for i, col in enumerate(colors):
        ang = -math.pi / 2 + i * math.pi / 2
        dx, dy = math.cos(ang), math.sin(ang)
        px_, py_ = -dy, dx
        p0 = (cx, cy)
        p1 = (cx + dx * r, cy + dy * r)
        c1 = (cx + dx * r * waist * 2 + px_ * r * waist, cy + dy * r * waist * 2 + py_ * r * waist)
        c2 = (cx + dx * r * waist * 2 - px_ * r * waist, cy + dy * r * waist * 2 - py_ * r * waist)
        dr.polygon([p0, c1, p1], fill=col)
        dr.polygon([p0, c2, p1], fill=col)


def okx_block(dr, x, y, s, color):
    """OKX blocky mark: stylised 3x3-ish square pattern. s = cell size in px, drawn at (x,y) top-left.
    The mark is 5 cells wide x 3 cells tall (drawn in a 5x3 grid)."""
    # pattern rows (1 = filled)
    pat = [
        [1, 0, 1, 0, 1],
        [1, 1, 1, 1, 1],
        [1, 0, 1, 0, 1],
    ]
    for r in range(3):
        for c in range(5):
            if pat[r][c]:
                dr.rectangle([x + c * s, y + r * s, x + (c + 1) * s - 1, y + (r + 1) * s - 1], fill=color)


def okx_logo(w, h, color, cell=None, word=True):
    """OKX blocky logo icon + wordmark, tight RGBA image. If word=False only the icon."""
    # the official OKX mark: rounded square blocks forming an X-ish shape. We approximate with 5x3 blocks.
    if cell is None:
        cell = h / 3.0 if not word else h / 3.0 * 0.9
    icon_w = cell * 5
    gap = cell * 0.5
    word_img = None
    if word:
        word_img = text_img("OKX", "ariblk", h * 0.86, color, track=-h * 0.03)
        W = int(icon_w + gap + word_img.size[0])
    else:
        W = int(icon_w)
    im = Image.new("RGBA", (W, int(h)), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    # draw icon scaled so its 3*cell height == h
    c = h / 3.0
    okx_block(dr, 0, 0, c, color)
    if word:
        dw = word_img.size[0]
        paste(im, word_img, icon_w + gap, h / 2, "lm")
    return im


def dropdown_rect(dr, box, r, fill=None, outline=None, width=1):
    dr.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)
