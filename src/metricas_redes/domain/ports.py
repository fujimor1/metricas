"""Puertos: contratos que la aplicación necesita. La infraestructura los implementa.
Así el caso de uso no sabe si los datos vienen de TikTok por Playwright, de una API o de un fake de pruebas."""
from __future__ import annotations

from typing import Any, ContextManager, Protocol

from .models import Platform, PostMetrics, PostRef


class SpanHandle(Protocol):
    def set(self, **fields: Any) -> None:
        """Agrega campos a todos los eventos que se emitan dentro (y al cierre) del span."""


class Telemetry(Protocol):
    def event(self, name: str, level: str = "info", **fields: Any) -> None: ...

    def span(self, name: str, *, level: str = "debug", fail_level: str = "warning", **fields: Any) -> ContextManager[SpanHandle]:
        """Mide un tramo: emite `<name>.start`, y `<name>.ok` o `<name>.failed` con la duración."""


class MetricsScraper(Protocol):
    platform: Platform

    def scrape(self, url: str) -> PostMetrics:
        """Devuelve las métricas o lanza un ScrapeError."""


class PostRepository(Protocol):
    def pending(self, *, refresh: bool) -> list[PostRef]:
        """Filas por procesar. Con refresh=True, todas las que tengan link."""

    def save_metrics(self, ref: PostRef, metrics: PostMetrics) -> None: ...

    def flush(self) -> None:
        """Persiste lo acumulado."""


class HistoryStore(Protocol):
    def append(self, run_id: str, ref: PostRef, metrics: PostMetrics) -> None:
        """Guarda cada lectura. El Excel solo conserva la última; esto conserva todas."""
