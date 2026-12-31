"""What scripts/mutate.py mutates: the lines a branch changed, read from its diff."""
import importlib.util
import re
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("mutate", Path(__file__).parent.parent / "scripts" / "mutate.py")
mutate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mutate)


def test_the_container_has_the_browsers_of_the_panels_own_playwright():
    lock = (Path(__file__).parent.parent / "frontend" / "package-lock.json").read_text()
    assert re.fullmatch(r"mcr\.microsoft\.com/playwright:v\d+\.\d+\.\d+-noble", mutate.image(lock))
    other = '{"packages": {"node_modules/@playwright/test": {"version": "9.8.7"}}}'
    assert mutate.image(other).endswith(":v9.8.7-noble")


def test_it_takes_two_workers_unless_told_otherwise():
    """On every part: a machine in use is slowed by more, and one with many cores can be given them."""
    assert mutate.options([]).workers == 2 and mutate.options(["core", "--workers", "6"]).workers == 6
    assert " -n 6 " in mutate.pytest_command(6, []) and mutate.pytest_command(6, []).endswith(" tests/core")
    assert mutate.pytest_command(2, ["tests/a.py", "tests/b.py"]).endswith(" tests/a.py tests/b.py")


def test_the_lines_changed_are_the_new_ones_by_file():
    """One line, several, and lines only taken out, which leave nothing to break; a file taken out has none."""
    assert mutate.changed("""\
--- a/core/home.py
+++ b/core/home.py
@@ -20 +20 @@ from .planner import Why
-DAYS = 7
+DAYS = 8
@@ -30,0 +31,3 @@ def watering():
+a
+b
+c
@@ -50,2 +53,0 @@ def gone():
-x
-y
--- a/core/only_less.py
+++ b/core/only_less.py
@@ -1 +0,0 @@
-z
--- a/core/old.py
+++ /dev/null
@@ -1,2 +0,0 @@
-z
-z
--- a/core/view.py
+++ b/core/view.py
@@ -9 +9 @@
-1
+2
""") == {"core/home.py": [(20, 20), (31, 33)], "core/view.py": [(9, 9)]}
