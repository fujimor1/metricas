from unittest.mock import MagicMock, Mock

import pytest

from metricas_redes.domain.errors import SessionRequired
from metricas_redes.infrastructure.instagram.scraper import InstagramScraper
from metricas_redes.infrastructure.tiktok.scraper import TikTokScraper


def test_instagram_sin_sesion_no_mide():
    session = Mock()
    session.has_cookie.return_value = False
    scraper = InstagramScraper(session, MagicMock(), Mock())
    with pytest.raises(SessionRequired) as exc:
        scraper.scrape("https://www.instagram.com/p/CiyHg6ovo6X/")
    assert exc.value.code == "session_required" and not exc.value.retryable
    session.new_page.assert_not_called()


def test_tiktok_ignora_respuesta_de_red_que_no_es_json():
    scraper = TikTokScraper(Mock(), MagicMock(), Mock(), 0)
    malo, bueno = Mock(), Mock()
    malo.json.side_effect = ValueError("Expecting value")
    bueno.json.return_value = {"ok": 1}
    assert scraper._from_network(Mock(), [malo, bueno]) == {"ok": 1}
    assert scraper._from_network(Mock(), [malo]) is None
