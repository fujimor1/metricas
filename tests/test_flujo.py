import datetime as dt

import openpyxl

from flujo.excel_final import PENDIENTE, armar

HEAD = ["FECHA", "ID_EMPRESA", "ID_TÍTULO", "RESUMEN", "CATEGORÍA", "ETIQUETA", "ME GUSTA", "COMENTARIOS", "COMPARTIDOS",
        "REPRODUCCIÓN", "ME ENCANTA", "ME IMPORTA", "ME DIVIERTE", "ME ASOMBRA", "ME ENTRISTECE", "ME ENOJA", "LINK"]


def _metricas(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(HEAD)
    ws.append([dt.datetime(2026, 12, 14), "B (TT)", "t2", "r", "c", "e", 5, 2, 1, 9] + [None] * 6 + ["https://tiktok.com/b"])
    ws.append([dt.datetime(2026, 12, 12), "A (LI)", "t1", "r", "c", "e"] + [None] * 10 + ["https://linkedin.com/a"])  # sin métricas
    wb.save(path)


def _comentarios(path, filas, estados):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Comentarios"
    ws.append(["FECHA", "ID_EMPRESA", "ID_TÍTULO", "NOMBRE", "COMENTARIO", "SENTIMIENTO", "PALABRA CLAVE", "Enlace", "FUENTE"])
    for f in filas:
        ws.append(f)
    rv = wb.create_sheet("Revisión")
    rv.append(["FUENTE", "ID_EMPRESA", "ID_TÍTULO", "Enlace", "TEXTOS RECUPERADOS", "ESTADO"])
    for e in estados:
        rv.append(e)
    wb.save(path)


def test_final_ordenado_con_fecha_de_publicacion(tmp_path):
    _metricas(tmp_path / "m.xlsx")
    _comentarios(tmp_path / "c.xlsx",
                 [[dt.datetime(2026, 12, 20), "B (TT)", "t2", "Ana", "hola =1+1", None, None, "https://tiktok.com/b", "TikTok"]],
                 [("TikTok", "B (TT)", "t2", "https://tiktok.com/b", 1, "Comentarios visibles recuperados"),
                  ("LinkedIn", "A (LI)", "t1", "https://linkedin.com/a", 0, "Sin comentarios visibles en LinkedIn")])
    resumen = armar(tmp_path / "m.xlsx", [tmp_path / "c.xlsx"], tmp_path / "f.xlsx")
    book = openpyxl.load_workbook(tmp_path / "f.xlsx")
    assert book.sheetnames == ["Publicaciones", "Comentarios", "Revisión"]
    posts = list(book["Publicaciones"].iter_rows(min_row=2, values_only=True))
    assert [p[0] for p in posts] == [dt.datetime(2026, 12, 12), dt.datetime(2026, 12, 14)]  # más antiguo primero
    assert "Sin lectura de métricas" in posts[0][17]
    comment = list(book["Comentarios"].iter_rows(min_row=2, values_only=True))[0]
    assert comment[0] == dt.datetime(2026, 12, 14) and comment[4] == "hola =1+1"  # FECHA = la de la publicación
    assert resumen["comentarios"] == 1 and resumen["sin_metricas"] == 1 and resumen["pendientes"] == []


def test_pendiente_se_completa_y_no_pisa_lo_leido(tmp_path):
    _metricas(tmp_path / "m.xlsx")
    pend = ("TikTok", "B (TT)", "t2", "https://tiktok.com/b", 0, PENDIENTE + ": captcha")
    _comentarios(tmp_path / "c1.xlsx", [], [pend])
    primero = armar(tmp_path / "m.xlsx", [tmp_path / "c1.xlsx"], tmp_path / "f1.xlsx")
    assert primero["pendientes"] == ["https://tiktok.com/b"]
    _comentarios(tmp_path / "c2.xlsx",
                 [[None, "B (TT)", "t2", "Luis", "ok", None, None, "https://tiktok.com/b", "TikTok"]],
                 [("TikTok", "B (TT)", "t2", "https://tiktok.com/b", 1, "Comentarios visibles recuperados")])
    segundo = armar(tmp_path / "f1.xlsx", [tmp_path / "f1.xlsx", tmp_path / "c2.xlsx"], tmp_path / "f2.xlsx")
    assert segundo["pendientes"] == [] and segundo["comentarios"] == 1
    # un nuevo intento que vuelve a quedar pendiente no borra lo ya leído
    tercero = armar(tmp_path / "f2.xlsx", [tmp_path / "f2.xlsx", tmp_path / "c1.xlsx"], tmp_path / "f3.xlsx")
    assert tercero["pendientes"] == [] and tercero["comentarios"] == 1
