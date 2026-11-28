"""The API reports errors as {detail, code, params} so the page can translate."""
# the `env` fixture and helpers live in test_api.py
from tests.test_api import create, created_view, env, offers_stream  # noqa: F401


def test_an_input_error_has_a_code_and_still_has_english_detail(env):
    client, _ = env
    response = create(client, countries="XX")
    body = response.json()
    assert response.status_code == 422
    assert body["code"] == "unknown_country"
    assert body["params"] == {"country": "XX"}
    assert "Unknown country" in body["detail"]


def test_an_unknown_offer_when_adding_has_a_code(env):
    client, _ = env
    stream = offers_stream(created_view(client))
    response = client.post(
        "/api/streams/" + str(stream["id"]) + "/offers", json={"offer_id": 99999}
    )
    assert response.status_code == 422
    assert response.json()["code"] == "offer_not_found"
    assert response.json()["params"] == {"id": 99999}


def test_adding_a_duplicate_has_a_code_and_the_offer_id(env):
    client, _ = env
    stream = offers_stream(created_view(client))
    response = client.post(
        "/api/streams/" + str(stream["id"]) + "/offers", json={"offer_id": 18001}
    )
    assert response.status_code == 409
    assert response.json()["code"] == "offer_already_in_stream"
    assert response.json()["params"] == {"id": 18001}


def test_not_found_responses_have_codes(env):
    client, _ = env
    campaign = client.get("/api/campaigns/999")
    assert campaign.status_code == 404
    assert campaign.json()["code"] == "campaign_not_found"
    stream = client.post("/api/streams/999/cancel")
    assert stream.status_code == 404
    assert stream.json()["code"] == "stream_not_found"


def test_a_keitaro_failure_passes_its_message_through_without_a_code(env):
    client, fake = env
    stream = offers_stream(created_view(client))
    base = "/api/streams/" + str(stream["id"])
    client.post(base + "/offers", json={"offer_id": 18002})
    fake.fail_push = True
    response = client.post(base + "/push")
    assert response.status_code == 502
    assert "Keitaro is down" in response.json()["detail"]
    assert "code" not in response.json()
