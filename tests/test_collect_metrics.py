"""Caso de uso con fakes: sin navegador, sin Excel, sin red."""
import random
from contextlib import contextmanager
from datetime import datetime, timezone

from metricas_redes.application.collect_metrics import CollectMetrics, PacingPolicy, RetryPolicy
from metricas_redes.domain.errors import BlockedByPlatform, DataNotFound, NavigationFailed, PostUnavailable
from metricas_redes.domain.models import Platform, PostMetrics, PostRef


class FakeTelemetry:
    def __init__(self):
        self.events = []

    def event(self, name, level="info", **fields):
        self.events.append((name, level, fields))

    @contextmanager
    def span(self, name, **fields):
        class H:
            def set(self, **kw): pass
        yield H()

    def names(self):
        return [e[0] for e in self.events]


class FakeRepo:
    def __init__(self, refs):
        self.refs, self.saved, self.flushed = refs, [], 0

    def pending(self, *, refresh):
        return self.refs

    def save_metrics(self, ref, metrics):
        self.saved.append((ref, metrics))

    def flush(self):
        self.flushed += 1


class FakeHistory:
    def __init__(self):
        self.rows = []

    def append(self, run_id, ref, metrics):
        self.rows.append((run_id, ref.url))


class ScriptedScraper:
    """Responde por URL con una lista de resultados (excepción o métricas) consumidos en orden."""
    platform = Platform.TIKTOK

    def __init__(self, script):
        self.script, self.calls = script, []

    def scrape(self, url):
        self.calls.append(url)
        outcome = self.script[url].pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def ok(url):
    return PostMetrics(Platform.TIKTOK, url, datetime.now(timezone.utc), likes=1, comments=2, shares=3, views=4)


def ref(n, host="www.tiktok.com"):
    return PostRef("Hoja", n, f"https://{host}/@x/video/{n}", "Empresa")


def build(refs, script, **kw):
    sleeps = []
    scraper = ScriptedScraper(script)
    repo, hist, tele = FakeRepo(refs), FakeHistory(), FakeTelemetry()
    uc = CollectMetrics(repo, hist, {Platform.TIKTOK: scraper}, tele,
                        retry=RetryPolicy(max_attempts=3, backoff_s=1, backoff_factor=2),
                        pacing=PacingPolicy(0, 0), sleep=sleeps.append, rng=random.Random(1), **kw)
    return uc, repo, hist, tele, scraper, sleeps


def test_camino_feliz_guarda_en_repo_e_historial():
    r = ref(1)
    uc, repo, hist, *_ = build([r], {r.url: [ok(r.url)]})
    s = uc.execute("run1")
    assert len(s.ok) == 1 and not s.failed
    assert repo.saved[0][0] == r and hist.rows == [("run1", r.url)]
    assert repo.flushed == 1


def test_reintenta_errores_transitorios_con_backoff():
    r = ref(1)
    uc, repo, _, tele, scraper, sleeps = build([r], {r.url: [NavigationFailed("x"), DataNotFound("y"), ok(r.url)]})
    s = uc.execute("run1")
    assert s.ok[0].attempts == 3
    assert 1.0 in sleeps and 2.0 in sleeps  # backoff exponencial
    assert tele.names().count("scrape.retry_scheduled") == 2


def test_no_reintenta_post_borrado():
    r = ref(1)
    uc, repo, _, _, scraper, _ = build([r], {r.url: [PostUnavailable("borrado")]})
    s = uc.execute("run1")
    assert len(scraper.calls) == 1
    assert s.errors_by_code() == {"post_unavailable": 1}
    assert repo.saved == []


def test_un_link_fallido_no_detiene_a_los_demas():
    a, b = ref(1), ref(2)
    uc, repo, *_ = build([a, b], {a.url: [PostUnavailable("x")], b.url: [ok(b.url)]})
    s = uc.execute("run1")
    assert (len(s.ok), len(s.failed)) == (1, 1)
    assert [x[0] for x in repo.saved] == [b]


def test_error_inesperado_se_registra_y_continua():
    a, b = ref(1), ref(2)
    uc, _, _, tele, *_ = build([a, b], {a.url: [RuntimeError("bug")], b.url: [ok(b.url)]})
    s = uc.execute("run1")
    assert s.errors_by_code() == {"unexpected_error": 1}
    assert "link.unexpected_error" in tele.names()
    assert len(s.ok) == 1


def test_cortacircuito_tras_bloqueos_seguidos():
    refs = [ref(i) for i in range(1, 6)]
    script = {r.url: [BlockedByPlatform("c")] * 3 for r in refs}
    uc, repo, _, tele, scraper, _ = build(refs, script, max_consecutive_blocks=2)
    s = uc.execute("run1")
    assert s.aborted_reason and len(s.results) == 2
    assert "run.aborted" in tele.names()
    assert repo.flushed == 1  # igual se persiste lo acumulado


def test_un_exito_reinicia_el_contador_de_bloqueos():
    a, b, c = ref(1), ref(2), ref(3)
    script = {a.url: [BlockedByPlatform("c")] * 3, b.url: [ok(b.url)], c.url: [BlockedByPlatform("c")] * 3}
    uc, *_ = build([a, b, c], script, max_consecutive_blocks=2)
    assert uc.execute("run1").aborted_reason is None


def test_omite_plataformas_sin_scraper_y_respeta_filtro():
    tk, fb = ref(1), ref(2, host="www.facebook.com")
    uc, repo, *_ = build([tk, fb], {tk.url: [ok(tk.url)]})
    s = uc.execute("run1")
    assert s.skipped == {"facebook:sin_scraper": 1}
    assert len(s.ok) == 1


def test_limite_y_ensayo_no_escribe():
    refs = [ref(i) for i in range(1, 4)]
    uc, repo, hist, *_ = build(refs, {r.url: [ok(r.url)] for r in refs})
    s = uc.execute("run1", limit=2, dry_run=True)
    assert len(s.results) == 2 and repo.saved == [] and hist.rows == []
