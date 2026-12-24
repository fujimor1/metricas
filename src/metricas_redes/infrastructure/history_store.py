from __future__ import annotations

import json
from pathlib import Path

from ..domain.models import PostMetrics, PostRef


class JsonlHistoryStore:
    """Una línea por lectura, para siempre. El Excel guarda solo el último valor; aquí queda la evolución
    (base para ver cómo crece un post semana a semana)."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def append(self, run_id: str, ref: PostRef, metrics: PostMetrics) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "captured_at": metrics.captured_at.isoformat(),
            "run_id": run_id,
            "platform": metrics.platform.value,
            "url": metrics.url,
            "owner": ref.owner,
            "sheet": ref.sheet,
            "row": ref.row,
            "likes": metrics.likes,
            "comments": metrics.comments,
            "shares": metrics.shares,
            "views": metrics.views,
            "saves": metrics.saves,
            "reactions": metrics.reactions or None,
            "published_at": metrics.published_at.isoformat() if metrics.published_at else None,
        }
        with self._path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
