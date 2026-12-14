"""
LocalDebugLogger — structured debug logging for local Docker-based debugging.

Standalone module (no HiredScore dependencies). Bundled with each debug skill and
mounted into the Docker container. Writes structured JSON files to a configurable
output directory so intermediate pipeline data (raw LLM output, enricher results,
etc.) is captured and persists on the host via a volume mount.

Data is already anonymized upstream by the ``mongodb-data-sync`` export, so this
logger does not perform any PII anonymization of its own.

Usage:
    from local_debug_logger import LocalDebugLogger

    logger = LocalDebugLogger("candidate_parsing")
    logger.log_step("llm_raw_output", {"output": raw_text, "tokens": 1234})
    logger.log_raw_output("llm_raw_output", raw_text)
    logger.finalize()
"""

import json
import os
import threading
from datetime import datetime


class _DebugJsonEncoder(json.JSONEncoder):
    """JSON encoder that handles common non-serializable types."""

    MAX_STR_LEN = 500_000  # 500KB per string field (disk only, not truncated)

    def default(self, obj):
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, bytes):
            try:
                return obj.decode("utf-8", errors="replace")[: self.MAX_STR_LEN]
            except Exception:
                return f"<bytes len={len(obj)}>"
        if isinstance(obj, set):
            return list(obj)
        # bson.ObjectId and similar — convert to string
        if hasattr(obj, "__str__"):
            return str(obj)
        return f"<non-serializable {type(obj).__name__}>"


class LocalDebugLogger:
    """Thread-safe structured debug logger that writes JSON files to disk.

    Each call to log_step() writes a numbered JSON file and prints a summary
    line to stdout.  At the end, finalize() writes a _summary.json index.

    Args:
        service_name: e.g. "candidate_parsing" or "application_service"
        output_dir:   root dir; logs go to {output_dir}/{service_name}/{run_id}/
        enabled:      if False, all methods are silent no-ops
    """

    def __init__(self, service_name, output_dir="/tmp/hs_debug_logs", enabled=True):
        self._service_name = service_name
        self._enabled = enabled
        self._output_dir = output_dir
        self._run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        self._log_dir = None  # created lazily on first write
        self._step_counter = 0
        self._steps = []
        self._lock = threading.Lock()

    @property
    def run_dir(self):
        """Return the path where logs will be written (lazy — dir created on first write)."""
        if self._log_dir:
            return self._log_dir
        return os.path.join(self._output_dir, self._service_name, self._run_id)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def log_step(self, step_name, data, summary=None):
        """Write a numbered JSON file for a pipeline step.

        Args:
            step_name: short identifier, e.g. "llm_raw_output"
            data:      dict of data to serialize (arbitrary nesting)
            summary:   optional one-line summary for stdout (auto-generated if None)
        """
        if not self._enabled:
            return

        with self._lock:
            self._step_counter += 1
            step_num = self._step_counter

        ts = datetime.now().isoformat()
        filename = f"{step_num:02d}_{step_name}.json"

        record = {
            "step": step_num,
            "step_name": step_name,
            "timestamp": ts,
            "service": self._service_name,
            "data": data,
        }

        self._ensure_log_dir()
        filepath = os.path.join(self._log_dir, filename)
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(record, f, indent=2, cls=_DebugJsonEncoder)
        except Exception as e:
            print(f"  [LOCAL-DEBUG] WARNING: Could not write {filepath}: {e}")

        # stdout summary
        if summary is None:
            summary = self._auto_summary(data)
        print(f"  [LOCAL-DEBUG] Step {step_num}: {step_name} — {summary}")

        with self._lock:
            self._steps.append(
                {
                    "step": step_num,
                    "step_name": step_name,
                    "timestamp": ts,
                    "filename": filename,
                }
            )

    def log_raw_output(self, source_name, raw_text):
        """Write raw text output to a plain .txt file (not JSON-wrapped).

        Useful for large raw outputs like LLM streaming results.
        """
        if not self._enabled:
            return

        self._ensure_log_dir()
        filename = f"{source_name}.raw.txt"
        filepath = os.path.join(self._log_dir, filename)
        try:
            text = raw_text if isinstance(raw_text, str) else str(raw_text)
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(text)
            print(
                f"  [LOCAL-DEBUG] Raw output: {source_name} ({len(text)} chars) -> {filename}"
            )
        except Exception as e:
            print(f"  [LOCAL-DEBUG] WARNING: Could not write {filepath}: {e}")

    def finalize(self):
        """Write _summary.json and print final log directory info."""
        if not self._enabled:
            return
        if not self._log_dir:
            print("  [LOCAL-DEBUG] No debug logs were written.")
            return

        summary_path = os.path.join(self._log_dir, "_summary.json")
        summary = {
            "service": self._service_name,
            "run_id": self._run_id,
            "total_steps": len(self._steps),
            "log_dir": self._log_dir,
            "steps": self._steps,
        }
        try:
            with open(summary_path, "w", encoding="utf-8") as f:
                json.dump(summary, f, indent=2)
        except Exception as e:
            print(f"  [LOCAL-DEBUG] WARNING: Could not write summary: {e}")

        files = [f for f in os.listdir(self._log_dir) if not f.startswith(".")]
        print(f"\n{'=' * 60}")
        print(f"Debug Logs ({len(files)} files)")
        print(f"{'=' * 60}")
        print(f"  Directory: {self._log_dir}")
        for fname in sorted(files):
            fpath = os.path.join(self._log_dir, fname)
            size = os.path.getsize(fpath)
            print(f"    {fname} ({self._human_size(size)})")
        print(
            f"\n  To view on host: ls ~/hs_debug_logs/{self._service_name}/{self._run_id}/"
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_log_dir(self):
        if self._log_dir is None:
            self._log_dir = os.path.join(
                self._output_dir, self._service_name, self._run_id
            )
            os.makedirs(self._log_dir, exist_ok=True)

    def _auto_summary(self, data):
        """Generate a short summary string from data dict."""
        if not isinstance(data, dict):
            return str(type(data).__name__)
        parts = []
        for key, val in list(data.items())[:4]:
            if isinstance(val, str):
                parts.append(f"{key}=str({len(val)} chars)")
            elif isinstance(val, dict):
                parts.append(f"{key}=dict({len(val)} keys)")
            elif isinstance(val, list):
                parts.append(f"{key}=list({len(val)} items)")
            elif isinstance(val, (int, float, bool)):
                parts.append(f"{key}={val}")
            else:
                parts.append(f"{key}={type(val).__name__}")
        if len(data) > 4:
            parts.append(f"... +{len(data) - 4} more")
        return ", ".join(parts) if parts else "(empty)"

    @staticmethod
    def _human_size(nbytes):
        for unit in ("B", "KB", "MB", "GB"):
            if nbytes < 1024:
                return f"{nbytes:.0f}{unit}" if unit == "B" else f"{nbytes:.1f}{unit}"
            nbytes /= 1024
        return f"{nbytes:.1f}TB"
