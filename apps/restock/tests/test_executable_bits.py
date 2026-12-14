"""The scripts CI runs must be committed executable (the repo is edited on Windows, where git ignores the mode)."""
import shutil
import subprocess
from pathlib import Path

import pytest

APP_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ("tests/unit.sh", "tests/integration.sh", "app/entrypoint.sh")


def _index_modes() -> dict[str, str]:
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    result = subprocess.run(["git", "ls-files", "-s", *SCRIPTS], cwd=APP_ROOT, capture_output=True, text=True)
    if result.returncode != 0 or not result.stdout.strip():
        pytest.skip("not a git checkout")
    modes = {}
    for line in result.stdout.splitlines():
        meta, path = line.split("\t", 1)
        modes[path] = meta.split()[0]
    return modes


def test_ci_scripts_are_committed_executable():
    modes = _index_modes()
    assert {path.removeprefix("apps/restock/"): mode for path, mode in modes.items()} == {
        script: "100755" for script in SCRIPTS
    }
