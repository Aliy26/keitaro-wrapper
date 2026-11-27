import json

import httpx
import pytest

from app.keitaro import (
    KeitaroClient,
    KeitaroError,
    geo_stream_payload,
    offers_payload,
    offers_stream_payload,
)

BASE = "https://kt.test/admin_api/v1"


def make_client(handler):
    return KeitaroClient(BASE, "SECRET", transport=httpx.MockTransport(handler))


def test_sends_api_key_and_uses_base_path():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("Api-Key")
        return httpx.Response(200, json=[])

    make_client(handler).list_offers()
    assert seen["url"] == BASE + "/offers"
    assert seen["key"] == "SECRET"


def test_groups_are_requested_by_campaign_type():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        return httpx.Response(200, json=[])

    make_client(handler).list_groups()
    assert seen["url"] == BASE + "/groups?type=campaigns"


def test_create_campaign_sends_expected_body():
    seen = {}

    def handler(request):
        seen["method"] = request.method
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": 291})

    result = make_client(handler).create_campaign("test_x_a", 1813, 10332, 836)
    assert result == {"id": 291}
    assert seen["method"] == "POST"
    assert seen["body"] == {
        "name": "test_x_a",
        "domain_id": 1813,
        "group_id": 10332,
        "traffic_source_id": 836,
    }


def test_list_streams_path():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        return httpx.Response(200, json=[])

    make_client(handler).list_streams(291)
    assert seen["url"] == BASE + "/campaigns/291/streams"


def test_set_stream_offers_uses_put_with_offers_only():
    seen = {}

    def handler(request):
        seen["method"] = request.method
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": 557})

    offers = [{"offer_id": 18001, "share": 100, "state": "active"}]
    make_client(handler).set_stream_offers(557, offers)
    assert seen["method"] == "PUT"
    assert seen["url"] == BASE + "/streams/557"
    assert seen["body"] == {"offers": offers}


def test_error_response_becomes_keitaro_error_with_message():
    def handler(request):
        return httpx.Response(422, json={"error": "offer not found"})

    with pytest.raises(KeitaroError) as info:
        make_client(handler).get_offer(999)
    assert info.value.status_code == 422
    assert "offer not found" in info.value.message


def test_error_without_json_body_still_reports_status():
    def handler(request):
        return httpx.Response(500, text="boom")

    with pytest.raises(KeitaroError) as info:
        make_client(handler).list_offers()
    assert info.value.status_code == 500
    assert "500" in info.value.message


def test_network_failure_is_wrapped():
    def handler(request):
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(KeitaroError) as info:
        make_client(handler).list_offers()
    assert info.value.status_code is None


def test_empty_response_returns_none():
    def handler(request):
        return httpx.Response(204)

    assert make_client(handler).delete_stream(1) is None


def test_geo_stream_payload_normalizes_country():
    payload = geo_stream_payload(291, " uz ")
    assert payload["name"] == "Geo UZ"
    assert payload["filters"] == [
        {"name": "country", "mode": "accept", "payload": ["UZ"]}
    ]
    assert payload["action_payload"] == "https://google.com"
    assert payload["type"] == "regular"


def test_offers_stream_payload_is_default_stream_with_one_offer():
    payload = offers_stream_payload(291, 18001)
    assert payload["type"] == "default"
    assert payload["schema"] == "landings"
    assert payload["offers"] == [
        {"offer_id": 18001, "share": 100, "state": "active"}
    ]


def test_offers_payload_builds_one_active_entry_per_pair():
    result = offers_payload([(1, 50), (3, 50)])
    assert result == [
        {"offer_id": 1, "share": 50, "state": "active"},
        {"offer_id": 3, "share": 50, "state": "active"},
    ]


def test_geo_stream_payload_supports_several_countries():
    payload = geo_stream_payload(291, "au, mx")
    assert payload["name"] == "Geo AU,MX"
    assert payload["filters"][0]["payload"] == ["AU", "MX"]
