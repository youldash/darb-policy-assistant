"""Monitoring: one JSON log per question, with steps, times, tools and errors."""

import json
import time
import uuid
from contextlib import contextmanager
from datetime import datetime

from .guardrails import mask_pii


class Trace:
    """Records what each step did. Personal data is masked before it is stored."""

    def __init__(self, question):
        self.run_id = uuid.uuid4().hex[:8]
        self.started = datetime.now().astimezone()
        self.question = mask_pii(question)[0][:300]
        self.status = "running"
        self.total_ms = 0
        self.steps = []
        self._clock = time.perf_counter()

    @contextmanager
    def step(self, name, tool=None, agent=None):
        """Time one step. The caller adds details to the dict it receives."""
        record = {"step": name, "result": "ok", "ms": 0}
        if tool:
            record["tool"] = tool
        start = time.perf_counter()
        try:
            yield record
        except Exception as error:
            record["result"] = "error"
            record["error"] = mask_pii(f"{type(error).__name__}: {error}")[0][:300]
            raise
        finally:
            record["ms"] = round((time.perf_counter() - start) * 1000)
            if agent is not None:
                record["tokens"] = agent.last_tokens
            self.steps.append(record)

    def finish(self, status, log_dir=None):
        """Close the run and save it. Returns the log file's path."""
        self.status = status
        self.total_ms = round((time.perf_counter() - self._clock) * 1000)
        if log_dir is None:
            return None
        log_dir.mkdir(parents=True, exist_ok=True)
        path = log_dir / f"{self.started:%Y%m%d-%H%M%S}_{self.run_id}.json"
        path.write_text(json.dumps(self.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def as_dict(self):
        return {
            "run_id": self.run_id,
            "started": self.started.isoformat(timespec="seconds"),
            "question": self.question,
            "status": self.status,
            "total_ms": self.total_ms,
            "total_tokens": sum(s.get("tokens", 0) for s in self.steps),
            "steps": self.steps,
        }

    def table(self):
        """Return the steps as a Markdown table."""
        rows = ["| Step | Result | Time (ms) | Tokens | Details |", "|---|---|---|---|---|"]
        for s in self.steps:
            details = "; ".join(
                f"{key}: {_one_line(value)}"
                for key, value in s.items()
                if value and key not in ("step", "result", "ms", "tokens")
            )
            rows.append(
                f"| {s['step']} | {s['result']} | {s['ms']} | {s.get('tokens', '')} | {details} |"
            )
        return "\n".join(rows)


def _one_line(value):
    text = ", ".join(map(str, value)) if isinstance(value, list) else str(value)
    return text.replace("|", "/").replace("\n", " ")
