"""All livery decals: text / logos repainted into the basecolor atlas by 3D projection."""
import math
import colorsys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import art

PU = 4500.0   # final px per world unit
SS = 2        # supersampling for the decal image

ORANGE_BG = (243, 150, 40)
BLACK_INK = (22, 22, 24)
WHITE = (245, 245, 245)


# ---------------------------------------------------------------- decal canvas
class Dec:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.W = max(4, int(round(w * PU)))
        self.H = max(4, int(round(h * PU)))
        self.im = Image.new("RGBA", (self.W * SS, self.H * SS), (0, 0, 0, 0))
        self.dr = ImageDraw.Draw(self.im)

    def px(self, a): return a * PU * SS
    def py(self, b): return b * PU * SS

    def text(self, s, a, b, cap, font="arialbd", color=BLACK_INK, anchor="mm",
             fit_w=None, fit_h=None, track=0.0, skew=0.0, sx=1.0, x_after=None):
        """cap = cap-height in world units. Returns (w_world, h_world).
        x_after: if given, a is ignored and text starts at x_after (world a)."""
        if cap and cap > 0:
            pxhi = cap / 0.716 * PU * SS
        else:
            pxhi = max(60.0, (fit_h or fit_w or 0.01) * PU * SS * 1.25)
        timg = art.text_img(s, font, pxhi, color, track=track * PU * SS, skew=skew, sx=sx, ss=1)
        if fit_w is not None and fit_h is not None:
            timg = timg.resize((max(1, int(round(fit_w * PU * SS))), max(1, int(round(fit_h * PU * SS)))), Image.LANCZOS)
        elif fit_w is not None:
            if timg.size[0] != int(round(fit_w * PU * SS)):
                k = fit_w * PU * SS / timg.size[0]
                timg = timg.resize((max(1, int(round(timg.size[0] * k))), max(1, int(round(timg.size[1] * k)))), Image.LANCZOS)
        elif fit_h is not None:
            k = fit_h * PU * SS / timg.size[1]
            timg = timg.resize((max(1, int(round(timg.size[0] * k))), max(1, int(round(timg.size[1] * k)))), Image.LANCZOS)
        tw, th = timg.size
        hiW, hiH = self.im.size
        if x_after is not None:
            avail = hiW - self.px(x_after) - 4
        elif anchor[0] == "l":
            avail = hiW - self.px(a) - 4
        elif anchor[0] == "r":
            avail = self.px(a) - 4
        else:
            avail = hiW - 8
        if tw > avail and avail > 8:
            k = avail / tw
            timg = timg.resize((max(1, int(tw * k)), max(1, int(th * k))), Image.LANCZOS)
            tw, th = timg.size
        # vertical clip guard
        if th > hiH * 0.98:
            k = hiH * 0.98 / th
            timg = timg.resize((max(1, int(tw * k)), max(1, int(th * k))), Image.LANCZOS)
            tw, th = timg.size
        if x_after is not None:
            x0 = self.px(x_after)
        elif anchor[0] == "l":
            x0 = self.px(a)
        elif anchor[0] == "r":
            x0 = self.px(a) - tw
        else:
            x0 = self.px(a) - tw / 2
        if anchor[1] == "t":
            y0 = self.py(b)
        elif anchor[1] == "b":
            y0 = self.py(b) - th
        else:
            y0 = self.py(b) - th / 2
        dx = int(round(x0)); dy = int(round(y0))
        if dx < 0 or dy < 0 or dx + tw > hiW or dy + th > hiH:
            print("   [Dec.text] out-of-canvas text %r at (%d,%d) size (%d,%d) canvas (%d,%d) -> clipped" % (s, dx, dy, tw, th, hiW, hiH))
            dx = max(0, min(dx, hiW - 1)); dy = max(0, min(dy, hiH - 1))
            timg = timg.crop((0, 0, min(tw, hiW - dx), min(th, hiH - dy)))
        self.im.alpha_composite(timg, (dx, dy))
        return tw / (PU * SS), th / (PU * SS)

    def out(self):
        return self.im.resize((self.W, self.H), Image.LANCZOS)


# ---------------------------------------------------------------- icon primitives (hi-res px)
def _bez(p0, p1, p2, n=10):
    out = []
    for i in range(n + 1):
        t = i / n
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
        out.append((x, y))
    return out


def gemini_star(d, cx, cy, r, hue_at=None, sat=0.92, val=1.0, rot=0.0):
    """4-point sparkle (concave astroid-like star) with angular hue gradient. cx,cy,r in hi-res px."""
    if hue_at is None:
        stops = [(90, 215 / 360), (150, 255 / 360), (200, 30 / 360), (250, 12 / 360), (300, 50 / 360), (340, 140 / 360), (450, 215 / 360)]

        def hue_at(ang):
            a = ang % 360
            pts = [(45, 50 / 360), (90, 215 / 360), (150, 262 / 360), (200, 26 / 360), (255, 10 / 360), (305, 52 / 360), (345, 140 / 360), (405, 215 / 360)]
            for (a0, h0), (a1, h1) in zip(pts, pts[1:]):
                if a0 <= a <= a1:
                    t = (a - a0) / (a1 - a0)
                    return h0 + (h1 - h0) * t
            return 215 / 360

    S = 4
    n = int(r * 2.8 * S)
    mask = Image.new("L", (n, n), 0)
    mdr = ImageDraw.Draw(mask)
    c = n / 2
    R = r * S
    tips = [(c + R * math.cos(math.radians(rot + k * 90)), c - R * math.sin(math.radians(rot + k * 90))) for k in range(4)]
    poly = []
    for k in range(4):
        T0 = tips[k]; T1 = tips[(k + 1) % 4]
        mid = math.radians(rot + k * 90 + 45)
        C = (c + 0.16 * R * math.cos(mid), c - 0.16 * R * math.sin(mid))
        for i in range(14):
            t = i / 14
            x = (1 - t) ** 2 * T0[0] + 2 * (1 - t) * t * C[0] + t ** 2 * T1[0]
            y = (1 - t) ** 2 * T0[1] + 2 * (1 - t) * t * C[1] + t ** 2 * T1[1]
            poly.append((x, y))
    mdr.polygon(poly, fill=255)
    mask = mask.resize((int(n / S), int(n / S)), Image.LANCZOS)
    m = np.asarray(mask, dtype=np.float32) / 255.0
    hh, ww = m.shape
    yy, xx = np.mgrid[0:hh, 0:ww].astype(np.float32)
    dx = xx - ww / 2 + 0.5
    dy = -(yy - hh / 2 + 0.5)
    ang = (np.degrees(np.arctan2(dy, dx)) + 360) % 360
    hs = np.vectorize(hue_at)(ang)
    rgb = np.zeros((hh, ww, 4), dtype=np.float32)
    hsv_i = np.floor(hs * 6).astype(np.int32)
    fr = hs * 6 - hsv_i
    p_ = val * (1 - sat)
    q = val * (1 - fr * sat)
    t = val * (1 - (1 - fr) * sat)
    idx = hsv_i % 6
    r_ = np.choose(idx, [val, q, p_, p_, t, val])
    g_ = np.choose(idx, [t, val, val, q, p_, p_])
    b_ = np.choose(idx, [p_, p_, t, val, val, q])
    # lighter center for sparkle
    whiten = np.clip(1.0 - np.sqrt(dx * dx + dy * dy) / (r * S * 0.75), 0, 1) ** 2 * 0.55
    rgb[..., 0] = r_ * (1 - whiten) + whiten
    rgb[..., 1] = g_ * (1 - whiten) + whiten
    rgb[..., 2] = b_ * (1 - whiten) + whiten
    rgb[..., 3] = m
    rgba = Image.fromarray(np.clip(rgb * 255, 0, 255).astype(np.uint8), "RGBA")
    px = int(round(cx - ww / 2)); py = int(round(cy - hh / 2))
    if px < 0 or py < 0 or px + ww > d.im.size[0] or py + hh > d.im.size[1]:
        # clip into a temp canvas
        tmp = Image.new("RGBA", d.im.size, (0, 0, 0, 0))
        tmp.alpha_composite(rgba, (max(0, px), max(0, py)), (max(0, -px), max(0, -py)))
        d.im.alpha_composite(tmp)
    else:
        d.im.alpha_composite(rgba, (px, py))


def okx_blocks(d, a, b, cell, color=WHITE, letters="OKX"):
    """Blocky OKX wordmark built from square cells. (a,b) top-left world coords in decal, cell = cell size (world)."""
    glyphs = {
        "O": [[1, 1, 1, 1],
              [1, 0, 0, 1],
              [1, 0, 0, 1],
              [1, 0, 0, 1],
              [1, 1, 1, 1]],
        "K": [[1, 0, 0, 1],
              [1, 0, 1, 0],
              [1, 1, 0, 0],
              [1, 0, 1, 0],
              [1, 0, 0, 1]],
        "X": [[1, 0, 0, 1],
              [1, 0, 0, 1],
              [0, 1, 1, 0],
              [1, 0, 0, 1],
              [1, 0, 0, 1]],
    }
    x = d.px(a); y = d.py(b); cs = cell * PU * SS
    gap = cs * 0.0
    cx = x
    for li, ch in enumerate(letters):
        g = glyphs[ch]
        for r in range(5):
            for c_ in range(4):
                if g[r][c_]:
                    d.dr.rectangle([cx + c_ * cs, y + r * cs, cx + (c_ + 1) * cs - 1 - cs * 0.0, y + (r + 1) * cs - 1], fill=color)
        cx += 4 * cs + cs * 1.0
    return cx - x


def dropbox_mark(d, a, b, u, color=BLACK_INK):
    """Dropbox glyph: 5 diamonds. u = diamond cell unit (world)."""
    def rhomb(cx, cy, w, h):
        pts = [(cx, cy - h / 2), (cx + w / 2, cy), (cx, cy + h / 2), (cx - w / 2, cy)]
        d.dr.polygon([(d.px(px_), d.py(py_)) for px_, py_ in pts], fill=color)
    # overall 2u wide x 2.5u tall, origin (a,b)
    w = u * 1.02; h = u * 0.86
    rhomb(a + u * 0.5, b + u * 0.42, w, h)
    rhomb(a + u * 1.5, b + u * 0.42, w, h)
    rhomb(a + u * 1.0, b + u * 1.18, w, h)   # middle joins
    rhomb(a + u * 0.5, b + u * 1.52, w, h)
    rhomb(a + u * 1.5, b + u * 1.52, w, h)
    rhomb(a + u * 1.0, b + u * 2.34, w, h)


def dpworld_swoosh(d, a, b, w, h, color=WHITE):
    """Approximation of DP World wave mark: two sweeping ribbons."""
    def ribbon(off, th):
        pts = []
        n = 24
        for i in range(n + 1):
            t = i / n
            x = a + w * t
            y = b + h * (0.5 + off + 0.28 * math.sin((t * 1.15 - 0.1) * math.pi))
            pts.append((d.px(x), d.py(y)))
        d.dr.line(pts, fill=color, width=int(th * PU * SS), joint="curve")
    ribbon(-0.16, h * 0.16)
    ribbon(0.14, h * 0.16)


def rubrik_mark(d, a, b, r, color=BLACK_INK):
    """Spiral-ish rosette."""
    cx = d.px(a + r); cy = d.py(b + r)
    R = r * PU * SS
    for k in range(7):
        ang = k * 2 * math.pi / 7
        rr = R * 0.52
        px_ = cx + rr * math.cos(ang); py_ = cy + rr * math.sin(ang)
        rad = R * 0.26
        d.dr.ellipse([px_ - rad, py_ - rad, px_ + rad, py_ + rad], outline=color, width=int(R * 0.09))
    rad = R * 0.18
    d.dr.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=color)


def groq_bolt(d, a, b, h, color=WHITE):
    w = h * 0.62
    pts = [(a + w * 0.62, b), (a + w * 0.05, b + h * 0.58), (a + w * 0.45, b + h * 0.58),
           (a + w * 0.30, b + h), (a + w * 0.95, b + h * 0.40), (a + w * 0.55, b + h * 0.40)]
    d.dr.polygon([(d.px(x), d.py(y)) for x, y in pts], fill=color)


# ---------------------------------------------------------------- decal images
def parts(d, parts_list, a_c, b_c, gap=0.0, align_v="m"):
    """Compose a row of text parts, centered horizontally at a_c (world) and vertically at b_c.
    parts_list items: (text, font, cap_world, color) or (text, font, cap_world, color, kwargs dict)."""
    imgs = []
    for it in parts_list:
        txt, fnt, cap, color = it[:4]
        kw = it[4] if len(it) > 4 else {}
        pxhi = cap / 0.716 * PU * SS
        im = art.text_img(txt, fnt, pxhi, color, track=kw.get("track", 0.0) * pxhi, skew=kw.get("skew", 0.0))
        imgs.append((im, kw))
    unit = PU * SS
    total = sum(im.size[0] for im, _ in imgs) + gap * unit * (len(imgs) - 1)
    maxw = d.im.size[0] * 0.96
    if total > maxw:
        k = maxw / total
        imgs = [(im.resize((max(1, int(im.size[0] * k)), max(1, int(im.size[1] * k))), Image.LANCZOS), kw) for im, kw in imgs]
        total = sum(im.size[0] for im, _ in imgs) + gap * unit * (len(imgs) - 1) * k
    x = d.px(a_c) - total / 2
    for im, kw in imgs:
        dy = kw.get("dy", 0.0) * unit
        y = d.py(b_c) - im.size[1] / 2 + dy
        d.im.alpha_composite(im, (int(round(x)), int(round(y))))
        x += im.size[0] + gap * unit
    return total / unit


def img_gemini(w=0.140, h=0.040, rev=False):
    """rev=True: mirrored layout for the opposite flank (text left, star right)."""
    d = Dec(w, h)
    r = 0.0175
    if not rev:
        gemini_star(d, d.px(0.0195), d.py(h * 0.5), d.px(r))
        d.text("Gemini", 0, h * 0.5, cap=0.0, font="gothicb", color=(246, 246, 246), anchor="lm", x_after=0.0405, fit_w=0.096, fit_h=0.021)
    else:
        gemini_star(d, d.px(w - 0.0195), d.py(h * 0.5), d.px(r))
        d.text("Gemini", w - 0.0405, h * 0.5, cap=0.0, font="gothicb", color=(246, 246, 246), anchor="rm", fit_w=0.096, fit_h=0.021)
    return d.out()


def img_dell_tech(w=0.108, h=0.021):
    d = Dec(w, h)
    parts(d, [("DELL", "ariblk", 0.0125, BLACK_INK), ("Technologies", "segoeuib", 0.0078, BLACK_INK)], w / 2, h * 0.5, gap=0.0014)
    return d.out()


def img_deloitte(w=0.095, h=0.019, green_dot=True):
    d = Dec(w, h)
    parts(d, [("Deloitte", "ariblk", 0.0112, BLACK_INK), (".", "ariblk", 0.0112, (134, 188, 37) if green_dot else BLACK_INK)],
          w / 2, h * 0.5, gap=0.0002)
    return d.out()


def img_webex(w=0.050, h=0.017):
    d = Dec(w, h)
    parts(d, [("webex", "arialbd", 0.0092, BLACK_INK), ("by cisco", "segoeuib", 0.0038, BLACK_INK, {"dy": 0.0018})],
          w / 2, h * 0.42, gap=0.0010)
    return d.out()


def img_rubrik(w=0.048, h=0.015, rev=False):
    d = Dec(w, h)
    r = h * 0.42
    if not rev:
        rubrik_mark(d, 0.003, h * 0.5 - r, r)
        d.text("rubrik", 0, h * 0.5, cap=0.0100, font="segoeuib", color=BLACK_INK, anchor="lm", x_after=0.003 + 2 * r + 0.0022)
    else:
        rubrik_mark(d, w - 0.003 - 2 * r, h * 0.5 - r, r)
        d.text("rubrik", w - 0.003 - 2 * r - 0.0022, h * 0.5, cap=0.0100, font="segoeuib", color=BLACK_INK, anchor="rm")
    return d.out()


def img_dewalt(w=0.046, h=0.014):
    d = Dec(w, h)
    d.text("DEWALT", w * 0.5, h * 0.5, cap=0.0, font="impact", color=BLACK_INK, anchor="mm", skew=0.12, fit_h=0.0115, fit_w=w - 0.007)
    return d.out()


def img_pirelli(w=0.042, h=0.014):
    d = Dec(w, h)
    d.text("PIRELLI", w * 0.5, h * 0.5, cap=0.0, font="impact", color=BLACK_INK, anchor="mm", skew=0.12, fit_h=0.0115, fit_w=w - 0.006)
    return d.out()


def img_hilton(w=0.060, h=0.031):
    d = Dec(w, h)
    bh = 0.0295
    top = (h - bh) / 2
    d.dr.rounded_rectangle([d.px(0.006), d.py(top + 0.0015), d.px(w - 0.005), d.py(top + bh - 0.0015)], radius=d.px(0.0035),
                           outline=BLACK_INK, width=int(PU * SS * 0.00095))
    parts(d, [("Hilton", "georgiab", 0.0105, BLACK_INK, {"track": 0.01})], w * 0.5, top + bh * 0.40)
    parts(d, [("FOR THE STAY", "trebucbd", 0.0036, BLACK_INK)], w * 0.5, top + bh * 0.755, gap=0.0004)
    return d.out()


def img_one(w=0.034, h=0.042):
    d = Dec(w, h)
    d.text("1", w * 0.5, h * 0.5, cap=0.0, font="ariblk", color=BLACK_INK, anchor="mm", fit_h=h * 0.84)
    return d.out()


def img_tipstar(w=0.032, h=0.032):
    d = Dec(w, h)
    gemini_star(d, d.px(w * 0.5), d.py(h * 0.5), d.px(min(w, h) * 0.44))
    return d.out()


def img_richard_mille(w=0.076, h=0.015):
    d = Dec(w, h)
    d.text("RICHARD MILLE", w * 0.5, h * 0.5, cap=0.0, font="arialbd", color=BLACK_INK, anchor="mm",
           fit_h=0.0088, fit_w=w - 0.008)
    return d.out()


def img_dpworld(w=0.108, h=0.034, rev=False):
    d = Dec(w, h)
    # icon + text, composed: icon 0.020 wide, text part
    t = art.text_img("DP World", "arialbi", 0.014 / 0.716 * PU * SS, WHITE)
    gap = PU * SS * 0.0015
    icon = PU * SS * 0.020
    total = icon + gap + t.size[0]
    x0 = d.px(w / 2) - total / 2
    if not rev:
        dpworld_swoosh(d, x0 / (PU * SS), 0.007, 0.019, 0.020, WHITE)
        d.im.alpha_composite(t, (int(round(x0 + icon + gap)), int(round(d.py(h / 2) - t.size[1] / 2))))
    else:
        d.im.alpha_composite(t, (int(round(x0)), int(round(d.py(h / 2) - t.size[1] / 2))))
        dpworld_swoosh(d, (x0 + t.size[0] + gap) / (PU * SS), 0.007, 0.019, 0.020, WHITE)
    return d.out()


def img_sweep(w=0.190, h=0.028, rev=False):
    """OKX (white blocky on black) + VELO (black on orange band).
    rev=True mirrors the layout (VELO left, OKX box right) for the opposite flank."""
    d = Dec(w, h)
    cell = 0.00275
    tw = 14 * cell
    if not rev:
        bx0, bx1 = 0.004, 0.080
        d.dr.rounded_rectangle([d.px(bx0), d.py(0.001), d.px(bx1), d.py(h - 0.001)], radius=d.px(0.004), fill=(20, 20, 22, 255))
        okx_blocks(d, (bx0 + bx1) / 2 - tw / 2, h / 2 - 5 * cell / 2, cell, WHITE, "OKX")
        d.text("VELO", 0, h * 0.5, cap=0.0, font="ariblk", color=(16, 16, 18), anchor="lm", x_after=0.090,
               fit_w=0.094, fit_h=h * 0.66, skew=0.10)
    else:
        bx0, bx1 = w - 0.080, w - 0.004
        d.dr.rounded_rectangle([d.px(bx0), d.py(0.001), d.px(bx1), d.py(h - 0.001)], radius=d.px(0.004), fill=(20, 20, 22, 255))
        okx_blocks(d, (bx0 + bx1) / 2 - tw / 2, h / 2 - 5 * cell / 2, cell, WHITE, "OKX")
        d.text("VELO", 0, h * 0.5, cap=0.0, font="ariblk", color=(16, 16, 18), anchor="lm", x_after=0.010,
               fit_w=0.094, fit_h=h * 0.66, skew=0.10)
    return d.out()


def img_dropbox(w=0.140, h=0.030, rev=False):
    d = Dec(w, h)
    u = 0.011
    mark_w = u * 2.0
    mg = 0.012
    if not rev:
        dropbox_mark(d, mg, h / 2 - u * 1.36, u, BLACK_INK)
        d.text("Dropbox", 0, h * 0.5, cap=0.0, font="arialbd", color=BLACK_INK, anchor="lm", x_after=mg + mark_w + 0.003,
               fit_h=0.015, fit_w=0.084)
    else:
        dropbox_mark(d, w - mg - mark_w, h / 2 - u * 1.36, u, BLACK_INK)
        d.text("Dropbox", w - mg - mark_w - 0.003, h * 0.5, cap=0.0, font="arialbd", color=BLACK_INK, anchor="rm",
               fit_h=0.015, fit_w=0.084)
    return d.out()


def img_oneflight(w=0.128, h=0.046):
    d = Dec(w, h)
    d.text("ONEflight", w * 0.5, h * 0.5, cap=0.0, font="ariblk", color=BLACK_INK, anchor="mm",
           skew=0.17, fit_h=h * 0.42, fit_w=w * 0.86)
    return d.out()



def img_endplate(w=0.084, h=0.056):
    """Front wing endplate outer face: carbon black with white OKX block wordmark + orange accent bars."""
    d = Dec(w, h)
    d.im.paste((18, 19, 21, 255), (0, 0, d.im.size[0], d.im.size[1]))
    cell = 0.0034
    tw = 14 * cell
    cy = h * 0.49
    okx_blocks(d, w / 2 - tw / 2 + 0.5 * cell, h * cy - 5 * cell / 2, cell, (240, 240, 240), "OKX")
    # small orange accent bars (as on the real endplate)
    d.dr.rectangle([d.px(w * 0.5 - 0.013), d.py(h * 0.235), d.px(w * 0.5 + 0.013), d.py(h * 0.235 + 0.0042)], fill=(246, 130, 10, 255))
    d.dr.rectangle([d.px(w * 0.5 - 0.013), d.py(h * 0.745 - 0.0042), d.px(w * 0.5 + 0.013), d.py(h * 0.745)], fill=(246, 130, 10, 255))
    return d.out()


def img_allwyn(w=0.094, h=0.023):
    d = Dec(w, h)
    d.text("allwyn", w * 0.5, h * 0.52, cap=0.0, font="arialbd", color=(244, 244, 244), anchor="mm",
           fit_w=w * 0.82, fit_h=h * 0.72)
    return d.out()


def img_rw_top(w=0.272, h=0.077):
    """Rear wing top surface (opaque orange): flap band with black OKX block wordmark + checker fillers + slot line +
    main plane 'The New | Money App' in black. Transparent strip at centre keeps the wing pillar visible."""
    ORANGE = (243, 141, 12)
    INK = (26, 24, 22)
    d = Dec(w, h)
    d.im.paste(ORANGE + (255,), (0, 0, d.im.size[0], d.im.size[1]))
    # transparent strip for the centre pillar (slightly asymmetric like the real fin)
    d.dr.rectangle([d.px(w / 2 - 0.023), 0, d.px(w / 2 + 0.013), d.im.size[1]], fill=(0, 0, 0, 0))
    # ---- flap band: b in [0, fh]
    fh = h - 0.0425
    cell = 0.0062
    tw = 14 * cell
    bx0 = w / 2 - tw / 2
    by0 = (fh - 5 * cell) / 2
    okx_blocks(d, bx0, by0, cell, INK + (255,), "OKX")

    def block(a, b, cw, chh, col=INK):
        d.dr.rectangle([d.px(a), d.py(b), d.px(a + cw) - 1, d.py(b + chh) - 1], fill=col + (255,))

    sq = cell * 0.96
    for a_from, a_to in ((0.016, bx0 - 0.008), (bx0 + tw + 0.008, w - 0.016)):
        ncol = int((a_to - a_from + 0.0005) // cell)
        for ci in range(ncol):
            for ri, r in enumerate((2, 4)):
                if (ci + ri) % 2 == 0:
                    block(a_from + ci * cell, by0 + (r - 1) * cell, sq, sq)
    # ---- slot line between flap and main plane
    d.dr.rectangle([0, d.py(fh), d.im.size[0], d.py(fh + 0.004)], fill=(30, 27, 24, 255))
    # ---- main plane: black lettering either side of the pillar
    ymid = fh + 0.004 + (h - fh - 0.004) / 2
    d.text("The New", 0.058, ymid, cap=0.0, font="arialbd", color=INK, anchor="mm", fit_w=0.086, fit_h=0.0155)
    d.text("Money App", 0.209, ymid, cap=0.0, font="arialbd", color=INK, anchor="mm", fit_w=0.098, fit_h=0.0155)
    d.text("TM", 0.2595, ymid - 0.0062, cap=0.0036, font="arialbd", color=INK, anchor="mm")
    return d.out()


# ---------------------------------------------------------------- geometry helpers
def side_decal(cv, name, side, zc, yc, w, h, theta, img, ndot=0.28, bg="auto",
               x0=None, depth0=None, ymin=None, ymax=None):
    s = 1 if side > 0 else -1
    N = np.array([float(s), 0.0, 0.0])
    if s < 0:
        th = math.radians(theta)
        X = np.array([0.0, math.sin(th), math.cos(th)])
        Y = np.array([0.0, -math.cos(th), math.sin(th)])
    else:
        # right view has h = -z: mirrored tilt so the decal slopes the same physical way as on the left
        th = -math.radians(theta)
        X = np.array([0.0, math.sin(th), -math.cos(th)])
        Y = np.array([0.0, -math.cos(th), -math.sin(th)])
    corner = np.array([0.0, yc, zc]) - X * (w / 2) - Y * (h / 2)
    p = cv.pos
    n = cv.nrm
    a = (p - corner) @ X
    b = (p - corner) @ Y
    nd = n @ N
    cand = cv.valid & (a >= 0) & (a <= w) & (b >= 0) & (b <= h) & (nd >= ndot) & (p[..., 0] * s > 0.018)
    xs = p[cand][:, 0] * s
    if x0 is None:
        if len(xs) < 30:
            print("   !! %s: only %d candidate texels" % (name, len(xs)))
            xm = 0.10; dep = 0.04
        else:
            lo, hi = np.percentile(xs, [3, 97])
            xm = float((lo + hi) / 2)
            dep = float((hi - lo) / 2) + 0.009
            print("   %s cand=%d |x| med=%.3f p3..p97=[%.3f..%.3f] -> x0=%.3f depth=%.3f" % (name, len(xs), np.median(xs), lo, hi, xm, dep))
    else:
        xm = x0
        dep = depth0 or 0.02
        print("   %s cand=%d explicit x0=%.3f depth=%.3f (|x| p2..p98=[%.3f..%.3f])" % (name, len(xs), xm, dep, *(np.percentile(xs, [2, 98]) if len(xs) else (0, 0))))
    origin = corner.copy()
    origin[0] = s * xm
    d = dict(name=name, origin=tuple(origin), xdir=tuple(X), ydir=tuple(Y), normal=tuple(N),
             w=w, h=h, img=img, ndot=ndot, depth=dep, bg=bg)
    if ymin is not None: d["ymin"] = ymin
    if ymax is not None: d["ymax"] = ymax
    return d


def top_decal(cv, name, zc, w, h, img, xc=0.0, ndot=0.45, bg="auto", depth0=0.006, y0=None, ymin=0.095):
    N = np.array([0.0, 1.0, 0.0]); X = np.array([1.0, 0.0, 0.0]); Y = np.array([0.0, 0.0, 1.0])
    origin = np.array([xc - w / 2, 0.0, zc - h / 2])
    p = cv.pos
    n = cv.nrm
    a = p[..., 0] - origin[0]
    b = p[..., 2] - origin[2]
    cand = cv.valid & (a >= 0) & (a <= w) & (b >= 0) & (b <= h) & (n[..., 1] >= ndot) & (p[..., 1] > ymin)
    ys = p[cand][:, 1]
    if len(ys) < 20:
        print("   !! %s: only %d candidate texels" % (name, len(ys)))
        ym = y0 if y0 else 0.1
        dep = depth0
    else:
        ym = float(np.median(ys)) if y0 is None else y0
        dep = max(depth0, float(np.percentile(np.abs(ys - ym), 97)) + 0.003)
        print("   %s cand=%d ymed=%.4f y[%.4f..%.4f] depth=%.4f" % (name, len(ys), ym, ys.min(), ys.max(), dep))
    origin[1] = ym
    return dict(name=name, origin=tuple(origin), xdir=tuple(X), ydir=tuple(Y), normal=tuple(N),
                w=w, h=h, img=img, ndot=ndot, depth=dep, bg=bg)


# ---------------------------------------------------------------- background covers & arbitrary planes
def top_cover(cv, name, z0, z1, w, xc=0.0, ndot=0.35, ymin=0.10, bg_nx=8, bg_ny=6, bg_filter=None, depth0=0.02, mfilter=None):
    """Erase old gibberish on a top-facing region by replacing it with a filtered median background."""
    N = np.array([0.0, 1.0, 0.0]); X = np.array([1.0, 0.0, 0.0]); Y = np.array([0.0, 0.0, 1.0])
    origin = np.array([xc - w / 2, 0.0, z0])
    p = cv.pos; n = cv.nrm
    a = p[..., 0] - origin[0]
    b = p[..., 2] - origin[2]
    cand = cv.valid & (a >= 0) & (a <= w) & (b >= 0) & (b <= z1 - z0) & (n[..., 1] >= ndot) & (p[..., 1] > ymin)
    ys = p[cand][:, 1]
    if len(ys) < 20:
        print("   !! %s cover: only %d cand texels" % (name, len(ys)))
        ym = 0.1; dep = depth0
    else:
        ym = float(np.median(ys))
        li, hi = np.percentile(ys, [3, 97])
        dep = max(depth0, float((hi - li) / 2) + 0.004)
        print("   %s cover cand=%d y[%.4f..%.4f] med=%.4f dep=%.4f" % (name, len(ys), li, hi, ym, dep))
    origin[1] = ym
    return dict(name=name, origin=tuple(origin), xdir=tuple(X), ydir=tuple(Y), normal=tuple(N),
                w=w, h=z1 - z0, img=None, ndot=ndot, depth=dep, bg="auto",
                bg_nx=bg_nx, bg_ny=bg_ny, bg_filter=bg_filter, ymin=ymin, mfilter=mfilter)


def side_cover(cv, name, side, y0, y1, z0, z1, ndot=0.30, x0=None, depth0=0.02,
               bg_nx=4, bg_ny=8, bg_filter=None):
    """Erase old gibberish on a side surface box (z0..z1, y0..y1). a=y (cells), b=z."""
    s = 1 if side > 0 else -1
    N = np.array([float(s), 0.0, 0.0]); X = np.array([0.0, 1.0, 0.0]); Y = np.array([0.0, 0.0, 1.0])
    origin = np.array([0.0, y0, z0])
    p = cv.pos; n = cv.nrm
    a = p[..., 1] - y0
    b = p[..., 2] - z0
    nd = n @ N
    cand = cv.valid & (a >= 0) & (a <= y1 - y0) & (b >= 0) & (b <= z1 - z0) & (nd >= ndot) & (p[..., 0] * s > 0.018)
    xs = p[cand][:, 0] * s
    if x0 is None:
        if len(xs) < 30:
            print("   !! %s cover: only %d cand" % (name, len(xs)))
            xm = 0.10; dep = 0.04
        else:
            lo, hi = np.percentile(xs, [3, 97])
            xm = float((lo + hi) / 2); dep = max(depth0, float((hi - lo) / 2) + 0.006)
    else:
        xm = x0; dep = depth0
    origin[0] = s * xm
    print("   %s cover cand=%d |x| med=%.3f -> x0=%.3f dep=%.3f" % (name, len(xs), float(np.median(xs)) if len(xs) else 0, xm, dep))
    return dict(name=name, origin=tuple(origin), xdir=tuple(X), ydir=tuple(Y), normal=tuple(N),
                w=y1 - y0, h=z1 - z0, img=None, ndot=ndot, depth=dep, bg="auto",
                bg_nx=bg_nx, bg_ny=bg_ny, bg_filter=bg_filter)


def plane_decal(cv, name, center, xdir, up, w, h, img, ndot=0.30, bg="auto", bg_nx=9, bg_ny=5, depth0=0.0045):
    """Generic planar decal on an arbitrary (slanted) panel. X=reading dir, up=glyph up."""
    X = np.array(xdir, dtype=np.float64); X /= np.linalg.norm(X)
    U = np.array(up, dtype=np.float64); U = U - X * (U @ X); U /= np.linalg.norm(U)
    N = np.cross(X, U); N /= np.linalg.norm(N)   # +N = viewer side (a=right, b=down as seen by viewer)
    Y = -U
    c0 = np.array(center, dtype=np.float64)
    p = cv.pos; n = cv.nrm
    rel = p - c0
    a = rel @ X; b = rel @ Y; c = rel @ N
    cand = cv.valid & (a >= -w / 2 - 0.01) & (a <= w / 2 + 0.01) & (b >= -h / 2 - 0.01) & (b <= h / 2 + 0.01) & (np.abs(c) <= 0.03) & ((n @ N) >= ndot)
    if cand.sum() < 20:
        print("   !! %s plane: only %d cand" % (name, int(cand.sum())))
        med = 0.0; dep = depth0
    else:
        cs = c[cand]
        med = float(np.median(cs))
        near = cs[np.abs(cs - med) < 0.006]
        if len(near) > 10:
            med = float(np.median(near))
        dep = max(depth0, float(np.percentile(np.abs(cs - med), 95)) + 0.002)
        dep = min(dep, 0.022)
        print("   %s plane cand=%d c med=%.4f p3..p97=[%.4f..%.4f] dep=%.4f N=%s" % (
            name, int(cand.sum()), med, *np.percentile(cs, [3, 97]), dep, np.round(N, 3)))
    origin = c0 + N * med - X * (w / 2) - Y * (h / 2)
    return dict(name=name, origin=tuple(origin), xdir=tuple(X), ydir=tuple(Y), normal=tuple(N),
                w=w, h=h, img=img, ndot=ndot, depth=dep, bg=bg, bg_nx=bg_nx, bg_ny=bg_ny)


def inpaint_top(cv, name, x0, x1, z0, z1, ndot=0.08, ymin=0.05, ymax=0.32, cell=0.004, blue=False, thr=0.30, force_pad=None):
    """Robust top-view de-noise: region = world box x0..x1, z0..z1, y in [ymin,ymax], n.y>=ndot (see Canvas._inpaint)."""
    N = np.array([0.0, 1.0, 0.0]); X = np.array([1.0, 0.0, 0.0]); Y = np.array([0.0, 0.0, 1.0])
    p = cv.pos; n = cv.nrm
    cand = cv.valid & (p[..., 0] >= x0) & (p[..., 0] <= x1) & (p[..., 2] >= z0) & (p[..., 2] <= z1) & \
        (p[..., 1] >= ymin) & (p[..., 1] <= ymax) & (n[..., 1] >= ndot)
    ys = p[cand][:, 1]
    if len(ys) < 20:
        print("   !! %s inpaint: only %d cand" % (name, len(ys)))
        ym = 0.15; dep = 0.05
    else:
        ym = float(np.median(ys)); lo, hi = np.percentile(ys, [1, 99])
        dep = float(max(hi - ym, ym - lo)) + 0.008
        print("   %s inpaint cand=%d y p1..p99=[%.4f..%.4f] med=%.4f dep=%.4f" % (name, len(ys), lo, hi, ym, dep))
    return dict(name=name, origin=(x0, ym, z0), xdir=tuple(X), ydir=tuple(Y), normal=tuple(N),
                w=x1 - x0, h=z1 - z0, img=None, inpaint=True, ndot=ndot, depth=dep, cell=cell, ymin=ymin, ymax=ymax,
                blue=blue, thr=thr, force_pad=force_pad)


# ---------------------------------------------------------------- tire sidewall ring artwork
TIRE_WHITE = (240, 240, 238)


def _paste_wrap(im, timg, x, y):
    """alpha_composite handling horizontal wrap of the ring strip."""
    W = im.size[0]; tw, th = timg.size
    xs = x % W
    if xs + tw <= W:
        im.alpha_composite(timg, (xs, y))
    else:
        im.alpha_composite(timg.crop((0, 0, W - xs, th)), (xs, y))
        im.alpha_composite(timg.crop((W - xs, 0, tw, th)), (0, y))


def img_tire_ring(r_w, r_top, r_bot, rc, small_rc, ppm=8000, cap=0.0094, cap_small=0.0036):
    """Unwrapped Pirelli sidewall strip (RGBA, transparent rubber): arc text around the outer sidewall.
    Clockwise from top as seen from outside: PIRELLI (top), PIRELLI (right), P ZERO (bottom, reads inverted),
    PIRELLI (left), small PZERO marks at the 4:30 / 10:30 gaps. x = angle (-pi..pi), y = radius (row0 = r_top)."""
    W = int(round(2 * math.pi * r_w * ppm)); H = int(round((r_top - r_bot) * ppm))
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    items = [
        (0.0,   rc, "PIRELLI", 0.0520, cap,       "ariblk"),
        (90.0,  rc, "PIRELLI", 0.0520, cap,       "ariblk"),
        (180.0, rc, "P ZERO",  0.0480, cap,       "ariblk"),
        (270.0, rc, "PIRELLI", 0.0520, cap,       "ariblk"),
        (135.0, small_rc, "PZERO", 0.0180, cap_small, "arialbd"),
        (315.0, small_rc, "PZERO", 0.0180, cap_small, "arialbd"),
    ]
    for phi, rcent, s, w, caph, fnt in items:
        timg = art.text_img(s, fnt, caph / 0.716 * ppm, TIRE_WHITE + (255,), ss=1)
        timg = timg.resize((max(1, int(round(w * ppm))), max(1, int(round(caph * ppm)))), Image.LANCZOS)
        tw, th = timg.size
        cx = (math.radians(phi) + math.pi) / (2 * math.pi) * W
        cy = (r_top - rcent) * ppm
        _paste_wrap(im, timg, int(round(cx - tw / 2)), int(round(cy - th / 2)))
    return im


def tire_decal(cv, name, sd, cy, cz, r_band, xmin, r_top, r_bot, img):
    """Annular sidewall decal spec for Canvas._ring (see paint.py)."""
    return dict(name=name, ring=True, sd=sd, cy=cy, cz=cz, r=tuple(r_band), xmin=xmin,
                r_top=r_top, r_bot=r_bot, img=img, flat=True)


FRONT_C = (0.08565, 0.34285)     # (cy, cz) left/front wheel axis
REAR_C = (0.08595, -0.35505)


def build_tire_imgs():
    fr = img_tire_ring(0.0730, 0.0920, 0.0580, rc=0.0727, small_rc=0.0713)
    rr = img_tire_ring(0.0755, 0.0945, 0.0600, rc=0.0751, small_rc=0.0737)
    return fr, rr


# ---------------------------------------------------------------- build all
def build(cv):
    ds = []

    # ============ 1) cleanup covers (erase old AI gibberish BEFORE decals go on top)
    # robust livery-aware de-noise on the big top surfaces (keeps pure orange / carbon, refills ink pixels)
    PAD_KNOTS = [(-0.035, 0.066), (-0.010, 0.069), (0.000, 0.076), (0.020, 0.084), (0.040, 0.085), (0.130, 0.085), (0.145, 0.092)]
    FORCE_ENG = [dict(knots=PAD_KNOTS, z=(-0.035, 0.145), xmax=0.157),                        # cockpit side pads
                 dict(knots=[(-0.444, 0.0), (-0.396, 0.0)], z=(-0.444, -0.396), xmax=0.100)]  # rear deck under wing
    ds.append(inpaint_top(cv, "cover_top_eng", -0.155, 0.155, -0.447, 0.232, ndot=0.08, ymin=0.085, ymax=0.30, cell=0.0045,
                          force_pad=FORCE_ENG))
    FORCE_NOSE = [dict(knots=[(0.160, 0.0648), (0.180, 0.0632), (0.204, 0.0602), (0.223, 0.0585), (0.260, 0.0552), (0.290, 0.0532), (0.315, 0.0520)],
                       z=(0.160, 0.315), inside=True)]
    ds.append(inpaint_top(cv, "cover_top_nose", -0.125, 0.125, 0.160, 0.530, ndot=-0.20, ymin=0.05, ymax=0.30, cell=0.004, blue=True,
                          force_pad=FORCE_NOSE))
    ds.append(inpaint_top(cv, "cover_top_rw", -0.142, 0.142, -0.542, -0.442, ndot=0.20, ymin=0.16, ymax=0.25, cell=0.0035))
    ds.append(top_cover(cv, "clean_tip", 0.527, 0.633, 0.062, ndot=0.05, ymin=0.030, bg_nx=8, bg_ny=12, bg_filter="dark", depth0=0.045))
    ds.append(side_cover(cv, "clean_delrow_R", 1, 0.148, 0.179, -0.198, -0.070, ndot=-0.20, x0=0.078, depth0=0.022, bg_nx=4, bg_ny=10))
    for side, tag in ((-1, "L"), (1, "R")):
        ds.append(side_cover(cv, "clean_dpblue_" + tag, side, 0.110, 0.1475, 0.168, 0.294, ndot=-0.20, x0=0.055, depth0=0.018, bg_nx=5, bg_ny=12, bg_filter="blue"))
    ds.append(side_cover(cv, "clean_swR_up", 1, 0.112, 0.150, -0.045, 0.165, ndot=-0.20, x0=0.140, depth0=0.020, bg_nx=4, bg_ny=14, bg_filter="orange"))
    ds.append(side_cover(cv, "clean_swR_low", 1, 0.097, 0.113, 0.030, 0.120, ndot=-0.20, x0=0.140, depth0=0.020, bg_nx=3, bg_ny=10, bg_filter="dark"))

    # ============ 2) nose stack (top view, rows from cockpit to tip)
    ds.append(top_decal(cv, "nose_hilton", 0.2590, 0.060, 0.036, img_hilton(0.060, 0.036), ndot=0.45))
    ds.append(top_decal(cv, "nose_one", 0.3475, 0.032, 0.042, img_one(0.032, 0.042), ndot=0.45))
    ds.append(top_decal(cv, "nose_dell", 0.3855, 0.062, 0.017, img_dell_tech(0.062, 0.017), ndot=0.45))
    ds.append(top_decal(cv, "nose_deloitte", 0.4050, 0.056, 0.016, img_deloitte(0.056, 0.016), ndot=0.45))
    ds.append(top_decal(cv, "nose_webex", 0.4245, 0.050, 0.017, img_webex(0.050, 0.017), ndot=0.45))
    ds.append(top_decal(cv, "nose_rubrik", 0.4445, 0.048, 0.016, img_rubrik(0.048, 0.016), ndot=0.45))
    ds.append(top_decal(cv, "nose_dewalt", 0.4665, 0.044, 0.015, img_dewalt(0.044, 0.015), ndot=0.45))
    ds.append(top_decal(cv, "nose_pirelli", 0.4885, 0.040, 0.015, img_pirelli(0.040, 0.015), ndot=0.45))
    ds.append(top_decal(cv, "nose_tipstar", 0.5990, 0.032, 0.032, img_tipstar(0.032, 0.032), ndot=0.10, depth0=0.045, ymin=0.030))

    # ============ 3) front wing top orange panels: ONEflight
    ds.append(plane_decal(cv, "wing_L", (-0.1001, 0.0502, 0.5674), (0.931, -0.134, 0.341), (0.346, 0.016, -0.939),
                          0.128, 0.046, img_oneflight(0.128, 0.046), ndot=0.30, bg_nx=9, bg_ny=5))
    ds.append(plane_decal(cv, "wing_R", (0.1028, 0.0509, 0.5653), (0.949, 0.131, -0.289), (-0.295, -0.027, -0.956),
                          0.127, 0.046, img_oneflight(0.127, 0.046), ndot=0.30, bg_nx=9, bg_ny=5))
    # ============ 3b) rear wing top: full-width opaque livery (flap OKX blocks + "The New Money App")
    ds.append(top_decal(cv, "rw_top", -0.4855, 0.272, 0.077, img_rw_top(0.272, 0.077), xc=0.0, ndot=0.25, bg="keep", depth0=0.02, ymin=0.18))

    # ============ 4) side decals (left + right; right uses mirrored layout, glyphs stay readable)
    for side, tag in ((-1, "L"), (1, "R")):
        rev = side > 0
        ds.append(side_decal(cv, "gemini_" + tag, side, -0.150, 0.1895, 0.140, 0.040, 4.0, img_gemini(0.140, 0.040, rev), ndot=-0.20, x0=0.028, depth0=0.018))
        ds.append(side_decal(cv, "dellrow_" + tag, side, -0.223, 0.1395, 0.108, 0.029, 3.7, img_dell_tech(0.108, 0.029), ndot=-0.20, x0=0.067, depth0=0.023))
        ds.append(side_decal(cv, "deloitterow_" + tag, side, -0.115, 0.1575, 0.095, 0.025, 3.7, img_deloitte(0.095, 0.025), ndot=-0.20, x0=0.072, depth0=0.019))
        ds.append(side_decal(cv, "allwyn_" + tag, side, -0.113, 0.2255, 0.094, 0.023, 5.0, img_allwyn(0.094, 0.023), ndot=-0.20, x0=0.021, depth0=0.011))
        ds.append(side_decal(cv, "sweep_" + tag, side, 0.053, 0.1255, 0.190, 0.028, 13.0, img_sweep(0.190, 0.028, rev), ndot=-0.20, x0=0.147, depth0=0.017))
        ds.append(side_decal(cv, "dpworld_" + tag, side, 0.227, 0.124, 0.110, 0.030, 6.0, img_dpworld(0.110, 0.030, rev), ndot=-0.20, x0=0.060, depth0=0.021))
        ds.append(side_decal(cv, "endplate_" + tag, side, 0.521, 0.0725, 0.084, 0.056, 0.0, img_endplate(0.084, 0.056), ndot=-0.20, x0=0.179, depth0=0.008, bg=None))
        # sits on the nose side wall only (|x|~0.052..0.062); stays clear of the nose top edge so glyph tops can't spill
        ds.append(side_decal(cv, "richardmille_" + tag, side, 0.215, 0.1575, 0.076, 0.013, 8.0, img_richard_mille(0.076, 0.013), ndot=-0.20, x0=0.058, depth0=0.0065))
        ds.append(side_decal(cv, "dropbox_" + tag, side, -0.4525, 0.1905, 0.140, 0.030, 1.0, img_dropbox(0.140, 0.030, rev), ndot=-0.20, x0=0.138, depth0=0.020))

    # ============ 5) tire sidewalls: erase blurry old ring text, paint crisp PIRELLI / P ZERO (outer faces only)
    tire_fr, tire_rr = build_tire_imgs()
    for side, tag in ((-1, "L"), (1, "R")):
        ds.append(tire_decal(cv, "tire_f" + tag, side, FRONT_C[0], FRONT_C[1], (0.0615, 0.0848), 0.2035,
                             0.0920, 0.0580, tire_fr))
        ds.append(tire_decal(cv, "tire_r" + tag, side, REAR_C[0], REAR_C[1], (0.0625, 0.0876), 0.2030,
                             0.0945, 0.0600, tire_rr))

    return ds
