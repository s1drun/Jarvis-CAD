"""The owner's phone as `tailscale serve` hands it to Jarvis. Made-up values only: never a real tailnet or login."""

from jarvis.web.server import TailnetName

TAILNET = "pc.tail1234.ts.net"
OWNER = "owner@example.com"


def tailnet_lookup(owner: str | None = OWNER):
    """A `lookup` for AllowedHosts: this PC's tailnet name, owned by `owner` (None: the owner isn't known)."""
    return lambda: TailnetName(TAILNET, owner)


def from_phone(**extra) -> dict:
    """The headers of a request from the owner's phone through the proxy (Serve keeps the Host, adds the rest)."""
    headers = {"host": TAILNET, "origin": f"https://{TAILNET}", "x-forwarded-for": "100.64.0.2",
               "x-forwarded-proto": "https", "tailscale-user-login": OWNER, "tailscale-user-name": "Owner"}
    headers.update({k.replace("_", "-"): v for k, v in extra.items()})
    return {k: v for k, v in headers.items() if v is not None}
