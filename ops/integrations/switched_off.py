"""Hard switch for platform APIs that Jim turned off (16 Dec 2026: TikTok and Meta/Instagram).

The modules tiktok.py and instagram.py use `requests` through `http()`. While SOCIAL_ENABLED is off they get this
stand-in instead, so not a single request can leave the server, whichever code path asks for it."""
import requests as _requests


class SocialOff(RuntimeError):
    """Raised instead of any TikTok/Meta network call while SOCIAL_ENABLED is off."""


class _Blocked:
    RequestException = _requests.RequestException  # `except requests.RequestException` keeps working

    def __init__(self, name: str):
        self._name = name

    def __getattr__(self, attr):
        raise SocialOff(f"{self._name} staat uit (Jim, 16 dec: alleen Emberfall op YouTube).")


def http(name: str):
    from ops.workflows import config
    return _requests if config.SOCIAL_ENABLED else _Blocked(name)
