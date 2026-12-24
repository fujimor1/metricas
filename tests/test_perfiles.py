from metricas_redes.infrastructure.config import load_settings


def test_perfil_de_comentarios_de_facebook_es_distinto_al_de_metricas():
    browser = load_settings().browser
    assert browser.facebook_comments_profile_dir != browser.profile_dir
    assert browser.facebook_comments_profile_dir.name == "perfil-navegador-fb"


def test_posts_incluyen_fecha_para_descartar_comentarios_anteriores(tmp_path):
    from datetime import datetime

    import openpyxl

    from metricas_redes.interface.comments import _posts

    path = tmp_path / "p.xlsx"
    book = openpyxl.Workbook()
    book.active.append(["FECHA", "ID_EMPRESA", "ID_TÍTULO", "LINK"])
    book.active.append([datetime(2026, 12, 13), "X (FB)", "t", "https://www.facebook.com/reel/123/"])
    book.save(path)
    assert list(_posts([path], []))[0][4] == datetime(2026, 12, 13)
