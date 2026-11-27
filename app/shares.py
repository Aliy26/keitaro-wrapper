from dataclasses import dataclass
from typing import Dict, List, Optional


class ShareError(ValueError):
    """Raised when the shares cannot be made to add up to 100."""


@dataclass
class OfferInput:
    offer_id: int
    active: bool = True
    pinned_share: Optional[int] = None


def calculate_shares(offers: List[OfferInput]) -> Dict[int, int]:
    """Return {offer_id: share} in whole percents.

    - Removed (inactive) offers get 0.
    - Pinned offers keep their share.
    - The rest is split equally among unpinned active offers; leftover
      points go to the first ones, so the total is always exactly 100.
    """
    ids = [o.offer_id for o in offers]
    if len(set(ids)) != len(ids):
        raise ShareError("Duplicate offer ids")

    shares = {o.offer_id: 0 for o in offers}
    active = [o for o in offers if o.active]
    if not active:
        return shares

    for o in active:
        if o.pinned_share is not None and not 0 <= o.pinned_share <= 100:
            raise ShareError(f"Pinned share {o.pinned_share}% is out of range")

    pinned = [o for o in active if o.pinned_share is not None]
    free = [o for o in active if o.pinned_share is None]

    pinned_total = sum(o.pinned_share for o in pinned)
    if pinned_total > 100:
        raise ShareError(f"Pinned shares add up to {pinned_total}%, more than 100%")

    for o in pinned:
        shares[o.offer_id] = o.pinned_share

    remaining = 100 - pinned_total
    if free:
        base, extra = divmod(remaining, len(free))
        for i, o in enumerate(free):
            shares[o.offer_id] = base + (1 if i < extra else 0)
    elif remaining != 0:
        raise ShareError(
            f"All offers are pinned but add up to {pinned_total}%, not 100%"
        )

    return shares
