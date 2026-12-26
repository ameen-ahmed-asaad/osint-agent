"""Email exposure (public profile lookups) and phone intelligence (offline metadata only)."""
from __future__ import annotations

import hashlib
import os

import phonenumbers
from phonenumbers import carrier, geocoder, number_type, timezone as pn_tz

from app.connectors.base import INFO, VERIFIED, BaseConnector, Finding

_TYPES = {v: k for k, v in phonenumbers.PhoneNumberType.__dict__.items() if not k.startswith("_")}


class GravatarConnector(BaseConnector):
    """Public Gravatar profile attached to an email (only a SHA-256 hash is sent)."""
    name = "gravatar"
    label = "Gravatar public profile"
    module = "email_exposure"
    supports = {"email"}
    sends_identifier_to = "gravatar.com (SHA-256 hash of the email only)"
    docs_url = "https://docs.gravatar.com/api/profiles/rest-api/"
    rate_per_minute = 30

    async def search(self, kind: str, value: str) -> list[Finding]:
        digest = hashlib.sha256(value.strip().lower().encode()).hexdigest()
        headers = {"Accept": "application/json"}
        key = os.getenv("GRAVATAR_API_KEY", "")
        if key:
            headers["Authorization"] = f"Bearer {key}"
        resp = await self.request("GET", f"https://api.gravatar.com/v3/profiles/{digest}",
                                  headers=headers, ok_statuses=(200, 404))
        if resp.status_code == 404:
            return [self.finding(kind, value, category="profile", status=INFO,
                                 title="No public Gravatar profile for this email")]
        d = resp.json()
        accounts = [a.get("url") for a in d.get("verified_accounts", []) if a.get("url")]
        out = [self.finding(
            kind, value, category="profile", status=VERIFIED,
            title=f"Public Gravatar profile: {d.get('display_name') or 'unnamed'}",
            detail="This email has a public profile; anything on it is visible to anyone who has the email.",
            entity_kind="profile", entity_value=d.get("profile_url", ""), source_url=d.get("profile_url", ""),
            attributes={"display_name": d.get("display_name"), "location": d.get("location"),
                        "verified_accounts": accounts},
        )]
        for url in accounts:
            out.append(self.finding(
                kind, value, category="account", status=VERIFIED,
                title=f"Account linked by the email owner on Gravatar: {url}",
                entity_kind="account", entity_value=url, source_url=url,
                attributes={"linked_via": "gravatar_verified_accounts"},
            ))
        return out


class PhoneConnector(BaseConnector):
    """Offline number metadata via libphonenumber. Never looks up the owner."""
    name = "phone"
    label = "Phone number metadata (libphonenumber, offline)"
    module = "phone_intelligence"
    supports = {"phone"}
    sends_identifier_to = "nobody (computed locally)"
    docs_url = "https://github.com/daviddrysdale/python-phonenumbers"
    rate_per_minute = 0

    async def search(self, kind: str, value: str) -> list[Finding]:
        n = phonenumbers.parse(value, None)
        valid = phonenumbers.is_valid_number(n)
        region = phonenumbers.region_code_for_number(n)
        attrs = {
            "valid": valid, "region": region,
            "country": geocoder.country_name_for_number(n, "en"),
            "area": geocoder.description_for_number(n, "en"),
            "line_type": _TYPES.get(number_type(n), "UNKNOWN"),
            "original_carrier": carrier.name_for_number(n, "en"),
            "timezones": list(pn_tz.time_zones_for_number(n)),
            "international": phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.INTERNATIONAL),
        }
        detail = (f"{attrs['country'] or region}; type {attrs['line_type']}; "
                  f"original carrier allocation: {attrs['original_carrier'] or 'unknown'} "
                  "(numbers can be ported, so the current carrier may differ)")
        return [self.finding(kind, value, category="phone", status=INFO,
                             title=("Valid" if valid else "Invalid") + f" number - {attrs['international']}",
                             detail=detail, source_name="libphonenumber metadata", attributes=attrs)]
