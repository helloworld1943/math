"""Loopback-only demonstration of the separate systems and their bridges."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
from urllib.parse import urlsplit

from .function_system import Functions
from .graph import LanguageError, Store
from .language import run
from .number_system import Numbers
from .type_system import Types

ROOT = Path(__file__).parent
LOG = logging.getLogger(__name__)
COMPONENTS = {
    "number": ("Number system", "number_system/__init__.py",
               "Integer arithmetic. No typing or function imports."),
    "type": ("Type system", "type_system/__init__.py",
             "Nominal types and explicit typing facts. No arithmetic or function imports."),
    "function": ("Function system", "function_system/__init__.py",
                 "Parameters and binding opaque values. No number or type imports."),
    "bridge": ("Explicit bridges", "bridge.py",
               "Typing contracts and evaluation dispatch connecting the three systems."),
    "graph": ("Shared graph storage", "graph.py",
              "Description storage and physical Node links, not language rules."),
    "language": ("Surface language", "language.py",
                 "Syntax, name resolution and lowering into subsystem descriptions."),
}
ASSETS = {"/": ("playground.html", "text/html"),
          "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}


def describe(source: str) -> dict[str, object]:
    result = run(source)
    nodes = []
    for node in result.graph.node_order:
        if node is result.graph.root:
            continue
        if node.value is None:
            raise RuntimeError("Missing description payload")
        payload = json.loads(node.value)
        targets = []
        for slot in range(result.graph.get_output_count(node)):
            target = result.graph.get_output(node, slot)
            if target is None:
                raise RuntimeError("Unbound committed graph output")
            targets.append(target.number)
        nodes.append({
            "id": node.number, "system": payload["system"], "kind": payload["kind"],
            "text": payload["text"], "physicalTargets": targets,
            "arguments": [targets[slot] for slot in payload["argumentSlots"]],
        })
    return {"output": result.output, "variables": result.variables,
            "trace": result.bridge_trace, "nodes": nodes}


def demonstrate(system: str) -> dict[str, object]:
    store = Store()
    if system == "number":
        numbers = Numbers(store)
        result: object = numbers.compute("*", 6, 7)
        explanation = "Numbers.compute('*', 6, 7) = 42. No typing facts or function definitions used."
    elif system == "type":
        types = Types(store)
        types.declare("Token")
        term = store.add("external", "opaque")
        types.assert_type(term, "Token")
        types.require(term, "Token")
        result = {"term": f"n{term.number}", "type": "Token"}
        explanation = "An opaque node is explicitly classified as Token. It is not evaluated or proved inhabited."
    elif system == "function":
        functions = Functions(store)
        x = functions.parameter("x")
        identity = functions.define((x,), x)
        result = functions.apply(identity, ("hello",), lambda body, frame: frame[body])
        explanation = "The function system binds and returns the opaque string 'hello'; no arithmetic or typing used."
    else:
        raise LanguageError("Unknown standalone system")
    return {"result": result, "explanation": explanation,
            "boundary": "Calls the selected subsystem directly, not the composition Bridge."}


class Handler(BaseHTTPRequestHandler):
    def reply(self, status: int, data: bytes, kind: str) -> None:
        self.send_response(status)
        for name, value in {
            "Content-Type": f"{kind}; charset=utf-8", "Content-Length": str(len(data)),
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; frame-ancestors 'none'",
        }.items():
            self.send_header(name, value)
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
            self.json_reply(403, {"ok": False, "error": "Use the local Bridges origin"})
            return
        path = urlsplit(self.path).path
        if path == "/api/components":
            components = [{"id": key, "name": name, "file": filename, "role": role,
                           "source": (ROOT / filename).read_text(encoding="utf-8")}
                          for key, (name, filename, role) in COMPONENTS.items()]
            self.json_reply(200, {"ok": True, "components": components,
                                 "example": (ROOT / "example.bridge").read_text(encoding="utf-8")})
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
        if self.path not in ("/api/run", "/api/demo"):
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
            key = "source" if self.path == "/api/run" else "system"
            if not isinstance(payload, dict) or set(payload) != {key} or not isinstance(payload[key], str):
                raise LanguageError(f"Provide exactly one text field: {key}")
            result = describe(payload[key]) if key == "source" else demonstrate(payload[key])
        except (json.JSONDecodeError, UnicodeDecodeError, LanguageError) as error:
            self.json_reply(400, {"ok": False, "error": str(error)})
        except RecursionError:
            self.json_reply(400, {"ok": False, "error": "Description nesting limit exceeded"})
        except Exception:
            LOG.exception("Unexpected demonstration failure")
            self.json_reply(500, {"ok": False, "error": "Internal error; see server log"})
        else:
            self.json_reply(200, {"ok": True, **result})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8771)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Separate systems: http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped separate-systems demonstration.", flush=True)


if __name__ == "__main__":
    main()
