"""Editor logic: add, remove, bring back, pin, cancel, push, and fetch/merge.

Everything here works on plain model objects (Campaign / Stream /
StreamOffer) and never touches the database or the web layer: the caller
loads the objects, calls these functions, and commits afterwards.

Rules (from the original tool's video):
- Changes are drafts until pushed; a stream with unpublished changes is dirty.
- Shares are whole numbers that always add up to 100 (see app/shares.py).
- Remove greys an offer out at 0%; after a push it stays in the archive and
  can be brought back.
- A pinned offer keeps its share while the others are recalculated.
- Cancel throws the draft away and goes back to what Keitaro has.
"""
from typing import Dict, List, Optional, Tuple

from app.keitaro import offers_payload
from app.models import (
    STATUS_ACTIVE,
    STATUS_REMOVED,
    Campaign,
    Stream,
    StreamOffer,
)
from app.shares import OfferInput, ShareError, calculate_shares


class EditorError(Exception):
    """The requested change is not possible. Nothing was changed."""

    def __init__(self, message: str, code: str = None, **params):
        super().__init__(message)
        self.code = code
        self.params = params


# ---- helpers ---------------------------------------------------------------

def find_link(stream: Stream, offer_id: int) -> Optional[StreamOffer]:
    for link in stream.offers:
        if link.offer_id == offer_id:
            return link
    return None


def _require_link(stream: Stream, offer_id: int) -> StreamOffer:
    link = find_link(stream, offer_id)
    if link is None:
        raise EditorError(
            "Offer " + str(offer_id) + " is not in this stream",
            code="offer_not_in_stream",
            id=offer_id,
        )
    return link


def _inputs(
    stream: Stream, overrides: Optional[Dict[int, Tuple[bool, bool]]] = None
) -> List[OfferInput]:
    """Describe the stream for calculate_shares.

    `overrides` maps offer_id -> (active, pinned) to ask "what if".
    """
    overrides = overrides or {}
    result = []
    for link in stream.offers:
        active = link.status == STATUS_ACTIVE
        pinned = bool(link.pinned)
        if link.offer_id in overrides:
            active, pinned = overrides[link.offer_id]
        result.append(
            OfferInput(link.offer_id, active, link.share if pinned else None)
        )
    return result


def _apply_shares(stream: Stream, shares: Dict[int, int]) -> None:
    for link in stream.offers:
        link.share = shares[link.offer_id]


# ---- editing ---------------------------------------------------------------
# Every function below calculates the new shares BEFORE changing anything, so
# a ShareError leaves the stream exactly as it was.

def add_offer(stream: Stream, offer_id: int, offer_name: str = "") -> StreamOffer:
    if not stream.offers:
        raise EditorError(
            "This stream has no offers and cannot be edited",
            code="stream_not_editable",
        )

    existing = find_link(stream, offer_id)
    if existing is not None:
        if existing.status == STATUS_ACTIVE:
            raise EditorError(
                "Offer " + str(offer_id) + " is already in this stream",
                code="offer_already_in_stream",
                id=offer_id,
            )
        return bring_back(stream, offer_id)

    shares = calculate_shares(_inputs(stream) + [OfferInput(offer_id, True, None)])
    link = StreamOffer(
        offer_id=offer_id,
        offer_name=offer_name,
        status=STATUS_ACTIVE,
        share=shares[offer_id],
        pinned=False,
        published_status=None,
        published_share=None,
    )
    stream.offers.append(link)
    _apply_shares(stream, shares)
    return link


def remove_offer(stream: Stream, offer_id: int) -> None:
    link = _require_link(stream, offer_id)
    if link.status != STATUS_ACTIVE:
        raise EditorError(
            "Offer " + str(offer_id) + " is already removed",
            code="offer_already_removed",
            id=offer_id,
        )

    shares = calculate_shares(_inputs(stream, {offer_id: (False, False)}))
    if link.published_status is None:
        # Keitaro never had it, so there is nothing to archive: just drop it.
        stream.offers.remove(link)
    else:
        link.status = STATUS_REMOVED
        link.pinned = False
    _apply_shares(stream, shares)


def bring_back(stream: Stream, offer_id: int) -> StreamOffer:
    link = _require_link(stream, offer_id)
    if link.status == STATUS_ACTIVE:
        raise EditorError(
            "Offer " + str(offer_id) + " is not removed",
            code="offer_not_removed",
            id=offer_id,
        )

    shares = calculate_shares(_inputs(stream, {offer_id: (True, False)}))
    link.status = STATUS_ACTIVE
    link.pinned = False
    _apply_shares(stream, shares)
    return link


def set_pin(stream: Stream, offer_id: int, pinned: bool) -> StreamOffer:
    """Pin (freeze the current share) or unpin an offer.

    Pinning never changes any numbers. If the pins later make it impossible to
    reach 100%, the next add/remove/bring back says so.
    """
    link = _require_link(stream, offer_id)
    if link.status != STATUS_ACTIVE:
        raise EditorError(
            "Only active offers can be pinned", code="only_active_pinned"
        )
    link.pinned = pinned
    return link


def cancel(stream: Stream) -> None:
    """Throw away the draft. Pins are kept."""
    for link in list(stream.offers):
        if link.published_status is None:
            stream.offers.remove(link)
        else:
            link.status = link.published_status
            link.share = link.published_share


# ---- push ------------------------------------------------------------------

def push(stream: Stream, client) -> bool:
    """Write the draft to Keitaro. Returns False if there was nothing to push."""
    if not stream.is_dirty:
        return False

    active = [link for link in stream.offers if link.status == STATUS_ACTIVE]
    if not active:
        raise EditorError(
            "A stream needs at least one active offer before it can be published",
            code="push_no_active",
        )
    total = sum(link.share for link in active)
    if total != 100:
        raise ShareError(
            "Shares add up to " + str(total) + "%, not 100%. Change an offer "
            "(add, remove or bring one back) to recalculate them",
            code="push_sum",
            total=total,
        )

    # If this raises, nothing local has changed and the draft is still there.
    client.set_stream_offers(
        stream.keitaro_id,
        offers_payload([(link.offer_id, link.share) for link in active]),
    )

    for link in stream.offers:
        link.published_status = link.status
        link.published_share = link.share
    return True


# ---- fetch / merge ---------------------------------------------------------

def merge_campaign(
    existing: Optional[Campaign],
    remote_campaign: dict,
    remote_streams: List[dict],
    offer_names: Dict[int, str],
) -> Campaign:
    """Bring the local copy in line with what Keitaro has right now.

    The "published" snapshot always follows Keitaro. The current state follows
    it too, unless the user has an unpublished draft on that offer: drafts are
    kept, so Fetch never silently throws a user's changes away.
    """
    campaign = existing
    if campaign is None:
        campaign = Campaign(
            keitaro_id=remote_campaign["id"], name=remote_campaign["name"]
        )
    campaign.name = remote_campaign["name"]

    local = {stream.keitaro_id: stream for stream in campaign.streams}
    seen = set()
    for remote in remote_streams:
        seen.add(remote["id"])
        stream = local.get(remote["id"])
        if stream is None:
            stream = Stream(
                keitaro_id=remote["id"],
                name=remote["name"],
                position=remote.get("position", 0),
            )
            campaign.streams.append(stream)
        stream.name = remote["name"]
        stream.position = remote.get("position", 0)
        _merge_offers(stream, remote.get("offers") or [], offer_names)

    for keitaro_id, stream in local.items():
        if keitaro_id not in seen:
            campaign.streams.remove(stream)  # deleted in Keitaro
    return campaign


def _merge_offers(
    stream: Stream, remote_offers: List[dict], offer_names: Dict[int, str]
) -> None:
    remote = {
        offer["offer_id"]: offer
        for offer in remote_offers
        if offer.get("state", STATUS_ACTIVE) == STATUS_ACTIVE
    }

    for link in list(stream.offers):
        name = offer_names.get(link.offer_id)
        if name:
            link.offer_name = name

        was_clean = not link.is_dirty
        remote_offer = remote.pop(link.offer_id, None)
        if remote_offer is not None:
            new_status, new_share = STATUS_ACTIVE, int(remote_offer["share"])
        elif link.published_status is None:
            continue  # added locally and not pushed yet: keep it as a draft
        else:
            new_status, new_share = STATUS_REMOVED, 0  # gone from Keitaro

        link.published_status = new_status
        link.published_share = new_share
        if was_clean:
            link.status = new_status
            link.share = new_share
            if new_status == STATUS_REMOVED:
                link.pinned = False

    for offer_id, remote_offer in remote.items():  # new in Keitaro
        share = int(remote_offer["share"])
        stream.offers.append(
            StreamOffer(
                offer_id=offer_id,
                offer_name=offer_names.get(offer_id, ""),
                status=STATUS_ACTIVE,
                share=share,
                pinned=False,
                published_status=STATUS_ACTIVE,
                published_share=share,
            )
        )
