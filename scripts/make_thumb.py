# -*- coding: utf-8 -*-
"""make_thumb.py - turn a magenta-background render into a clean 512x512 transparent PNG thumbnail.

Step: render the model in perspective with bg=ff00ff (render_dbg.html supports bg=<hex>), then:
  python make_thumb.py <render_magenta.png> <out_preview.png> [--size 512] [--margin 0.05]

Pipeline: key out magenta -> un-premultiply edge colours (no magenta halo) -> trim to content ->
pad to square with margin -> premultiplied LANCZOS resize -> straight-alpha RGBA.
"""
import sys

import numpy as np
from PIL import Image


def key_magenta(rgb, lo=36.0, hi=150.0):
    """rgb float (H,W,3) 0..255 -> RGBA uint8 with clean alpha edge."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    k = np.minimum(r, b) - g                       # 255 on pure magenta, <=0 on orange/white/black/blue-ish
    a = np.clip(1.0 - (k - lo) / (hi - lo), 0.0, 1.0)
    # un-premultiply against magenta (255,0,255): fg = (px - (1-a)*bg) / a
    bg = np.array([255.0, 0.0, 255.0], dtype=np.float32)
    af = np.maximum(a[..., None], 0.08)
    fg = np.clip((rgb - (1.0 - a[..., None]) * bg) / af, 0.0, 255.0)
    # where nearly transparent, bleed nothing (colour irrelevant), keep fg for edge texels
    a3 = a[..., None]
    out = np.concatenate([fg * a3, a3 * 255.0], axis=2)  # premultiplied RGBA float
    return out


def make_thumb(src, dst, size=512, margin=0.05):
    im = Image.open(src).convert("RGB")
    rgb = np.asarray(im, dtype=np.float32)
    pm = key_magenta(rgb)                         # premultiplied RGBA float 0..255
    a = pm[..., 3] > 16
    ys, xs = np.nonzero(a)
    if len(xs) == 0:
        raise SystemExit("nothing left after keying - was the background really ff00ff?")
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    crop = pm[y0:y1, x0:x1]
    h, w = crop.shape[:2]
    side = int(round(max(w, h) / (1.0 - 2 * margin)))
    canvas = np.zeros((side, side, 4), dtype=np.float32)
    oy, ox = (side - h) // 2, (side - w) // 2
    canvas[oy:oy + h, ox:ox + w] = crop
    # premultiplied resize (PIL RGBA resize treats channels independently; keep alpha-weighted colour)
    cw, ch = canvas.shape[1], canvas.shape[0]
    chans = [Image.fromarray(canvas[..., i].astype(np.float32), mode="F").resize((size, size), Image.LANCZOS) for i in range(4)]
    rs = np.stack([np.asarray(c, dtype=np.float32) for c in chans], axis=2)
    al = np.clip(rs[..., 3:4], 0.0, 255.0)
    rgb_out = np.where(al > 1.0, rs[..., :3] / np.maximum(al / 255.0, 1e-3), 0.0)
    # bleed edge colour into transparent texels (avoids dark/bright fringes when downscaled again)
    out = np.zeros((size, size, 4), dtype=np.uint8)
    out[..., :3] = np.clip(rgb_out, 0, 255).astype(np.uint8)
    out[..., 3] = np.clip(al[..., 0], 0, 255).astype(np.uint8)
    Image.fromarray(out, "RGBA").save(dst)
    print("saved %s (%dx%d RGBA, source crop %dx%d from %dx%d)" % (dst, size, size, w, h, im.size[0], im.size[1]))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opts = {a.split("=")[0]: a.split("=")[1] for a in sys.argv[1:] if a.startswith("--") and "=" in a}
    if len(args) < 2:
        print(__doc__)
        sys.exit(2)
    make_thumb(args[0], args[1], size=int(opts.get("--size", "512")), margin=float(opts.get("--margin", "0.05")))
