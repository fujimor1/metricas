"""Une cada feed de RSS.app con su ID_EMPRESA del catalogo 'Seguidores' (p. ej. 'Danper (FB)')."""
import re
from urllib.parse import urlsplit, parse_qs

import openpyxl


def clave_cuenta(url):
    """Identificador estable de una cuenta: red + usuario/pagina, sin importar www, m., / final o parametros."""
    if not isinstance(url, str) or not url.startswith("http"):
        return None
    p = urlsplit(url.strip())
    host = (p.hostname or "").lower().removeprefix("www.").removeprefix("m.").removeprefix("web.")
    partes = [x for x in p.path.split("/") if x]
    if host.endswith("facebook.com"):
        if partes and partes[0] == "groups" and len(partes) > 1:
            return "fb:groups/" + partes[1].lower()
        if partes and partes[0] == "people" and len(partes) > 2:
            return "fb:id/" + partes[2]
        if partes and partes[0] == "profile.php":
            return "fb:id/" + (parse_qs(p.query).get("id") or [""])[0]
        return "fb:" + partes[0].lower() if partes else None
    if host.endswith("instagram.com"):
        return "ig:" + partes[0].lower().lstrip("@") if partes else None
    if host.endswith("tiktok.com"):
        return "tt:" + partes[0].lower().lstrip("@") if partes else None
    if host.endswith("linkedin.com"):
        return "li:" + partes[1].lower() if len(partes) > 1 and partes[0] in ("company", "school") else None
    return None


def cargar_catalogo(ruta_bd):
    """{clave_cuenta: (ID_EMPRESA, region)} y {ID_EMPRESA: region}, leidos en solo lectura."""
    wb = openpyxl.load_workbook(ruta_bd, read_only=True, data_only=True)
    por_clave, regiones = {}, {}
    for fila in wb["Seguidores"].iter_rows(min_row=2, max_col=8, values_only=True):
        id_empresa, link, region = fila[0], fila[4], fila[6]
        if not id_empresa:
            continue
        regiones[id_empresa] = region
        clave = clave_cuenta(link)
        if clave and clave not in por_clave:
            por_clave[clave] = (id_empresa, region)
    wb.close()
    return por_clave, regiones
