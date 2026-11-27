import pytest

from app.editor import (
    EditorError,
    add_offer,
    bring_back,
    cancel,
    find_link,
    merge_campaign,
    push,
    remove_offer,
    set_pin,
)
from app.keitaro import KeitaroError
from app.models import STATUS_ACTIVE, STATUS_REMOVED, Campaign, Stream, StreamOffer
from app.shares import OfferInput, ShareError, calculate_shares


# ---- helpers ---------------------------------------------------------------

def published_stream(*offer_ids):
    """An offers stream exactly as Keitaro has it: nothing unpublished."""
    stream = Stream(keitaro_id=557, name="Offers", position=2)
    shares = calculate_shares([OfferInput(i) for i in offer_ids])
    for i in offer_ids:
        stream.offers.append(StreamOffer(
            offer_id=i, offer_name="Offer " + str(i), status=STATUS_ACTIVE,
            share=shares[i], pinned=False,
            published_status=STATUS_ACTIVE, published_share=shares[i],
        ))
    return stream


def shares_of(stream):
    return {o.offer_id: o.share for o in stream.offers}


def ids_of(stream):
    return [o.offer_id for o in stream.offers]


class FakeClient:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def set_stream_offers(self, stream_id, offers):
        if self.fail:
            raise KeitaroError("boom", status_code=500)
        self.calls.append((stream_id, offers))
        return {"id": stream_id}


# ---- add -------------------------------------------------------------------

def test_adding_an_offer_resplits_shares_and_makes_the_stream_dirty():
    stream = published_stream(1, 2, 3)
    assert not stream.is_dirty
    link = add_offer(stream, 4, "Offer 4")
    assert shares_of(stream) == {1: 25, 2: 25, 3: 25, 4: 25}
    assert link.published_status is None
    assert link.offer_name == "Offer 4"
    assert stream.is_dirty


def test_adding_an_offer_that_is_already_active_is_rejected():
    stream = published_stream(1, 2)
    with pytest.raises(EditorError):
        add_offer(stream, 2)


def test_adding_to_a_stream_without_offers_is_rejected():
    with pytest.raises(EditorError):
        add_offer(Stream(keitaro_id=556, name="Geo UZ"), 1)


def test_adding_a_removed_offer_brings_it_back():
    stream = published_stream(1, 2, 3)
    remove_offer(stream, 3)
    add_offer(stream, 3)
    assert find_link(stream, 3).status == STATUS_ACTIVE
    assert shares_of(stream) == {1: 34, 2: 33, 3: 33}
    assert len(stream.offers) == 3


# ---- remove ----------------------------------------------------------------

def test_removing_a_published_offer_greys_it_out_and_resplits():
    stream = published_stream(1, 2, 3)
    remove_offer(stream, 3)
    removed = find_link(stream, 3)
    assert removed.status == STATUS_REMOVED
    assert removed.share == 0
    assert shares_of(stream) == {1: 50, 2: 50, 3: 0}
    assert stream.is_dirty


def test_removing_a_never_published_offer_just_drops_it():
    stream = published_stream(1, 2, 3)
    add_offer(stream, 4)
    remove_offer(stream, 4)
    assert ids_of(stream) == [1, 2, 3]
    assert shares_of(stream) == {1: 34, 2: 33, 3: 33}
    assert not stream.is_dirty


def test_removing_an_already_removed_offer_is_rejected():
    stream = published_stream(1, 2, 3)
    remove_offer(stream, 3)
    with pytest.raises(EditorError):
        remove_offer(stream, 3)


def test_removing_an_unknown_offer_is_rejected():
    with pytest.raises(EditorError):
        remove_offer(published_stream(1, 2), 99)


def test_removing_an_offer_also_unpins_it():
    stream = published_stream(1, 2, 3)
    set_pin(stream, 1, True)
    remove_offer(stream, 1)
    assert find_link(stream, 1).pinned is False


# ---- bring back ------------------------------------------------------------

def test_bring_back_restores_the_offer_and_resplits():
    stream = published_stream(1, 2, 3)
    remove_offer(stream, 3)
    bring_back(stream, 3)
    assert shares_of(stream) == {1: 34, 2: 33, 3: 33}
    assert not stream.is_dirty


def test_bring_back_of_an_active_offer_is_rejected():
    with pytest.raises(EditorError):
        bring_back(published_stream(1, 2), 1)


# ---- pins ------------------------------------------------------------------

def test_a_pinned_share_survives_other_changes():
    stream = published_stream(1, 2, 3, 4)
    set_pin(stream, 1, True)
    remove_offer(stream, 4)
    assert shares_of(stream) == {1: 25, 2: 38, 3: 37, 4: 0}


def test_a_pinned_share_survives_adding_an_offer():
    stream = published_stream(1, 2, 3)
    set_pin(stream, 1, True)
    add_offer(stream, 4)
    assert shares_of(stream)[1] == 34
    assert sum(shares_of(stream).values()) == 100


def test_pinning_changes_no_numbers_and_does_not_make_the_stream_dirty():
    stream = published_stream(1, 2, 3)
    before = shares_of(stream)
    set_pin(stream, 1, True)
    assert shares_of(stream) == before
    assert not stream.is_dirty


def test_unpinning_lets_the_share_move_again():
    stream = published_stream(1, 2, 3, 4)
    set_pin(stream, 1, True)
    set_pin(stream, 1, False)
    remove_offer(stream, 4)
    assert shares_of(stream) == {1: 34, 2: 33, 3: 33, 4: 0}


def test_a_removed_offer_cannot_be_pinned():
    stream = published_stream(1, 2, 3)
    remove_offer(stream, 3)
    with pytest.raises(EditorError):
        set_pin(stream, 3, True)


def test_impossible_pins_are_reported_and_change_nothing():
    stream = published_stream(1, 2, 3)  # 34 / 33 / 33
    set_pin(stream, 1, True)
    set_pin(stream, 2, True)
    with pytest.raises(ShareError):
        remove_offer(stream, 3)
    assert find_link(stream, 3).status == STATUS_ACTIVE
    assert shares_of(stream) == {1: 34, 2: 33, 3: 33}


def test_all_pins_covering_100_leave_a_new_offer_at_zero():
    stream = published_stream(1, 2)
    set_pin(stream, 1, True)
    set_pin(stream, 2, True)
    add_offer(stream, 3)
    assert shares_of(stream) == {1: 50, 2: 50, 3: 0}


# ---- cancel ----------------------------------------------------------------

def test_cancel_restores_the_published_state():
    stream = published_stream(1, 2, 3)
    add_offer(stream, 4)
    remove_offer(stream, 1)
    cancel(stream)
    assert ids_of(stream) == [1, 2, 3]
    assert shares_of(stream) == {1: 34, 2: 33, 3: 33}
    assert all(o.status == STATUS_ACTIVE for o in stream.offers)
    assert not stream.is_dirty


def test_cancel_brings_back_a_removed_published_offer():
    stream = published_stream(1, 2, 3)
    remove_offer(stream, 3)
    cancel(stream)
    assert find_link(stream, 3).status == STATUS_ACTIVE
    assert not stream.is_dirty


def test_cancel_keeps_pins():
    stream = published_stream(1, 2, 3)
    set_pin(stream, 1, True)
    add_offer(stream, 4)
    cancel(stream)
    assert find_link(stream, 1).pinned is True


# ---- push ------------------------------------------------------------------

def test_push_sends_the_active_offers_and_marks_everything_published():
    stream = published_stream(1, 2, 3)
    remove_offer(stream, 3)
    client = FakeClient()
    assert push(stream, client) is True
    assert client.calls == [(557, [
        {"offer_id": 1, "share": 50, "state": "active"},
        {"offer_id": 2, "share": 50, "state": "active"},
    ])]
    removed = find_link(stream, 3)
    assert (removed.published_status, removed.published_share) == (STATUS_REMOVED, 0)
    assert not stream.is_dirty


def test_push_with_nothing_to_push_does_not_call_keitaro():
    client = FakeClient()
    assert push(published_stream(1, 2), client) is False
    assert client.calls == []


def test_push_needs_at_least_one_active_offer():
    stream = published_stream(1)
    remove_offer(stream, 1)
    client = FakeClient()
    with pytest.raises(EditorError):
        push(stream, client)
    assert client.calls == []


def test_push_refuses_shares_that_do_not_add_up_to_100():
    stream = published_stream(1, 2, 3)
    find_link(stream, 1).share = 30
    client = FakeClient()
    with pytest.raises(ShareError):
        push(stream, client)
    assert client.calls == []


def test_a_failed_push_keeps_the_draft():
    stream = published_stream(1, 2, 3)
    remove_offer(stream, 3)
    with pytest.raises(KeitaroError):
        push(stream, FakeClient(fail=True))
    assert stream.is_dirty
    assert find_link(stream, 3).status == STATUS_REMOVED


def test_a_pushed_pin_survives_the_push():
    stream = published_stream(1, 2, 3, 4)
    set_pin(stream, 1, True)
    remove_offer(stream, 4)
    push(stream, FakeClient())
    assert find_link(stream, 1).pinned is True
    assert not stream.is_dirty


# ---- fetch / merge ---------------------------------------------------------

REMOTE_CAMPAIGN = {"id": 291, "name": "test_x_manual1"}
NAMES = {18001: "Offer A", 18003: "Offer B", 18005: "Offer C", 18007: "Offer D"}


def remote_streams(offers=None):
    if offers is None:
        offers = [
            {"offer_id": 18001, "share": 66, "state": "active"},
            {"offer_id": 18003, "share": 33, "state": "active"},
        ]
    return [
        {"id": 556, "name": "Geo UZ", "position": 1, "offers": []},
        {"id": 557, "name": "Offers", "position": 2, "offers": offers},
    ]


def offers_stream_of(campaign):
    return [s for s in campaign.streams if s.keitaro_id == 557][0]


def test_first_fetch_creates_the_campaign_streams_and_offers():
    campaign = merge_campaign(None, REMOTE_CAMPAIGN, remote_streams(), NAMES)
    assert campaign.keitaro_id == 291
    assert [s.keitaro_id for s in campaign.streams] == [556, 557]
    geo, offers = campaign.streams
    assert not geo.has_offers
    assert shares_of(offers) == {18001: 66, 18003: 33}
    assert find_link(offers, 18001).offer_name == "Offer A"
    assert not offers.is_dirty


def test_merging_twice_changes_nothing():
    campaign = merge_campaign(None, REMOTE_CAMPAIGN, remote_streams(), NAMES)
    campaign = merge_campaign(campaign, REMOTE_CAMPAIGN, remote_streams(), NAMES)
    assert len(campaign.streams) == 2
    assert len(offers_stream_of(campaign).offers) == 2
    assert not offers_stream_of(campaign).is_dirty


def test_a_clean_offer_follows_changes_made_in_keitaro():
    campaign = merge_campaign(None, REMOTE_CAMPAIGN, remote_streams(), NAMES)
    changed = remote_streams([
        {"offer_id": 18001, "share": 50, "state": "active"},
        {"offer_id": 18003, "share": 50, "state": "active"},
    ])
    campaign = merge_campaign(campaign, REMOTE_CAMPAIGN, changed, NAMES)
    stream = offers_stream_of(campaign)
    assert shares_of(stream) == {18001: 50, 18003: 50}
    assert not stream.is_dirty


def test_an_unpublished_draft_survives_a_fetch():
    campaign = merge_campaign(None, REMOTE_CAMPAIGN, remote_streams(), NAMES)
    stream = offers_stream_of(campaign)
    remove_offer(stream, 18003)
    campaign = merge_campaign(campaign, REMOTE_CAMPAIGN, remote_streams(), NAMES)
    link = find_link(offers_stream_of(campaign), 18003)
    assert link.status == STATUS_REMOVED
    assert link.is_dirty


def test_an_offer_deleted_in_keitaro_becomes_removed():
    campaign = merge_campaign(None, REMOTE_CAMPAIGN, remote_streams(), NAMES)
    only_one = remote_streams([{"offer_id": 18001, "share": 100, "state": "active"}])
    campaign = merge_campaign(campaign, REMOTE_CAMPAIGN, only_one, NAMES)
    stream = offers_stream_of(campaign)
    gone = find_link(stream, 18003)
    assert gone.status == STATUS_REMOVED
    assert gone.share == 0
    assert gone.published_status == STATUS_REMOVED
    assert not stream.is_dirty
    # ... and it can be brought back like any removed offer
    bring_back(stream, 18003)
    assert shares_of(stream) == {18001: 50, 18003: 50}


def test_an_offer_added_locally_but_not_pushed_is_kept_by_a_fetch():
    campaign = merge_campaign(None, REMOTE_CAMPAIGN, remote_streams(), NAMES)
    add_offer(offers_stream_of(campaign), 18005, "Offer C")
    campaign = merge_campaign(campaign, REMOTE_CAMPAIGN, remote_streams(), NAMES)
    stream = offers_stream_of(campaign)
    assert find_link(stream, 18005) is not None
    assert stream.is_dirty


def test_an_offer_added_in_keitaro_shows_up_after_a_fetch():
    campaign = merge_campaign(None, REMOTE_CAMPAIGN, remote_streams(), NAMES)
    more = remote_streams([
        {"offer_id": 18001, "share": 60, "state": "active"},
        {"offer_id": 18003, "share": 30, "state": "active"},
        {"offer_id": 18007, "share": 10, "state": "active"},
    ])
    campaign = merge_campaign(campaign, REMOTE_CAMPAIGN, more, NAMES)
    stream = offers_stream_of(campaign)
    assert shares_of(stream) == {18001: 60, 18003: 30, 18007: 10}
    assert find_link(stream, 18007).offer_name == "Offer D"
    assert not stream.is_dirty


def test_a_stream_deleted_in_keitaro_disappears_locally():
    campaign = merge_campaign(None, REMOTE_CAMPAIGN, remote_streams(), NAMES)
    campaign = merge_campaign(
        campaign, REMOTE_CAMPAIGN, remote_streams()[:1], NAMES
    )
    assert [s.keitaro_id for s in campaign.streams] == [556]


def test_disabled_remote_offers_are_treated_as_absent():
    campaign = merge_campaign(None, REMOTE_CAMPAIGN, remote_streams(), NAMES)
    disabled = remote_streams([
        {"offer_id": 18001, "share": 100, "state": "active"},
        {"offer_id": 18003, "share": 0, "state": "disabled"},
        {"offer_id": 18005, "share": 0, "state": "disabled"},
    ])
    campaign = merge_campaign(campaign, REMOTE_CAMPAIGN, disabled, NAMES)
    stream = offers_stream_of(campaign)
    assert find_link(stream, 18003).status == STATUS_REMOVED
    assert find_link(stream, 18005) is None
