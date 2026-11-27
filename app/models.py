"""Local copy of the Keitaro state the editor works on.

Draft vs. published
-------------------
Every offer link keeps its current state (`status`, `share`) next to a
snapshot of what Keitaro has (`published_status`, `published_share`):

- `published_status` is None for an offer that was added locally and never
  pushed.
- A link is "dirty" (unpublished) when the current state differs from the
  snapshot. A stream is yellow in the UI when any of its links is dirty.
- Push writes the current state to Keitaro and copies it into the snapshot.
- Cancel copies the snapshot back (and deletes links that were never pushed).

Pins exist only here, Keitaro does not know about them. A pinned offer keeps
its current `share` when the other shares are recalculated.
"""
from datetime import datetime
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

STATUS_ACTIVE = "active"
STATUS_REMOVED = "removed"


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(primary_key=True)
    keitaro_id: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )

    streams: Mapped[List["Stream"]] = relationship(
        back_populates="campaign",
        cascade="all, delete-orphan",
        order_by="Stream.position",
    )


class Stream(Base):
    __tablename__ = "streams"

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(
        ForeignKey("campaigns.id", ondelete="CASCADE"), index=True
    )
    keitaro_id: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    position: Mapped[int] = mapped_column(Integer, default=0)

    campaign: Mapped["Campaign"] = relationship(back_populates="streams")
    offers: Mapped[List["StreamOffer"]] = relationship(
        back_populates="stream",
        cascade="all, delete-orphan",
        order_by="StreamOffer.id",
    )

    @property
    def has_offers(self) -> bool:
        return len(self.offers) > 0

    @property
    def is_dirty(self) -> bool:
        return any(offer.is_dirty for offer in self.offers)


class StreamOffer(Base):
    __tablename__ = "stream_offers"
    __table_args__ = (
        UniqueConstraint("stream_id", "offer_id", name="uq_stream_offer"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    stream_id: Mapped[int] = mapped_column(
        ForeignKey("streams.id", ondelete="CASCADE"), index=True
    )
    offer_id: Mapped[int] = mapped_column(Integer)
    offer_name: Mapped[str] = mapped_column(String(255), default="")

    # current (draft) state
    status: Mapped[str] = mapped_column(String(16), default=STATUS_ACTIVE)
    share: Mapped[int] = mapped_column(Integer, default=0)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)

    # what Keitaro has right now
    published_status: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    published_share: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    stream: Mapped["Stream"] = relationship(back_populates="offers")

    @property
    def is_dirty(self) -> bool:
        return (
            self.status != self.published_status
            or self.share != self.published_share
        )
