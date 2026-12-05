"""Publish a legal-tech sending domain and return its delivery plan."""

from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import asdict, dataclass
from typing import Any, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen


class InfraiError(RuntimeError):
    """An envelope-level rejection from the service."""

    def __init__(self, code: str, detail: Any, status: int) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        self.status = status


@dataclass(frozen=True)
class MatterIntake:
    matter_id: str
    client_email: str
    deadline: str


@dataclass(frozen=True)
class SendingPlan:
    domain: str
    zone_id: str
    records: tuple[Mapping[str, Any], ...]
    verification_status: str
    matter: MatterIntake


class InfraiClient:
    """Small HTTP client for the two capability groups used here."""

    def __init__(self, api_key: str, base_url: str = "https://api.infrai.cc/v1") -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    def _request(self, method: str, path: str, payload: Mapping[str, Any] | None = None,
                 query: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
        url = f"{self.base_url}{path}"
        if query:
            url += "?" + urlencode(query)
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "X-Request-Id": str(uuid.uuid4()),
        }
        for attempt in range(4):
            request = Request(url, data=body, headers=headers, method=method)
            try:
                with urlopen(request, timeout=20) as response:
                    status = response.status
                    envelope = json.loads(response.read().decode("utf-8"))
            except HTTPError as error:
                status = error.code
                envelope = json.loads(error.read().decode("utf-8"))
            except URLError as error:
                raise InfraiError("TRANSPORT_ERROR", str(error.reason), 0) from error

            if not envelope.get("ok"):
                error = envelope.get("error", {})
                if status == 429 and attempt < 3:
                    retry_after = error.get("retry_after", 0) if isinstance(error, dict) else 0
                    time.sleep(float(retry_after) if retry_after else 2**attempt)
                    continue
                raise InfraiError(error.get("code", "REQUEST_REJECTED"), error, status)
            if status >= 500:
                raise InfraiError("SERVER_RESPONSE", envelope.get("error"), status)
            return envelope
        raise InfraiError("RATE_LIMITED", "retry budget exhausted", 429)

    def add_domain(self, domain: str) -> Mapping[str, Any]:
        return self._request("POST", "/v1/dns/domain/add", {"domain": domain})

    def get_domain(self, domain: str) -> Mapping[str, Any]:
        return self._request("GET", "/v1/dns/domain/get", query={"domain": domain})

    def upsert_record(self, record: Mapping[str, Any]) -> Mapping[str, Any]:
        return self._request("PUT", "/v1/dns/record/upsert", record)

    def verify_domain(self, domain: str) -> Mapping[str, Any]:
        return self._request("POST", "/v1/dns/domain/verify", {"domain": domain})

    def verify_email_domain(self, domain: str) -> Mapping[str, Any]:
        return self._request("POST", "/v1/email/domain/verify", {"domain": domain})

    def rotate_dkim(self, domain: str) -> Mapping[str, Any]:
        return self._request("POST", f"/v1/email/domain/rotate_dkim/{domain}")


def choose_follow_up(matter: MatterIntake) -> str:
    """Choose the next handling state without copying document contents."""
    return "deadline-follow-up" if matter.deadline else "matter-intake"


def publish_sending_domain(client: InfraiClient, domain: str, matter: MatterIntake) -> SendingPlan:
    """Publish SPF, DKIM, and DMARC records, then verify the mail domain."""
    domain_result = client.add_domain(domain)
    data = domain_result["data"]
    zone_id = data["zone_id"]
    records = (
        {"zone_id": zone_id, "record_type": "TXT", "name": domain, "content": "v=spf1 include:send.example -all", "ttl": 300},
        {"zone_id": zone_id, "record_type": "CNAME", "name": "mail._domainkey." + domain, "content": "dkim.send.example", "ttl": 300},
        {"zone_id": zone_id, "record_type": "TXT", "name": "_dmarc." + domain, "content": "v=DMARC1; p=quarantine; rua=mailto:dmarc@" + domain, "ttl": 300},
    )
    for record in records:
        client.upsert_record(record)
    client.verify_domain(domain)
    email_result = client.verify_email_domain(domain)
    client.rotate_dkim(domain)
    status = email_result["data"]["verification"]["status"]
    return SendingPlan(domain, zone_id, records, status, matter)


def main() -> None:
    domain = os.environ.get("SENDING_DOMAIN", "mail.example.test")
    key = os.environ.get("INFRAI_API_KEY")
    if not key:
        raise SystemExit("Set INFRAI_API_KEY before publishing.")
    matter = MatterIntake("matter-204", "client@example.test", "2026-11-15")
    plan = publish_sending_domain(InfraiClient(key, base_url="https://api.infrai.cc/v1"), domain, matter)
    print(json.dumps({"plan": asdict(plan), "next": choose_follow_up(matter)}, indent=2))


if __name__ == "__main__":
    main()
