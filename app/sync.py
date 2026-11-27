"""Load a campaign from Keitaro and merge it into the local database."""
from sqlalchemy import select

from app.editor import merge_campaign
from app.models import Campaign
from app.offers import offer_names


def fetch_campaign(db, client, keitaro_campaign_id: int) -> Campaign:
    remote_campaign = client.get_campaign(keitaro_campaign_id)
    remote_streams = client.list_streams(keitaro_campaign_id)
    names = offer_names(client)

    existing = db.scalars(
        select(Campaign).where(Campaign.keitaro_id == keitaro_campaign_id)
    ).first()
    campaign = merge_campaign(existing, remote_campaign, remote_streams, names)
    db.add(campaign)
    db.commit()
    return campaign
