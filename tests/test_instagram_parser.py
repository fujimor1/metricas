import json
from datetime import datetime, timezone

import pytest

from metricas_redes.domain.errors import DataNotFound
from metricas_redes.infrastructure.instagram.parser import (
    find_media, is_unavailable_title, load_json_blobs, parse_media, shortcode_from_url,
)

NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)
URL = "https://www.instagram.com/reel/DgsmU2_jM5q/"
CODE = "DgsmU2_jM5q"


def media(**over):
    base = {"code": CODE, "taken_at": 1796752900, "media_type": 2, "product_type": "clips", "like_count": 5,
            "comment_count": 0, "like_and_view_counts_disabled": False, "user": {"username": "agrokasa.peru"}}
    base.update(over)
    return base


def page_blob(m, depth=3):
    """Anida el media a profundidad como en la página real, junto a un post sugerido de OTRO código."""
    other = {"code": "OTROPOST123", "like_count": 999, "comment_count": 99}
    node = {"xig_polaris_media": {"if_not_gated_logged_out": m}, "sugeridos": [other]}
    for _ in range(depth):
        node = {"__bbox": {"result": node}}
    return json.dumps({"require": [node]})


def test_extrae_likes_comentarios_y_deja_vacio_lo_que_no_entrega():
    m = parse_media(media(), URL, NOW)
    assert (m.likes, m.comments, m.shares, m.views) == (5, 0, None, None)
    assert m.extra["author"] == "agrokasa.peru" and m.extra["kind"] == "clips"
    assert m.published_at is not None


def test_cero_comentarios_es_cero_no_vacio():
    assert parse_media(media(), URL, NOW).comments == 0


def test_likes_ocultos_quedan_vacios_y_se_marcan():
    m = parse_media(media(like_and_view_counts_disabled=True, like_count=-1, comment_count=3), URL, NOW)
    assert m.likes is None and m.comments == 3 and m.extra["likes_hidden"] is True


def test_like_count_negativo_es_oculto_aunque_no_venga_la_bandera():
    assert parse_media(media(like_count=-1), URL, NOW).likes is None


def test_toma_reproducciones_si_la_plataforma_las_entrega():
    assert parse_media(media(play_count=1234), URL, NOW).views == 1234
    assert parse_media(media(view_count=77), URL, NOW).views == 77


def test_sin_ninguna_metrica_es_data_not_found():
    with pytest.raises(DataNotFound):
        parse_media(media(like_count=None, comment_count=None), URL, NOW)


def test_encuentra_el_media_del_link_y_no_el_de_un_sugerido():
    docs = load_json_blobs([page_blob(media())], CODE)
    found = find_media(docs, CODE)
    assert found["like_count"] == 5


def test_no_encuentra_si_el_shortcode_no_esta():
    assert find_media(load_json_blobs([page_blob(media())], "NOEXISTE"), "NOEXISTE") is None


def test_ignora_bloques_ilegibles_o_ajenos():
    assert load_json_blobs(["{no es json " + CODE, "{}"], CODE) == []


@pytest.mark.parametrize("url,code", [
    ("https://www.instagram.com/p/DgsmU2_jM5q", "DgsmU2_jM5q"),
    ("https://www.instagram.com/safcoperu/p/Dgigw-fDpT0/", "Dgigw-fDpT0"),
    ("https://www.instagram.com/reel/Dgm7o_UwO87/?utm_source=ig_web_copy_link&x=1", "Dgm7o_UwO87"),
    ("https://www.instagram.com/agricoladonricardo/reel/DglMVb3MMhn/", "DglMVb3MMhn"),
    ("https://www.instagram.com/safcoperu/", None),
])
def test_shortcode_de_cualquier_forma_de_link(url, code):
    assert shortcode_from_url(url) == code


def test_titulo_de_post_borrado():
    assert is_unavailable_title("Post no está disponible • Instagram")
    assert not is_unavailable_title("Instagram")
