"""Loopback-only Bridges translator, requirement runner, and explicit Nod oracle."""

from __future__ import annotations

import argparse
import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from nod.language import LanguageError

from .language import BridgesError
from .nod_adapter import translate


ROOT = Path(__file__).parent
LOG = logging.getLogger(__name__)
ASSETS = {
    "/": (ROOT / "translator.html", "text/html; charset=utf-8"),
    "/translator.js": (ROOT / "translator.js", "text/javascript; charset=utf-8"),
    "/translator.css": (ROOT / "translator.css", "text/css; charset=utf-8"),
    "/graph.js": (ROOT.parent / "nod" / "graph.js", "text/javascript; charset=utf-8"),
    "/example.nod": (ROOT / "translation_example.nod", "text/plain; charset=utf-8"),
    "/dependent.nod": (ROOT.parent / "nod" / "any_evidence_example.nod", "text/plain; charset=utf-8"),
    "/abstract.nod": (ROOT.parent / "nod" / "abstract_example.nod", "text/plain; charset=utf-8"),
    "/execution.nod": (ROOT / "execution_example.nod", "text/plain; charset=utf-8"),
    "/numbers.nod": (ROOT.parent / "nod" / "nat_example.nod", "text/plain; charset=utf-8"),
    "/order.nod": (ROOT.parent / "nod" / "nat_order_example.nod", "text/plain; charset=utf-8"),
    "/multifile.json": (ROOT.parent / "nod" / "package_dependency_example.json", "application/json; charset=utf-8"),
}
MAX_BODY = 4_000_000


class Handler(BaseHTTPRequestHandler):
    def reply(self, status: int, data: bytes, content_type: str) -> None:
        self.send_response(status)
        for key, value in {
            "Content-Type": content_type, "Content-Length": str(len(data)),
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; frame-ancestors 'none'",
        }.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def json_reply(self, status: int, payload: dict[str, object]) -> None:
        self.reply(status, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

    def allowed(self) -> bool:
        hosts = {f"127.0.0.1:{self.server.server_address[1]}", f"localhost:{self.server.server_address[1]}"}
        return self.headers.get("Host", "") in hosts and self.headers.get("Origin") in (
            None, *(f"http://{host}" for host in hosts),
        )

    def do_GET(self) -> None:
        if not self.allowed():
            self.json_reply(403, {"ok": False, "error": {"message": "Use the local Bridges origin"}})
            return
        path = urlsplit(self.path).path
        if path == "/api/programs":
            try:
                self.programs()
            except Exception:
                LOG.exception("Cannot load requirement implementation catalog")
                self.json_reply(500, {"ok": False, "error": {"stage": "server", "message": "Cannot load rule catalog; see server log"}})
            return
        asset = ASSETS.get(path)
        if asset is None:
            self.json_reply(404, {"ok": False, "error": {"message": "Not found"}})
            return
        path, kind = asset
        self.reply(200, path.read_bytes(), kind)

    def programs(self) -> None:
        from .execution import program_catalog

        self.json_reply(200, {"ok": True, **program_catalog()})

    def do_POST(self) -> None:
        if not self.allowed():
            self.close_connection = True
            self.json_reply(403, {"ok": False, "error": {"message": "Cross-origin requests are not allowed"}})
            return
        if self.path not in ("/api/translate", "/api/run-requirements", "/api/compare"):
            self.close_connection = True
            self.json_reply(404, {"ok": False, "error": {"message": "Not found"}})
            return
        if self.headers.get_content_type() != "application/json":
            self.close_connection = True
            self.json_reply(415, {"ok": False, "error": {"message": "Expected application/json"}})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 < length <= MAX_BODY:
            self.close_connection = True
            self.json_reply(413, {"ok": False, "error": {"message": "Invalid or oversized request"}})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, dict):
                raise BridgesError("input", "Provide a JSON request object")
            if self.path == "/api/run-requirements":
                if (set(payload) - {"text", "check_only"} or not isinstance(payload.get("text"), str)
                        or not isinstance(payload.get("check_only", False), bool)):
                    raise BridgesError("input", "Provide requirement text and optional Boolean check_only")
                from .execution import run_relations

                result = run_relations(payload["text"], check_only=payload.get("check_only", False))
            else:
                allowed = {"source", "sources", "check"} if self.path == "/api/translate" else {"source", "sources"}
                if (set(payload) - allowed or not isinstance(payload.get("source"), str)
                        or not isinstance(payload.get("check", True), bool)):
                    raise BridgesError("input", "Provide source text, optional filename-keyed sources, and a Boolean check")
                sources = payload.get("sources", {})
                if not isinstance(sources, dict) or any(
                    not isinstance(key, str) or not isinstance(value, str) for key, value in sources.items()
                ):
                    raise BridgesError("input", "sources must map filenames to source text")
                if self.path == "/api/translate":
                    result = translate(payload["source"], check=payload.get("check", True), sources=sources)
                else:
                    from .execution import compare_nod

                    result = compare_nod(payload["source"], sources)
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            self.json_reply(400, {"ok": False, "error": {"stage": "input", "message": f"Invalid UTF-8 JSON: {error}"}})
        except (BridgesError, LanguageError) as error:
            self.json_reply(400, {"ok": False, "error": {
                "stage": error.stage, "message": error.message, "line": error.line, "column": error.column,
            }})
        except RecursionError:
            self.json_reply(400, {"ok": False, "error": {"stage": "limit", "message": "Description nesting is too deep"}})
        except Exception:
            LOG.exception("Unexpected translation failure")
            self.json_reply(500, {"ok": False, "error": {"stage": "server", "message": "Internal error; see server log"}})
        else:
            self.json_reply(200, {"ok": True, **result})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8770)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Bridges translator: http://127.0.0.1:{server.server_address[1]}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped Bridges translator.", flush=True)


if __name__ == "__main__":
    main()
