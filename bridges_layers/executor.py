"""Execute a saved Language X graph directly. No Nod source or compiler is used."""

import argparse
import json
from pathlib import Path
import re
import sys

from .independent import check
from .x_syntax import XError


def execute(text: str, *, check_only: bool = False, focus: str | None = None,
            composition_only: bool = False) -> dict:
    """Use the same X checker/runtime as the playground; never translate input."""
    if isinstance(text, str) and re.match(r"\s*(?://[^\n]*(?:\n|$)\s*)*package\b", text):
        raise XError("This is Nod-like source, not Language X. This executor accepts node/context declarations and Req statements; "
                     "translate valid Nod separately. Draft placeholders are not executable.", stage="input")
    return check(text, check_only=check_only, focus=focus, composition_only=composition_only)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", help="UTF-8 Language X file, or - to read X from stdin")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true", help="Check without executing statements")
    mode.add_argument("--composition-only", action="store_true", help="Check graph grammar only, without semantic checking or runtime")
    parser.add_argument("--json", action="store_true", help="Print the machine-readable result instead of program output")
    parser.add_argument("--trace", action="store_true", help="Print JSON including the complete checking dependency record")
    args = parser.parse_args()
    try:
        text = sys.stdin.read() if args.program == "-" else Path(args.program).read_text(encoding="utf-8")
        result = execute(text, check_only=args.check_only, composition_only=args.composition_only)
    except (XError, OSError, UnicodeError, RecursionError) as error:
        print(str(error), file=sys.stderr)
        return 1
    if args.json or args.trace:
        report = result if args.trace else {
            key: value for key, value in result.items() if key not in ("events", "records", "roots", "runtimeTrace", "grammarGraph")
        }
        print(json.dumps(report, indent=2))
    elif not result["accepted"]:
        error = result["error"]
        print(f"{error['stage']} at X line {error['line']}: {error['message']}", file=sys.stderr)
    elif result["execution"]["status"] == "completed":
        for line in result["summary"]["output"]:
            print(line)
    else:
        print("X composition passed; semantics and runtime were not checked." if result["compositionOnly"]
              else "X checking succeeded; runtime statements were not executed.", file=sys.stderr)
    return 0 if result["accepted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
