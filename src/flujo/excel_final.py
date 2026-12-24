"""Arma el Excel final de una región: Publicaciones (con métricas), Comentarios y Revisión.

- Publicaciones: columnas A-Q de la BD + NOTA, de la publicación más antigua a la más reciente (naranja = sin lectura de métricas).
- Comentarios: la columna FECHA es la de la PUBLICACIÓN (para asociarlos); SENTIMIENTO y PALABRA CLAVE quedan vacíos.
- Revisión: una fila por publicación con lo que se pudo leer y por qué faltan comentarios.
"""
from __future__ import annotations

from pathlib import Path

import openpyxl
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo

PENDIENTE = "PENDIENTE"
COMMENT_HEADERS = ("FECHA", "ID_EMPRESA", "ID_TÍTULO", "NOMBRE", "COMENTARIO", "SENTIMIENTO", "PALABRA CLAVE", "Enlace", "FUENTE")
REVIEW_HEADERS = ("FUENTE", "ID_EMPRESA", "ID_TÍTULO", "Enlace", "TEXTOS RECUPERADOS", "ESTADO")


def _is_pending(state) -> bool:
    return str(state or "").startswith(PENDIENTE)


def _posts_sheet(book):
    return book["Publicaciones"] if "Publicaciones" in book.sheetnames else book.active


def _text(cell) -> None:
    if isinstance(cell.value, str):
        cell.data_type = "s"  # un comentario que empieza con "=" no debe leerse como fórmula


def armar(metricas: Path, comentarios: list[Path], salida: Path) -> dict:
    """`comentarios`: uno o varios Excel de `metricas_redes comentarios`. Si una publicación está en varios, manda el último,
    salvo que el último la deje PENDIENTE y uno anterior sí la haya leído."""
    met = _posts_sheet(openpyxl.load_workbook(metricas))
    header = [c.value for c in met[1]][:17]

    reviews: dict[str, tuple] = {}
    by_link: dict[str, list] = {}
    for path in comentarios:
        book = openpyxl.load_workbook(path)
        rows_by_link: dict[str, list] = {}
        for row in book["Comentarios"].iter_rows(min_row=2, values_only=True):
            rows_by_link.setdefault(row[7], []).append(list(row))
        for row in book["Revisión"].iter_rows(min_row=2, values_only=True):
            link = row[3]
            if link in reviews and _is_pending(row[5]) and not _is_pending(reviews[link][5]):
                continue
            reviews[link] = tuple(row)
            by_link[link] = rows_by_link.get(link, [])

    posts = []
    for raw in met.iter_rows(min_row=2, values_only=True):
        row = list(raw[:17])
        if not row[16]:
            continue
        empty = all(v is None for v in row[6:16])
        state = reviews.get(row[16], (0, 0, 0, 0, 0, ""))[5]
        notes = []
        if empty:
            notes.append("Sin lectura de métricas (contenido no disponible o restringido)")
        if state and not str(state).startswith("Comentarios visibles recuperados"):
            notes.append("Comentarios: " + str(state))
        posts.append((row + ["; ".join(notes) or None], empty))
    posts.sort(key=lambda p: p[0][0])  # estable: del más antiguo al más reciente
    order = {p[0][16]: i for i, p in enumerate(posts)}
    date_by_link = {p[0][16]: p[0][0] for p in posts}

    book = openpyxl.Workbook()
    ws = book.active
    ws.title = "Publicaciones"
    ws.append(header + ["NOTA"])
    orange = PatternFill("solid", fgColor="F8CBAD")
    for row, empty in posts:
        ws.append(row)
        ws.cell(ws.max_row, 1).number_format = "dd/mm/yyyy"
        for cell in ws[ws.max_row]:
            _text(cell)
        if empty:
            for cell in ws[ws.max_row]:
                cell.fill = orange
    widths = (12, 24, 34, 46, 16, 22, 10, 12, 12, 14, 11, 11, 11, 11, 13, 10, 60, 60)

    cs = book.create_sheet("Comentarios")
    cs.append(COMMENT_HEADERS)
    rows = [r for link, items in by_link.items() if link in order for r in items]
    for r in rows:
        r[0] = date_by_link[r[7]]  # FECHA = fecha de la publicación
    rows.sort(key=lambda r: (r[0], order[r[7]]))  # estable: dentro de cada post queda el orden por fecha del comentario
    for r in rows:
        cs.append(r)
        cs.cell(cs.max_row, 1).number_format = "dd/mm/yyyy"
        for cell in cs[cs.max_row]:
            _text(cell)

    rv = book.create_sheet("Revisión")
    rv.append(REVIEW_HEADERS)
    for link, row in sorted(reviews.items(), key=lambda kv: order.get(kv[0], 0)):
        if link in order:
            rv.append(row)
            for cell in rv[rv.max_row]:
                _text(cell)

    for sheet, name, cols in ((ws, "Publicaciones", widths),
                              (cs, "ComentariosRecuperados", (14, 26, 30, 30, 78, 18, 23, 56, 17)),
                              (rv, "RevisionComentarios", (15, 26, 30, 56, 24, 52))):
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        sheet.freeze_panes = "A2"
        for column, width in zip("ABCDEFGHIJKLMNOPQR", cols):
            sheet.column_dimensions[column].width = width
        if sheet.max_row > 1:
            table = Table(displayName=name, ref=sheet.dimensions)
            table.tableStyleInfo = TableStyleInfo(name="TableStyleLight13", showRowStripes=True)
            sheet.add_table(table)
    salida.parent.mkdir(parents=True, exist_ok=True)
    book.save(salida)
    pending = [r[3] for r in rv.iter_rows(min_row=2, values_only=True) if _is_pending(r[5])]
    return {"publicaciones": len(posts), "comentarios": len(rows), "sin_metricas": sum(1 for _, e in posts if e),
            "pendientes": pending}
