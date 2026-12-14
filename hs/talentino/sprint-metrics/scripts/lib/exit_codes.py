from __future__ import annotations

from enum import IntEnum


class ExitCode(IntEnum):
    OK = 0
    NOT_FOUND = 3
    FILE_NOT_FOUND = 4
    VALIDATION_ERROR = 5
    UPSTREAM_ERROR = 8
