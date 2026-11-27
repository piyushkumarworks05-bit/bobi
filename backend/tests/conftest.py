"""The private grader is deliberately optional and outside the repository."""

import os
from pathlib import Path

import pytest


@pytest.fixture
def external_bank():
    configured = os.environ.get("ANALYST_GRADING_BANK")
    if not configured:
        pytest.skip(
            "External grading disabled: set ANALYST_GRADING_BANK to a bank outside the repository."
        )
    path = Path(configured).resolve()
    repository = Path(__file__).resolve().parents[1]
    if path == repository or repository in path.parents:
        pytest.fail("ANALYST_GRADING_BANK must be outside the repository.")
    if not path.is_dir():
        pytest.fail("ANALYST_GRADING_BANK is not an existing directory.")
    return path
