from datetime import datetime, timezone

import openpyxl
import pytest

from metricas_redes.application.platform_resolver import resolve_platform
from metricas_redes.domain.models import Platform, PostMetrics
from metricas_redes.infrastructure.excel_repository import ExcelPostRepository

HEADERS = ["FECHA", "ID_EMPRESA", "ME GUSTA", "COMENTARIOS", "COMPARTIDOS", "REPRODUCCIÓN", "LINK"]


class NullTelemetry:
    def event(self, *a, **k): pass

    def span(self, *a, **k):
        from contextlib import nullcontext
        return nullcontext(type("H", (), {"set": lambda self, **k: None})())


@pytest.fixture
def excel(tmp_path):
    path = tmp_path / "pub.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Norte"
    ws.append(HEADERS)
    ws.append(["06/12", "Hass (TT)", None, None, None, None, "https://www.tiktok.com/@h/video/1"])
    ws.append(["06/12", "Hass (TT)", 5, 1, 0, 100, "https://www.tiktok.com/@h/video/2"])  # ya llena
    ws.append(["06/12", "Hass (FB)", None, None, None, None, "https://www.facebook.com/x/posts/3"])
    ws.append([None] * 7)  # fila vacía de formato
    wb.create_sheet("Notas").append(["solo texto"])  # hoja sin LINK
    wb.save(path)
    return path


def metrics(url="https://www.tiktok.com/@h/video/1"):
    return PostMetrics(Platform.TIKTOK, url, datetime.now(timezone.utc), likes=9, comments=0, shares=4, views=900)


def test_pendientes_ignora_filas_llenas_vacias_y_hojas_sin_link(excel, tmp_path):
    repo = ExcelPostRepository(excel, tmp_path / "out.xlsx", NullTelemetry())
    assert [r.row for r in repo.pending(refresh=False)] == [2, 4]
    assert [r.row for r in repo.pending(refresh=True)] == [2, 3, 4]


def test_filas_prellenadas_con_cero_cuentan_como_pendientes(tmp_path):
    path = tmp_path / "ceros.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(HEADERS)
    ws.append(["x", "A", 0, 0, 0, 0, "https://www.tiktok.com/@h/video/1"])      # relleno con ceros -> pendiente
    ws.append(["x", "A", "0", "", None, 0, "https://www.tiktok.com/@h/video/2"])  # ceros como texto -> pendiente
    ws.append(["x", "A", 0, 3, 0, 0, "https://www.tiktok.com/@h/video/3"])      # tiene un valor real -> no se pisa
    wb.save(path)
    repo = ExcelPostRepository(path, tmp_path / "o.xlsx", NullTelemetry())
    assert [r.row for r in repo.pending(refresh=False)] == [2, 3]


def test_escribe_en_copia_y_no_toca_el_original(excel, tmp_path):
    out = tmp_path / "out.xlsx"
    repo = ExcelPostRepository(excel, out, NullTelemetry())
    ref = repo.pending(refresh=False)[0]
    repo.save_metrics(ref, metrics())
    repo.flush()
    row = [c.value for c in openpyxl.load_workbook(out)["Norte"][2]]
    assert row[2:6] == [9, 0, 4, 900]  # el 0 de comentarios se escribe como 0
    assert openpyxl.load_workbook(excel)["Norte"].cell(2, 3).value is None


def test_continua_sobre_la_copia_si_ya_existe(excel, tmp_path):
    out = tmp_path / "out.xlsx"
    first = ExcelPostRepository(excel, out, NullTelemetry())
    first.save_metrics(first.pending(refresh=False)[0], metrics())
    first.flush()
    second = ExcelPostRepository(excel, out, NullTelemetry())
    assert [r.row for r in second.pending(refresh=False)] == [4]  # la fila 2 ya quedó hecha


def test_encuentra_columnas_por_nombre_aunque_cambie_el_orden(tmp_path):
    path = tmp_path / "otro.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["link", "Reproduccion", "me gusta", "Comentarios", "Compartidos"])  # sin tildes, otro orden
    ws.append(["https://www.tiktok.com/@h/video/1", None, None, None, None])
    wb.save(path)
    repo = ExcelPostRepository(path, tmp_path / "o.xlsx", NullTelemetry())
    repo.save_metrics(repo.pending(refresh=False)[0], metrics())
    repo.flush()
    assert [c.value for c in openpyxl.load_workbook(tmp_path / "o.xlsx").active[2]] == [
        "https://www.tiktok.com/@h/video/1", 900, 9, 0, 4]


@pytest.mark.parametrize("url,expected", [
    ("https://www.tiktok.com/@a/video/1", Platform.TIKTOK),
    ("https://vm.tiktok.com/ZM123", Platform.TIKTOK),
    ("https://m.facebook.com/x/posts/1", Platform.FACEBOOK),
    ("https://www.instagram.com/p/abc/", Platform.INSTAGRAM),
    ("https://www.linkedin.com/posts/x", Platform.LINKEDIN),
    ("https://nottiktok.com/x", Platform.UNKNOWN),
    ("", Platform.UNKNOWN),
])
def test_resolve_platform(url, expected):
    assert resolve_platform(url) == expected
