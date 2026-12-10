"""Loopback-only Nod -> annotated Rel u+ -> execution demo."""

from __future__ import annotations

import argparse
import json
import logging
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from nod.language import LanguageError, run_source
from nod.server import Handler as NodHandler

from .converter import compile_rel, inspect_rel
from .kernel import execute_rel
from .reductions import normalized_input
from .semantic_graph import MAX_TEXT, parse_rel


ROOT = Path(__file__).parent
LOG = logging.getLogger(__name__)
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/graph-viewer.js": ("../../bridges_layers/grammar_graph.js", "text/javascript; charset=utf-8"),
    "/grammar-rules-nod.text": ("grammar-rules-nod.text", "text/plain; charset=utf-8"),
    "/grammar-meta.txt": ("../grammar-meta.txt", "text/plain; charset=utf-8"),
    "/grammar-meta.md": ("../grammar-meta.md", "text/plain; charset=utf-8"),
    "/grammar-computation.txt": ("../grammar-computation.txt", "text/plain; charset=utf-8"),
}
ENDPOINTS = {"/api/compile", "/api/graph", "/api/check", "/api/execute", "/api/compare"}


class Handler(NodHandler):
    server_version = "NodRelDemo/2"

    def do_GET(self) -> None:
        if not self.allowed():
            self.json_reply(403, {"ok": False, "error": {"message": "Use the local demo origin"}})
            return
        path = urlsplit(self.path).path
        if path not in ASSETS:
            self.json_reply(404, {"ok": False, "error": {"message": "Not found"}})
            return
        name, content_type = ASSETS[path]
        self.reply(200, (ROOT / name).read_bytes(), content_type)

    def do_POST(self) -> None:
        if not self.allowed():
            self.close_connection = True
            self.json_reply(403, {"ok": False, "error": {"message": "Cross-origin requests are not allowed"}})
            return
        if self.path not in ENDPOINTS:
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
        if not 0 < length <= MAX_TEXT * 2:
            self.close_connection = True
            self.json_reply(413, {"ok": False, "error": {"message": "Invalid or oversized request body"}})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, dict):
                raise LanguageError("input", "Expected a JSON object")
            if self.path == "/api/compile":
                if set(payload) - {"source", "sources"} or "source" not in payload:
                    raise LanguageError("input", "Provide source and optional filename-keyed sources")
                result = compile_rel(payload["source"], payload.get("sources"))
            elif self.path == "/api/compare":
                if set(payload) - {"source", "sources", "rel"} or not {"source", "rel"} <= set(payload):
                    raise LanguageError("input", "Provide source, rel and optional filename-keyed sources")
                actual = execute_rel(payload["rel"])
                expected = run_source(normalized_input(payload["source"]), payload.get("sources"))
                comparisons = {key: actual[key] == expected[key] for key in ("output", "variables", "objects")}
                result = {"matches": all(comparisons.values()), "comparisons": comparisons,
                          "relExecution": actual, "nodOutput": expected["output"]}
            else:
                if set(payload) != {"rel"}:
                    raise LanguageError("input", "Provide only annotated rel text")
                if self.path == "/api/graph":
                    graph = parse_rel(payload["rel"])
                    result = {"diagram": graph.diagram(),
                              "validation": "Graph composition only; type/proof checking and execution have not run."}
                else:
                    result = inspect_rel(payload["rel"]) if self.path == "/api/check" else execute_rel(payload["rel"])
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            self.json_reply(400, {"ok": False, "error": {"stage": "input", "message": f"Invalid UTF-8 JSON: {error}"}})
        except LanguageError as error:
            self.json_reply(400, {"ok": False, "error": error.as_dict()})
        except Exception:
            LOG.exception("Unexpected Nod/Rel request failure")
            self.json_reply(500, {"ok": False, "error": {"message": "Internal error; see server log"}})
        else:
            self.json_reply(200, {"ok": True, **result})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8783)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Nod / Rel u+ demo: http://127.0.0.1:{server.server_address[1]}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped Nod / Rel demo.", flush=True)


if __name__ == "__main__":
    main()
