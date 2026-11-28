"""Campaign creator: validates the input and builds the campaign in Keitaro.

Result in Keitaro: one campaign with two streams, in this order:
  1. everyone from the chosen country (or countries) -> https://google.com
  2. everyone else (the default stream)            -> the chosen offer at 100%

If any step after the campaign was created fails, the campaign is deleted
again so no half-built campaign is left behind.
"""
from dataclasses import dataclass
from typing import List

from app.keitaro import (
    KeitaroError,
    geo_stream_payload,
    offers_stream_payload,
)

MAX_NAME_LENGTH = 100

# ISO 3166-1 alpha-2 country codes.
ISO_COUNTRY_CODES = frozenset(
    """
    AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ
    BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR
    CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR
    GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU
    ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ
    LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ
    MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF
    PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI
    SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR
    TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW
    """.split()
)


class ValidationError(ValueError):
    """The user's input is wrong. Nothing was created."""

    def __init__(self, message: str, code: str = None, **params):
        super().__init__(message)
        self.code = code
        self.params = params


class CreationError(Exception):
    """Keitaro failed while creating the campaign."""

    def __init__(
        self, message: str, campaign_id: int = None, code: str = None, **params
    ):
        super().__init__(message)
        self.message = message
        self.campaign_id = campaign_id
        self.code = code
        self.params = params


@dataclass
class CreatedCampaign:
    campaign_id: int
    name: str
    countries: List[str]
    offer_id: int
    geo_stream_id: int
    offers_stream_id: int


def normalize_name(raw: str, prefix: str) -> str:
    name = " ".join((raw or "").split())
    if not name:
        raise ValidationError("Campaign name is required", code="name_required")
    if not name.startswith(prefix):
        name = prefix + name
    if len(name) > MAX_NAME_LENGTH:
        raise ValidationError(
            "Campaign name is too long (max " + str(MAX_NAME_LENGTH) + " characters)",
            code="name_too_long",
            max=MAX_NAME_LENGTH,
        )
    return name


def normalize_countries(raw: str) -> List[str]:
    codes: List[str] = []
    for part in (raw or "").split(","):
        code = part.strip().upper()
        if not code:
            continue
        if code not in ISO_COUNTRY_CODES:
            raise ValidationError(
                "Unknown country code: " + code,
                code="unknown_country",
                country=code,
            )
        if code not in codes:
            codes.append(code)
    if not codes:
        raise ValidationError("Country code is required", code="country_required")
    return codes


def campaign_admin_url(api_base_url: str, campaign_id: int) -> str:
    """Link to the campaign in the Keitaro admin."""
    root = api_base_url.split("/admin_api")[0].rstrip("/")
    return root + "/admin/#!/campaign.editor/" + str(campaign_id)


def create_campaign_with_streams(
    client,
    *,
    name: str,
    countries: str,
    offer_id: int,
    prefix: str,
    domain_id: int,
    group_id: int,
    source_id: int,
) -> CreatedCampaign:
    # 1. Validate everything we can before touching Keitaro.
    full_name = normalize_name(name, prefix)
    codes = normalize_countries(countries)
    if not isinstance(offer_id, int) or isinstance(offer_id, bool) or offer_id <= 0:
        raise ValidationError(
            "Offer id must be a positive number", code="offer_id_invalid"
        )

    # 2. The offer has to exist.
    try:
        client.get_offer(offer_id)
    except KeitaroError as exc:
        if exc.status_code == 404:
            raise ValidationError(
                "Offer " + str(offer_id) + " does not exist",
                code="offer_not_found",
                id=offer_id,
            )
        raise CreationError(
            "Could not check the offer. " + exc.message,
            code="offer_check_failed",
            reason=exc.message,
        )

    # 3. Create the campaign, then its two streams (geo stream first).
    try:
        campaign = client.create_campaign(full_name, domain_id, group_id, source_id)
    except KeitaroError as exc:
        raise CreationError(
            "Could not create the campaign. " + exc.message,
            code="campaign_create_failed",
            reason=exc.message,
        )

    campaign_id = campaign["id"]
    try:
        geo = client.create_stream(geo_stream_payload(campaign_id, ",".join(codes)))
        offers = client.create_stream(offers_stream_payload(campaign_id, offer_id))
    except KeitaroError as exc:
        # 4. Roll back so no half-built campaign stays behind.
        try:
            client.delete_campaign(campaign_id)
            cleanup = "The unfinished campaign was deleted."
            code = "streams_failed_deleted"
        except KeitaroError:
            cleanup = (
                "The unfinished campaign " + str(campaign_id)
                + " could not be deleted; please remove it in Keitaro."
            )
            code = "streams_failed_left"
        raise CreationError(
            "Could not create the streams. " + exc.message + " " + cleanup,
            campaign_id=campaign_id,
            code=code,
            reason=exc.message,
            campaign=campaign_id,
        )

    return CreatedCampaign(
        campaign_id=campaign_id,
        name=full_name,
        countries=codes,
        offer_id=offer_id,
        geo_stream_id=geo["id"],
        offers_stream_id=offers["id"],
    )
