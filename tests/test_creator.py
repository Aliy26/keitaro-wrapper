import pytest

from app.creator import (
    CreationError,
    ValidationError,
    campaign_admin_url,
    create_campaign_with_streams,
    normalize_countries,
    normalize_name,
)
from app.keitaro import KeitaroError

PREFIX = "test_ivanov_"


class FakeClient:
    """Stands in for KeitaroClient and records what was called."""

    def __init__(self, missing_offer=False, fail_on_stream=None,
                 offer_check_status=None, fail_delete=False):
        self.calls = []
        self.missing_offer = missing_offer
        self.fail_on_stream = fail_on_stream  # 1 = geo stream, 2 = offers stream
        self.offer_check_status = offer_check_status
        self.fail_delete = fail_delete
        self.streams_created = 0
        self.payloads = []

    def get_offer(self, offer_id):
        self.calls.append("get_offer")
        if self.offer_check_status:
            raise KeitaroError("down", status_code=self.offer_check_status)
        if self.missing_offer:
            raise KeitaroError("not found", status_code=404)
        return {"id": offer_id}

    def create_campaign(self, name, domain_id, group_id, traffic_source_id):
        self.calls.append("create_campaign")
        self.campaign_args = (name, domain_id, group_id, traffic_source_id)
        return {"id": 300}

    def create_stream(self, payload):
        self.calls.append("create_stream")
        self.streams_created += 1
        if self.fail_on_stream == self.streams_created:
            raise KeitaroError("boom", status_code=500)
        self.payloads.append(payload)
        return {"id": 600 + self.streams_created}

    def delete_campaign(self, campaign_id):
        self.calls.append("delete_campaign")
        self.deleted = campaign_id
        if self.fail_delete:
            raise KeitaroError("cannot delete", status_code=500)


def run(client, **overrides):
    args = dict(
        name="campaign1",
        countries="UZ",
        offer_id=18001,
        prefix=PREFIX,
        domain_id=1813,
        group_id=10332,
        source_id=836,
    )
    args.update(overrides)
    return create_campaign_with_streams(client, **args)


def test_happy_path_creates_campaign_then_geo_then_offers_stream():
    client = FakeClient()
    result = run(client)
    assert client.calls == ["get_offer", "create_campaign",
                            "create_stream", "create_stream"]
    assert client.campaign_args == ("test_ivanov_campaign1", 1813, 10332, 836)
    geo, offers = client.payloads
    assert geo["filters"][0]["payload"] == ["UZ"]
    assert offers["offers"][0]["offer_id"] == 18001
    assert result.campaign_id == 300
    assert result.geo_stream_id == 601
    assert result.offers_stream_id == 602
    assert result.name == "test_ivanov_campaign1"


def test_prefix_is_added_when_missing_and_not_doubled():
    assert normalize_name("abc", PREFIX) == "test_ivanov_abc"
    assert normalize_name("test_ivanov_abc", PREFIX) == "test_ivanov_abc"


def test_name_whitespace_is_cleaned():
    assert normalize_name("  my   campaign ", PREFIX) == "test_ivanov_my campaign"


@pytest.mark.parametrize("bad", ["", "   ", None])
def test_empty_name_is_rejected(bad):
    with pytest.raises(ValidationError):
        normalize_name(bad, PREFIX)


def test_too_long_name_is_rejected():
    with pytest.raises(ValidationError):
        normalize_name("x" * 200, PREFIX)


def test_country_is_uppercased_and_trimmed():
    assert normalize_countries(" uz ") == ["UZ"]


def test_several_countries_are_supported_and_deduplicated():
    assert normalize_countries("uz, au,UZ , mx") == ["UZ", "AU", "MX"]


@pytest.mark.parametrize("bad", ["", " ", ",", "U", "UZB", "12", "XX", "ZZ", "U Z"])
def test_invalid_countries_are_rejected(bad):
    with pytest.raises(ValidationError):
        normalize_countries(bad)


@pytest.mark.parametrize("bad", [0, -5, None, "18001", True])
def test_invalid_offer_id_is_rejected_before_any_call(bad):
    client = FakeClient()
    with pytest.raises(ValidationError):
        run(client, offer_id=bad)
    assert client.calls == []


def test_missing_offer_is_a_validation_error_and_creates_nothing():
    client = FakeClient(missing_offer=True)
    with pytest.raises(ValidationError):
        run(client)
    assert "create_campaign" not in client.calls


def test_keitaro_down_while_checking_offer_creates_nothing():
    client = FakeClient(offer_check_status=500)
    with pytest.raises(CreationError):
        run(client)
    assert "create_campaign" not in client.calls


def test_failure_on_geo_stream_deletes_the_campaign():
    client = FakeClient(fail_on_stream=1)
    with pytest.raises(CreationError) as info:
        run(client)
    assert client.deleted == 300
    assert info.value.campaign_id == 300
    assert "deleted" in info.value.message


def test_failure_on_offers_stream_deletes_the_campaign():
    client = FakeClient(fail_on_stream=2)
    with pytest.raises(CreationError):
        run(client)
    assert client.deleted == 300


def test_failed_cleanup_tells_the_user_which_campaign_is_left():
    client = FakeClient(fail_on_stream=2, fail_delete=True)
    with pytest.raises(CreationError) as info:
        run(client)
    assert "300" in info.value.message
    assert "could not be deleted" in info.value.message


def test_admin_url_is_built_from_the_api_url():
    url = campaign_admin_url(
        "https://keitaro-for-tests.etolegko.com/admin_api/v1", 291
    )
    assert url == "https://keitaro-for-tests.etolegko.com/admin/#!/campaign.editor/291"
