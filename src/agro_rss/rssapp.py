"""Lectura de los paquetes (bundles) de RSS.app. Las llaves salen de variables de entorno, nunca del codigo."""
import json
import os
import time
import urllib.error
import urllib.request

API = "https://api.rss.app/v1"


def _llaves():
    # Se usan las llaves "PRUEBA" a pedido del usuario.
    return os.environ["RSS_API_KEY_PRUEBA"], os.environ["RSS_API_SECRET_PRUEBA"]


def pedir(ruta, intentos=3):
    clave, secreto = _llaves()
    peticion = urllib.request.Request(f"{API}{ruta}", headers={"Authorization": f"Bearer {clave}:{secreto}"})
    for n in range(intentos):
        try:
            return json.load(urllib.request.urlopen(peticion, timeout=90))
        except (urllib.error.URLError, TimeoutError) as e:
            if n == intentos - 1 or getattr(e, "code", 500) in (400, 401, 403, 404):
                raise
            time.sleep(3 * (n + 1))


def buscar_bundle(nombre_contiene):
    for b in pedir("/bundles?limit=100")["data"]:
        if nombre_contiene.lower() in (b.get("name") or "").lower():
            return b["id"]
    raise LookupError(f"No hay un paquete que contenga '{nombre_contiene}'")


def feeds_del_bundle(id_bundle):
    """Cada feed del paquete con su cuenta de origen (source_url) y sus publicaciones recientes."""
    for id_feed in pedir(f"/bundles/{id_bundle}")["feeds"]:
        yield pedir(f"/feeds/{id_feed}")
