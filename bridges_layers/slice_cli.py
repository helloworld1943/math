import argparse
import json
from pathlib import Path
import sys

from .language import analyze
from .model import LanguageError


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the earlier fn/let layered-language experiment")
    parser.add_argument("source", type=Path)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    try:
        result = analyze(args.source.read_text(encoding="utf-8"), check_only=args.check_only)
    except (LanguageError, OSError, UnicodeError, RecursionError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0 if result["accepted"] and result["execution"]["status"] != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
