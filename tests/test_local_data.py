"""data/local holds what a source's terms do not allow to be passed on
(CoinGecko's figures, fetched with the user's own key): nothing under it may
be in the repository."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def test_no_file_under_data_local_is_tracked():
    if git("rev-parse", "--is-inside-work-tree").returncode:
        pytest.skip("not a git checkout")
    listed = git("ls-files", "data/local")
    assert listed.returncode == 0, listed.stderr
    assert listed.stdout == "", f"tracked, but not to be passed on:\n{listed.stdout}"


def test_data_local_is_ignored():
    if git("rev-parse", "--is-inside-work-tree").returncode:
        pytest.skip("not a git checkout")
    # check-ignore exits 0 when the path is ignored, whether or not it exists.
    assert git("check-ignore", "-q", "data/local/coingecko/supply.csv").returncode == 0
