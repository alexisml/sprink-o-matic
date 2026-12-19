#!/usr/bin/env python3
"""Check that every outside link in docs/AI-INSTRUCTIONS.md loads (HTTP 200 after redirects): its autolinks
and its Markdown links.

The tests can't: Home Assistant's test plugin blocks the network. Run it by hand when the file's
references change:

    python3 scripts/check_ai_links.py
"""
from __future__ import annotations

import pathlib
import re
import sys
import urllib.request

DOC = pathlib.Path(__file__).resolve().parents[1] / "docs" / "AI-INSTRUCTIONS.md"


def links(text: str) -> list[str]:
    """Every outside link: autolinks (<https://...>) and Markdown links ([text](https://...)), once each."""
    found = re.findall(r"<(https?://[^>\s]+)>|\]\((https?://[^)\s]+)\)", text)
    return list(dict.fromkeys(a or b for a, b in found))


def main() -> int:
    bad = 0
    for url in links(DOC.read_text(encoding="utf-8")):
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 - the doc's own https links
                status = r.status
        except Exception as e:  # noqa: BLE001 - report any failure as that link's
            status = e
        print(f"{status} {url}")
        bad += status != 200
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
