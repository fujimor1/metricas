"""Caso de uso: recorrer las filas pendientes, medir cada link y guardar el resultado.

No sabe nada de Playwright ni de Excel: solo habla con los puertos del dominio.
"""
from __future__ import annotations

import random
import time
import traceback
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from ..domain.errors import BlockedByPlatform, ScrapeError, UnexpectedError
from ..domain.models import Platform, PostMetrics, PostRef
from ..domain.ports import HistoryStore, MetricsScraper, PostRepository, Telemetry
from .platform_resolver import resolve_platform
from .summary import LinkResult, RunSummary


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    backoff_s: float = 5.0
    backoff_factor: float = 2.0


@dataclass(frozen=True)
class PacingPolicy:
    """Pausa aleatoria entre links: hace el ritmo menos mecánico y baja el riesgo de bloqueo."""

    min_s: float = 3.0
    max_s: float = 8.0


class CollectMetrics:
    def __init__(
        self,
        repo: PostRepository,
        history: HistoryStore,
        scrapers: dict[Platform, MetricsScraper],
        telemetry: Telemetry,
        retry: RetryPolicy = RetryPolicy(),
        pacing: PacingPolicy = PacingPolicy(),
        max_consecutive_blocks: int = 3,
        resolver: Callable[[str], Platform] = resolve_platform,
        sleep: Callable[[float], None] = time.sleep,
        rng: random.Random | None = None,
    ) -> None:
        self._repo = repo
        self._history = history
        self._scrapers = scrapers
        self._tele = telemetry
        self._retry = retry
        self._pacing = pacing
        self._max_blocks = max_consecutive_blocks
        self._resolve = resolver
        self._sleep = sleep
        self._rng = rng or random.Random()

    def execute(
        self,
        run_id: str,
        *,
        platforms: set[Platform] | None = None,
        limit: int | None = None,
        refresh: bool = False,
        dry_run: bool = False,
    ) -> RunSummary:
        summary = RunSummary(run_id=run_id, started_at=datetime.now(timezone.utc), dry_run=dry_run)
        with self._tele.span("run", level="info", fail_level="error", refresh=refresh, dry_run=dry_run, limit=limit):
            todo = self._plan(summary, platforms, limit, refresh)
            consecutive_blocks = 0
            try:
                for i, (ref, platform) in enumerate(todo, start=1):
                    result = self._process(run_id, ref, platform, f"{i}/{len(todo)}", dry_run)
                    summary.results.append(result)
                    consecutive_blocks = consecutive_blocks + 1 if result.error_code == BlockedByPlatform.code else 0
                    if consecutive_blocks >= self._max_blocks:
                        summary.aborted_reason = f"{consecutive_blocks} bloqueos seguidos de la plataforma"
                        self._tele.event("run.aborted", level="error", reason=summary.aborted_reason,
                                         hint="Cambia de red/cuenta o espera unas horas antes de reintentar.")
                        break
                    if i < len(todo):
                        self._sleep(self._rng.uniform(self._pacing.min_s, self._pacing.max_s))
            finally:
                self._repo.flush()
            self._tele.event("run.summary", level="info", **{k: v for k, v in summary.to_dict().items() if k != "links"})
        return summary

    # -- planificación -----------------------------------------------------------------
    def _plan(self, summary: RunSummary, platforms: set[Platform] | None, limit: int | None, refresh: bool):
        refs = self._repo.pending(refresh=refresh)
        summary.total_pending = len(refs)
        todo: list[tuple[PostRef, Platform]] = []
        for ref in refs:
            platform = self._resolve(ref.url)
            if platforms is not None and platform not in platforms:
                summary.skipped[f"{platform.value}:no_seleccionada"] += 1
            elif platform not in self._scrapers:
                summary.skipped[f"{platform.value}:sin_scraper"] += 1
            else:
                todo.append((ref, platform))
        if limit is not None:
            todo = todo[:limit]
        self._tele.event("run.plan", level="info", pending=len(refs), to_process=len(todo),
                         skipped=dict(summary.skipped),
                         by_platform=dict(Counter(p.value for _, p in todo)))
        return todo

    # -- un link -----------------------------------------------------------------------
    def _process(self, run_id: str, ref: PostRef, platform: Platform, index: str, dry_run: bool) -> LinkResult:
        started = time.perf_counter()
        attempts = 0
        try:
            with self._tele.span("link", level="info", fail_level="error", index=index, sheet=ref.sheet,
                                 row=ref.row, owner=ref.owner, platform=platform.value, url=ref.url) as sp:
                metrics, attempts = self._scrape_with_retry(self._scrapers[platform], ref.url)
                sp.set(attempts=attempts, likes=metrics.likes, comments=metrics.comments,
                       shares=metrics.shares, views=metrics.views)
                if not dry_run:
                    with self._tele.span("persist"):
                        self._repo.save_metrics(ref, metrics)
                        self._history.append(run_id, ref, metrics)
            return LinkResult(ref, platform, "ok", attempts, _ms(started), metrics=metrics)
        except ScrapeError as exc:
            return LinkResult(ref, platform, "failed", exc.attempts or attempts, _ms(started),
                              error_code=exc.code, error_message=str(exc)[:300])
        except Exception as exc:  # bug nuestro o imprevisto: no tumbar toda la corrida por un link
            self._tele.event("link.unexpected_error", level="error", url=ref.url,
                             error_type=type(exc).__name__, error_message=str(exc)[:300],
                             traceback=traceback.format_exc())
            return LinkResult(ref, platform, "failed", attempts, _ms(started),
                              error_code=UnexpectedError.code, error_message=f"{type(exc).__name__}: {exc}"[:300])

    def _scrape_with_retry(self, scraper: MetricsScraper, url: str) -> tuple[PostMetrics, int]:
        for attempt in range(1, self._retry.max_attempts + 1):
            try:
                with self._tele.span("scrape.attempt", attempt=attempt):
                    return scraper.scrape(url), attempt
            except ScrapeError as exc:
                exc.attempts = attempt
                if not exc.retryable or attempt == self._retry.max_attempts:
                    raise
                delay = self._retry.backoff_s * self._retry.backoff_factor ** (attempt - 1)
                self._tele.event("scrape.retry_scheduled", level="warning", attempt=attempt,
                                 delay_s=delay, error_code=exc.code)
                self._sleep(delay)
        raise AssertionError("inalcanzable")  # pragma: no cover


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
