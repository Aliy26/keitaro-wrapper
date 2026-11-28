from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.responses import FileResponse, JSONResponse

from app.config import get_settings
from app.creator import (
    CreationError,
    ValidationError as InputError,
    create_campaign_with_streams,
)
from app.db import get_db
from app.editor import (
    EditorError,
    add_offer,
    bring_back,
    cancel,
    push,
    remove_offer,
    set_pin,
)
from app.keitaro import KeitaroError, get_keitaro_client
from app.models import Campaign, Stream
from app.offers import OfferNotFound, resolve_offer_name, search_offers
from app.schemas import AddOfferIn, CreateCampaignIn, ImportCampaignIn, PinIn
from app.shares import ShareError
from app.sync import fetch_campaign
from app.views import campaign_view, stream_view

STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="Keitaro wrapper")


# ---- errors -> clean JSON responses -----------------------------------------

class NotFound(Exception):
    """A campaign or stream id that does not exist."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code
        self.params = {}


def _error(status_code: int, message: str, exc=None) -> JSONResponse:
    """`detail` is always English text; `code` and `params` (when present) let
    the page show the same message in the user's language."""
    content = {"detail": message}
    code = getattr(exc, "code", None)
    if code:
        content["code"] = code
        content["params"] = getattr(exc, "params", None) or {}
    return JSONResponse(status_code=status_code, content=content)


@app.exception_handler(InputError)
async def input_error_handler(request, exc):
    return _error(422, str(exc), exc)


@app.exception_handler(OfferNotFound)
async def offer_not_found_handler(request, exc):
    return _error(422, str(exc), exc)


@app.exception_handler(EditorError)
async def editor_error_handler(request, exc):
    return _error(409, str(exc), exc)


@app.exception_handler(ShareError)
async def share_error_handler(request, exc):
    return _error(409, str(exc), exc)


@app.exception_handler(CreationError)
async def creation_error_handler(request, exc):
    return _error(502, exc.message, exc)


@app.exception_handler(NotFound)
async def not_found_handler(request, exc):
    return _error(404, str(exc), exc)


@app.exception_handler(KeitaroError)
async def keitaro_error_handler(request, exc):
    return _error(502, exc.message)


# ---- dependencies ------------------------------------------------------------

def get_client():
    client = get_keitaro_client()
    try:
        yield client
    finally:
        client.close()


def _campaign_or_404(db, campaign_id: int) -> Campaign:
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise NotFound("Campaign not found", code="campaign_not_found")
    return campaign


def _stream_or_404(db, stream_id: int) -> Stream:
    stream = db.get(Stream, stream_id)
    if stream is None:
        raise NotFound("Stream not found", code="stream_not_found")
    return stream


# ---- page and lookups ----------------------------------------------------------

@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/config")
def config(settings=Depends(get_settings)):
    return {"campaign_prefix": settings.campaign_prefix}


@app.get("/api/offers")
def offers(q: str = "", client=Depends(get_client)):
    return search_offers(client, q)


@app.get("/api/keitaro/campaigns")
def keitaro_campaigns(client=Depends(get_client)):
    return [{"id": c["id"], "name": c["name"]} for c in client.list_campaigns()]


# ---- campaigns -------------------------------------------------------------------

@app.post("/api/campaigns", status_code=201)
def create_campaign(
    body: CreateCampaignIn,
    db=Depends(get_db),
    client=Depends(get_client),
    settings=Depends(get_settings),
):
    created = create_campaign_with_streams(
        client,
        name=body.name,
        countries=body.countries,
        offer_id=body.offer_id,
        prefix=settings.campaign_prefix,
        domain_id=settings.keitaro_domain_id,
        group_id=settings.keitaro_group_id,
        source_id=settings.keitaro_source_id,
    )
    try:
        campaign = fetch_campaign(db, client, created.campaign_id)
    except KeitaroError as exc:
        raise CreationError(
            "Campaign " + str(created.campaign_id) + " was created in Keitaro, "
            "but loading it failed: " + exc.message,
            campaign_id=created.campaign_id,
            code="campaign_loaded_failed",
            id=created.campaign_id,
            reason=exc.message,
        )
    return campaign_view(campaign, settings.keitaro_base_url)


@app.post("/api/campaigns/import")
def import_campaign(
    body: ImportCampaignIn,
    db=Depends(get_db),
    client=Depends(get_client),
    settings=Depends(get_settings),
):
    campaign = fetch_campaign(db, client, body.keitaro_id)
    return campaign_view(campaign, settings.keitaro_base_url)


@app.get("/api/campaigns/{campaign_id}")
def get_campaign(
    campaign_id: int, db=Depends(get_db), settings=Depends(get_settings)
):
    campaign = _campaign_or_404(db, campaign_id)
    return campaign_view(campaign, settings.keitaro_base_url)


@app.post("/api/campaigns/{campaign_id}/fetch")
def fetch(
    campaign_id: int,
    db=Depends(get_db),
    client=Depends(get_client),
    settings=Depends(get_settings),
):
    local = _campaign_or_404(db, campaign_id)
    campaign = fetch_campaign(db, client, local.keitaro_id)
    return campaign_view(campaign, settings.keitaro_base_url)


# ---- editing one stream ------------------------------------------------------------

@app.post("/api/streams/{stream_id}/offers")
def add_stream_offer(
    stream_id: int,
    body: AddOfferIn,
    db=Depends(get_db),
    client=Depends(get_client),
):
    stream = _stream_or_404(db, stream_id)
    name = resolve_offer_name(client, body.offer_id)
    add_offer(stream, body.offer_id, name)
    db.commit()
    return stream_view(stream)


@app.delete("/api/streams/{stream_id}/offers/{offer_id}")
def remove_stream_offer(stream_id: int, offer_id: int, db=Depends(get_db)):
    stream = _stream_or_404(db, stream_id)
    remove_offer(stream, offer_id)
    db.commit()
    return stream_view(stream)


@app.post("/api/streams/{stream_id}/offers/{offer_id}/bring-back")
def bring_back_stream_offer(stream_id: int, offer_id: int, db=Depends(get_db)):
    stream = _stream_or_404(db, stream_id)
    bring_back(stream, offer_id)
    db.commit()
    return stream_view(stream)


@app.put("/api/streams/{stream_id}/offers/{offer_id}/pin")
def pin_stream_offer(
    stream_id: int, offer_id: int, body: PinIn, db=Depends(get_db)
):
    stream = _stream_or_404(db, stream_id)
    set_pin(stream, offer_id, body.pinned)
    db.commit()
    return stream_view(stream)


@app.post("/api/streams/{stream_id}/cancel")
def cancel_stream(stream_id: int, db=Depends(get_db)):
    stream = _stream_or_404(db, stream_id)
    cancel(stream)
    db.commit()
    return stream_view(stream)


@app.post("/api/streams/{stream_id}/push")
def push_stream(
    stream_id: int, db=Depends(get_db), client=Depends(get_client)
):
    stream = _stream_or_404(db, stream_id)
    push(stream, client)
    db.commit()
    return stream_view(stream)
