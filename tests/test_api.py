"""End-to-end tests of the web API against an in-memory fake of Keitaro."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.db import Base, get_db
from app.keitaro import KeitaroError
from app.main import app, get_client
from app.offers import clear_cache

SETTINGS = SimpleNamespace(
    campaign_prefix="test_ivanov_",
    keitaro_domain_id=1813,
    keitaro_group_id=10332,
    keitaro_source_id=836,
    keitaro_base_url="https://kt.test/admin_api/v1",
)


class FakeKeitaro:
    """Just enough of Keitaro to run the wrapper end to end."""

    def __init__(self):
        self.offers = {
            i: {"id": i, "name": str(i) + " Offer " + str(i), "country": ["UZ"]}
            for i in (18001, 18002, 18003, 18004, 18005)
        }
        self.campaigns = {}
        self.streams = {}
        self.pushes = []
        self.fail_push = False
        self._next_id = 100

    def _new_id(self):
        self._next_id += 1
        return self._next_id

    def list_offers(self):
        return list(self.offers.values())

    def get_offer(self, offer_id):
        if offer_id not in self.offers:
            raise KeitaroError("not found", status_code=404)
        return self.offers[offer_id]

    def create_campaign(self, name, domain_id, group_id, traffic_source_id):
        campaign_id = self._new_id()
        self.campaigns[campaign_id] = {"id": campaign_id, "name": name}
        return dict(self.campaigns[campaign_id])

    def get_campaign(self, campaign_id):
        if campaign_id not in self.campaigns:
            raise KeitaroError("not found", status_code=404)
        return dict(self.campaigns[campaign_id])

    def list_campaigns(self, offset=0, limit=100):
        return [dict(c) for c in self.campaigns.values()]

    def delete_campaign(self, campaign_id):
        self.campaigns.pop(campaign_id, None)

    def create_stream(self, payload):
        stream_id = self._new_id()
        siblings = [
            s for s in self.streams.values()
            if s["campaign_id"] == payload["campaign_id"]
        ]
        self.streams[stream_id] = {
            "id": stream_id,
            "campaign_id": payload["campaign_id"],
            "name": payload["name"],
            "position": len(siblings) + 1,
            "filters": payload.get("filters", []),
            "offers": [dict(o) for o in payload.get("offers", [])],
        }
        return self.streams[stream_id]

    def list_streams(self, campaign_id):
        found = [s for s in self.streams.values() if s["campaign_id"] == campaign_id]
        return sorted(found, key=lambda s: s["position"])

    def set_stream_offers(self, stream_id, offers):
        if self.fail_push:
            raise KeitaroError("Keitaro is down", status_code=500)
        self.pushes.append((stream_id, offers))
        self.streams[stream_id]["offers"] = [dict(o) for o in offers]
        return self.streams[stream_id]


@pytest.fixture
def env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )
    fake = FakeKeitaro()

    def override_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_client] = lambda: fake
    app.dependency_overrides[get_settings] = lambda: SETTINGS
    clear_cache()
    yield TestClient(app), fake
    app.dependency_overrides.clear()
    clear_cache()


def create(client, name="first", countries="uz", offer_id=18001):
    return client.post(
        "/api/campaigns",
        json={"name": name, "countries": countries, "offer_id": offer_id},
    )


def offers_stream(view):
    return view["streams"][1]


def shares(stream):
    return {o["offer_id"]: o["share"] for o in stream["offers"]}


def created_view(client):
    response = create(client)
    assert response.status_code == 201
    return response.json()


# ---- page and lookups ------------------------------------------------------

def test_the_page_is_served(env):
    client, _ = env
    response = client.get("/")
    assert response.status_code == 200
    assert "Keitaro wrapper" in response.text


def test_config_exposes_the_name_prefix(env):
    client, _ = env
    assert client.get("/api/config").json() == {"campaign_prefix": "test_ivanov_"}


def test_offer_search_by_id_and_by_name(env):
    client, _ = env
    assert len(client.get("/api/offers?q=1800").json()) == 5
    found = client.get("/api/offers?q=offer 18003").json()
    assert [o["id"] for o in found] == [18003]
    assert found[0]["country"] == ["UZ"]
    assert len(client.get("/api/offers").json()) == 5


def test_keitaro_campaigns_can_be_listed(env):
    client, fake = env
    campaign_id = fake.create_campaign("test_ivanov_old", 1, 2, 3)["id"]
    assert client.get("/api/keitaro/campaigns").json() == [
        {"id": campaign_id, "name": "test_ivanov_old"}
    ]


# ---- creating ----------------------------------------------------------------

def test_create_builds_the_campaign_and_both_streams(env):
    client, fake = env
    response = create(client, name="first", countries="uz", offer_id=18001)
    assert response.status_code == 201
    view = response.json()
    assert view["name"] == "test_ivanov_first"
    assert view["admin_url"] == "https://kt.test/admin/#!/campaign.editor/" + str(
        view["keitaro_id"]
    )
    geo, offers = view["streams"]
    assert not geo["has_offers"]
    assert shares(offers) == {18001: 100}
    assert not offers["dirty"]

    geo_in_keitaro = fake.list_streams(view["keitaro_id"])[0]
    assert geo_in_keitaro["filters"][0]["payload"] == ["UZ"]


def test_create_rejects_an_unknown_country_and_creates_nothing(env):
    client, fake = env
    response = create(client, countries="XX")
    assert response.status_code == 422
    assert "Unknown country" in response.json()["detail"]
    assert fake.campaigns == {}


def test_create_rejects_an_unknown_offer_and_creates_nothing(env):
    client, fake = env
    response = create(client, offer_id=99999)
    assert response.status_code == 422
    assert fake.campaigns == {}


def test_create_with_missing_fields_is_a_422(env):
    client, _ = env
    assert client.post("/api/campaigns", json={"name": "x"}).status_code == 422


# ---- editing ------------------------------------------------------------------

def test_add_then_push_updates_keitaro(env):
    client, fake = env
    view = created_view(client)
    stream = offers_stream(view)

    added = client.post(
        "/api/streams/" + str(stream["id"]) + "/offers", json={"offer_id": 18002}
    )
    assert added.status_code == 200
    body = added.json()
    assert body["dirty"]
    assert shares(body) == {18001: 50, 18002: 50}
    assert body["offers"][1]["name"] == "18002 Offer 18002"

    pushed = client.post("/api/streams/" + str(stream["id"]) + "/push")
    assert pushed.status_code == 200
    assert not pushed.json()["dirty"]
    assert fake.pushes[-1] == (
        stream["keitaro_id"],
        [
            {"offer_id": 18001, "share": 50, "state": "active"},
            {"offer_id": 18002, "share": 50, "state": "active"},
        ],
    )


def test_remove_then_push_removes_the_offer_in_keitaro_but_keeps_the_archive(env):
    client, fake = env
    stream = offers_stream(created_view(client))
    base = "/api/streams/" + str(stream["id"])
    client.post(base + "/offers", json={"offer_id": 18002})
    client.post(base + "/push")

    removed = client.delete(base + "/offers/18002").json()
    assert removed["dirty"]
    second = [o for o in removed["offers"] if o["offer_id"] == 18002][0]
    assert second["status"] == "removed"
    assert second["share"] == 0

    pushed = client.post(base + "/push").json()
    assert not pushed["dirty"]
    assert [o["offer_id"] for o in fake.streams[stream["keitaro_id"]]["offers"]] == [
        18001
    ]
    assert len(pushed["offers"]) == 2  # still listed, greyed out


def test_bring_back_restores_a_removed_offer(env):
    client, _ = env
    stream = offers_stream(created_view(client))
    base = "/api/streams/" + str(stream["id"])
    client.post(base + "/offers", json={"offer_id": 18002})
    client.post(base + "/push")
    client.delete(base + "/offers/18002")

    back = client.post(base + "/offers/18002/bring-back").json()
    assert shares(back) == {18001: 50, 18002: 50}
    assert not back["dirty"]


def test_cancel_discards_the_draft(env):
    client, _ = env
    stream = offers_stream(created_view(client))
    base = "/api/streams/" + str(stream["id"])
    client.post(base + "/offers", json={"offer_id": 18002})

    cancelled = client.post(base + "/cancel").json()
    assert shares(cancelled) == {18001: 100}
    assert not cancelled["dirty"]


def test_a_pinned_share_survives_adding_another_offer(env):
    client, _ = env
    stream = offers_stream(created_view(client))
    base = "/api/streams/" + str(stream["id"])
    client.post(base + "/offers", json={"offer_id": 18002})
    client.post(base + "/push")

    pinned = client.put(base + "/offers/18001/pin", json={"pinned": True}).json()
    assert pinned["offers"][0]["pinned"] is True
    assert not pinned["dirty"]

    after = client.post(base + "/offers", json={"offer_id": 18003}).json()
    assert shares(after) == {18001: 50, 18002: 25, 18003: 25}


def test_adding_an_unknown_offer_is_a_422(env):
    client, _ = env
    stream = offers_stream(created_view(client))
    response = client.post(
        "/api/streams/" + str(stream["id"]) + "/offers", json={"offer_id": 99999}
    )
    assert response.status_code == 422


def test_adding_an_offer_twice_is_a_409(env):
    client, _ = env
    stream = offers_stream(created_view(client))
    response = client.post(
        "/api/streams/" + str(stream["id"]) + "/offers", json={"offer_id": 18001}
    )
    assert response.status_code == 409


def test_adding_an_offer_to_the_geo_stream_is_a_409(env):
    client, _ = env
    geo = created_view(client)["streams"][0]
    response = client.post(
        "/api/streams/" + str(geo["id"]) + "/offers", json={"offer_id": 18002}
    )
    assert response.status_code == 409


def test_a_failed_push_is_a_502_and_keeps_the_draft(env):
    client, fake = env
    view = created_view(client)
    stream = offers_stream(view)
    base = "/api/streams/" + str(stream["id"])
    client.post(base + "/offers", json={"offer_id": 18002})

    fake.fail_push = True
    response = client.post(base + "/push")
    assert response.status_code == 502
    assert "Keitaro is down" in response.json()["detail"]

    again = client.get("/api/campaigns/" + str(view["id"])).json()
    assert offers_stream(again)["dirty"]


# ---- fetch / import -----------------------------------------------------------

def test_fetch_brings_in_changes_made_in_keitaro(env):
    client, fake = env
    view = created_view(client)
    fake.streams[offers_stream(view)["keitaro_id"]]["offers"] = [
        {"offer_id": 18001, "share": 60, "state": "active"},
        {"offer_id": 18002, "share": 40, "state": "active"},
    ]

    fetched = client.post("/api/campaigns/" + str(view["id"]) + "/fetch").json()
    stream = offers_stream(fetched)
    assert shares(stream) == {18001: 60, 18002: 40}
    assert stream["offers"][1]["name"] == "18002 Offer 18002"
    assert not stream["dirty"]


def test_fetch_keeps_an_unpublished_draft(env):
    client, _ = env
    view = created_view(client)
    stream = offers_stream(view)
    client.post(
        "/api/streams/" + str(stream["id"]) + "/offers", json={"offer_id": 18002}
    )

    fetched = client.post("/api/campaigns/" + str(view["id"]) + "/fetch").json()
    assert shares(offers_stream(fetched)) == {18001: 50, 18002: 50}
    assert offers_stream(fetched)["dirty"]


def test_import_loads_an_existing_campaign_once(env):
    client, fake = env
    campaign_id = fake.create_campaign("test_ivanov_old", 1, 2, 3)["id"]
    fake.create_stream({"campaign_id": campaign_id, "name": "Geo", "filters": []})
    fake.create_stream({
        "campaign_id": campaign_id,
        "name": "Offers",
        "offers": [{"offer_id": 18003, "share": 100, "state": "active"}],
    })

    first = client.post("/api/campaigns/import", json={"keitaro_id": campaign_id})
    assert first.status_code == 200
    assert first.json()["name"] == "test_ivanov_old"
    assert shares(offers_stream(first.json())) == {18003: 100}

    second = client.post("/api/campaigns/import", json={"keitaro_id": campaign_id})
    assert second.json()["id"] == first.json()["id"]
    assert len(second.json()["streams"]) == 2


def test_importing_an_unknown_campaign_is_a_502(env):
    client, _ = env
    response = client.post("/api/campaigns/import", json={"keitaro_id": 12345})
    assert response.status_code == 502


# ---- not found ------------------------------------------------------------------

def test_unknown_campaign_and_stream_are_404(env):
    client, _ = env
    assert client.get("/api/campaigns/999").status_code == 404
    assert client.post("/api/campaigns/999/fetch").status_code == 404
    assert client.post("/api/streams/999/cancel").status_code == 404
