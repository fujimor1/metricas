import json

from metricas_redes.infrastructure.comment_reader import facebook_comments


def video(identifier, name, message):
    comment = {"id": identifier, "author": {"name": name}, "body": {"text": message},
               "created_time": 1797273600}
    comments = {"comments": {"edges": [{"node": comment}, {"node": comment}]}}
    return {
        "associated_video": {"id": identifier},
        "comment_list_renderer": {"feedback": {"comment_rendering_instance_for_feed_location": comments}},
    }


def test_comentarios_del_video_solicitado_sin_duplicados():
    blobs = [json.dumps([video("123", "Autora", "¡Felicitaciones!"), video("456", "Otra", "Distinto")])]
    result = facebook_comments(blobs, "https://www.facebook.com/reel/123/")
    assert len(result) == 1
    assert result[0][:3] == ("123", "Autora", "¡Felicitaciones!")
    assert result[0][3] is not None
    assert facebook_comments(blobs, "https://www.facebook.com/reel/999/") == []


def test_post_de_facebook_se_reconoce_por_el_story_token_de_la_pagina():
    # El pfbid del link no es el que usa Facebook dentro de sus datos: lo une el story_token de la ruta.
    from metricas_redes.infrastructure.comment_reader import facebook_comments as fc
    comment = {"id": "c1", "author": {"name": "Ana"}, "body": {"text": "Hola"}, "created_time": 1797273600}
    renderer = {"comment_list_renderer": {"feedback": {
        "url": "https://www.facebook.com/Pagina/posts/pfbidCANONICO",
        "comment_rendering_instance_for_feed_location": {"comments": {"edges": [{"node": comment}]}}}}}
    route = '{"initialRouteInfo": {"route": {"params": {"story_token":"pfbidCANONICO"}}}}'
    url = "https://www.facebook.com/Pagina/posts/pfbidDELLINK"
    assert fc([json.dumps(renderer), route], url)[0][1:3] == ("Ana", "Hola")
    assert fc([json.dumps(renderer)], url) == []


def test_fecha_de_comentario_de_facebook():
    from datetime import datetime
    from metricas_redes.infrastructure.comment_reader import parse_facebook_date as pd
    assert pd("sábado, 21 de noviembre de 2026 a las 9:39\u202fam") == datetime(2026, 11, 21, 9, 39)
    assert pd("martes, 8 de diciembre de 2026 a las 5:50\u202fpm") == datetime(2026, 12, 8, 17, 50)
    assert pd("hace una semana") is None


def test_comentarios_y_respuestas_de_tiktok():
    from metricas_redes.infrastructure.comment_reader import tiktok_comments

    payloads = [
        {"comments": [{"cid": "1", "text": "Hola 😍", "user": {"nickname": "Ana"}, "create_time": 1797273600,
                       "reply_comment": [{"cid": "2", "text": "Gracias", "user": {"nickname": "Safco"}}]},
                      {"cid": "3", "text": "", "user": {"nickname": "Luis"}, "sticker": {"id": 1}}]},
        {"comments": [{"cid": "2", "text": "Gracias", "user": {"nickname": "Safco"}}]},  # misma respuesta: no se repite
    ]
    result = tiktok_comments(payloads)
    assert [(r[1], r[2]) for r in result] == [("Ana", "Hola 😍"), ("Safco", "Gracias"), ("Luis", "[Sticker]")]
