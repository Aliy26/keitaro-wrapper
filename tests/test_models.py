import pytest
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import Base
from app.models import (
    STATUS_ACTIVE,
    STATUS_REMOVED,
    Campaign,
    Stream,
    StreamOffer,
)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def make_campaign(keitaro_id=291):
    return Campaign(keitaro_id=keitaro_id, name="test_x_a")


def count(session, model):
    return session.scalar(select(func.count()).select_from(model))


def test_tables_are_created(session):
    names = inspect(session.get_bind()).get_table_names()
    assert {"campaigns", "streams", "stream_offers"} <= set(names)


def test_saves_and_reads_back_the_whole_tree(session):
    campaign = make_campaign()
    stream = Stream(keitaro_id=557, name="Offers", position=2)
    stream.offers.append(
        StreamOffer(offer_id=18001, status=STATUS_ACTIVE, share=100)
    )
    campaign.streams.append(stream)
    session.add(campaign)
    session.commit()

    loaded = session.scalars(select(Campaign)).one()
    assert loaded.streams[0].offers[0].offer_id == 18001
    assert loaded.streams[0].offers[0].stream.campaign is loaded


def test_never_published_offer_is_dirty_until_published():
    offer = StreamOffer(offer_id=1, status=STATUS_ACTIVE, share=100)
    assert offer.is_dirty
    offer.published_status = STATUS_ACTIVE
    offer.published_share = 100
    assert not offer.is_dirty


def test_changed_share_is_dirty():
    offer = StreamOffer(
        offer_id=1, status=STATUS_ACTIVE, share=50,
        published_status=STATUS_ACTIVE, published_share=100,
    )
    assert offer.is_dirty


def test_removed_offer_is_dirty_until_the_removal_is_published():
    offer = StreamOffer(
        offer_id=1, status=STATUS_REMOVED, share=0,
        published_status=STATUS_ACTIVE, published_share=50,
    )
    assert offer.is_dirty
    offer.published_status = STATUS_REMOVED
    offer.published_share = 0
    assert not offer.is_dirty


def test_stream_is_dirty_when_any_offer_is_dirty():
    stream = Stream(keitaro_id=1, name="Offers")
    stream.offers.append(StreamOffer(
        offer_id=1, status=STATUS_ACTIVE, share=50,
        published_status=STATUS_ACTIVE, published_share=50,
    ))
    assert not stream.is_dirty
    stream.offers.append(StreamOffer(offer_id=2, status=STATUS_ACTIVE, share=50))
    assert stream.is_dirty


def test_stream_without_offers_is_clean_and_reports_no_offers():
    stream = Stream(keitaro_id=1, name="Geo UZ")
    assert not stream.has_offers
    assert not stream.is_dirty


def test_same_offer_twice_in_one_stream_is_rejected(session):
    campaign = make_campaign()
    stream = Stream(keitaro_id=557, name="Offers")
    stream.offers.append(StreamOffer(offer_id=1, status=STATUS_ACTIVE, share=50))
    stream.offers.append(StreamOffer(offer_id=1, status=STATUS_ACTIVE, share=50))
    campaign.streams.append(stream)
    session.add(campaign)
    with pytest.raises(IntegrityError):
        session.commit()


def test_same_offer_in_two_streams_is_allowed(session):
    campaign = make_campaign()
    for keitaro_id in (1, 2):
        stream = Stream(keitaro_id=keitaro_id, name="S" + str(keitaro_id))
        stream.offers.append(StreamOffer(offer_id=1, status=STATUS_ACTIVE, share=100))
        campaign.streams.append(stream)
    session.add(campaign)
    session.commit()
    assert count(session, StreamOffer) == 2


def test_keitaro_campaign_id_is_unique(session):
    session.add(make_campaign(291))
    session.add(make_campaign(291))
    with pytest.raises(IntegrityError):
        session.commit()


def test_deleting_a_campaign_deletes_its_streams_and_offers(session):
    campaign = make_campaign()
    stream = Stream(keitaro_id=557, name="Offers")
    stream.offers.append(StreamOffer(offer_id=1, status=STATUS_ACTIVE, share=100))
    campaign.streams.append(stream)
    session.add(campaign)
    session.commit()

    session.delete(campaign)
    session.commit()
    assert count(session, Campaign) == 0
    assert count(session, Stream) == 0
    assert count(session, StreamOffer) == 0
