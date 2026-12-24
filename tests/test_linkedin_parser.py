import json
from datetime import datetime, timezone

import pytest

from metricas_redes.domain.errors import DataNotFound
from metricas_redes.infrastructure.linkedin.parser import (
    activity_id_from_url, is_unavailable_title, parse_posting, primary_posting,
)

NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)
URL = "https://www.linkedin.com/feed/update/urn:li:activity:7537598402927157248"


def stat(kind, n):
    return {"@type": "InteractionCounter", "interactionType": f"http://schema.org/{kind}", "userInteractionCount": n}


def ld_post(likes=36, comments=0, **extra):
    doc = {"@context": "http://schema.org", "@type": "SocialMediaPosting", "datePublished": "2026-12-12T19:25:01.063Z",
           "commentCount": comments,
           "author": {"@type": "Organization", "name": "Don Ricardo", "interactionStatistic": stat("FollowAction", 42910)},
           "interactionStatistic": [stat("LikeAction", likes), stat("CommentAction", comments)]}
    doc.update(extra)
    return json.dumps(doc)


def test_toma_likes_y_comentarios_del_json_raiz():
    m = parse_posting(primary_posting([ld_post(36, 2)]), None, None, URL, NOW)
    assert (m.likes, m.comments, m.shares, m.views) == (36, 2, None, None)
    assert m.extra["source"] == "json_ld" and m.published_at is not None


def test_cero_comentarios_es_cero_no_vacio():
    assert parse_posting(primary_posting([ld_post(5, 0)]), None, None, URL, NOW).comments == 0


def test_ignora_estadisticas_anidadas_del_autor_o_del_video():
    """El 'LikeAction=0' anidado en el video y el FollowAction del autor no son los del post."""
    raw = ld_post(18, 1, caption={"interactionStatistic": {"interactionType": "http://schema.org/LikeAction",
                                                           "userInteractionCount": 0}})
    m = parse_posting(primary_posting([raw]), None, None, URL, NOW)
    assert m.likes == 18


def test_sin_json_usa_el_contador_visible_de_la_tarjeta():
    m = parse_posting(None, "27", "3", URL, NOW)
    assert (m.likes, m.comments) == (27, 3) and m.extra["source"] == "visible"


def test_avisa_si_json_y_visible_no_coinciden_y_usa_el_json():
    m = parse_posting(primary_posting([ld_post(36, 0)]), "40", None, URL, NOW)
    assert m.likes == 36 and m.extra["mismatch"] == {"likes": {"json": 36, "visible": 40}}


def test_sin_nada_legible_es_data_not_found():
    with pytest.raises(DataNotFound):
        parse_posting(None, None, None, URL, NOW)


def test_ignora_json_ilegible_y_busca_en_graph():
    graph = json.dumps({"@graph": [{"@type": "Organization"}, json.loads(ld_post(7, 1))]})
    assert primary_posting(["{roto", graph])["interactionStatistic"][0]["userInteractionCount"] == 7


@pytest.mark.parametrize("url,expected", [
    ("https://www.linkedin.com/feed/update/urn:li:activity:7537598402927157248", "7537598402927157248"),
    ("https://www.linkedin.com/feed/update/urn:li:ugcPost:7537598402927157248/", "7537598402927157248"),
    ("https://www.linkedin.com/posts/camposol_dia-del-suelo-activity-7534723214124490752-abcd", "7534723214124490752"),
    ("https://www.linkedin.com/company/camposol/", None),
])
def test_id_de_actividad_de_cualquier_forma_de_link(url, expected):
    assert activity_id_from_url(url) == expected


def test_titulos_de_no_disponible():
    assert is_unavailable_title("Página no encontrada | LinkedIn")
    assert not is_unavailable_title("Agrícola SAFCO celebra a su equipo")
