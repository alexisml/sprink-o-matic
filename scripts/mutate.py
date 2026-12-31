#!/usr/bin/env python3
"""Mutation testing of what a branch changes: break each changed line in small ways and see whether a test fails.

A mutant that survives is a line no test holds to what it does. Kill it with a test, or say why it changes nothing.

Usage:
  uv run python scripts/mutate.py                    # the lines changed since origin/main, core and panel
  uv run python scripts/mutate.py panel              # the panel alone (needs `npm ci` in frontend/)
  uv run python scripts/mutate.py panel --container  # the same in Docker
  uv run python scripts/mutate.py core --tests tests/core/test_home.py tests/core/test_view.py
  uv run python scripts/mutate.py panel --tests simulator.spec.ts
  uv run python scripts/mutate.py --workers 6        # six at a time, not two
  uv run python scripts/mutate.py --whole            # all of each changed file
  uv run python scripts/mutate.py --base HEAD~1      # changed since another commit

`--container` is for a Mac: every browser started there leaves something taken in the window server until the session
ends, and a run starts thousands. It needs Docker running, and fetches Playwright's own image.

Of the core, what is committed is tested, in a worktree of its own; of the panel, the files as they are, in a copy. The
tools (cosmic-ray, Stryker) are fetched when it runs, at the versions below: neither the build nor CI depends on them.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STRYKER = "@stryker-mutator/core@10.2.0"
COSMIC_RAY = "cosmic-ray==8.10.0"
WORKERS = 2                                  # processors in use at a time: the machine is somebody's
CORE, PANEL = "custom_components/sprink_o_matic/core", "frontend/src"
# Swaps of operators that fail on any test (`a | b` as `a ** b`), or that say what another one says already.
NOISE = [r"core/ReplaceBinaryOperator_(?!Sub_Add|Add_Sub|Mul_Div|Div_Mul|BitOr_BitAnd|BitAnd_BitOr)",
         r"core/ReplaceComparisonOperator_(Is_(?!IsNot)|IsNot_(?!Is$))",
         r"core/ReplaceComparisonOperator_(?!Is).*_Is(Not)?$"]


def changed(diff: str) -> dict[str, list[tuple[int, int]]]:
    """The lines each file has new or different, from `git diff -U0`: first and last of each stretch."""
    out: dict[str, list[tuple[int, int]]] = {}
    lines: list[tuple[int, int]] = []
    for line in diff.splitlines():
        if line.startswith("+++ "):
            lines = out.setdefault(line[6:], []) if line.startswith("+++ b/") else []
        elif m := re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@", line):
            first, count = int(m[1]), int(m[2] or 1)
            if count:
                lines.append((first, first + count - 1))
    return {name: stretches for name, stretches in out.items() if stretches}


def git(*command: str) -> str:
    return subprocess.run(["git", *command], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def run(*command: str, cwd: Path = ROOT, **env: str) -> None:
    print("$", *command, flush=True)
    subprocess.run(command, cwd=cwd, check=True, env=os.environ | env)


def image(lock: str) -> str:
    """Playwright's image with the browsers of the version that `package-lock.json` has."""
    version = json.loads(lock)["packages"]["node_modules/@playwright/test"]["version"]
    return f"mcr.microsoft.com/playwright:v{version}-noble"


def in_container(command: list[str], env: dict[str, str], cpus: int) -> None:
    """Runs it on a copy of the files as they are, with node_modules of its own: the Mac's aren't Linux's."""
    with tempfile.TemporaryDirectory() as tmp:
        for name in git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0"):
            if name and (ROOT / name).is_file():
                (Path(tmp) / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / name, Path(tmp) / name)
        given = [x for name, value in env.items() for x in ("-e", f"{name}={value}")]
        me = f"{os.getuid()}:{os.getgid()}"                  # what it writes is mine, to be deleted after
        run("docker", "run", "--rm", "--init", f"--cpus={cpus}", "--user", me, "-e", "HOME=/tmp",
            *given, "-v", f"{tmp}:/repo", "-w", "/repo",
            image((ROOT / "frontend/package-lock.json").read_text()), "sh", "-c",
            'npm ci --prefix frontend --no-audit --no-fund && exec "$@"', "sh", *command)
        results = ROOT / "frontend/test-results"
        results.mkdir(exist_ok=True)
        shutil.copy2(Path(tmp) / "frontend/test-results/mutation.json", results)


def panel(files: dict[str, list[tuple[int, int]]], whole: bool, tests: list[str], workers: int, container: bool
          ) -> None:
    what = [f if whole else f"{f}:{first}-{last}" for f, stretches in files.items() for first, last in stretches]
    command = ["npx", "-y", STRYKER, "run", "frontend/stryker.config.mjs", "--mutate", ",".join(dict.fromkeys(what))]
    env = {"WORKERS": str(workers)} | ({"SPECS": " ".join(tests)} if tests else {})
    if container:
        in_container(command, env, workers)
    else:
        run(*command, **env)


def pytest_command(workers: int, tests: list[str]) -> str:
    return f"{sys.executable} -m pytest -x -n {workers} -p no:cacheprovider {' '.join(tests or ['tests/core'])}"


def core(base: str, files: dict[str, list[tuple[int, int]]], whole: bool, tests: list[str], workers: int) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tree, tool = Path(tmp) / "tree", ("uvx", "--from", COSMIC_RAY)
        run("git", "worktree", "add", "--detach", str(tree), "HEAD")
        try:
            (Path(tmp) / "cr.toml").write_text("\n".join([
                "[cosmic-ray]", f"module-path = {json.dumps(list(files))}", "timeout = 600.0", "excluded-modules = []",
                f"test-command = {json.dumps(pytest_command(workers, tests))}",
                "[cosmic-ray.distributor]", 'name = "local"',
                "[cosmic-ray.filters.git-filter]", f"branch = {json.dumps(base)}",
                "[cosmic-ray.filters.operators-filter]", f"exclude-operators = {json.dumps(NOISE)}"]))
            config, session = str(Path(tmp) / "cr.toml"), str(Path(tmp) / "session.sqlite")
            run(*tool, "cosmic-ray", "init", config, session, cwd=tree)
            run(*tool, "cr-filter-operators", session, config, cwd=tree)
            if not whole:
                run(*tool, "cr-filter-git", "--config", config, session, cwd=tree)
            run(*tool, "cosmic-ray", "baseline", config, cwd=tree)     # tests that fail unbroken would "find" it all
            run(*tool, "cosmic-ray", "exec", config, session, cwd=tree)
            run(*tool, "cr-report", session, "--surviving-only", "--show-diff", cwd=tree)
            with contextlib.closing(sqlite3.connect(session)) as db:          # the report counts the ones left out too
                print("core:", dict(db.execute("SELECT lower(test_outcome), count(*) FROM work_results "
                                               "WHERE worker_outcome = 'NORMAL' GROUP BY 1")))
        finally:
            run("git", "worktree", "remove", "--force", str(tree))


def options(given: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("part", nargs="?", choices=["core", "panel"], help="one of the two; both without it")
    p.add_argument("--base", default="origin/main")
    p.add_argument("--whole", action="store_true", help="all of each changed file, not its changed lines")
    p.add_argument("--tests", nargs="+", default=[], help="the tests to run on each mutant (default: all of its part)")
    p.add_argument("--container", action="store_true", help="the panel's in Docker")
    p.add_argument("--workers", type=int, default=WORKERS, help="tests at a time (default: %(default)s)")
    return p.parse_args(given)


def main() -> None:
    a = options()
    base = git("merge-base", a.base, "HEAD").strip()
    files = changed(git("diff", "-U0", base, "--", f"{CORE}/*.py", f"{PANEL}/*.ts"))
    for part, under in (("core", CORE), ("panel", PANEL)):
        its = {f: s for f, s in files.items() if f.startswith(under)}
        if a.part not in (None, part):
            continue
        if not its:
            print(f"{part}: nothing changed since {a.base}")
        elif part == "core":
            core(base, its, a.whole, a.tests, a.workers)
        else:
            panel(its, a.whole, a.tests, a.workers, a.container)


if __name__ == "__main__":
    main()
