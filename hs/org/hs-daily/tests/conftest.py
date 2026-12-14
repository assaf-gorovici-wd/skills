import json
import os
import sys
from pathlib import Path

import pytest

_TESTS_DIR = Path(__file__).resolve().parent
_SCRIPTS = _TESTS_DIR.parent / "scripts"
for _path in (_SCRIPTS, _TESTS_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from lib._constants import CRITICAL_CONFIG_PATH, DET_ENV  # noqa: E402


@pytest.fixture(autouse=True, scope="session")
def _det_env() -> None:
    os.environ.update(DET_ENV)


@pytest.fixture(scope="session")
def scripts_dir() -> Path:
    return _SCRIPTS


@pytest.fixture(scope="session")
def critical_config() -> dict:
    return json.loads(CRITICAL_CONFIG_PATH.read_text(encoding="utf-8"))
