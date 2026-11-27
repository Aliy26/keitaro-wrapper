from pydantic import BaseModel


class CreateCampaignIn(BaseModel):
    name: str
    countries: str
    offer_id: int


class ImportCampaignIn(BaseModel):
    keitaro_id: int


class AddOfferIn(BaseModel):
    offer_id: int


class PinIn(BaseModel):
    pinned: bool
