"""`lens ui`: a local web app over the runs folder (stdlib http.server; nothing leaves the machine).

    /                          the app (static/index.html)
    /api/rules                 every rule's summary and why
    /api/runs                  the runs, newest first
    /api/runs/<run>            a run's run.json
    /api/runs/<run>/<capture>  a capture's findings.json, meta.json and tree (flattened)
    /files/<run>/<capture>/<f> shot.png, annotated.png
"""
from __future__ import annotations

import json
import mimetypes
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from ..config import Config
from ..model.scene import flatten

STATIC = Path(__file__).with_name("static")
FILES = {"shot.png", "annotated.png"}


def _safe(root: Path, *parts: str) -> Path | None:
    p = root.joinpath(*parts).resolve()
    return p if str(p).startswith(str(root.resolve())) and p.exists() else None


def make_handler(config: Config):
    runs = config.runs_dir

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet
            pass

        def _send(self, body: bytes, ctype: str, status=HTTPStatus.OK):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, status=HTTPStatus.OK):
            self._send(json.dumps(obj).encode(), "application/json", status)

        def do_GET(self):
            path = [unquote(p) for p in urlparse(self.path).path.strip("/").split("/") if p]
            if not path:
                return self._send((STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
            if path[0] == "static" and len(path) == 2 and (f := _safe(STATIC, path[1])):
                return self._send(f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
            if path[0] == "api":
                return self._api(path[1:])
            if path[0] == "files" and len(path) == 4 and path[3] in FILES:
                if f := _safe(runs, *path[1:]):
                    return self._send(f.read_bytes(), "image/png")
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

        def _api(self, p):
            if p == ["project"]:
                return self._json({"name": config.name, "root": str(config.root)})
            if p == ["rules"]:
                from ..rules import RULES, load_builtins, load_project
                load_builtins()
                load_project([config.root / x for x in config.rule_paths])
                return self._json({r.id: {"severity": r.severity, "summary": r.summary, "why": r.why}
                                   for r in RULES.values()})
            if p == ["runs"]:
                out = []
                for d in sorted(runs.glob("*"), reverse=True) if runs.exists() else []:
                    if d.is_symlink() or not (d / "run.json").exists():
                        continue
                    r = json.loads((d / "run.json").read_text())
                    out.append({"run": d.name, "verdict": r["verdict"], "counts": r["counts"],
                                "scenes": len(r["scenes"]), "finished_at": r.get("finished_at")})
                return self._json(out)
            if len(p) == 2 and p[0] == "runs" and (f := _safe(runs, p[1], "run.json")):
                return self._json(json.loads(f.read_text()))
            if len(p) == 3 and p[0] == "runs" and (d := _safe(runs, p[1], p[2])):
                out = {}
                for name in ("findings", "meta"):
                    if (d / f"{name}.json").exists():
                        out[name] = json.loads((d / f"{name}.json").read_text())
                if (d / "tree.json").exists():
                    out["elements"] = [e.to_json() for e in flatten(json.loads((d / "tree.json").read_text()))]
                if (d / "ocr.json").exists():
                    out["ocr"] = json.loads((d / "ocr.json").read_text())
                return self._json(out)
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    return H


def serve(config: Config, port: int, log, open_browser: bool = True) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(config))
    url = f"http://127.0.0.1:{port}/"
    log(f"Lens UI for {config.name} at {url}  (Ctrl-C to stop)")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
