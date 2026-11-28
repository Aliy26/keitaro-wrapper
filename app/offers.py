"""Offer catalog helpers (read-only, cached for a minute)."""
import time
from typing import Dict, List

from app.keitaro import KeitaroError

CACHE_SECONDS = 60
_cache = {"at": 0.0, "offers": []}


class OfferNotFound(Exception):
    """The offer id does not exist in Keitaro."""

    def __init__(self, message: str, code: str = "offer_not_found", **params):
        super().__init__(message)
        self.code = code
        self.params = params


def clear_cache() -> None:
    _cache["at"] = 0.0
    _cache["offers"] = []


def get_offers(client) -> List[dict]:
    now = time.monotonic()
    if not _cache["offers"] or now - _cache["at"] > CACHE_SECONDS:
        _cache["offers"] = client.list_offers()
        _cache["at"] = now
    return _cache["offers"]


def offer_names(client) -> Dict[int, str]:
    return {offer["id"]: offer["name"] for offer in get_offers(client)}


def search_offers(client, query: str, limit: int = 20) -> List[dict]:
    q = (query or "").strip().lower()
    offers = get_offers(client)
    if q:
        offers = [
            o for o in offers if q in str(o["id"]) or q in o["name"].lower()
        ]
    return [
        {"id": o["id"], "name": o["name"], "country": o.get("country") or []}
        for o in offers[:limit]
    ]


def resolve_offer_name(client, offer_id: int) -> str:
    """Return the offer's name, or raise OfferNotFound."""
    names = offer_names(client)
    if offer_id in names:
        return names[offer_id]
    try:  # the cache may be a little stale, so ask Keitaro directly
        return client.get_offer(offer_id)["name"]
    except KeitaroError as exc:
        if exc.status_code == 404:
            raise OfferNotFound(
                "Offer " + str(offer_id) + " does not exist", id=offer_id
            )
        raise
