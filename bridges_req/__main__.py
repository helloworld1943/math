"""Run a retained Bridges graph with optional context bindings."""

import argparse
import json
import sys
from pathlib import Path

from . import BridgesError, Status, evaluate, parse


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Bridges source file to read explicitly")
    parser.add_argument("--bind", action="append", default=[], metavar="NAME=INTEGER")
    parser.add_argument("--context", default="", help="Context path, for example gg or gg.inner")
    parser.add_argument("--graph", action="store_true", help="Include the retained Node description graph")
    args = parser.parse_args()
    try:
        bindings = {}
        for binding in args.bind:
            name, separator, raw = binding.partition("=")
            if not separator or not raw or len(raw) > 1025:
                raise BridgesError("input", "--bind requires NAME=INTEGER (at most 1024 digits)")
            if name in bindings:
                raise BridgesError("input", f"Duplicate binding '{name}'")
            digits = raw[1:] if raw.startswith(("-", "+")) else raw
            if not digits or not digits.isascii() or not digits.isdecimal() or len(digits) > 1024:
                raise BridgesError("input", "--bind accepts decimal integers only")
            bindings[name] = int(raw)
        program = parse(args.source.read_text(encoding="utf-8"))
        evaluation = evaluate(program, bindings, context=args.context)
        result = evaluation.as_dict()
        result["expressions"] = {name: program.expression(name) for name in evaluation.values}
        if args.graph:
            result["graph"] = program.export_graph()
        print(json.dumps(result, indent=2))
        return 0 if evaluation.status is Status.SATISFIED else 1
    except (BridgesError, OSError, UnicodeError) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
