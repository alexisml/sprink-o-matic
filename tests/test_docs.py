"""The docs agree with themselves and with the repository.

- every link inside the repository, and its anchor, resolves;
- a marker "not in x.y.z yet" names the latest release (the manifest's version), so the pull request that
  bumps the version fails until each marker is turned into that release, and no other release is newer;
- the index in docs/FEATURES.md, the feature pages and the manual's "Not yet" page tell the same story;
- every test a page names exists.

The names in docs/AI-INSTRUCTIONS.md are checked against the code by ha/test_ai_instructions.py.
"""
import json
import pathlib
import re
import urllib.parse

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
TESTS = ROOT / "tests"
PAGES = sorted([ROOT / "README.md", *DOCS.rglob("*.md")])
VERSION = json.loads((ROOT / "custom_components/sprink_o_matic/manifest.json").read_text())["version"]
INDEX = re.compile(r"^\| \[(F-\d{3})\]\((\S+?)\) \| .* \| ([^|]+?) \|$", re.M)
LEGEND = ("Shipped", "Merged", "Built, not wired", "Decided", "Proposed", "Parked", "Dropped")
# Tests named by a design that isn't built yet: each feature here must not be shipped or merged.
PLANNED_TESTS = {"F-228"}


def _text(page: pathlib.Path) -> str:
    return page.read_text(encoding="utf-8")


def _prose(page: pathlib.Path) -> str:
    """A page without its code blocks."""
    return re.sub(r"^( *)(```|~~~).*?^\1\2 *$", "", _text(page), flags=re.M | re.S)


def _slug(heading: str) -> str:
    """The anchor GitHub gives a heading."""
    plain = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    plain = re.sub(r"<[^>]+>", "", plain).strip().lower()
    return re.sub(r"[^\w\- ]", "", plain).replace(" ", "-")


def _anchors(page: pathlib.Path) -> set[str]:
    out, seen = set(re.findall(r"<a id=\"([^\"]+)\"", _prose(page))), {}
    for heading in re.findall(r"^#{1,6} +(.+?) *#*$", _prose(page), re.M):
        slug = _slug(heading)
        n = seen[slug] = seen.get(slug, -1) + 1
        out.add(f"{slug}-{n}" if n else slug)
    return out


def _release(text: str) -> tuple[int, ...]:
    return tuple(int(n) for n in text.split("."))


def _index() -> dict[str, tuple[str, str]]:
    rows = INDEX.findall(_text(DOCS / "FEATURES.md"))
    assert len(rows) == len({r[0] for r in rows}), "a feature is in the index twice"
    return {fid: (link, status) for fid, link, status in rows}


def _shipped_or_merged(status: str) -> bool:
    return status.startswith(("Shipped", "Merged"))


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(ROOT)))
def test_links_resolve(page):
    bad = []
    prose = re.sub(r"`[^`\n]*`", "", _prose(page))
    for link in re.findall(r"\]\(<?([^)\s>]+)>?(?: \"[^\"]*\")?\)", prose):
        if re.match(r"[a-z]+:", link):
            continue
        path, _, anchor = urllib.parse.unquote(link).partition("#")
        target = (page.parent / path).resolve() if path else page
        if not target.exists() or anchor and target.suffix == ".md" and anchor not in _anchors(target):
            bad.append(link)
    assert not bad, bad


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(ROOT)))
def test_releases_named_are_true(page):
    """No page calls the latest release's contents missing, or names a release that doesn't exist yet."""
    text = _text(page)
    pending = {v for v in re.findall(r"\bnot in (\d{4}\.\d+\.\d+) yet", text, re.I)}
    assert pending <= {VERSION}, f"'not in x yet' must name {VERSION}: {pending}"
    newer = {v for v in re.findall(r"\b(20\d\d\.\d{1,2}\.\d+)\b", text) if _release(v) > _release(VERSION)}
    assert not newer, f"later than {VERSION}: {newer}"


def test_the_index_and_the_feature_pages_match():
    index = _index()
    headings: dict[str, str] = {}
    for page in sorted((DOCS / "features").glob("*.md")):
        for heading in re.findall(r"^#{2,4} (F-\d{3} .+)$", _prose(page), re.M):
            fid = heading[:5]
            assert fid not in headings, f"{fid} has two headings"
            headings[fid] = f"features/{page.name}#{_slug(heading)}"
    assert set(index) == set(headings)
    page_and_id = re.compile(r"[^#]+#f-\d{3}")        # the rest of an anchor may be an older one (test_links_resolve)
    assert {f: page_and_id.match(link)[0] for f, (link, _) in index.items()} == {
        f: page_and_id.match(link)[0] for f, link in headings.items()}


def test_statuses_use_the_legend():
    index = _index()
    bad = {f: s for f, (_, s) in index.items() if not s.startswith(LEGEND)
           or s.startswith("Merged") and f"not in {VERSION} yet" not in s}
    assert not bad, bad


def test_the_counts_match_the_index():
    index = _index()
    table = _text(DOCS / "FEATURES.md").split("**Counts,**", 1)[1].split("\n### ", 1)[0]
    rows = re.findall(r"^\| ([^|]+?) \| (\d+) \| ([^|]*?) \|$", table, re.M)
    for word in ("Merged", "Decided", "Parked", "Dropped"):
        count, ids = next((int(n), re.findall(r"F-\d{3}", ids)) for name, n, ids in rows if name.startswith(word))
        assert sorted(ids) == sorted(f for f, (_, s) in index.items() if s.startswith(word)), word
        assert count == len(ids), word
    assert sum(int(n) for _, n, _ in rows) == len(index)


def test_not_yet_lists_no_shipped_feature_whole():
    """The manual's "Not yet" page: a feature the index calls merged is under "Merged", a parked one under
    "Parked", and every decided one is listed. A shipped feature may appear for the part still to come, so
    its index row must say so."""
    parts = dict(re.findall(r"^## (\w+)[^\n]*\n(.*?)(?=^## |\Z)", _text(DOCS / "manual/not-yet.md"), re.M | re.S))
    listed = {name: set(re.findall(r"\[(F-\d{3})\]", body)) for name, body in parts.items()}
    assert {"Merged", "Decided", "Parked"} <= set(listed)
    for fid, (_, status) in _index().items():
        if status.startswith("Merged"):
            assert fid in listed["Merged"], fid
        elif status.startswith("Parked"):
            assert fid in listed["Parked"], fid
        elif status.startswith("Decided"):
            assert fid in listed["Decided"], fid
        elif status.startswith("Dropped"):
            assert not any(fid in ids for ids in listed.values()), fid
        elif status.startswith("Shipped"):
            assert fid not in listed["Merged"] or f"not in {VERSION} yet" in status, fid
            assert fid not in listed["Decided"] or re.search(r"not built|not wired", status, re.I), fid


def test_the_tests_named_exist():
    sources = {str(p.relative_to(TESTS)): p.read_text(encoding="utf-8") for p in TESTS.rglob("*.py")}
    index, bad = _index(), []
    for page in PAGES:
        feature = ""
        for line in _text(page).splitlines():
            if m := re.match(r"#{2,4} (F-\d{3}) ", line):
                feature = m[1]
            if feature in PLANNED_TESTS and not _shipped_or_merged(index[feature][1]):
                continue
            for file, test in re.findall(r"`(?:tests/)?((?:\w+/)*test_\w+\.py)(?:::(test_\w+))?`", line):
                if file not in sources or test and not re.search(rf"def {test}\b", sources[file]):
                    bad.append(f"{page.name}: {file}::{test}")
    assert not bad, bad
