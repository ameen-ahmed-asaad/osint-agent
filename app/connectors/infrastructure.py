"""Domain & infrastructure intelligence: DNS, RDAP registration, certificate transparency."""
from __future__ import annotations

import asyncio
import re

import dns.exception
import dns.resolver

from app.connectors.base import INFO, VERIFIED, BaseConnector, ConnectorError, Finding


_HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9-]{1,63}\.)+[a-z]{2,63}$")


class DNSConnector(BaseConnector):
    name = "dns"
    label = "DNS"
    module = "domain_infrastructure"
    supports = {"domain", "email"}
    sends_identifier_to = "your DNS resolver"
    docs_url = "https://www.dnspython.org/"
    rate_per_minute = 120
    RECORDS = ["A", "AAAA", "MX", "NS", "TXT"]

    async def search(self, kind: str, value: str) -> list[Finding]:
        domain = value.split("@", 1)[1] if kind == "email" else value
        records = await asyncio.to_thread(self._resolve_all, domain)
        out = []
        for rtype, values in records.items():
            for v in values:
                cat_title = f"{rtype} record: {v[:120]}"
                attrs = {"record_type": rtype}
                if rtype == "TXT" and "v=spf1" in v.lower():
                    attrs["spf"] = True
                out.append(self.finding(kind, value, category="dns", status=INFO, title=cat_title,
                                        entity_kind="dns", entity_value=f"{rtype}:{v}", attributes=attrs))
        dmarc = [t for t in await asyncio.to_thread(self._resolve, f"_dmarc.{domain}", "TXT")
                 if "v=dmarc1" in t.lower()]
        out.append(self.finding(kind, value, category="dns", status=INFO,
                                title=f"DMARC: {dmarc[0][:120]}" if dmarc else "No DMARC record (spoofing risk)",
                                entity_kind="dns", entity_value=f"DMARC:{dmarc[0] if dmarc else 'none'}"))
        if kind == "email" and not records.get("MX"):
            out.append(self.finding(kind, value, category="dns", status=INFO,
                                    title="Email domain has no MX record - address cannot receive mail"))
        return out

    def _resolve(self, name: str, rtype: str) -> list[str]:
        try:
            ans = dns.resolver.resolve(name, rtype, lifetime=8)
            return [r.to_text().strip() for r in ans]
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            return []
        except dns.exception.Timeout as exc:
            raise ConnectorError("DNS: resolver timed out") from exc
        except dns.resolver.NoNameservers as exc:
            raise ConnectorError(f"DNS: no nameserver answered for {name} ({rtype})") from exc
        except dns.exception.DNSException as exc:
            raise ConnectorError(f"DNS: lookup failed ({type(exc).__name__})") from exc

    def _resolve_all(self, domain: str) -> dict[str, list[str]]:
        return {r: self._resolve(domain, r) for r in self.RECORDS}


class RDAPConnector(BaseConnector):
    name = "rdap"
    label = "RDAP (registration data)"
    module = "domain_infrastructure"
    supports = {"domain"}
    sends_identifier_to = "rdap.org and the registry's RDAP server"
    docs_url = "https://about.rdap.org/"
    rate_per_minute = 20

    async def search(self, kind: str, value: str) -> list[Finding]:
        resp = await self.request("GET", f"https://rdap.org/domain/{value}",
                                  headers={"Accept": "application/rdap+json"}, ok_statuses=(200, 404))
        if resp.status_code == 404:
            return [self.finding(kind, value, category="registration", status=INFO,
                                 title="No RDAP record (TLD may not support RDAP)")]
        data = resp.json()
        events = {e.get("eventAction"): e.get("eventDate", "")[:10] for e in data.get("events", [])}
        registrar = ""
        for ent in data.get("entities", []):
            if "registrar" in ent.get("roles", []):
                for item in (ent.get("vcardArray") or [None, []])[1]:
                    if item and item[0] == "fn":
                        registrar = item[3]
        out = [self.finding(
            kind, value, category="registration", status=VERIFIED,
            title=f"Registered {events.get('registration', '?')} via {registrar or 'unknown registrar'}",
            detail=f"Expires {events.get('expiration', '?')}; last changed {events.get('last changed', '?')}; "
                   f"status: {', '.join(data.get('status', []))}",
            entity_kind="registrar", entity_value=registrar,
            source_url=next((l.get("href", "") for l in data.get("links", []) if l.get("rel") == "self"), ""),
            attributes={"events": events, "status": data.get("status", []),
                        "nameservers": [n.get("ldhName") for n in data.get("nameservers", [])]},
        )]
        return out


class CrtShConnector(BaseConnector):
    name = "crtsh"
    label = "Certificate Transparency (crt.sh)"
    module = "domain_infrastructure"
    supports = {"domain"}
    sends_identifier_to = "crt.sh"
    docs_url = "https://crt.sh/"
    rate_per_minute = 6
    max_retries = 3  # crt.sh is often slow
    timeout = 60

    async def search(self, kind: str, value: str) -> list[Finding]:
        resp = await self.request("GET", "https://crt.sh/", params={"q": f"%.{value}", "output": "json"})
        rows = resp.json() if resp.content.strip() else []
        names: dict[str, str] = {}
        for row in rows:
            for n in str(row.get("name_value", "")).splitlines():
                n = n.strip().lower().lstrip("*.")
                if not _HOST_RE.match(n):
                    continue  # crt.sh also returns organisation names / CNs - skip anything not a hostname
                if (n == value or n.endswith("." + value)) and n not in names:
                    names[n] = row.get("not_before", "")[:10]
        out = []
        for host, first_seen in sorted(names.items())[:200]:
            out.append(self.finding(
                kind, value, category="certificate", status=VERIFIED,
                title=f"Hostname in certificate logs: {host}", detail=f"Certificate valid from {first_seen}",
                entity_kind="domain", entity_value=host,
                source_url=f"https://crt.sh/?q={host}", attributes={"first_seen": first_seen},
            ))
        if not out:
            out.append(self.finding(kind, value, category="certificate", status=INFO,
                                    title="No certificates found in CT logs"))
        return out
