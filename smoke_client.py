"""Read-only check of the Keitaro client against the real emulator.

Usage:  python smoke_client.py 291
It only reads; it never creates or changes anything.
"""
import sys

from app.keitaro import KeitaroError, get_keitaro_client


def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python smoke_client.py <campaign_id>")
        sys.exit(1)
    campaign_id = int(sys.argv[1])

    with get_keitaro_client() as client:
        try:
            campaign = client.get_campaign(campaign_id)
            print("Campaign:", campaign["id"], campaign["name"])
            for stream in client.list_streams(campaign_id):
                print("  Stream", stream["id"], stream["name"],
                      "(position", str(stream["position"]) + ")")
                for flt in stream.get("filters", []):
                    print("    filter:", flt["name"], flt["mode"], flt["payload"])
                for offer in stream.get("offers", []):
                    print("    offer", offer["offer_id"], "share", offer["share"],
                          offer["state"])
            print("Offers in catalog:", len(client.list_offers()))
        except KeitaroError as exc:
            print("Keitaro error:", exc.message, "(HTTP", exc.status_code, ")")
            sys.exit(1)


if __name__ == "__main__":
    main()
