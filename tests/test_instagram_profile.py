import json
from unittest.mock import MagicMock, Mock, patch

from metricas_redes.infrastructure.instagram.parser import parse_reel_counter
from metricas_redes.infrastructure.instagram.scraper import InstagramScraper


def test_contador_de_reels():
    assert parse_reel_counter("0") == (0, False)
    assert parse_reel_counter("1.240") == (1240, False)
    assert parse_reel_counter("6,7\u00a0mil") == (6700, True)
    assert parse_reel_counter("1,2 M") == (1200000, True)
    assert parse_reel_counter("Safco\n12") is None


def test_usa_perfil_solo_si_faltan_vistas_del_reel():
    scraper = InstagramScraper(Mock(), MagicMock(), Mock())
    page = Mock()
    url = "https://www.instagram.com/p/AbCd/"
    media = {"code": "AbCd", "product_type": "clips", "like_count": 11, "comment_count": 0,
             "user": {"username": "safcoperu"}}
    with patch.object(scraper, "_profile_counter", return_value=(410, False)) as counter:
        result = scraper._resolve(url, "AbCd", [json.dumps(media)], "", page)
        counter.assert_called_once_with(page, "safcoperu", "AbCd")
        assert (result.likes, result.comments, result.views) == (11, 0, 410)
        assert result.extra["views_source"] == "perfil_reels"
        for fields, expected in [({"play_count": 0}, 0), ({"product_type": "carousel_container"}, None),
                                 ({"like_and_view_counts_disabled": True}, None)]:
            counter.reset_mock()
            result = scraper._resolve(url, "AbCd", [json.dumps(media | fields)], "", page)
            counter.assert_not_called()
            assert result.views == expected
