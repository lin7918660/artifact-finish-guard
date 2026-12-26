"""Progress-based completion guard for a single bounded task.

The caller supplies trusted checkpoint evidence and enforces the verdict.
The guard never executes commands, calls a model, or decides semantic quality.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Mapping, Optional, Sequence


@dataclass(frozen=True)
class Decision:
    status: str
    reason: str
    progressed: bool = False


TERMINAL_STATES = frozenset(("SUCCEEDED", "FAILED", "STALLED", "DEADLINE"))
MAX_ARTIFACTS = 16
MAX_OBSERVED_DIGESTS = 4096


class Guard:
    """Track work milestones, content evidence and completion for one task.

    All timestamps must be in the same monotonic clock domain. Stages may
    advance along the explicitly configured sequence, never by oscillation.
    Artifact maps are snapshots from a trusted observer, not agent claims.
    """

    def __init__(self, *, stall_seconds: float, deadline_seconds: float,
                 artifacts: Sequence[str], baseline: Mapping[str, str],
                 stages: Sequence[str] = (), start: Optional[float] = None):
        if not all(isinstance(v, (float, int)) and not isinstance(v, bool)
                   and math.isfinite(v) and v > 0
                   for v in (stall_seconds, deadline_seconds)):
            raise ValueError("time limits must be positive finite numbers")
        if stall_seconds > deadline_seconds:
            raise ValueError("stall must not exceed deadline")
        if (not artifacts or len(artifacts) > MAX_ARTIFACTS
                or len(set(artifacts)) != len(artifacts)
                or not all(isinstance(x, str) and x for x in artifacts)):
            raise ValueError("one to sixteen distinct artifact names required")
        if len(set(stages)) != len(stages) or not all(isinstance(x, str) and x for x in stages):
            raise ValueError("stages must contain distinct names")
        self.artifacts = tuple(artifacts)
        self._stages = {name: i for i, name in enumerate(stages)}
        self._stage_high = -1
        self._revision = 0
        self.stall_seconds = float(stall_seconds)
        self.deadline_seconds = float(deadline_seconds)
        self.start = self.last_progress = self.last_observed = self._timestamp(start)
        self.baseline = self._validated_snapshot(baseline)
        self._latest = dict(self.baseline)
        self._seen = {(name, digest) for name, digest in self.baseline.items()}
        self._decision: Optional[Decision] = None

    @staticmethod
    def _timestamp(now: Optional[float]) -> float:
        value = time.monotonic() if now is None else now
        if not isinstance(value, (float, int)) or isinstance(value, bool) or not math.isfinite(value):
            raise ValueError("timestamp must be finite")
        return float(value)

    def _validated_snapshot(self, snapshot: Mapping[str, str]) -> dict[str, str]:
        if not isinstance(snapshot, Mapping):
            raise ValueError("artifact snapshot must be a mapping")
        checked = {}
        for name, digest in snapshot.items():
            if (name not in self.artifacts or not isinstance(digest, str)
                    or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest)):
                raise ValueError("unexpected artifact or invalid SHA-256 digest")
            checked[name] = digest
        return checked

    def _advance_time(self, now: Optional[float]) -> float:
        value = self._timestamp(now)
        if value < self.last_observed:
            raise ValueError("monotonic timestamp moved backwards")
        self.last_observed = value
        return value

    def _expire(self, t: float) -> Optional[Decision]:
        if self._decision:
            return self._decision
        if t - self.start >= self.deadline_seconds:
            self._decision = Decision("DEADLINE", "hard_deadline")
        elif t - self.last_progress >= self.stall_seconds:
            self._decision = Decision("STALLED", "no_new_work_evidence")
        return self._decision

    def observe(self, *, now: Optional[float] = None,
                snapshot: Optional[Mapping[str, str]] = None,
                stage: Optional[str] = None, revision: Optional[int] = None) -> Decision:
        """Heartbeat alone is not progress. Repeated digests/IDs are not progress."""
        if self._decision:
            return self._decision
        checked = self._validated_snapshot(snapshot) if snapshot is not None else None
        if revision is not None and (not isinstance(revision, int)
                or isinstance(revision, bool) or revision < 0):
            raise ValueError("revision must be a non-negative integer")
        t = self._advance_time(now)
        expired = self._expire(t)
        if expired:
            return expired
        reasons = []
        if stage is not None:
            index = self._stages.get(stage, -1)
            if index > self._stage_high:
                self._stage_high = index
                reasons.append("new_milestone")
        if revision is not None and revision > self._revision:
            self._revision = revision
            reasons.append("higher_revision")
        if checked is not None:
            self._latest = checked
            new = set(checked.items()) - self._seen
            # Limit memory even if an adapter reports unbounded varieties.
            if new and len(self._seen) + len(new) <= MAX_OBSERVED_DIGESTS:
                self._seen.update(new)
                reasons.append("new_artifact_content")
        if reasons:
            self.last_progress = t
        return Decision("RUNNING", "+".join(reasons) or "no_new_work", bool(reasons))

    def finish(self, *, process_ok: bool, snapshot: Mapping[str, str],
               now: Optional[float] = None) -> Decision:
        """Success requires a successful worker plus all expected fresh outputs.

        This verifies content provenance only, not correctness of a result.
        Semantic/quality validation remains the caller's responsibility.
        """
        if self._decision:
            return self._decision
        d = self.observe(now=now, snapshot=snapshot)
        if d.status in TERMINAL_STATES:
            return d
        if process_ok is not True:
            self._decision = Decision("FAILED", "worker_failed")
        elif any(name not in self._latest or self._latest[name] == self.baseline.get(name)
                 for name in self.artifacts):
            self._decision = Decision("FAILED", "required_fresh_artifact_missing")
        else:
            self._decision = Decision("SUCCEEDED", "worker_ok_and_fresh_artifacts")
        return self._decision
