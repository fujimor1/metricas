from unittest.mock import MagicMock

from metricas_redes.infrastructure.facebook.scraper import FacebookScraper
from metricas_redes.infrastructure.facebook.parser import watch_play_count


def video(identifier, count):
    fields = {"play_count": count, "video_view_count": 308}
    return {"id": identifier, "feedback": {"video_view_count_renderer": {"feedback": fields}}}


def test_video_principal():
    docs = [{"data": [video("99", 5000), video("42", 704)]}]
    assert watch_play_count(docs, "42") == 704
    assert watch_play_count(docs, "8") is None


def test_cero_y_duplicados():
    assert watch_play_count([video(42, 0), video("42", 0)], "42") == 0
    assert watch_play_count([video(42, 2), video(42, 3)], "42") is None


def test_sin_contador_valido():
    for count in (None, -1, True, "6,7 mil"):
        assert watch_play_count([video(42, count)], "42") is None
    assert watch_play_count([{"id": "42", "feedback": None}], "42") is None


def test_respaldo_y_prioridad():
    scraper = FacebookScraper(MagicMock(), MagicMock(), MagicMock())
    url = "https://www.facebook.com/reel/42/"
    docs = [{"unified_reactors": {"count": 61}}, {"total_comment_count": 0}]
    args = (url, docs, "Público\n61\n4\nReels", "6,7 mil reproducciones", True)
    for exact, expected in [(None, 6700), (6785, 6785), (0, 0)]:
        result = scraper._resolve(*args, exact)
        assert (result.url, result.likes, result.comments, result.shares) == (url, 61, 0, 4)
        assert result.views == expected
        assert ("views" in result.extra["approximate_fields"]) == (exact is None)
