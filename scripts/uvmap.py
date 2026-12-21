"""uvmap.py - rasterize the UV atlas into per-texel world-space lookup maps.

For every atlas texel (pixel centre) covered by a UV triangle store:
  pos.npy (N,N,3) float32  world position
  nrm.npy (N,N,3) float32  world normal
  tri.npy (N,N)   int32    triangle index (-1 = empty texel)

This is what makes 3D-projected repainting possible: any atlas pixel can be queried for its 3D location,
independent of how fragmented / mirrored the UV layout is.

Output dir: <work>/uvmaps (size 4096) or <work>/uvmaps_<size>.
CLI:  python uvmap.py [--size 4096] [--glb path] [--out dir] [--force]
API:  load(size=4096, root=None, glb=None, out=None) -> (pos, nrm, tri)
"""
import os
import sys
import time

import numpy as np

import glbio


def _uvdir(size, root=None, glb=None, out=None):
    if out:
        os.makedirs(out, exist_ok=True)
        return out
    root, _ = glbio.paths(root, glb)
    d = os.path.join(glbio.work_dir(root), "uvmaps" if size == 4096 else "uvmaps_%d" % size)
    os.makedirs(d, exist_ok=True)
    return d


def build(size=4096, root=None, glb=None, out=None, verbose=True):
    pos, nrm, uv, idx = glbio.geometry(glb=glb)
    N = int(size)
    out = _uvdir(N, root, glb, out)
    posmap = np.zeros((N, N, 3), np.float32)
    nrmmap = np.zeros((N, N, 3), np.float32)
    trimap = np.full((N, N), -1, np.int32)

    u = uv[:, 0] * N
    v = uv[:, 1] * N
    U, V, P, NR = u[idx], v[idx], pos[idx], nrm[idx]
    M = len(idx)
    t0 = time.time()
    # small triangles first, larger ones overwrite on overlap
    area = np.abs((U[:, 1] - U[:, 0]) * (V[:, 2] - V[:, 0]) - (U[:, 2] - U[:, 0]) * (V[:, 1] - V[:, 0]))
    order = np.argsort(area)
    for k in order:
        ux, vy = U[k], V[k]
        x0, x1 = int(np.floor(ux.min())), int(np.ceil(ux.max()))
        y0, y1 = int(np.floor(vy.min())), int(np.ceil(vy.max()))
        if x1 <= x0:
            x1 = x0 + 1
        if y1 <= y0:
            y1 = y0 + 1
        x0, y0 = max(x0, 0), max(y0, 0)
        x1, y1 = min(x1, N), min(y1, N)
        if x0 >= x1 or y0 >= y1:
            continue
        xs = np.arange(x0, x1, dtype=np.float32) + 0.5
        ys = np.arange(y0, y1, dtype=np.float32) + 0.5
        gx, gy = np.meshgrid(xs, ys)
        ax, ay = ux[0], vy[0]
        bx, by = ux[1], vy[1]
        cx, cy = ux[2], vy[2]
        den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(den) < 1e-12:
            continue
        w0 = ((by - cy) * (gx - cx) + (cx - bx) * (gy - cy)) / den
        w1 = ((cy - ay) * (gx - cx) + (ax - cx) * (gy - cy)) / den
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -0.03) & (w1 >= -0.03) & (w2 >= -0.03)      # slight dilation closes sampling cracks
        if not inside.any():
            continue
        ii = np.nonzero(inside)
        ry = ii[0] + y0
        rx = ii[1] + x0
        b0 = w0[ii].astype(np.float32)[:, None]
        b1 = w1[ii].astype(np.float32)[:, None]
        b2 = w2[ii].astype(np.float32)[:, None]
        p, n = P[k], NR[k]
        posmap[ry, rx] = b0 * p[0] + b1 * p[1] + b2 * p[2]
        nrmmap[ry, rx] = b0 * n[0] + b1 * n[1] + b2 * n[2]
        trimap[ry, rx] = k
        if verbose and k % 100000 == 0:
            print("tri", k, "%.1fs" % (time.time() - t0), flush=True)

    np.save(os.path.join(out, "pos.npy"), posmap)
    np.save(os.path.join(out, "nrm.npy"), nrmmap)
    np.save(os.path.join(out, "tri.npy"), trimap)
    cov = float((trimap >= 0).mean())
    print("uvmap done %.1fs size=%d coverage=%.1f%% -> %s" % (time.time() - t0, N, cov * 100, out))
    return out, cov


def load(size=4096, root=None, glb=None, out=None, force=False):
    out = _uvdir(size, root, glb, out) if (root or glb or out or force) else None
    if out is None:
        root, glb = glbio.paths(None, None)
        out = _uvdir(size, root, glb)
    files = [os.path.join(out, f) for f in ("pos.npy", "nrm.npy", "tri.npy")]
    ok = all(os.path.exists(f) for f in files) and np.load(files[2], mmap_mode="r").shape[0] == int(size)
    if force or not ok:
        build(size=size, root=root, glb=glb, out=out)
    return np.load(files[0]), np.load(files[1]), np.load(files[2])


if __name__ == "__main__":
    argv = sys.argv[1:]

    def opt(name, default=None):
        return argv[argv.index(name) + 1] if name in argv else default

    sz = int(opt("--size", "4096"))
    if "--out" in argv:
        build(size=sz, glb=opt("--glb"), out=opt("--out"), verbose=True)
    else:
        build(size=sz, root=opt("--dir"), glb=opt("--glb"), verbose=True)
