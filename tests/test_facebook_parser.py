"""Parser de Facebook con estructuras mínimas que replican la forma real observada en páginas públicas."""
import pytest

from metricas_redes.domain.errors import DataNotFound
from metricas_redes.infrastructure.facebook.parser import (
    ShownCount, VisibleCounts, consistent, parse_count_text, parse_views, parse_visible_post,
    parse_visible_reel, post_candidates, resolve_post, resolve_reel)


def feedback(reactions, shares=0, comments=0, edges=()):
    """Bloque de feedback de un post tal como lo entrega Facebook."""
    return {
        "reaction_count": {"count": reactions}, "share_count": {"count": shares},
        "comment_rendering_instance": {}, "comments_count_summary_renderer": {
            "feedback": {"comment_rendering_instance": {"comments": {"total_count": comments}}}},
        "top_reactions": {"edges": [{"node": {"localized_name": n}, "reaction_count": c} for n, c in edges]},
    }


# ------------------------------------------------------------------ números abreviados
@pytest.mark.parametrize("text,value,approx", [
    ("45", 45, False), ("1.234", 1234, False), ("4,3 mil", 4300, True), ("395 mil", 395000, True),
    ("1,2 M", 1_200_000, True), ("  7 ", 7, False),
])
def test_parse_count_text(text, value, approx):
    assert parse_count_text(text) == ShownCount(value, approx)


@pytest.mark.parametrize("text", ["", "Reels", "Público", "12 reacciones", "mil"])
def test_parse_count_text_rechaza_lo_que_no_es_numero(text):
    assert parse_count_text(text) is None


def test_consistencia_exacta_y_aproximada():
    assert consistent(45, ShownCount(45, False)) and not consistent(46, ShownCount(45, False))
    assert consistent(4316, ShownCount(4300, True))      # "4,3 mil" puede ser 4316
    assert not consistent(5000, ShownCount(4300, True))


# ------------------------------------------------------------------ posts
def test_post_elige_el_bloque_que_coincide_con_lo_visible_no_el_primero():
    docs = [{"a": feedback(999, 9, 9)}, {"b": {"c": feedback(45, 1, 0, [("Me gusta", 42), ("Me encanta", 3)])}}]
    visible = parse_visible_post("Texto\nTodas las reacciones:\n45\n1 vez compartido\nPublicaciones recientes\nOtro")
    r = resolve_post(docs, visible, None)
    assert (r.reactions, r.shares, r.comments, r.verified) == (45, 1, 0, True)
    assert r.breakdown == {"like": 42, "love": 3}


def test_post_ignora_numeros_de_publicaciones_recientes():
    visible = parse_visible_post("Todas las reacciones: 11\nMe gusta\nPublicaciones recientes\n7 comentarios\n3 veces compartido")
    assert visible.reactions.value == 11
    assert visible.comments is None and visible.shares is None


def test_post_sin_coincidencia_usa_lo_visible_y_lo_declara():
    r = resolve_post([{"x": feedback(1)}], parse_visible_post("Todas las reacciones: 4,3 mil"), None)
    assert (r.reactions, r.verified) == (4300, False)
    assert "likes" in r.approximate


def test_post_sin_nada_es_data_not_found():
    with pytest.raises(DataNotFound):
        resolve_post([], VisibleCounts(), None)


def test_post_cero_reacciones_toma_el_primer_bloque():
    r = resolve_post([{"x": feedback(0)}], parse_visible_post("Texto sin contadores"), None)
    assert r.reactions == 0


# ------------------------------------------------------------------ reels
def reel_docs(reactors, comments):
    return [{"u": {"unified_reactors": {"count": c}}} for c in reactors] + [{"t": {"total_comment_count": c}} for c in comments]


def test_reel_con_tres_contadores_usa_json_exacto():
    docs = reel_docs([332, 168, 4316], [15, 3, 91])
    r = resolve_reel(docs, parse_visible_reel("x\nPúblico\n4,3 mil\n91\n80\nReels\nVe más"), parse_views("395 mil reproducciones"))
    assert (r.reactions, r.comments, r.shares, r.views) == (4316, 91, 80, 395000)
    assert "views" in r.approximate and r.verified


def test_reel_con_dos_numeros_y_cero_comentarios_son_compartidos():
    r = resolve_reel(reel_docs([61], [0]), parse_visible_reel("Público\n61\n4\nReels"), None)
    assert (r.reactions, r.comments, r.shares) == (61, 0, 4)


def test_reel_con_dos_numeros_y_comentarios_en_json_son_comentarios():
    r = resolve_reel(reel_docs([61], [4]), parse_visible_reel("Público\n61\n4\nReels"), None)
    assert (r.comments, r.shares) == (4, 0)


def test_reel_ambiguo_no_adivina():
    with pytest.raises(DataNotFound):
        resolve_reel(reel_docs([61], [9]), parse_visible_reel("Público\n61\n4\nReels"), None)  # ni 4 ni 0


def test_reel_solo_reacciones_implica_cero_en_lo_demas():
    r = resolve_reel(reel_docs([61], [0]), parse_visible_reel("Público\n61\nReels"), None)
    assert (r.comments, r.shares) == (0, 0)


def test_reel_sin_barra_es_data_not_found():
    with pytest.raises(DataNotFound):
        resolve_reel([], parse_visible_reel("Sin contadores\nReels"), None)


def test_post_candidates_orden_de_documento():
    docs = [{"a": feedback(1)}, {"b": [feedback(2), feedback(3)]}]
    assert [c.reactions for c in post_candidates(docs)] == [1, 2, 3]
