import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from metricas_redes.domain.errors import DataNotFound, PostUnavailable
from metricas_redes.infrastructure.tiktok.parser import parse_video_detail, video_id_from_url

NOW = datetime(2026, 12, 16, tzinfo=timezone.utc)
URL = "https://www.tiktok.com/@hass.peru/video/7716666295885909300"


@pytest.fixture
def detail():
    return json.loads((Path(__file__).parent / "fixtures" / "tiktok_video_detail.json").read_text(encoding="utf-8"))


def test_extrae_las_cuatro_metricas(detail):
    m = parse_video_detail(detail, URL, NOW)
    assert (m.likes, m.comments, m.shares, m.views) == (6, 0, 2, 266)
    assert m.extra["author"] == "hass.peru"
    assert m.extra["video_id"] == "7716666295885909300"
    assert m.published_at is not None


def test_cero_comentarios_es_cero_no_vacio(detail):
    assert parse_video_detail(detail, URL, NOW).comments == 0


def test_usa_stats_si_no_hay_statsV2(detail):
    del detail["itemInfo"]["itemStruct"]["statsV2"]
    assert parse_video_detail(detail, URL, NOW).views == 266


def test_post_borrado_no_se_reintenta(detail):
    detail["statusCode"] = 10204
    with pytest.raises(PostUnavailable) as exc:
        parse_video_detail(detail, URL, NOW)
    assert exc.value.retryable is False


def test_estructura_cambiada_es_data_not_found(detail):
    detail["itemInfo"] = {}
    with pytest.raises(DataNotFound):
        parse_video_detail(detail, URL, NOW)


def test_stats_sin_metricas_reconocibles(detail):
    detail["itemInfo"]["itemStruct"]["statsV2"] = {"otraCosa": "1"}
    with pytest.raises(DataNotFound):
        parse_video_detail(detail, URL, NOW)


@pytest.mark.parametrize("url,expected", [
    ("https://www.tiktok.com/@x/video/123", "123"),
    ("https://www.tiktok.com/@x/photo/456?image_index=2", "456"),
    ("https://vm.tiktok.com/abc", None),
])
def test_video_id_from_url(url, expected):
    assert video_id_from_url(url) == expected
