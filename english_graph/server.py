"""Loopback HTML demo. Run: python -m english_graph.server --port 8773."""

import argparse
import json
import logging
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import ai
from .catalog import describe, export
from .model import DemoError, answer, build, exact_fields, validate
from .sample import TEXT, PROPOSAL
from .article import example as article_example

ROOT = Path(__file__).parent
LOG = logging.getLogger(__name__)
ASSETS = {
    "/": (ROOT / "playground.html", "text/html"),
    "/app.js": (ROOT / "app.js", "text/javascript"),
    "/style.css": (ROOT / "style.css", "text/css"),
    "/grammar_graph.js": (ROOT.parent / "bridges_layers/grammar_graph.js", "text/javascript"),
}


class Handler(BaseHTTPRequestHandler):
    def allowed(self):
        hosts = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        return self.headers.get("Host") in hosts and self.headers.get("Origin") in (
            None, *(f"http://{host}" for host in hosts))

    def reply(self, status, content, kind="application/json"):
        data = json.dumps(content).encode() if kind == "application/json" else content
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                         "object-src 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self.allowed():
            self.reply(403, {"error": "Use the local playground origin"})
            return
        path = urlsplit(self.path).path
        if path in ASSETS:
            filename, kind = ASSETS[path]
            self.reply(200, filename.read_bytes(), kind)
        elif path == "/api/catalog":
            self.reply(200, {"requirements": export(), "sample": {"source": TEXT, "proposal": PROPOSAL},
                             "openaiKeyConfigured": bool(os.environ.get("OPENAI_API_KEY", "").strip()),
                             "grammarDescription": describe()})
        elif path == "/grammar.txt":
            self.reply(200, describe().encode(), "text/plain")
        elif path == "/api/article":
            self.reply(200, article_example())
        else:
            self.reply(404, {"error": "Not found"})

    def do_POST(self):
        if not self.allowed():
            self.close_connection = True
            self.reply(403, {"error": "Use the local playground origin"})
            return
        if self.path not in ("/api/models", "/api/extract", "/api/build", "/api/ask"):
            self.close_connection = True
            self.reply(404, {"error": "Not found"})
            return
        if self.headers.get_content_type() != "application/json":
            self.close_connection = True
            self.reply(415, {"error": "Expected application/json"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1_000_000:
                self.close_connection = True
                raise DemoError("Request must contain 1–1000000 bytes")
            data = json.loads(self.rfile.read(length))
            mode = "local"
            if isinstance(data, dict) and ("mode" in data or "remoteConsent" in data):
                mode, consent = data.get("mode"), data.get("remoteConsent")
                if mode not in ("local", "openai") or type(consent) is not bool:
                    raise DemoError("Supply AI mode and a Boolean remoteConsent")
                if mode == "openai" and consent is not True:
                    raise DemoError("Explicit remote consent is required before contacting OpenAI")
                data = {key: value for key, value in data.items() if key not in ("mode", "remoteConsent")}
            if self.path == "/api/models":
                exact_fields(data, ("endpoint",), "Model request")
                result = {"models": ai.models(data["endpoint"], mode=mode)}
            elif self.path == "/api/extract":
                exact_fields(data, ("source", "endpoint", "model"), "Extraction request")
                proposal = ai.extract(data["endpoint"], data["model"], data["source"], mode=mode)
                result = build(data["source"], proposal, origin=f"{'OpenAI' if mode == 'openai' else 'Local AI'}: {data['model']}")
            elif self.path == "/api/build":
                exact_fields(data, ("source", "proposal"), "Build request")
                result = build(data["source"], data["proposal"], origin="Manually supplied proposal")
            else:
                exact_fields(data, ("source", "proposal", "query", "question", "endpoint", "model"), "Question request")
                proposal = validate(data["source"], data["proposal"])
                query = data["query"]
                if query is None:
                    query = ai.question(data["endpoint"], data["model"], data["question"], proposal, mode=mode)
                    if isinstance(query, dict) and set(query) == {"error"}:
                        raise DemoError(f"Question cannot be mapped to one relation: {query['error']}")
                result = answer(data["source"], proposal, query)
        except (DemoError, ValueError, UnicodeDecodeError) as error:
            LOG.warning("English graph request rejected: %s", error)
            self.reply(400, {"error": str(error)})
        else:
            self.reply(200, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8773)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.daemon_threads = True
    print(f"English graph demo: http://127.0.0.1:{args.port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
