"""Translate Nod to Language X, or check a saved X program without original source."""

import argparse
import json
from pathlib import Path
import sys

from .independent import check
from .x_syntax import XError


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--translate", action="store_true", help="Read Nod and print Language X")
    modes.add_argument("--run", action="store_true", help="Execute X after checking; otherwise check only")
    parser.add_argument("--trace", action="store_true", help="Include the actual invocation tree")
    parser.add_argument("--grammar-debug", action="store_true", help="Check the preserved old grammar serialization")
    args = parser.parse_args()
    try:
        text = args.program.read_text(encoding="utf-8")
        if args.translate:
            from .semantic_x import translate
            print(translate(text)["text"], end="")
            return 0
        if args.grammar_debug:
            from .nod_rules import check_grammar
            result = check_grammar(text, check_only=not args.run)
        else:
            result = check(text, check_only=not args.run)
    except (ValueError, OSError, UnicodeError, RecursionError) as error:
        print(str(error), file=sys.stderr)
        return 1
    if not args.trace:
        result = {key: value for key, value in result.items() if key not in ("events", "records", "roots", "runtimeTrace", "grammarGraph")}
    print(json.dumps(result, indent=2))
    return 0 if result["accepted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
