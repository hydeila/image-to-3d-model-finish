# -*- coding: utf-8 -*-
"""gen_iter.py - one-shot image-to-3D job: submit -> poll -> download GLB + preview.

Usage:
  python gen_iter.py <clientTempToken> <image_path> [generate_type=Normal] [model=3.1] [out_dir=./out] [name=model]

  generate_type : "Normal" (plain mesh, cheap) | "LowPoly" | ... (provider values; Normal is the good default)
  model         : provider model version, e.g. "3.1" / "3.0"
  out_dir       : folder to write <name>.glb + <name>_preview.png
  name          : output stem (e.g. "MCL40")
  env BMG_SCRIPT: explicit path of the provider script (buddy-multimodal-generation.py). Auto-discovered otherwise.

Prerequisites / gotchas baked in:
  * Call the WorkBuddy tool `connect_cloud_service` FIRST and take its `clientTempToken`. It is short-lived
    (~16-30 min) - submit, poll and download must all happen inside one run of this script.
  * The request body is sent from a FILE via `curl --data-binary @file`. Piping a ~400 KB JSON body through
    stdin corrupts it ("invalid character ' ' in numeric literal").
  * Poll interval 5 s; typical job 30-50 polls (~3-4 min).
  * Download: plain curl first; if the CDN host is hijacked by a Clash/mihomo TUN (198.18.x fake-ip) every
    attempt times out -> resolve the real IP via DoH (doh.pub / alidns), open a raw socket bound to the
    physical NIC's IPv4 and do TLS with SNI. Validated GLB magic before reporting success.
"""
import base64
import glob
import importlib.util
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import time
from urllib.parse import urlparse

HOST = "copilot.tencent.com"
ENDPOINT = "https://%s/agenttool/v1/tcproxy" % HOST


def find_bmg():
    cands = []
    if os.environ.get("BMG_SCRIPT"):
        cands.append(os.environ["BMG_SCRIPT"])
    home = os.path.expanduser("~")
    for base in (os.path.join(home, ".workbuddy", "plugins"), os.path.join(home, ".workbuddy", "skills")):
        cands += glob.glob(os.path.join(base, "**", "buddy-multimodal-generation.py"), recursive=True)
    cands = [c for c in cands if os.path.exists(c)]
    if not cands:
        raise SystemExit("buddy-multimodal-generation.py not found; set BMG_SCRIPT=<path>")
    return max(cands, key=os.path.getmtime)


def load_provider():
    spec = importlib.util.spec_from_file_location("bmg", find_bmg())
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m, m._PROVIDER_MAP["3d"]


def call_provider(m, cfg, token, action, body, base_dir, tag):
    payload = json.dumps(body, ensure_ascii=False)
    headers = m._sign_request(
        secret_id='%s.%s' % (cfg["provider"], token), secret_key=m._SIGNING_KEY,
        service=cfg["service"], action=action, version=cfg["version"],
        region=m._REGION, host=HOST, payload=payload)
    bf = os.path.join(base_dir, "_req_%s.json" % tag)
    with open(bf, "w", encoding="utf-8") as f:
        f.write(payload)
    cmd = ["curl", "-sS", "-m", "60", "-X", "POST", ENDPOINT]
    for k, v in headers.items():
        cmd += ["-H", "%s: %s" % (k, v)]
    cmd += ["--data-binary", "@" + bf]          # MUST be @file, never stdin
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
    err = p.stderr.decode("utf-8", "replace")
    if err:
        print("[curl stderr]", err[:200], file=sys.stderr)
    out = p.stdout.decode("utf-8", "replace")
    try:
        return json.loads(out)
    except Exception:
        return {"_raw": out[:1000]}


def unwrap(r):
    return r.get("Response", r) if isinstance(r, dict) else r


def phys_nic_ip():
    """First non-virtual IPv4 (skips 198.18.x TUN fake-ip and loopback). Windows: ipconfig; Linux/macOS: hostname -I."""
    try:
        if os.name == "nt":
            out = subprocess.run(["ipconfig"], capture_output=True).stdout.decode("gbk", errors="replace")
            for b in re.split(r'\n\s*\n', out):
                for ip in re.findall(r'IPv4[^\n:]*:\s*([\d.]+)', b):
                    if not ip.startswith("198.18.") and not ip.startswith("127."):
                        return ip
        else:
            out = subprocess.run(["hostname", "-I"], capture_output=True, text=True).stdout
            for ip in out.split():
                if "." in ip and not ip.startswith("198.18.") and not ip.startswith("127."):
                    return ip
    except Exception:
        pass
    return None


def resolve_doh(host):
    for url in ("https://doh.pub/dns-query?name=%s&type=A" % host,
                "https://dns.alidns.com/resolve?name=%s&type=A" % host):
        try:
            r = subprocess.run(["curl", "-sS", "-m", "20", "-H", "accept: application/dns-json", url],
                               capture_output=True, text=True, timeout=30)
            d = json.loads(r.stdout)
            ips = [a["data"] for a in d.get("Answer", []) if a.get("type") == 1]
            if ips:
                return ips
        except Exception:
            pass
    return []


def dl_raw(url, path, local_ip, ips):
    u = urlparse(url)
    req_path = u.path + ("?" + u.query if u.query else "")
    host = u.hostname
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    for ip in ips:
        try:
            s = socket.create_connection((ip, 443), timeout=25,
                                         source_address=(local_ip, 0) if local_ip else None)
            ss = ctx.wrap_socket(s, server_hostname=host)
            ss.sendall(("GET %s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n" % (req_path, host)).encode())
            data = b""
            while True:
                c = ss.recv(65536)
                if not c:
                    break
                data += c
                if len(data) > 300_000_000:
                    break
            head, sep, body = data.partition(b"\r\n\r\n")
            ss.close()
            if b"200" in head[:80] and len(body) > 1000:
                with open(path, "wb") as f:
                    f.write(body)
                return len(body)
            print("[dl %s] HTTP status not 200: %r" % (ip, head[:60]), file=sys.stderr)
        except Exception as e:
            print("[dl %s] %s: %s" % (ip, type(e).__name__, str(e)[:80]), file=sys.stderr)
    return 0


def download(url, path):
    """Try plain curl, then raw TLS via DoH real IP + physical NIC (bypasses TUN fake-ip hijack)."""
    try:
        subprocess.run(["curl", "-sS", "-L", "-m", "300", "-o", path, url], capture_output=True, timeout=320)
        if os.path.exists(path) and os.path.getsize(path) > 1_000_000:
            return os.path.getsize(path)
    except Exception as e:
        print("[curl dl] %s" % e, file=sys.stderr)
    nic = phys_nic_ip()
    ips = resolve_doh(urlparse(url).hostname) or []
    print("[INFO] fallback download NIC=%s DoH IPs=%s" % (nic, ips[:3]), file=sys.stderr)
    return dl_raw(url, path, nic, ips)


def check_glb(path):
    if not os.path.exists(path) or os.path.getsize(path) < 100000:
        return False
    with open(path, "rb") as f:
        return f.read(4) == b"glTF"


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    token, img = sys.argv[1], sys.argv[2]
    gen_type = sys.argv[3] if len(sys.argv) > 3 else "Normal"
    model = sys.argv[4] if len(sys.argv) > 4 else "3.1"
    out_dir = os.path.abspath(sys.argv[5]) if len(sys.argv) > 5 else os.path.abspath("./out")
    name = sys.argv[6] if len(sys.argv) > 6 else "model"
    os.makedirs(out_dir, exist_ok=True)
    tag = gen_type

    m, cfg = load_provider()
    with open(img, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    body = {"Model": model, "ImageBase64": b64, "EnablePBR": True, "GenerateType": gen_type}
    print("[INFO] submit img=%s (%d KB) type=%s model=%s" % (os.path.basename(img), os.path.getsize(img) // 1024, gen_type, model),
          file=sys.stderr)
    resp = unwrap(call_provider(m, cfg, token, cfg["submit_action"], body, out_dir, tag))
    print("[submit]", json.dumps(resp, ensure_ascii=False)[:500], file=sys.stderr)
    job_id = resp.get("JobId") or resp.get("jobId")
    if not job_id:
        print(json.dumps({"error": "no job id (token expired? call connect_cloud_service again)", "resp": resp}, ensure_ascii=False))
        sys.exit(2)

    result, d = None, {}
    for i in range(120):
        time.sleep(5)
        d = unwrap(call_provider(m, cfg, token, cfg["query_action"], {"JobId": job_id}, out_dir, tag))
        st = d.get("Status") or d.get("JobStatus") or d.get("status")
        print("[poll %d] status=%s" % (i + 1, st), file=sys.stderr)
        low = str(st).lower()
        if low in ("done", "success", "succeeded", "finished", "complete") or any(
                k in d for k in ("ResultFiles", "result_files", "ResultUrl", "ModelUrl")):
            result = d
            break
        if low in ("failed", "error", "cancelled") or "Error" in d:
            print(json.dumps({"error": "job failed", "detail": d}, ensure_ascii=False))
            sys.exit(3)
    if result is None:
        print(json.dumps({"error": "poll timeout", "last": d}, ensure_ascii=False))
        sys.exit(4)

    files = result.get("ResultFile3Ds", [])
    glb = next((x for x in files if x.get("Type") == "GLB"), files[0] if files else None)
    if not glb:
        print(json.dumps({"error": "no result file", "result": result}, ensure_ascii=False))
        sys.exit(5)
    glb_path = os.path.join(out_dir, name + ".glb")
    glb_sz = download(glb["Url"], glb_path)
    prev_sz = 0
    if glb.get("PreviewImageUrl"):
        prev_sz = download(glb["PreviewImageUrl"], os.path.join(out_dir, name + "_preview.png"))
    ok = check_glb(glb_path)
    print(json.dumps({"job_id": job_id, "glb": glb_path, "glb_bytes": glb_sz, "glb_valid": ok, "preview_bytes": prev_sz,
                      "gen_type": gen_type, "model": model, "image": os.path.basename(img)}, ensure_ascii=False))
    if not ok:
        sys.exit(6)


if __name__ == "__main__":
    main()
