"""Thin client for the Keitaro Admin API.

This is the only module that talks to Keitaro. Everything else in the
project calls these methods and never builds HTTP requests itself.

Facts confirmed against the emulator:
- Auth is the `Api-Key` header.
- PUT /streams/{id} with `offers` replaces the whole offer list; an offer
  that is left out is removed from the stream.
- Shares are stored as whole numbers (decimals are truncated), and the
  emulator does not check that they add up to 100.
- Streams are ordered by creation, so create the geo stream first.
"""
from typing import Any, Dict, Iterable, List, Optional, Tuple

import httpx

from app.config import get_settings


class KeitaroError(Exception):
    """Raised when Keitaro cannot be reached or answers with an error."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        body: Any = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.body = body


def geo_stream_payload(campaign_id: int, country: str) -> Dict[str, Any]:
    """Stream 1: everyone from `country` is redirected to Google.

    `country` may hold several codes separated by commas ("AU,MX").
    """
    codes = [c.strip().upper() for c in country.split(",") if c.strip()]
    return {
        "campaign_id": campaign_id,
        "name": "Geo " + ",".join(codes),
        "type": "regular",
        "schema": "redirect",
        "action_type": "http",
        "action_payload": "https://google.com",
        "filters": [{"name": "country", "mode": "accept", "payload": codes}],
    }


def offers_stream_payload(campaign_id: int, offer_id: int) -> Dict[str, Any]:
    """Stream 2: the fallback stream that sends everyone else to the offer."""
    return {
        "campaign_id": campaign_id,
        "name": "Offers",
        "type": "default",
        "schema": "landings",
        "offers": [{"offer_id": offer_id, "share": 100, "state": "active"}],
    }


def offers_payload(pairs: Iterable[Tuple[int, int]]) -> List[Dict[str, Any]]:
    """Turn (offer_id, share) pairs of the ACTIVE offers into Keitaro's format.

    Offers that should be removed are simply not passed in: leaving an offer
    out of the list is how Keitaro removes it from the stream.
    """
    return [
        {"offer_id": offer_id, "share": share, "state": "active"}
        for offer_id, share in pairs
    ]


class KeitaroClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        timeout: float = 15.0,
        transport: Optional[httpx.BaseTransport] = None,
    ):
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Api-Key": api_key},
            timeout=timeout,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "KeitaroClient":
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.close()

    # ---- low level -------------------------------------------------------

    @staticmethod
    def _json_or_text(response: httpx.Response) -> Any:
        try:
            return response.json()
        except ValueError:
            return response.text

    @classmethod
    def _error_message(cls, response: httpx.Response) -> str:
        body = cls._json_or_text(response)
        if isinstance(body, dict):
            for key in ("error", "message", "detail"):
                if body.get(key):
                    return "Keitaro error: " + str(body[key])
        return "Keitaro returned HTTP " + str(response.status_code)

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise KeitaroError("Cannot reach Keitaro: " + str(exc)) from exc

        if response.status_code >= 400:
            raise KeitaroError(
                self._error_message(response),
                status_code=response.status_code,
                body=self._json_or_text(response),
            )
        if not response.content:
            return None
        return self._json_or_text(response)

    # ---- read-only catalog ----------------------------------------------

    def list_offers(self) -> List[Dict[str, Any]]:
        return self._request("GET", "/offers")

    def get_offer(self, offer_id: int) -> Dict[str, Any]:
        return self._request("GET", "/offers/" + str(offer_id))

    def list_domains(self) -> List[Dict[str, Any]]:
        return self._request("GET", "/domains")

    def list_groups(self) -> List[Dict[str, Any]]:
        return self._request("GET", "/groups", params={"type": "campaigns"})

    def list_traffic_sources(self) -> List[Dict[str, Any]]:
        return self._request("GET", "/traffic_sources")

    # ---- campaigns -------------------------------------------------------

    def create_campaign(
        self,
        name: str,
        domain_id: int,
        group_id: int,
        traffic_source_id: int,
    ) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/campaigns",
            json={
                "name": name,
                "domain_id": domain_id,
                "group_id": group_id,
                "traffic_source_id": traffic_source_id,
            },
        )

    def get_campaign(self, campaign_id: int) -> Dict[str, Any]:
        return self._request("GET", "/campaigns/" + str(campaign_id))

    def list_campaigns(self, offset: int = 0, limit: int = 100) -> List[Dict[str, Any]]:
        return self._request(
            "GET", "/campaigns", params={"offset": offset, "limit": limit}
        )

    def delete_campaign(self, campaign_id: int) -> None:
        self._request("DELETE", "/campaigns/" + str(campaign_id))

    # ---- streams ---------------------------------------------------------

    def list_streams(self, campaign_id: int) -> List[Dict[str, Any]]:
        return self._request("GET", "/campaigns/" + str(campaign_id) + "/streams")

    def get_stream(self, stream_id: int) -> Dict[str, Any]:
        return self._request("GET", "/streams/" + str(stream_id))

    def create_stream(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", "/streams", json=payload)

    def delete_stream(self, stream_id: int) -> None:
        self._request("DELETE", "/streams/" + str(stream_id))

    def set_stream_offers(
        self, stream_id: int, offers: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Replace the stream's whole offer list (this is what Push uses)."""
        return self._request("PUT", "/streams/" + str(stream_id), json={"offers": offers})


def get_keitaro_client() -> KeitaroClient:
    settings = get_settings()
    return KeitaroClient(settings.keitaro_base_url, settings.keitaro_api_key)
