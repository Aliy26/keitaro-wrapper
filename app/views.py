"""Turn model objects into the JSON the page uses."""
from typing import Optional

from app.creator import campaign_admin_url
from app.models import STATUS_REMOVED


def change_of(link) -> Optional[str]:
    """What is unpublished on this offer: added / removed / restored / share."""
    if not link.is_dirty:
        return None
    if link.published_status is None:
        return "added"
    if link.status == STATUS_REMOVED:
        return "removed"
    if link.published_status == STATUS_REMOVED:
        return "restored"
    return "share"


def offer_view(link) -> dict:
    return {
        "offer_id": link.offer_id,
        "name": link.offer_name or "",
        "status": link.status,
        "share": link.share,
        "pinned": bool(link.pinned),
        "dirty": link.is_dirty,
        "change": change_of(link),
        "published_share": link.published_share,
    }


def stream_view(stream) -> dict:
    return {
        "id": stream.id,
        "keitaro_id": stream.keitaro_id,
        "name": stream.name,
        "position": stream.position or 0,
        "has_offers": stream.has_offers,
        "dirty": stream.is_dirty,
        "offers": [offer_view(link) for link in stream.offers],
    }


def campaign_view(campaign, api_base_url: str) -> dict:
    streams = sorted(campaign.streams, key=lambda s: s.position or 0)
    return {
        "id": campaign.id,
        "keitaro_id": campaign.keitaro_id,
        "name": campaign.name,
        "admin_url": campaign_admin_url(api_base_url, campaign.keitaro_id),
        "streams": [stream_view(stream) for stream in streams],
    }
