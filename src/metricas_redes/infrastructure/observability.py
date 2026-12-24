"""Observabilidad: logs estructurados + spans con duración + contexto automático.

Modelo (el mismo que usa OpenTelemetry, por si luego se quiere exportar a Jaeger/Grafana):
  * run_id  ~ trace id: une todo lo ocurrido en una corrida.
  * span    ~ span: un tramo medido (run > link > scrape.attempt > tiktok.navigate ...).
  * event   ~ log record con atributos.
Cada línea del archivo .jsonl es un evento con TODO el contexto acumulado (url, fila, intento...),
así `grep`/jq/pandas bastan para responder "¿en qué falla? ¿qué tarda?".
"""
from __future__ import annotations

import json
import logging
import sys
import traceback
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any, Iterator

_ctx: ContextVar[dict | None] = ContextVar("metricas_ctx", default=None)
_LEVELS = {"debug": logging.DEBUG, "info": logging.INFO, "warning": logging.WARNING, "error": logging.ERROR}


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "event": record.getMessage(),
        }
        for key, value in getattr(record, "fields", {}).items():
            payload.setdefault(key, value)
        return json.dumps(payload, ensure_ascii=False, default=str)


class _ConsoleFormatter(logging.Formatter):
    _HIDE = {"run_id", "traceback", "sheet", "owner", "index", "refresh", "dry_run", "limit", "started_at"}

    def format(self, record: logging.LogRecord) -> str:
        fields = getattr(record, "fields", {})
        parts = []
        for k, v in fields.items():
            if k in self._HIDE or v is None:
                continue
            text = str(v)
            parts.append(f"{k}={text if len(text) <= 70 else text[:67] + '...'}")
        stamp = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
        return f"{stamp} {record.levelname:<7} {record.getMessage():<22} " + " ".join(parts)


class _Span:
    def __init__(self, ctx: dict) -> None:
        self._ctx = ctx

    def set(self, **fields: Any) -> None:
        self._ctx.update(fields)


class JsonTelemetry:
    def __init__(self, run_id: str, log_file: Path, console_level: str = "info") -> None:
        self.run_id = run_id
        self.log_file = log_file
        log_file.parent.mkdir(parents=True, exist_ok=True)
        self._logger = logging.getLogger(f"metricas.{run_id}")
        self._logger.setLevel(logging.DEBUG)
        self._logger.propagate = False

        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(_JsonFormatter())

        console = logging.StreamHandler(sys.stdout)
        console.setLevel(_LEVELS[console_level])
        console.setFormatter(_ConsoleFormatter())

        self._handlers = (file_handler, console)
        for h in self._handlers:
            self._logger.addHandler(h)

    def event(self, name: str, level: str = "info", **fields: Any) -> None:
        ctx = _ctx.get() or {}
        self._logger.log(_LEVELS[level], name, extra={"fields": {"run_id": self.run_id, **ctx, **fields}})

    @contextmanager
    def span(self, name: str, *, level: str = "debug", fail_level: str = "warning", **fields: Any) -> Iterator[_Span]:
        ctx = {**(_ctx.get() or {}), **fields}
        token = _ctx.set(ctx)
        handle = _Span(ctx)
        started = perf_counter()
        self.event(f"{name}.start", level="debug")
        try:
            yield handle
        except BaseException as exc:
            info: dict[str, Any] = {
                "duration_ms": int((perf_counter() - started) * 1000),
                "error_type": type(exc).__name__,
                "error_code": getattr(exc, "code", None),
                "error_message": str(exc)[:500],
                "retryable": getattr(exc, "retryable", None),
            }
            if getattr(exc, "context", None):
                info["error_context"] = exc.context
            if not hasattr(exc, "code"):  # excepción "no esperada": guardar la traza completa
                info["traceback"] = traceback.format_exc()
            self.event(f"{name}.failed", level=fail_level, **info)
            raise
        else:
            self.event(f"{name}.ok", level=level, duration_ms=int((perf_counter() - started) * 1000))
        finally:
            _ctx.reset(token)

    def close(self) -> None:
        for h in self._handlers:
            h.flush()
            h.close()
            self._logger.removeHandler(h)
