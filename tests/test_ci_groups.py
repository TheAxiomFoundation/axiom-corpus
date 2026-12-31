"""The required check covers every test group and every job it stands for."""

import subprocess
from pathlib import Path

import pytest
import yaml

from tests.ci_groups import group_for

ROOT = Path(__file__).resolve().parents[1]
JOBS = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]
REQUIRED = JOBS["test"]
GROUPS = {
    JOBS[name]["env"]["CI_TEST_GROUP"]: name
    for name in REQUIRED["needs"]
    if "CI_TEST_GROUP" in JOBS[name].get("env", {})
}


def _commands(job):
    return [step["run"] for step in job["steps"] if "run" in step]


def test_every_test_file_belongs_to_a_group_that_the_required_check_waits_for():
    files = [path.relative_to(ROOT).as_posix() for path in (ROOT / "tests").rglob("test_*.py")]
    assert {group_for(path) for path in files} == set(GROUPS)
    for name in GROUPS.values():
        assert any("-p tests.ci_groups" in command for command in _commands(JOBS[name])), name


def test_the_required_check_combines_the_coverage_of_every_group():
    (combine,) = [
        line.split()
        for command in _commands(REQUIRED)
        for line in command.splitlines()
        if line.startswith("coverage combine ")
    ]
    assert sorted(combine[2:]) == sorted(f"coverage-{group}" for group in GROUPS)


def test_the_required_check_passes_only_when_every_job_it_needs_succeeded():
    assert REQUIRED["name"] == "test (3.14)"
    # Without always(), a failed job would skip this one, and GitHub counts a
    # skipped required check as passed.
    assert REQUIRED["if"] == "always()"
    first = REQUIRED["steps"][0]
    assert "if" not in first and "continue-on-error" not in first
    variables = {
        value.removeprefix("${{ needs.").removesuffix(".result }}"): name
        for name, value in first["env"].items()
    }
    assert set(variables) == set(REQUIRED["needs"])

    def passes(results):
        env = {variables[job]: result for job, result in results.items()}
        return subprocess.run(["/bin/bash", "-ec", first["run"]], env=env).returncode == 0

    good = dict.fromkeys(variables, "success")
    assert passes(good)
    for job in variables:
        for result in ("failure", "cancelled", "skipped", ""):
            assert not passes(good | {job: result}), (job, result)


@pytest.mark.parametrize("name", REQUIRED["needs"])
def test_no_job_behind_the_required_check_hides_a_failure(name):
    job = JOBS[name]
    assert "if" not in job and "continue-on-error" not in job
    assert not [step.get("name") for step in job["steps"] if "continue-on-error" in step]
