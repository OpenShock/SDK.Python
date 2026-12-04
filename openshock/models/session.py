from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from .common import parse_dt, require_dt, require_uuid


@dataclass
class Session:
    id: UUID
    ip: str
    user_agent: str
    created: datetime
    expires: datetime
    last_used: datetime | None = None
    asn_org: str | None = None
    is_vpn: bool | None = None
    country_code: str | None = None
    city: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Session:
        return cls(
            id=require_uuid(data["id"]),
            ip=data["ip"],
            user_agent=data["userAgent"],
            created=require_dt(data["created"]),
            expires=require_dt(data["expires"]),
            last_used=parse_dt(data.get("lastUsed")),
            asn_org=data.get("asnOrg"),
            is_vpn=data.get("isVpn"),
            country_code=data.get("countryCode"),
            city=data.get("city"),
        )
