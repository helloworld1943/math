import argparse
import json
from pathlib import Path
import sys

from .graph import LanguageError
from .language import run


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the separate-systems Bridges experiment")
    parser.add_argument("source", type=Path)
    parser.add_argument("--trace", action="store_true", help="Show the explicit bridge decisions")
    args = parser.parse_args()
    try:
        result = run(args.source.read_text(encoding="utf-8"))
    except (LanguageError, OSError, UnicodeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    payload: dict[str, object] = {
        "output": result.output, "variables": result.variables,
        "graphNodes": len(result.graph.node_order),
    }
    if args.trace:
        payload["bridgeTrace"] = result.bridge_trace
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
