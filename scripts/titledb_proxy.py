#!/usr/bin/env python3
"""Local HTTP proxy for borntohonk/titledb that transparently decompresses .zst files.

borntohonk/titledb replaced {region}.{lang}.json (and titles.json) with .json.zst
archives, while ivaano/titledbConverter still requests uncompressed .json paths.
When an upstream file returns 404, this proxy fetches <path>.zst, decompresses it
with `zstd -dc` into a temporary file, and serves it with HTTP 200.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

UPSTREAM_BASE = "https://raw.githubusercontent.com/borntohonk/titledb/master/"
HOST = "127.0.0.1"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765


class TitleDbProxyHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        rel_path = self.path.lstrip("/").split("?", 1)[0]
        if not rel_path or ".." in rel_path:
            self.send_error(400, "Invalid path")
            return

        url = UPSTREAM_BASE + rel_path
        try:
            with urllib.request.urlopen(url, timeout=120) as resp:
                length = resp.headers.get("Content-Length")
                self.send_response(200)
                self.send_header("Content-Type", resp.headers.get("Content-Type", "application/octet-stream"))
                if length:
                    self.send_header("Content-Length", length)
                self.end_headers()
                shutil.copyfileobj(resp, self.wfile, length=65536)
            return
        except urllib.error.HTTPError as exc:
            if exc.code != 404 or rel_path.endswith(".zst"):
                self.send_error(exc.code, exc.reason)
                return

        zst_url = url + ".zst"
        with tempfile.TemporaryFile() as out_tmp:
            try:
                with urllib.request.urlopen(zst_url, timeout=120) as zst_resp:
                    proc = subprocess.Popen(
                        ["zstd", "-dc", "-q"],
                        stdin=subprocess.PIPE,
                        stdout=out_tmp,
                        stderr=subprocess.PIPE,
                    )
                    assert proc.stdin is not None
                    shutil.copyfileobj(zst_resp, proc.stdin, length=65536)
                    proc.stdin.close()
                    stderr = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
                    rc = proc.wait()
                    if rc != 0:
                        self.send_error(502, f"zstd failed (exit {rc}): {stderr.strip()}")
                        return
            except urllib.error.HTTPError as exc:
                self.send_error(exc.code, exc.reason)
                return
            except Exception as exc:
                self.send_error(502, str(exc))
                return

            size = out_tmp.tell()
            out_tmp.seek(0)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(size))
            self.end_headers()
            shutil.copyfileobj(out_tmp, self.wfile, length=65536)

    def log_message(self, format: str, *args) -> None:
        sys.stderr.write(f"[titledb-proxy] {format % args}\n")
        sys.stderr.flush()


if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), TitleDbProxyHandler)
    print(f"Serving titledb proxy on http://{HOST}:{PORT}/ -> {UPSTREAM_BASE}", flush=True)
    server.serve_forever()
