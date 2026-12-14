import hashlib
from pathlib import Path

from lib._constants import SCHEMA_VERSION
from lib.atomic_write import atomic_write
from lib.stable_json import stable_dumps

_HASH_CHUNK_BYTES = 65536


def _sha256_of_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(_HASH_CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_of_dir(root: Path, glob: str) -> dict[str, str]:
    if not root.is_dir():
        return {}
    files = (
        p
        for p in sorted(root.rglob(glob))
        if p.is_file() and "__pycache__" not in p.parts
    )
    return {p.relative_to(root).as_posix(): _sha256_of_file(p) for p in files}


def params_sha256(scope: dict, thresholds: dict) -> str:
    payload = stable_dumps({"scope": scope, "thresholds": thresholds})
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def write_audit(
    inputs_dir: Path, out_dir: Path, scope: dict, thresholds: dict, tools_root: Path
) -> None:
    audit = {
        "schema_version": SCHEMA_VERSION,
        "inputs_sha256": sha256_of_dir(inputs_dir, "*"),
        "tools_sha256": sha256_of_dir(tools_root, "*.py"),
        "params_sha256": params_sha256(scope, thresholds),
    }
    atomic_write(out_dir / "audit.json", stable_dumps(audit) + "\n")
