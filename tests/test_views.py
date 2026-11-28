from app.models import STATUS_ACTIVE, STATUS_REMOVED, Stream, StreamOffer
from app.views import offer_view, stream_view


def link(status=STATUS_ACTIVE, share=50, published_status=STATUS_ACTIVE,
         published_share=50):
    return StreamOffer(
        offer_id=1, offer_name="Offer 1", status=status, share=share,
        pinned=False, published_status=published_status,
        published_share=published_share,
    )


def test_a_published_offer_has_no_pending_change():
    view = offer_view(link())
    assert view["dirty"] is False
    assert view["change"] is None


def test_a_never_pushed_offer_is_marked_added():
    view = offer_view(link(published_status=None, published_share=None))
    assert view["dirty"] is True
    assert view["change"] == "added"


def test_an_offer_removed_but_not_pushed_is_marked_removed():
    view = offer_view(link(status=STATUS_REMOVED, share=0))
    assert view["change"] == "removed"


def test_an_offer_brought_back_but_not_pushed_is_marked_restored():
    view = offer_view(link(
        status=STATUS_ACTIVE, share=50,
        published_status=STATUS_REMOVED, published_share=0,
    ))
    assert view["change"] == "restored"


def test_a_changed_share_is_marked_and_reports_the_published_value():
    view = offer_view(link(share=25, published_share=50))
    assert view["change"] == "share"
    assert view["published_share"] == 50


def test_a_removed_and_pushed_offer_is_not_pending():
    view = offer_view(link(
        status=STATUS_REMOVED, share=0,
        published_status=STATUS_REMOVED, published_share=0,
    ))
    assert view["change"] is None


def test_the_stream_view_carries_the_change_of_each_offer():
    stream = Stream(keitaro_id=1, name="Offers", position=2)
    stream.offers.append(link())
    stream.offers.append(link(published_status=None, published_share=None))
    stream.offers[1].offer_id = 2
    view = stream_view(stream)
    assert [o["change"] for o in view["offers"]] == [None, "added"]
    assert view["dirty"] is True
