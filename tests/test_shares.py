import pytest

from app.shares import OfferInput, ShareError, calculate_shares


def offers(*ids):
    return [OfferInput(i) for i in ids]


def test_single_offer_gets_100():
    assert calculate_shares(offers(1)) == {1: 100}


def test_two_offers_split_evenly():
    assert calculate_shares(offers(1, 2)) == {1: 50, 2: 50}


def test_three_offers_leftover_goes_to_first():
    assert calculate_shares(offers(1, 2, 3)) == {1: 34, 2: 33, 3: 33}


def test_four_offers():
    assert calculate_shares(offers(1, 2, 3, 4)) == {1: 25, 2: 25, 3: 25, 4: 25}


@pytest.mark.parametrize("n", range(1, 51))
def test_total_is_always_100(n):
    result = calculate_shares(offers(*range(n)))
    assert sum(result.values()) == 100


def test_removed_offer_gets_zero_and_others_resplit():
    data = [OfferInput(1), OfferInput(2, active=False), OfferInput(3)]
    assert calculate_shares(data) == {1: 50, 2: 0, 3: 50}


def test_no_active_offers_all_zero():
    data = [OfferInput(1, active=False), OfferInput(2, active=False)]
    assert calculate_shares(data) == {1: 0, 2: 0}


def test_empty_list():
    assert calculate_shares([]) == {}


def test_pinned_share_is_kept_and_rest_resplit():
    data = [OfferInput(1, pinned_share=25), OfferInput(2), OfferInput(3)]
    assert calculate_shares(data) == {1: 25, 2: 38, 3: 37}


def test_pin_survives_adding_an_offer():
    data = [
        OfferInput(1, pinned_share=25),
        OfferInput(2),
        OfferInput(3),
        OfferInput(4),
    ]
    assert calculate_shares(data) == {1: 25, 2: 25, 3: 25, 4: 25}


def test_removed_pinned_offer_does_not_reserve_share():
    data = [OfferInput(1, active=False, pinned_share=40), OfferInput(2)]
    assert calculate_shares(data) == {1: 0, 2: 100}


def test_all_pinned_summing_to_100_is_ok():
    data = [OfferInput(1, pinned_share=60), OfferInput(2, pinned_share=40)]
    assert calculate_shares(data) == {1: 60, 2: 40}


def test_all_pinned_not_summing_to_100_raises():
    data = [OfferInput(1, pinned_share=60), OfferInput(2, pinned_share=30)]
    with pytest.raises(ShareError):
        calculate_shares(data)


def test_pinned_over_100_raises():
    data = [OfferInput(1, pinned_share=70), OfferInput(2, pinned_share=50)]
    with pytest.raises(ShareError):
        calculate_shares(data)


def test_pin_out_of_range_raises():
    with pytest.raises(ShareError):
        calculate_shares([OfferInput(1, pinned_share=150)])


def test_duplicate_ids_raise():
    with pytest.raises(ShareError):
        calculate_shares(offers(1, 1))


def test_pins_fill_everything_leaves_others_at_zero():
    data = [OfferInput(1, pinned_share=100), OfferInput(2)]
    assert calculate_shares(data) == {1: 100, 2: 0}
