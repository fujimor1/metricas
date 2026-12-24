from __future__ import annotations

from urllib.parse import urlparse

from ..domain.models import Platform

_HOSTS: dict[Platform, tuple[str, ...]] = {
    Platform.TIKTOK: ("tiktok.com",),
    Platform.FACEBOOK: ("facebook.com", "fb.com", "fb.watch"),
    Platform.INSTAGRAM: ("instagram.com",),
    Platform.LINKEDIN: ("linkedin.com", "lnkd.in"),
}


def resolve_platform(url: str) -> Platform:
    host = (urlparse(url.strip()).hostname or "").lower()
    for platform, suffixes in _HOSTS.items():
        if any(host == s or host.endswith("." + s) for s in suffixes):
            return platform
    return Platform.UNKNOWN
