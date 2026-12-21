"""atlas_painter.py - 3D-projected decal painter for a GLB baseColor + normal atlas.

Why: image-to-3D atlases are fragmented, overlapping and mirrored - editing them in 2D is hopeless.
Fix: rasterize the UV layout back to world space (uvmap.py), author every decal / cleanup as a flat RGBA
artwork in a local 2D plane (origin, xdir, ydir, normal), then alpha-blend it onto exactly the atlas texels
that physically lie inside that 3D oriented box.

A decal "spec" is a plain dict consumed by AtlasPainter.paint():
  common:  name, origin, xdir, ydir, normal, w, h, depth, ndot, img (PIL RGBA | None), bg, flat,
           optional ymin/ymax/mfilter/bg_nx/bg_ny/bg_filter
  bg:      "auto" (median grid of the CURRENT painted buffer) | "keep" (keep what is already painted)
           | (r,g,b) solid | None (keep raw pristine pixels)
  special: {"inpaint": True, ...}  livery-aware de-noise (erase gibberish, keep orange/carbon/special hues)
           {"ring": True, ...}     annular band from a polar-unwrapped strip (tire sidewalls)
Projection helpers that BUILD these specs live in the project's decals.py (see references/decal_cookbook.md
and references/example_mcl40_decals.py).

CLI:
  python atlas_painter.py <decals.py> [--dir MODEL_DIR] [--glb in.glb] [--src basecolor.png] [--nrm normal.png]
                                       [--out out.glb] [--only a,b] [--dbg]
  python atlas_painter.py --extract [--dir MODEL_DIR] [--glb in.glb]
  python atlas_painter.py --probe   --dir MODEL_DIR            # print bbox + axis reminders from the model
"""
import os
import sys
import time

import numpy as np
from PIL import Image

import glbio
import uvmap

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


class AtlasPainter:
    def __init__(self, root=None, glb=None, src=None, nrm=None, work=None, size=None):
        self.root, self.glb = glbio.paths(root, glb)
        self.work = work or glbio.work_dir(self.root)
        src = src or self._first_existing(["src_basecolor.png", "src_basecolor.jpg"])
        nrm = nrm or self._first_existing(["src_normal.png", "src_normal.jpg"])
        if src is None or nrm is None:
            glbio.extract_textures(self.root, self.glb, self.work)
            src = src or self._first_existing(["src_basecolor.png", "src_basecolor.jpg"])
            nrm = nrm or self._first_existing(["src_normal.png", "src_normal.jpg"])
        if src is None or nrm is None:
            raise FileNotFoundError("missing pristine basecolor/normal atlas; pass src=..., nrm=... explicitly")
        self.src_path, self.nrm_path = src, nrm
        t0 = time.time()
        self.src = np.asarray(Image.open(src).convert("RGB"), dtype=np.float32)   # pristine reference
        self.arr = self.src.copy()                                               # current painted buffer
        self.H, self.W = self.src.shape[:2]
        self.nrmap = np.asarray(Image.open(nrm).convert("RGB"), dtype=np.uint8).copy()
        assert self.nrmap.shape[:2] == (self.H, self.W), (self.nrmap.shape, self.src.shape)
        self.pos, self.nrm, self.tri = uvmap.load(size=int(size or self.W), root=self.root, glb=self.glb)
        assert self.pos.shape[:2] == (self.H, self.W), \
            "uvmap is %s but atlas is %dx%d - rebuild uvmap with --size %d" % (self.pos.shape[:2], self.W, self.H, self.W)
        self.valid = self.tri >= 0
        print("painter loaded %.1fs: atlas %dx%d, uv coverage %.1f%%" % (
            time.time() - t0, self.W, self.H, self.valid.mean() * 100))

    def _first_existing(self, names):
        for n in names:
            p = os.path.join(self.work, n)
            if os.path.exists(p):
                return p
        return None

    # ------------------------------------------------------------------ projection mask
    def mask_for(self, d):
        p, n = self.pos, self.nrm
        org = np.array(d["origin"], dtype=np.float32)
        X = np.array(d["xdir"], dtype=np.float32)
        Y = np.array(d["ydir"], dtype=np.float32)
        N = np.array(d["normal"], dtype=np.float32)
        N = N / np.linalg.norm(N)
        rel = p - org
        c = rel[..., 0] * N[0] + rel[..., 1] * N[1] + rel[..., 2] * N[2]
        a = rel[..., 0] * X[0] + rel[..., 1] * X[1] + rel[..., 2] * X[2]
        b = rel[..., 0] * Y[0] + rel[..., 1] * Y[1] + rel[..., 2] * Y[2]
        w, h = d["w"], d["h"]
        m = self.valid & (np.abs(c) <= d.get("depth", 0.03)) & (a >= 0) & (a < w) & (b >= 0) & (b < h)
        ndot = n[..., 0] * N[0] + n[..., 1] * N[1] + n[..., 2] * N[2]
        m &= ndot >= d.get("ndot", 0.0)
        if d.get("ymin") is not None:
            m &= p[..., 1] >= d["ymin"]
        if d.get("ymax") is not None:
            m &= p[..., 1] <= d["ymax"]
        return m, a, b

    # ------------------------------------------------------------------ paint one spec
    def paint(self, d, dbg=False, dbg_dir=None):
        if d.get("inpaint"):
            return self._inpaint(d)
        if d.get("ring"):
            return self._ring(d)
        m, a, b = self.mask_for(d)
        mf = d.get("mfilter")
        if mf:
            s = self.src
            r_, g_, b_ = s[..., 0], s[..., 1], s[..., 2]
            if mf == "warm":
                m &= ((r_ - b_) > 22) & (r_ > 45) & (g_ > 25)
            elif mf == "cool":
                m &= ((r_ - b_) < 20) & ((g_ - b_) < 28)
            print("      [mfilter %s] -> %d texels" % (mf, int(m.sum())))
        cnt = int(m.sum())
        if cnt == 0:
            print("!! %-16s EMPTY MASK (check origin/xdir/ydir/depth/ndot)" % d["name"])
            return
        w, h = d["w"], d["h"]
        # flatten tangent-space normal relief inside the region -> removes embossed ghost glyphs
        if d.get("flat", True):
            self.nrmap[m] = (128, 128, 255)
        bg = d.get("bg", "auto")
        if bg == "auto":
            base = self._auto_bg(m, a, b, w, h, nx=d.get("bg_nx", 7), ny=d.get("bg_ny", 5), flt=d.get("bg_filter"))
        elif bg is None:
            base = self.src[m]
        elif bg == "keep":
            base = self.arr[m].copy()
        else:
            base = np.broadcast_to(np.array(bg, dtype=np.float32), (cnt, 3))
        # ---- pure background cleanup (no artwork)
        if d.get("img") is None:
            self.arr[m] = np.clip(base, 0, 255)
            ys, xs = np.nonzero(m)
            print("   %-16s COVER  texels=%6d  bbox=u[%d..%d] v[%d..%d]" % (
                d["name"], cnt, xs.min(), xs.max(), ys.min(), ys.max()))
            if dbg:
                self._save_dbg(d["name"], xs, ys, dbg_dir)
            return
        IW, IH = d["img"].size
        f = np.asarray(d["img"], dtype=np.float32)  # (IH, IW, 4)
        fx = a[m] / w * IW - 0.5
        fy = b[m] / h * IH - 0.5
        x0 = np.floor(fx).astype(np.int32)
        y0 = np.floor(fy).astype(np.int32)
        tx = (fx - x0)[:, None]
        ty = (fy - y0)[:, None]

        def samp(ix, iy):
            np.clip(ix, 0, IW - 1, out=ix)
            np.clip(iy, 0, IH - 1, out=iy)
            return f[iy, ix]

        c00, c10 = samp(x0, y0), samp(x0 + 1, y0)
        c01, c11 = samp(x0, y0 + 1), samp(x0 + 1, y0 + 1)
        dec = (c00 * (1 - tx) + c10 * tx) * (1 - ty) + (c01 * (1 - tx) + c11 * tx) * ty
        alpha = dec[:, 3:4] / 255.0
        self.arr[m] = np.clip(base * (1 - alpha) + dec[:, :3] * alpha, 0, 255)
        ys, xs = np.nonzero(m)
        print("   %-16s texels=%6d  bbox=u[%d..%d] v[%d..%d]" % (d["name"], cnt, xs.min(), xs.max(), ys.min(), ys.max()))
        if dbg:
            self._save_dbg(d["name"], xs, ys, dbg_dir)

    def _save_dbg(self, name, xs, ys, dbg_dir=None):
        pad = 20
        x0_, x1_ = max(0, xs.min() - pad), min(self.W, xs.max() + pad)
        y0_, y1_ = max(0, ys.min() - pad), min(self.H, ys.max() + pad)
        out = os.path.join(dbg_dir or self.work, "dbg_%s.png" % name)
        Image.fromarray(self.arr[y0_:y1_, x0_:x1_].astype(np.uint8)).save(out)
        return out

    # ------------------------------------------------------------------ annular band (tires)
    def _ring(self, d):
        """Paint an annular band from a polar-unwrapped artwork strip.
        Strip: x = angle clockwise from top as seen from outside (-pi..pi, wraps), y = radius (row 0 = r_top).
        Old ink inside the band is replaced by a rubber shading field estimated from clean dark-neutral rubber
        pixels (median on a phi x r grid -> diffuse -> 3x3 smooth -> bilinear); artwork is alpha-blended on top;
        the normal map inside the band is flattened so old embossed lettering disappears."""
        p = self.pos
        sd, cy, cz = d["sd"], d["cy"], d["cz"]
        r0, r1 = d["r"]
        dy = p[..., 1] - cy
        dz = p[..., 2] - cz
        r = np.sqrt(dy * dy + dz * dz)
        phi = np.arctan2(-sd * dz, dy)                      # 0 at top, + clockwise seen from outside
        m = self.valid & (p[..., 0] * sd >= d["xmin"]) & (r >= r0) & (r <= r1)
        cnt = int(m.sum())
        if cnt == 0:
            print("!! %-16s EMPTY MASK" % d["name"])
            return
        ys, xs = np.nonzero(m)
        av, rv = phi[m], r[m]
        src = self.src[m]
        lum = 0.3 * src[:, 0] + 0.6 * src[:, 1] + 0.1 * src[:, 2]
        spread = src.max(axis=1) - src.min(axis=1)
        clean = (lum < 105) & (spread < 30)                  # dark neutral rubber only (no white ink / AA fringe)

        NA, NR = 24, 10
        ia = np.clip(((av + np.pi) / (2 * np.pi) * NA).astype(np.int32), 0, NA - 1)
        ir = np.clip(((rv - r0) / (r1 - r0) * NR).astype(np.int32), 0, NR - 1)
        cid = ir * NA + ia
        G = np.zeros((NR, NA, 3), dtype=np.float64)
        K = np.zeros((NR, NA), dtype=bool)
        idx = np.nonzero(clean)[0]
        if len(idx) == 0:
            print("!! %-16s no clean rubber pixels (adjust clean thresholds)" % d["name"])
            return
        c = cid[idx]
        order = np.argsort(c, kind="stable")
        cs, ix = c[order], idx[order]
        cuts = np.flatnonzero(np.diff(cs)) + 1
        for grp in np.split(ix, cuts):                       # fast group-by via sorted split
            c_ = int(cid[grp[0]])
            G[c_ // NA, c_ % NA] = np.median(src[grp], axis=0)
            K[c_ // NA, c_ % NA] = True
        for _ in range(60):                                  # diffuse into empty cells (phi wraps around)
            if K.all():
                break
            S = np.zeros_like(G)
            C = np.zeros((NR, NA))
            for dr, da in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                rr = np.clip(np.arange(NR) + dr, 0, NR - 1)
                aa = (np.arange(NA) + da) % NA
                kk = K[rr][:, aa]
                S += G[rr][:, aa] * kk[..., None]
                C += kk
            fill = (~K) & (C > 0)
            if not fill.any():
                break
            G[fill] = S[fill] / C[fill][:, None]
            K |= fill
        Gp = np.pad(G, ((1, 1), (1, 1), (0, 0)), mode="edge")
        Gp[:, 0] = Gp[:, -2]
        Gp[:, -1] = Gp[:, 1]
        Gs = np.zeros_like(G)
        for dr in range(3):
            for da in range(3):
                Gs += Gp[dr:dr + NR, da:da + NA]
        Gs /= 9.0
        fa = ((av + np.pi) / (2 * np.pi) * NA - 0.5) % NA
        fr = np.clip((rv - r0) / (r1 - r0) * NR - 0.5, 0, NR - 1)
        a0 = np.floor(fa).astype(np.int32)
        a1 = (a0 + 1) % NA
        r_0 = np.minimum(np.floor(fr).astype(np.int32), NR - 1)
        r_1 = np.minimum(r_0 + 1, NR - 1)
        ta = (fa - a0)[:, None]
        tr = (fr - r_0)[:, None]
        base = ((Gs[r_0, a0] * (1 - ta) + Gs[r_0, a1] * ta) * (1 - tr)
                + (Gs[r_1, a0] * (1 - ta) + Gs[r_1, a1] * ta) * tr)

        img = np.asarray(d["img"], dtype=np.float32)
        IH, IW = img.shape[:2]
        r_top, r_bot = d["r_top"], d["r_bot"]
        u = ((av + np.pi) / (2 * np.pi) * IW) % IW - 0.5     # wrap horizontally
        v = np.clip((r_top - rv) / (r_top - r_bot) * (IH - 1), 0, IH - 1)
        u0 = np.floor(u).astype(np.int32)
        u1 = (u0 + 1) % IW
        u0 %= IW
        v0 = np.floor(v).astype(np.int32)
        v1 = np.minimum(v0 + 1, IH - 1)
        tu = (u - np.floor(u))[:, None]
        tv = (v - v0)[:, None]
        dec = (img[v0, u0] * (1 - tu) + img[v0, u1] * tu) * (1 - tv) + (img[v1, u0] * (1 - tu) + img[v1, u1] * tu) * tv
        alpha = dec[:, 3:4] / 255.0
        self.arr[m] = np.clip(base * (1 - alpha) + dec[:, :3] * alpha, 0, 255)
        if d.get("flat", True):
            self.nrmap[m] = (128, 128, 255)
        print("   %-16s RING   texels=%6d  r[%.4f..%.4f]  rubber-base lum=%.0f  bbox=u[%d..%d] v[%d..%d]" % (
            d["name"], cnt, rv.min(), rv.max(), float(base.mean()), xs.min(), xs.max(), ys.min(), ys.max()))

    # ------------------------------------------------------------------ livery-aware de-noise
    def _inpaint(self, d):
        """Erase old gibberish in a region: keep only 'pure' pixels (clean livery orange / neutral carbon /
        special hues like lime or blue) and refill every other (ink / anti-aliased) pixel from a smoothly
        diffused per-class colour field. Class (orange vs carbon) per texel = bilinear-sampled orange-evidence
        fraction on a fine grid, so black ink lying on orange is repainted orange while carbon weave survives."""
        m, a, b = self.mask_for(d)
        cnt = int(m.sum())
        if cnt == 0:
            print("!! %-16s EMPTY MASK" % d["name"])
            return
        w, h = d["w"], d["h"]
        cell = d.get("cell", 0.004)          # coarse grid for colour fields (world units per cell)
        cellf = d.get("cellf", 0.0015)       # fine grid for the class contour
        ys, xs = np.nonzero(m)
        cols = self.src[m]
        r, g, bl = cols[:, 0], cols[:, 1], cols[:, 2]
        lum = 0.3 * r + 0.6 * g + 0.1 * bl
        good_or = (r > 175) & (g > 78) & (bl < 85) & ((r - bl) > 110) & ((r - g) > 52)
        neutral = (np.abs(r - bl) <= 16) & (np.abs(g - bl) <= 16)
        good_dk = neutral & (lum < 175) & ~good_or
        lgreen = (g > 140) & (bl < 110) & (g >= r - 25) & (r > 120)
        blue = (bl > r + 35) & (bl > g + 16) & (bl > 95)
        special = lgreen.copy()
        if d.get("blue", False):
            special |= blue
        av, bv = a[m], b[m]

        def box(A, k=5):
            p = k // 2
            Ap = np.pad(A, ((p, p), (p, p)) + ((0, 0),) * (A.ndim - 2), mode="edge")
            S = np.zeros_like(A)
            ny_, nx_ = A.shape[0], A.shape[1]
            for dy in range(k):
                for dx in range(k):
                    S += Ap[dy:dy + ny_, dx:dx + nx_]
            return S

        # fine grid: orange-livery evidence fraction -> smooth contour per texel
        FX = max(2, int(round(w / cellf)))
        FY = max(2, int(round(h / cellf)))
        fx_ = np.clip((av / w * FX).astype(np.int32), 0, FX - 1)
        fy_ = np.clip((bv / h * FY).astype(np.int32), 0, FY - 1)
        fid = fy_ * FX + fx_
        ev = (((r - bl) > 45) & (r > 95) & (g > 45) & ~special) | good_or
        n_ev = np.bincount(fid, weights=ev.astype(np.float64), minlength=FX * FY).reshape(FY, FX)
        n_tot = np.bincount(fid, minlength=FX * FY).astype(np.float64).reshape(FY, FX)
        se = box(n_ev, d.get("kf", 11))
        st = box(n_tot, d.get("kf", 11))
        F = (se / np.maximum(st, 1e-9)).astype(np.float32)
        gx = np.clip(av / w * FX - 0.5, 0, FX - 1)
        gy = np.clip(bv / h * FY - 0.5, 0, FY - 1)
        ix0 = np.clip(np.floor(gx).astype(np.int32), 0, FX - 1)
        ix1 = np.clip(ix0 + 1, 0, FX - 1)
        iy0 = np.clip(np.floor(gy).astype(np.int32), 0, FY - 1)
        iy1 = np.clip(iy0 + 1, 0, FY - 1)
        tx, ty = gx - ix0, gy - iy0
        Ft = (F[iy0, ix0] * (1 - tx) + F[iy0, ix1] * tx) * (1 - ty) + (F[iy1, ix0] * (1 - tx) + F[iy1, ix1] * tx) * ty
        thr = d.get("thr", 0.30)
        class_or = Ft > thr
        fps = d.get("force_pad") or []
        if fps:                              # geometric override where evidence is too low (dense text areas)
            pm = self.pos[m]
            xm, zm = pm[:, 0], pm[:, 2]
            for fp in (fps if isinstance(fps, list) else [fps]):
                kz = np.array([k[0] for k in fp["knots"]])
                kx = np.array([k[1] for k in fp["knots"]])
                xl = np.interp(zm, kz, kx)
                if fp.get("inside"):
                    inpad = (zm >= fp["z"][0]) & (zm <= fp["z"][1]) & (np.abs(xm) <= xl)
                else:
                    inpad = (zm >= fp["z"][0]) & (zm <= fp["z"][1]) & (np.abs(xm) >= xl) & (np.abs(xm) <= fp.get("xmax", 0.155))
                class_or |= inpad

        # coarse grid: per-class median colours, diffused over empty cells, lightly smoothed
        NX = max(2, int(round(w / cell)))
        NY = max(2, int(round(h / cell)))
        cx = np.clip((av / w * NX).astype(np.int32), 0, NX - 1)
        cy = np.clip((bv / h * NY).astype(np.int32), 0, NY - 1)
        cellid = cy * NX + cx

        def grid_of(sel):
            G = np.zeros((NY, NX, 3), dtype=np.float64)
            K = np.zeros((NY, NX), dtype=bool)
            if not sel.any():
                return G, K
            idx = np.nonzero(sel)[0]
            c = cellid[idx]
            order = np.argsort(c, kind="stable")
            cs, ix = c[order], idx[order]
            cuts = np.flatnonzero(np.diff(cs)) + 1
            for grp in np.split(ix, cuts):
                cid = int(cellid[grp[0]])
                G[cid // NX, cid % NX] = np.median(cols[grp], axis=0)
                K[cid // NX, cid % NX] = True
            return G, K

        def diffuse(G, K, iters=600):
            G = G.copy()
            K = K.copy()
            for _ in range(iters):
                if K.all():
                    break
                Gp = np.pad(G * K[..., None], ((1, 1), (1, 1), (0, 0)))
                Kp = np.pad(K.astype(np.float64), ((1, 1), (1, 1)))
                S = Gp[0:NY, 1:NX + 1] + Gp[2:NY + 2, 1:NX + 1] + Gp[1:NY + 1, 0:NX] + Gp[1:NY + 1, 2:NX + 2]
                C = Kp[0:NY, 1:NX + 1] + Kp[2:NY + 2, 1:NX + 1] + Kp[1:NY + 1, 0:NX] + Kp[1:NY + 1, 2:NX + 2]
                new = (~K) & (C > 0)
                G[new] = S[new] / C[new][:, None]
                K |= new
            return G, K

        def smooth(G, k=3, passes=2):
            for _ in range(passes):
                G = box(G, k) / (k * k)
            return G

        G_or, K_or = grid_of(good_or & ~special)
        G_dk, K_dk = grid_of(good_dk & ~special)
        if K_or.sum() == 0 or K_dk.sum() == 0:
            print("!! %s: missing class evidence (or=%d dk=%d)" % (d["name"], int(K_or.sum()), int(K_dk.sum())))
        G_or, K_or = diffuse(G_or, K_or)
        G_dk, K_dk = diffuse(G_dk, K_dk)
        G_or = smooth(G_or, 5, 3)
        G_dk = smooth(G_dk, 3, 2)
        gx2 = np.clip(av / w * NX - 0.5, 0, NX - 1)
        gy2 = np.clip(bv / h * NY - 0.5, 0, NY - 1)

        def bilin(G):
            jx0 = np.clip(np.floor(gx2).astype(np.int32), 0, NX - 1)
            jx1 = np.clip(jx0 + 1, 0, NX - 1)
            jy0 = np.clip(np.floor(gy2).astype(np.int32), 0, NY - 1)
            jy1 = np.clip(jy0 + 1, 0, NY - 1)
            ux = (gx2 - jx0)[:, None]
            uy = (gy2 - jy0)[:, None]
            return (G[jy0, jx0] * (1 - ux) + G[jy0, jx1] * ux) * (1 - uy) + (G[jy1, jx0] * (1 - ux) + G[jy1, jx1] * ux) * uy

        fill = np.where(class_or[:, None], bilin(G_or), bilin(G_dk))
        # orange zones: repaint every non-special texel with the clean orange field (erases all old ink)
        # carbon zones: refill only non-carbon texels (keeps carbon weave texture intact)
        bad = np.where(class_or, ~special, ~(good_dk | special))
        arr_m = self.arr[m]
        arr_m[bad] = np.clip(fill[bad], 0, 255)
        self.arr[m] = arr_m
        if d.get("flat", True):
            self.nrmap[ys, xs] = (128, 128, 255)
        print("   %-16s INPAINT texels=%6d orange=%.0f%% replaced=%6d (%.0f%%) bbox=u[%d..%d] v[%d..%d]" % (
            d["name"], cnt, 100.0 * class_or.mean(), int(bad.sum()), 100.0 * bad.mean(), xs.min(), xs.max(), ys.min(), ys.max()))

    # ------------------------------------------------------------------ median-grid background
    def _auto_bg(self, m, a, b, w, h, nx=7, ny=5, flt=None):
        """Coarse median grid over the decal region -> bilinear upsample (removes old text, keeps shading).
        flt: None | 'dark' | 'orange' | 'notwhite' | 'blue'. Always samples the CURRENT painted buffer
        (self.arr), so earlier cleanup layers are respected - never the raw pristine atlas."""
        src = self.arr
        av, bv, col = a[m], b[m], src[m]
        keep = np.ones(len(col), dtype=bool)
        if flt == "dark":
            keep = (col[:, 0] < 125) & ((col[:, 0] - col[:, 2]) < 28)
        elif flt == "orange":
            keep = (col[:, 0] > 150) & (col[:, 2] < 130) & ((col[:, 0] - col[:, 2]) > 60)
        elif flt == "notwhite":
            lum = 0.3 * col[:, 0] + 0.6 * col[:, 1] + 0.1 * col[:, 2]
            keep = ~((lum > 165) & ((col.max(axis=1) - col.min(axis=1)) < 45))
        elif flt == "blue":
            keep = (col[:, 2] > 70) & ((col[:, 2] - col[:, 0]) > 35)
        gmed = np.median(col[keep], axis=0) if (flt is not None and keep.any()) else None
        # group-by via stable sort (fast even for 100k+ texels)
        cx = np.clip((av / w * nx).astype(np.int32), 0, nx - 1)
        cy = np.clip((bv / h * ny).astype(np.int32), 0, ny - 1)
        cell = cy * nx + cx
        grid = np.zeros((ny * nx, 3), dtype=np.float32)
        gavail = np.zeros(ny * nx, dtype=bool)
        idx = np.arange(len(col))
        sel = idx[keep]
        if len(sel):
            csel = cell[sel]
            order = np.argsort(csel, kind="stable")
            cs, ix = csel[order], sel[order]
            cuts = np.flatnonzero(np.diff(cs)) + 1
            for grp in np.split(ix, cuts):
                if len(grp) < 3:
                    continue
                grid[cell[grp[0]]] = np.median(col[grp], axis=0)
                gavail[cell[grp[0]]] = True
        if gmed is not None:
            grid[~gavail] = gmed
            gavail[:] = True
        elif not gavail.all():                # sparse cells: global median of whatever is there
            c_all = cell
            order = np.argsort(c_all, kind="stable")
            cs, ix = c_all[order], idx[order]
            cuts = np.flatnonzero(np.diff(cs)) + 1
            for grp in np.split(ix, cuts):
                c_ = cell[grp[0]]
                if not gavail[c_]:
                    grid[c_] = np.median(col[grp], axis=0)
                    gavail[c_] = True
            if not gavail.all():
                grid[~gavail] = np.median(col, axis=0)
            print("      (auto_bg %s: some cells sparse -> global median fill)" % flt)
        G = grid.reshape(ny, nx, 3)
        gx = av / w * nx - 0.5
        gy = bv / h * ny - 0.5
        ix0 = np.clip(np.floor(gx).astype(np.int32), 0, nx - 1)
        iy0 = np.clip(np.floor(gy).astype(np.int32), 0, ny - 1)
        ix1 = np.clip(ix0 + 1, 0, nx - 1)
        iy1 = np.clip(iy0 + 1, 0, ny - 1)
        tx = np.clip(gx - ix0, 0, 1)[:, None]
        ty = np.clip(gy - iy0, 0, 1)[:, None]
        return (G[iy0, ix0] * (1 - tx) + G[iy0, ix1] * tx) * (1 - ty) + (G[iy1, ix0] * (1 - tx) + G[iy1, ix1] * tx) * ty

    # ------------------------------------------------------------------ save back into GLB
    def save(self, out_glb=None, tex_out=None, nrm_out=None, glb=None):
        glb = glb or self.glb
        # default output next to the source model: <root>/<MODEL>_work.glb (served as <MODEL>_work.glb by http.server)
        out_glb = out_glb or os.path.join(self.root, os.path.splitext(os.path.basename(glb))[0] + "_work.glb")
        tex_out = tex_out or os.path.join(self.work, "basecolor_painted.png")
        nrm_out = nrm_out or os.path.join(self.work, "normal_painted.png")
        Image.fromarray(np.clip(self.arr + 0.5, 0, 255).astype(np.uint8)).save(tex_out, compress_level=6)
        Image.fromarray(self.nrmap).save(nrm_out, compress_level=6)
        js, binc = glbio.load_glb(glb)
        idx = glbio.tex_indices(js)
        if "basecolor" not in idx or "normal" not in idx:
            raise RuntimeError("cannot locate basecolor/normal textures in material: %s" % idx)
        js, binc = glbio.replace_image(js, binc, idx["basecolor"], open(tex_out, "rb").read())
        js, binc = glbio.replace_image(js, binc, idx["normal"], open(nrm_out, "rb").read())
        total = glbio.save_glb(out_glb, js, binc)
        print("saved %s (%.1f MB) -> %s" % (out_glb, total / 1048576.0, os.path.basename(out_glb)))
        # self-check: re-open the written file and confirm the embedded images are our PNGs
        js2, b2 = glbio.load_glb(out_glb)
        idx2 = glbio.tex_indices(js2)
        ok = (idx2 == idx
              and len(glbio.image_bytes(js2, b2, idx2["basecolor"])) == os.path.getsize(tex_out)
              and len(glbio.image_bytes(js2, b2, idx2["normal"])) == os.path.getsize(nrm_out)
              and glbio.image_bytes(js2, b2, idx2["basecolor"])[:8] == b"\x89PNG\r\n\x1a\n")
        if not ok:
            raise RuntimeError("GLB self-check failed after save: %s" % out_glb)
        return out_glb


def run(decals_path, out_glb=None, only=None, dbg=False, painter=None, painter_kwargs=None, max_specs=None):
    """Import a decals.py module (must expose build(painter) -> list of specs), paint, save."""
    import importlib.util
    d = os.path.dirname(os.path.abspath(decals_path))
    if d not in sys.path:
        sys.path.insert(0, d)
    spec = importlib.util.spec_from_file_location("decals", decals_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cv = painter or AtlasPainter(**(painter_kwargs or {}))
    ds = mod.build(cv)
    print("specs:", len(ds))
    only = set(only) if only else None
    n = 0
    for i, dd in enumerate(ds):
        if only and dd["name"] not in only:
            continue
        print("[%d/%d] %s" % (i + 1, len(ds), dd["name"]))
        cv.paint(dd, dbg=dbg)
        n += 1
        if max_specs and n >= max_specs:
            print("(stopped after %d specs: --max)" % n)
            break
    return cv.save(out_glb)


def _probe(painter):
    p, n = painter.pos[painter.valid], painter.nrm[painter.valid]
    print("valid texels :", len(p), "(%.1f%% of atlas)" % (100.0 * len(p) / painter.valid.size))
    print("world bbox   : min", np.round(p.min(0), 4), "max", np.round(p.max(0), 4))
    print("axis reminder: inspect ortho renders to confirm which axis is nose / up / left;")
    print("               nose is usually +Z or -Z, up is +Y, left/right is -/+X.")


if __name__ == "__main__":
    argv = sys.argv[1:]

    def opt(name, default=None, flag=False):
        if name not in argv:
            return default
        return True if flag else argv[argv.index(name) + 1]

    root, glb_arg = opt("--dir"), opt("--glb")
    if "--extract" in argv:
        glbio.extract_textures(root, glb_arg)
        sys.exit(0)
    if "--probe" in argv:
        kw = {}
        if root:
            kw["root"] = root
        if glb_arg:
            kw["glb"] = glb_arg
        _probe(AtlasPainter(**kw))
        sys.exit(0)
    pos_args = [a for i, a in enumerate(argv) if not a.startswith("--") and (i == 0 or not argv[i - 1].startswith("--"))]
    if not pos_args:
        print(__doc__)
        sys.exit(1)
    kw = {}
    if root:
        kw["root"] = root
    if glb_arg:
        kw["glb"] = glb_arg
    if opt("--src"):
        kw["src"] = opt("--src")
    if opt("--nrm"):
        kw["nrm"] = opt("--nrm")
    only = opt("--only")
    run(pos_args[0], out_glb=opt("--out"), only=only.split(",") if only else None, dbg="--dbg" in argv,
        painter_kwargs=kw, max_specs=int(opt("--max", "0")) or None)
