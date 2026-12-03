"""Loopback HTML playground for layered semantic obligations."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
from urllib.parse import urlsplit

from .engine import catalog
from .language import analyze
from .model import LanguageError

ROOT = Path(__file__).parent
LOG = logging.getLogger(__name__)
ASSETS = {"/": ("x_playground.html", "text/html"),
          "/slice": ("playground.html", "text/html"),
          "/x_app.js": ("x_app.js", "text/javascript"),
          "/x_style.css": ("x_style.css", "text/css"),
          "/grammar_graph.js": ("grammar_graph.js", "text/javascript"),
          "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
ASSETS["/composition.lark"] = ("composition.lark", "text/plain")
EXAMPLES = {
    "combined": ("Checked calls", (ROOT / "example.bridge").read_text(encoding="utf-8")),
    "mismatch": ("Wrong argument type",
                 "fn twice(x:Int) -> Int = x + x\nprint twice(True)"),
    "arity": ("Missing argument",
              "fn add(x:Int, y:Int) -> Int = x + y\nprint add(3)"),
    "body": ("Invalid function body",
             "fn wrong(x:Bool) -> Int = x\nprint wrong(True)"),
    "nominal": ("Nominal identity",
                "type Token\nfn identity(x:Token) -> Token = x\n# No Token inhabitant is constructed."),
    "sharing": ("Shared lower-level checks",
                "let x:Int = 10\nfn twice(n:Int) -> Int = n + n\nprint twice(x)\nprint twice(x)"),
    "runtime": ("Static pass / runtime error",
                "fn divide(x:Int) -> Int = 10 // x\nprint divide(0)"),
}
SHARED = {
    "engine": ("engine.py", "Dispatch, memoization, dependency recording and statuses; no language-form rules."),
    "model": ("model.py", "Syntax, source descriptions, name resolution and ordered Node construction."),
    "runtime": ("runtime.py", "Separate call-by-value evaluation, integer arithmetic and resource bounds."),
    "orchestration": ("language.py", "Select static roots, gate runtime on acceptance, assemble the report."),
}


class Handler(BaseHTTPRequestHandler):
    def reply(self, status: int, data: bytes, kind: str) -> None:
        self.send_response(status)
        for key, value in {
            "Content-Type": f"{kind}; charset=utf-8", "Content-Length": str(len(data)),
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; frame-ancestors 'none'",
        }.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def json_reply(self, status: int, payload: dict[str, object]) -> None:
        self.reply(status, json.dumps(payload).encode(), "application/json")

    def allowed(self) -> bool:
        hosts = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        return (self.headers.get("Host") in hosts
                and self.headers.get("Origin") in (None, *(f"http://{host}" for host in hosts)))

    def do_GET(self) -> None:
        if not self.allowed():
            self.json_reply(403, {"ok": False, "error": "Use the local playground origin"})
            return
        path = urlsplit(self.path).path
        if path in ("/api/x/catalog", "/api/grammar-x/catalog"):
            from .x_server import catalog as x_catalog
            self.json_reply(200, {"ok": True, **x_catalog(grammar_debug=path.startswith("/api/grammar-x/"))})
        elif path == "/api/catalog":
            self.json_reply(200, {
                "ok": True, "rules": catalog(),
                "shared": [{"id": name, "file": filename, "role": role,
                            "source": (ROOT / filename).read_text(encoding="utf-8")}
                           for name, (filename, role) in SHARED.items()],
                "examples": [{"id": name, "name": label, "source": source}
                             for name, (label, source) in EXAMPLES.items()],
            })
        elif path in ASSETS:
            filename, kind = ASSETS[path]
            self.reply(200, (ROOT / filename).read_bytes(), kind)
        else:
            self.json_reply(404, {"ok": False, "error": "Not found"})

    def do_POST(self) -> None:
        if not self.allowed():
            self.close_connection = True
            self.json_reply(403, {"ok": False, "error": "Cross-origin requests are not allowed"})
            return
        if self.path in ("/api/x/translate", "/api/x/check", "/api/grammar-x/translate", "/api/grammar-x/check",
                         "/api/reference-x/check", "/api/reference-nod/check"):
            from .x_server import post
            post(self)
            return
        if self.path != "/api/analyze":
            self.close_connection = True
            self.json_reply(404, {"ok": False, "error": "Not found"})
            return
        if self.headers.get_content_type() != "application/json":
            self.close_connection = True
            self.json_reply(415, {"ok": False, "error": "Expected application/json"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if not 0 < length <= 200000 or self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            self.json_reply(413, {"ok": False, "error": "Invalid or oversized request"})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if (not isinstance(payload, dict) or set(payload) - {"source", "check_only"}
                    or not isinstance(payload.get("source"), str)
                    or type(payload.get("check_only", False)) is not bool):
                raise LanguageError("Provide source text and optional Boolean check_only")
            result = analyze(payload["source"], check_only=payload.get("check_only", False))
        except (json.JSONDecodeError, UnicodeDecodeError, LanguageError) as error:
            self.json_reply(400, {"ok": False, "error": str(error)})
        except RecursionError:
            self.json_reply(400, {"ok": False, "error": "Description nesting limit exceeded"})
        except Exception:
            LOG.exception("Unexpected layered checker failure")
            self.json_reply(500, {"ok": False, "error": "Internal error; see server log"})
        else:
            self.json_reply(200, {"ok": True, **result})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8772)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Layered constraints: http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped layered constraints playground.", flush=True)


if __name__ == "__main__":
    main()
