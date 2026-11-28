"""Every user-facing error carries a code and parameters, so the page can show
it in the user's language. The English `message` stays as it was."""
import pytest

from app.creator import (
    CreationError,
    ValidationError,
    normalize_countries,
    normalize_name,
)
from app.editor import (
    EditorError,
    add_offer,
    bring_back,
    push,
    remove_offer,
    set_pin,
)
from app.offers import OfferNotFound
from app.shares import OfferInput, ShareError, calculate_shares
from tests.test_creator import PREFIX, FakeClient, run
from tests.test_editor import FakeClient as FakePushClient
from tests.test_editor import find_link, published_stream
from app.models import Stream


# ---- shares ----------------------------------------------------------------

def test_duplicate_ids_have_a_code():
    with pytest.raises(ShareError) as info:
        calculate_shares([OfferInput(1), OfferInput(1)])
    assert info.value.code == "duplicate_offers"


def test_pins_over_100_report_the_total():
    data = [OfferInput(1, pinned_share=70), OfferInput(2, pinned_share=50)]
    with pytest.raises(ShareError) as info:
        calculate_shares(data)
    assert info.value.code == "pins_over_100"
    assert info.value.params == {"total": 120}


def test_pin_out_of_range_reports_the_share():
    with pytest.raises(ShareError) as info:
        calculate_shares([OfferInput(1, pinned_share=150)])
    assert info.value.code == "pin_out_of_range"
    assert info.value.params == {"share": 150}


def test_all_pinned_not_100_reports_the_total():
    data = [OfferInput(1, pinned_share=60), OfferInput(2, pinned_share=30)]
    with pytest.raises(ShareError) as info:
        calculate_shares(data)
    assert info.value.code == "all_pinned_not_100"
    assert info.value.params == {"total": 90}


# ---- creator ---------------------------------------------------------------

def test_name_errors_have_codes():
    with pytest.raises(ValidationError) as info:
        normalize_name("  ", PREFIX)
    assert info.value.code == "name_required"
    with pytest.raises(ValidationError) as info:
        normalize_name("x" * 200, PREFIX)
    assert info.value.code == "name_too_long"
    assert info.value.params == {"max": 100}


def test_country_errors_have_codes():
    with pytest.raises(ValidationError) as info:
        normalize_countries("")
    assert info.value.code == "country_required"
    with pytest.raises(ValidationError) as info:
        normalize_countries("uz, xx")
    assert info.value.code == "unknown_country"
    assert info.value.params == {"country": "XX"}


def test_invalid_offer_id_has_a_code():
    with pytest.raises(ValidationError) as info:
        run(FakeClient(), offer_id=0)
    assert info.value.code == "offer_id_invalid"


def test_missing_offer_reports_its_id():
    with pytest.raises(ValidationError) as info:
        run(FakeClient(missing_offer=True), offer_id=18001)
    assert info.value.code == "offer_not_found"
    assert info.value.params == {"id": 18001}


def test_keitaro_down_while_checking_the_offer_has_a_code():
    with pytest.raises(CreationError) as info:
        run(FakeClient(offer_check_status=500))
    assert info.value.code == "offer_check_failed"
    assert info.value.params == {"reason": "down"}


def test_failed_stream_creation_reports_the_cleanup_result():
    with pytest.raises(CreationError) as info:
        run(FakeClient(fail_on_stream=1))
    assert info.value.code == "streams_failed_deleted"
    assert info.value.params == {"reason": "boom", "campaign": 300}

    with pytest.raises(CreationError) as info:
        run(FakeClient(fail_on_stream=2, fail_delete=True))
    assert info.value.code == "streams_failed_left"
    assert info.value.params == {"reason": "boom", "campaign": 300}


# ---- editor ----------------------------------------------------------------

def error_of(call):
    with pytest.raises(EditorError) as info:
        call()
    return info.value


def test_editor_errors_have_codes_and_ids():
    stream = published_stream(1, 2, 3)
    assert error_of(lambda: add_offer(stream, 2)).code == "offer_already_in_stream"
    assert error_of(lambda: add_offer(stream, 2)).params == {"id": 2}
    assert error_of(lambda: remove_offer(stream, 99)).code == "offer_not_in_stream"
    assert error_of(lambda: bring_back(stream, 1)).code == "offer_not_removed"

    remove_offer(stream, 3)
    assert error_of(lambda: remove_offer(stream, 3)).code == "offer_already_removed"
    assert error_of(lambda: set_pin(stream, 3, True)).code == "only_active_pinned"


def test_a_stream_without_offers_cannot_be_edited():
    bare = Stream(keitaro_id=556, name="Geo UZ")
    assert error_of(lambda: add_offer(bare, 1)).code == "stream_not_editable"


def test_push_errors_have_codes():
    only = published_stream(1)
    remove_offer(only, 1)
    assert error_of(lambda: push(only, FakePushClient())).code == "push_no_active"

    stream = published_stream(1, 2, 3)
    find_link(stream, 1).share = 30
    with pytest.raises(ShareError) as info:
        push(stream, FakePushClient())
    assert info.value.code == "push_sum"
    assert info.value.params == {"total": 96}


# ---- offers ----------------------------------------------------------------

def test_offer_not_found_error_has_a_code_and_an_id():
    error = OfferNotFound("Offer 5 does not exist", id=5)
    assert error.code == "offer_not_found"
    assert error.params == {"id": 5}
