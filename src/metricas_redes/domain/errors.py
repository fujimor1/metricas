"""Errores del dominio. Cada uno tiene un `code` estable: es lo que se agrupa en logs y reportes
para responder "¿en qué falla más?" sin leer mensajes sueltos."""
from __future__ import annotations


class ScrapeError(Exception):
    code = "scrape_error"
    retryable = True

    def __init__(self, message: str, **context: object) -> None:
        super().__init__(message)
        self.context = context
        self.attempts = 0  # lo completa el caso de uso al agotar reintentos


class NavigationFailed(ScrapeError):
    """No se pudo cargar la página (timeout, red caída, DNS...)."""

    code = "navigation_failed"


class BlockedByPlatform(ScrapeError):
    """Captcha, 403/429 o muro de login. Reintentar enseguida suele empeorarlo."""

    code = "blocked"


class DataNotFound(ScrapeError):
    """La página cargó pero no hay datos donde esperábamos: probable cambio de estructura de la plataforma."""

    code = "data_not_found"


class PostUnavailable(ScrapeError):
    """La publicación fue borrada, es privada o no existe. Reintentar no sirve."""

    code = "post_unavailable"
    retryable = False


class SessionRequired(ScrapeError):
    """La plataforma exige una sesión iniciada y el perfil del programa no la tiene. Medir sin ella da cifras
    desfasadas sin avisar, así que se prefiere no medir. Reintentar no sirve: hay que iniciar sesión a mano."""

    code = "session_required"
    retryable = False


class UnexpectedError(ScrapeError):
    """Error de programación u otro imprevisto. No se reintenta."""

    code = "unexpected_error"
    retryable = False
