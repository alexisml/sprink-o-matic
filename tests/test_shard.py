"""CI runs the suite in parts, one per runner (.github/workflows/tests.yml): none of it may be lost."""
import pathlib

import pytest

from tests.conftest import shard

WORKFLOW = pathlib.Path(__file__).parents[1] / ".github/workflows/tests.yml"


@pytest.mark.parametrize("n", [1, 2, 4, 7])
def test_the_parts_are_the_whole_suite_each_test_once(n):
    items = list(range(23))
    assert sorted(i for k in range(n) for i in shard(items, f"{k}/{n}")) == items


@pytest.mark.parametrize("part", ["4/4", "-1/4", "0/0"])
def test_a_part_that_does_not_exist_is_refused(part):
    with pytest.raises(pytest.UsageError):
        shard([1, 2, 3], part)


def test_ci_runs_every_part_and_the_required_check_needs_them_all():
    yaml = pytest.importorskip("yaml")                      # Home Assistant brings it
    jobs = yaml.safe_load(WORKFLOW.read_text())["jobs"]
    parts = jobs["suite"]["strategy"]["matrix"]["part"]
    assert parts == list(range(len(parts)))
    run = next(s["run"] for s in jobs["suite"]["steps"] if s.get("name") == "Run the tests")
    assert "--shard ${{ matrix.part }}/${{ strategy.job-total }}" in run
    check = jobs["tests"]
    assert check["needs"] == "suite" and check["if"] == "always()"        # skipped would count as passed
    assert any("needs.suite.result != 'success'" in s.get("if", "") and s["run"] == "exit 1" for s in check["steps"])
    assert jobs["suite"]["outputs"]["parts"] == "${{ strategy.job-total }}"
    cover = next(s for s in check["steps"] if s.get("name") == "Coverage")
    assert cover["env"]["PARTS"] == "${{ needs.suite.outputs.parts }}"
    assert cover["run"].index('"$got" -eq "$PARTS" ] || {') < cover["run"].index("coverage combine")
