"""Repositorio sobre un Excel existente: encuentra las columnas por NOMBRE de encabezado (no por posición),
así que si agregas o mueves columnas en tu plantilla no se rompe.

Seguridad de datos:
  * Por defecto NUNCA toca el archivo original: escribe una copia `<nombre>_metricas.xlsx`.
  * Si esa copia ya existe (corrida anterior interrumpida), continúa sobre ella.
  * Guarda cada `save_every` filas: si algo falla a mitad, no se pierde todo.
"""
from __future__ import annotations

import unicodedata
from datetime import datetime
from pathlib import Path

import openpyxl

from ..domain.models import PostMetrics, PostRef
from ..domain.ports import Telemetry

METRIC_COLUMNS = {
    "likes": "ME GUSTA",
    "comments": "COMENTARIOS",
    "shares": "COMPARTIDOS",
    "views": "REPRODUCCIÓN",
}
REACTION_COLUMNS = {  # Facebook (cuando se agregue)
    "love": "ME ENCANTA",
    "care": "ME IMPORTA",
    "haha": "ME DIVIERTE",
    "wow": "ME ASOMBRA",
    "sad": "ME ENTRISTECE",
    "angry": "ME ENOJA",
}


def _is_placeholder(value: object) -> bool:
    """Vacío o 0 = "aún no medido". Algunas plantillas vienen prellenadas con 0; un post con TODO en 0 solo se
    vuelve a medir (inofensivo), pero una fila con algún valor real nunca se pisa sin --refrescar."""
    if value is None or isinstance(value, bool):
        return value is None
    if isinstance(value, str):
        return value.strip() in ("", "0")
    return value == 0


def _norm(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    return " ".join(text.upper().split())


class ExcelPostRepository:
    def __init__(self, source: Path, output: Path, telemetry: Telemetry, save_every: int = 10) -> None:
        self._tele = telemetry
        self._output = output
        self._save_every = save_every
        self._dirty = 0
        load_from = output if (output != source and output.exists()) else source
        with telemetry.span("excel.load", level="info", file=str(load_from), resumed=load_from == output and output != source):
            self._wb = openpyxl.load_workbook(load_from)
            self._sheets = self._index_sheets()
        if not self._sheets:
            raise ValueError(f"Ninguna hoja de {load_from.name} tiene una columna 'LINK'.")

    # -- lectura -----------------------------------------------------------------------
    def _index_sheets(self) -> dict[str, dict[str, int]]:
        sheets: dict[str, dict[str, int]] = {}
        for ws in self._wb.worksheets:
            headers = {_norm(c.value): c.column for c in ws[1] if c.value}
            if "LINK" not in headers:
                self._tele.event("excel.sheet_skipped", level="warning", sheet=ws.title, reason="sin columna LINK")
                continue
            cols = {"url": headers["LINK"]}
            if "ID_EMPRESA" in headers:
                cols["owner"] = headers["ID_EMPRESA"]
            for field, header in {**METRIC_COLUMNS, **REACTION_COLUMNS}.items():
                if _norm(header) in headers:
                    cols[field] = headers[_norm(header)]
                else:
                    self._tele.event("excel.column_missing", level="warning", sheet=ws.title, column=header)
            sheets[ws.title] = cols
        return sheets

    def pending(self, *, refresh: bool) -> list[PostRef]:
        refs: list[PostRef] = []
        without_url = 0
        for title, cols in self._sheets.items():
            ws = self._wb[title]
            metric_cols = [cols[f] for f in METRIC_COLUMNS if f in cols]
            for row in range(2, ws.max_row + 1):
                url = ws.cell(row, cols["url"]).value
                if not url or not str(url).strip().lower().startswith("http"):
                    without_url += 1
                    continue
                touched = any(not _is_placeholder(ws.cell(row, c).value) for c in metric_cols)
                if touched and not refresh:
                    continue
                owner = ws.cell(row, cols["owner"]).value if "owner" in cols else ""
                refs.append(PostRef(sheet=title, row=row, url=str(url).strip(), owner=str(owner or "")))
        self._tele.event("excel.pending", level="info", rows=len(refs), rows_without_url=without_url, refresh=refresh)
        return refs

    # -- escritura ---------------------------------------------------------------------
    def save_metrics(self, ref: PostRef, metrics: PostMetrics) -> None:
        ws = self._wb[ref.sheet]
        cols = self._sheets[ref.sheet]
        values = {f: getattr(metrics, f) for f in METRIC_COLUMNS}
        values.update(metrics.reactions)
        for field, value in values.items():
            if value is not None and field in cols:
                ws.cell(ref.row, cols[field]).value = value
        self._dirty += 1
        if self._dirty >= self._save_every:
            self.flush()

    def flush(self) -> None:
        if not self._dirty:
            return
        target = self._output
        try:
            self._save(target)
        except PermissionError:
            # El archivo está abierto en Excel. Se guarda aparte en lugar de perder el trabajo.
            target = target.with_name(f"{target.stem}_{datetime.now():%H%M%S}{target.suffix}")
            self._tele.event("excel.locked", level="error", path=str(self._output), fallback=str(target),
                             hint="Cierra el Excel para que el archivo principal se actualice.")
            self._save(target)
            self._output = target
        self._dirty = 0

    def _save(self, target: Path) -> None:
        with self._tele.span("excel.save", level="info", file=str(target)):
            target.parent.mkdir(parents=True, exist_ok=True)
            self._wb.save(target)

    @property
    def output_path(self) -> Path:
        return self._output
