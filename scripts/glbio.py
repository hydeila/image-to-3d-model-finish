"""glbio.py - GLB read/write + geometry/texture helpers (numpy + PIL only).

Path resolution (all optional; pass args or set env vars):
  MODEL_DIR   project model folder containing <name>.glb and _work/   (default ./model)
  MODEL_GLB   explicit .glb path                                      (default $MODEL_DIR/$MODEL_NAME.glb)
  MODEL_NAME  model file stem                                         (default "model")

CLI:
  python glbio.py [--glb path]            # stats: verts/tris/bbox/uv/textures
  python glbio.py --extract [--glb path]  # dump pristine src_basecolor.png / src_normal.png / src_mr.png
"""
import json
import os
import struct
import sys

import numpy as np


def paths(model_dir=None, glb=None):
    root = model_dir or os.environ.get("MODEL_DIR") or os.path.join(os.getcwd(), "model")
    g = glb or os.environ.get("MODEL_GLB") or os.path.join(
        root, os.environ.get("MODEL_NAME", "model") + ".glb")
    return root, g


def work_dir(root=None):
    root = root or paths()[0]
    d = os.path.join(root, "_work")
    os.makedirs(d, exist_ok=True)
    return d


def load_glb(path=None):
    """Return (gltf_json_dict, bin_bytes). Validates magic/version and tolerates trailing padding."""
    path = path or paths()[1]
    data = open(path, "rb").read()
    if len(data) < 20:
        raise ValueError("file too small to be a GLB: %s (%d bytes)" % (path, len(data)))
    magic, ver, length = struct.unpack("<4sII", data[:12])
    if magic != b"glTF":
        raise ValueError("bad magic %r - not a GLB: %s" % (magic, path))
    if ver != 2:
        raise ValueError("unsupported glTF container version %d" % ver)
    if length != len(data):
        print("[warn] GLB header length %d != file size %d" % (length, len(data)), file=sys.stderr)
    off, chunks = 12, []
    while off + 8 <= len(data):
        clen, ctype = struct.unpack("<I4s", data[off:off + 8])
        chunks.append((ctype, data[off + 8:off + 8 + clen]))
        off += 8 + clen
    js = json.loads(chunks[0][1].decode("utf-8"))
    binc = chunks[1][1] if len(chunks) > 1 else b""
    return js, binc


def save_glb(path, js, binc):
    """Write GLB v2 with JSON+BIN chunks, 4-byte aligned; fixes buffers[0].byteLength BEFORE encoding JSON."""
    bb = bytearray(binc)
    while len(bb) % 4:
        bb.append(0)
    js["buffers"][0]["byteLength"] = len(bb)
    jb = json.dumps(js, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    while len(jb) % 4:
        jb += b" "
    total = 12 + 8 + len(jb) + 8 + len(bb)
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, total))
        f.write(struct.pack("<I4s", len(jb), b"JSON"))
        f.write(jb)
        f.write(struct.pack("<I4s", len(bb), b"BIN\x00"))
        f.write(bytes(bb))
    return total


def view_bytes(js, binc, i):
    """Bytes of bufferViews[i]."""
    bv = js["bufferViews"][i]
    o = bv.get("byteOffset", 0)
    return binc[o:o + bv["byteLength"]]


def image_bytes(js, binc, image_index):
    """Bytes of images[image_index] (resolves its bufferView - image index != bufferView index!)."""
    return view_bytes(js, binc, js["images"][image_index]["bufferView"])


def replace_image(js, binc, image_index, new_data, mime="image/png"):
    """Replace the bytes behind images[image_index] and rebuild the whole BIN chunk, realigning every
    bufferView to a 4-byte boundary (lengths change when a repainted atlas is re-encoded)."""
    bv_index = js["images"][image_index]["bufferView"]
    n = len(js["bufferViews"])
    newbin = bytearray()
    for i in range(n):
        bv = js["bufferViews"][i]
        o = bv.get("byteOffset", 0)
        chunk = binc[o:o + bv["byteLength"]]
        if i == bv_index:
            chunk = new_data
            js["images"][image_index]["mimeType"] = mime
        while len(newbin) % 4:
            newbin.append(0)
        bv["byteOffset"] = len(newbin)
        bv["byteLength"] = len(chunk)
        newbin += chunk
    js["images"][image_index].pop("uri", None)
    return js, bytes(newbin)


def tex_indices(js):
    """Map material texture slots -> image index using the material definition (never hardcode order).
    Returns e.g. {'basecolor': 1, 'normal': 0, 'mr': 2}."""
    out = {}
    mats = js.get("materials", [])
    if not mats:
        return out
    m = mats[0]
    pbr = m.get("pbrMetallicRoughness", {})
    texs = js.get("textures", [])

    def src(ti):
        return texs[ti["index"]]["source"]

    if "baseColorTexture" in pbr:
        out["basecolor"] = src(pbr["baseColorTexture"])
    if "normalTexture" in m:
        out["normal"] = src(m["normalTexture"])
    if "metallicRoughnessTexture" in pbr:
        out["mr"] = src(pbr["metallicRoughnessTexture"])
    return out


def extract_textures(root=None, glb=None, out_dir=None):
    """Dump the GLB's embedded images to <work>/src_<slot>.png (or .jpg). Run ONCE on the pristine model."""
    root, glb = paths(root, glb)
    out_dir = out_dir or work_dir(root)
    os.makedirs(out_dir, exist_ok=True)
    js, binc = load_glb(glb)
    saved = {}
    for k, i in tex_indices(js).items():
        data = image_bytes(js, binc, i)
        ext = ".png" if js["images"][i].get("mimeType", "image/png") == "image/png" else ".jpg"
        p = os.path.join(out_dir, "src_%s%s" % (k, ext))
        with open(p, "wb") as f:
            f.write(data)
        saved[k] = p
        print("extracted %-9s image[%d] %-55s %8.1f KB -> %s" % (
            k, i, js["images"][i].get("name", ""), len(data) / 1024.0, os.path.basename(p)))
    return saved


def _quat_to_mat(q):
    x, y, z, w = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]], dtype=np.float64)


def _node_matrix(n):
    if "matrix" in n:
        return np.array(n["matrix"], dtype=np.float64).reshape(4, 4).T
    M = np.eye(4)
    if "rotation" in n:
        M[:3, :3] = _quat_to_mat(n["rotation"])
    if "scale" in n:
        M[:3, :3] = M[:3, :3] @ np.diag(n["scale"])
    if "translation" in n:
        M[:3, 3] = n["translation"]
    return M


def mesh_world_matrix(js):
    """World matrix of the first node that references a mesh (accounts for root rotation like the
    common 90-deg X quaternion baked by image-to-3D exporters)."""
    nodes = js.get("nodes", [])
    if not nodes:
        return np.eye(4)
    scenes = js.get("scenes") or [{"nodes": list(range(len(nodes)))}]
    roots = scenes[js.get("scene", 0)].get("nodes") or list(range(len(nodes)))
    found = []

    def walk(ni, parent):
        n = nodes[ni]
        W = parent @ _node_matrix(n)
        if "mesh" in n:
            found.append(W)
        for c in n.get("children", []):
            walk(c, W)

    for r in roots:
        walk(r, np.eye(4))
    return found[0] if found else np.eye(4)


def geometry(js=None, binc=None, glb=None):
    """World-space arrays of meshes[0] primitive 0: pos(N,3) float64, nrm(N,3) float64, uv(N,2) float64,
    idx(M,3) int64. World space = glTF scene space (= three.js root space, after node transforms)."""
    if js is None:
        js, binc = load_glb(glb)

    def acc(ai, dtype, comps):
        a = js["accessors"][ai]
        bv = js["bufferViews"][a["bufferView"]]
        o = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        arr = np.frombuffer(binc, dtype=dtype, count=a["count"] * comps, offset=o)
        return arr.reshape(a["count"], comps) if comps > 1 else arr

    prim = js["meshes"][0]["primitives"][0]
    at = prim["attributes"]
    pos = acc(at["POSITION"], np.float32, 3).astype(np.float64)
    nrm = acc(at["NORMAL"], np.float32, 3).astype(np.float64)
    uv = acc(at["TEXCOORD_0"], np.float32, 2).astype(np.float64)
    ia = js["accessors"][prim["indices"]]
    # 5125 = UNSIGNED_INT, 5123 = UNSIGNED_SHORT, 5121 = UNSIGNED_BYTE - read with the declared type!
    idt = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32}[ia["componentType"]]
    idx = np.frombuffer(binc, dtype=idt, count=ia["count"],
                        offset=js["bufferViews"][ia["bufferView"]].get("byteOffset", 0) + ia.get("byteOffset", 0)
                        ).astype(np.int64).reshape(-1, 3)
    W = mesh_world_matrix(js)
    R = W[:3, :3]
    pos = pos @ R.T + W[:3, 3]
    nrm = nrm @ np.linalg.inv(R)          # row-vector form of inv(R)^T @ n
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm = nrm / np.maximum(ln, 1e-12)
    return pos, nrm, uv, idx


def stats(glb=None):
    root, glb = paths(None, glb)
    js, binc = load_glb(glb)
    pos, nrm, uv, idx = geometry(js, binc)
    print("file      :", glb, "%.2f MB" % (os.path.getsize(glb) / 1048576.0))
    print("generator :", js.get("asset", {}).get("generator"))
    print("verts/tris:", len(pos), "/", len(idx))
    print("bbox min  :", np.round(pos.min(0), 4), " max:", np.round(pos.max(0), 4))
    print("size      :", np.round(pos.max(0) - pos.min(0), 4), " (world X,Y,Z)")
    print("uv range  :", np.round(uv.min(0), 4), np.round(uv.max(0), 4))
    ti = tex_indices(js)
    print("textures  :", ti)
    for k, i in ti.items():
        n = js["images"][i]
        print("   %-9s image[%d] (bufferView %s) %-50s %8.1f KB" % (
            k, i, n.get("bufferView"), n.get("name", ""), len(image_bytes(js, binc, i)) / 1024.0))


if __name__ == "__main__":
    argv = sys.argv[1:]
    glb_arg = None
    if "--glb" in argv:
        glb_arg = argv[argv.index("--glb") + 1]
    if "--extract" in argv:
        extract_textures(glb=glb_arg)
    else:
        stats(glb=glb_arg)
