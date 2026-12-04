#!/usr/bin/env python3
"""
Generate the synchronous client (openshock/_sync) from the async one (openshock/_async).

The async code is the single source of truth. Run this after editing anything under
openshock/_async:

    python scripts/unasync.py            # rewrite openshock/_sync
    python scripts/unasync.py --check    # exit 1 if openshock/_sync is out of date (used in CI)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "openshock" / "_async"
DST = ROOT / "openshock" / "_sync"

HEADER = "# This file is generated from openshock/_async by scripts/unasync.py. Do not edit it by hand.\n"

# Applied in order, on whole words.
REPLACEMENTS: list[tuple[str, str]] = [
    (r"\basync def\b", "def"),
    (r"\basync with\b", "with"),
    (r"\basync for\b", "for"),
    (r"\bawait ", ""),
    (r"\bAsyncOpenShock(\w*)Client\b", r"OpenShock\1Client"),
    (r"\b_AsyncBaseClient\b", "_BaseClient"),
    (r"\bAsync(\w+)Resource\b", r"\1Resource"),
    (r"\bhttpx\.AsyncClient\b", "httpx.Client"),
    (r"\bhttpx\.AsyncBaseTransport\b", "httpx.BaseTransport"),
    (r"\b__aenter__\b", "__enter__"),
    (r"\b__aexit__\b", "__exit__"),
    (r"\baclose\b", "close"),
]


def convert(source: str) -> str:
    for pattern, repl in REPLACEMENTS:
        source = re.sub(pattern, repl, source)
    return HEADER + source if source.strip() else source


def main() -> int:
    check = "--check" in sys.argv[1:]
    stale: list[Path] = []
    expected: set[Path] = set()

    for src in sorted(SRC.rglob("*.py")):
        dst = DST / src.relative_to(SRC)
        expected.add(dst)
        new = convert(src.read_text(encoding="utf-8"))
        old = dst.read_text(encoding="utf-8") if dst.exists() else None
        if new == old:
            continue
        stale.append(dst)
        if not check:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(new, encoding="utf-8")

    for dst in sorted(DST.rglob("*.py")) if DST.exists() else []:
        if dst not in expected:
            stale.append(dst)
            if not check:
                dst.unlink()

    if check and stale:
        print("openshock/_sync is out of date. Run `python scripts/unasync.py`. Stale files:")
        for path in stale:
            print(f"  {path.relative_to(ROOT)}")
        return 1
    if not check:
        print(f"unasync: {len(stale)} file(s) updated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
