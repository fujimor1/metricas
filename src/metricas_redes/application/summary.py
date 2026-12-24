from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from ..domain.models import Platform, PostMetrics, PostRef


@dataclass
class LinkResult:
    ref: PostRef
    platform: Platform
    status: str  # "ok" | "failed"
    attempts: int
    duration_ms: int
    error_code: str | None = None
    error_message: str | None = None
    metrics: PostMetrics | None = None

    def to_dict(self) -> dict:
        d = {
            "sheet": self.ref.sheet,
            "row": self.ref.row,
            "owner": self.ref.owner,
            "url": self.ref.url,
            "platform": self.platform.value,
            "status": self.status,
            "attempts": self.attempts,
            "duration_ms": self.duration_ms,
        }
        if self.status == "failed":
            d.update(error_code=self.error_code, error_message=self.error_message)
        elif self.metrics:
            m = self.metrics
            d.update(likes=m.likes, comments=m.comments, shares=m.shares, views=m.views, saves=m.saves)
        return d


@dataclass
class RunSummary:
    run_id: str
    started_at: datetime
    total_pending: int = 0
    results: list[LinkResult] = field(default_factory=list)
    skipped: Counter = field(default_factory=Counter)
    aborted_reason: str | None = None
    dry_run: bool = False

    @property
    def ok(self) -> list[LinkResult]:
        return [r for r in self.results if r.status == "ok"]

    @property
    def failed(self) -> list[LinkResult]:
        return [r for r in self.results if r.status == "failed"]

    def errors_by_code(self) -> dict[str, int]:
        return dict(Counter(r.error_code for r in self.failed))

    def to_dict(self) -> dict:
        durations = sorted(r.duration_ms for r in self.results)
        p50 = durations[len(durations) // 2] if durations else None
        return {
            "run_id": self.run_id,
            "started_at": self.started_at.isoformat(),
            "dry_run": self.dry_run,
            "total_pending": self.total_pending,
            "processed": len(self.results),
            "ok": len(self.ok),
            "failed": len(self.failed),
            "skipped": dict(self.skipped),
            "errors_by_code": self.errors_by_code(),
            "median_link_ms": p50,
            "aborted_reason": self.aborted_reason,
            "links": [r.to_dict() for r in self.results],
        }
