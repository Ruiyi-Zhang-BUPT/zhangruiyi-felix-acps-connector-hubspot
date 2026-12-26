"""ACPs-native connector: HubSpot CRM company reads and contact creation.

A direct rewrite of DeerFlow's former ``hubspot`` capability against the
official HubSpot CRM v3 REST API, using only the Python standard library.  The
module exposes the ACPs connector object ``CONNECTOR`` with ``capabilities()``
and ``invoke(capability_id, payload)``.  It does not define a network service
or any protocol server; the shared runtime imports it in-process.

Configuration (read on every invoke, never accepted as payload fields):

* ``HUBSPOT_TOKEN`` - a private app access token with
  ``crm.objects.companies.read`` and ``crm.objects.contacts.write``.
* ``HUBSPOT_BASE_URL`` - optional, defaults to ``https://api.hubapi.com``.

Reading companies never creates records.  A contact is written only when
``create_contact`` is invoked, and an uncertain write must not be retried
blindly (the caller should first check for duplicates).

Official API: https://developers.hubspot.com/docs/reference/api/crm/objects/companies
"""

from __future__ import annotations

import copy
import http.client
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

CONNECTOR_ID = "deerflow.hubspot"
VERSION = "0.1.0"
USER_AGENT = "zhangruiyi-felix-acps-connector-hubspot/0.1.0"

GET_COMPANIES = "deerflow.hubspot.get_companies"
CREATE_CONTACT = "deerflow.hubspot.create_contact"
DEFAULT_BASE_URL = "https://api.hubapi.com"
COMPANY_PROPERTIES = "name,domain,industry,phone,city,country"
CONTACT_TEXT_FIELDS = ("firstname", "lastname", "phone", "company", "jobtitle")
MAX_RESPONSE_BYTES = 2_000_000
TIMEOUT_SECONDS = 20
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_EMAIL_RE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")

CAPABILITIES: list[dict[str, Any]] = [
    {
        "id": GET_COMPANIES,
        "title": "HubSpot 公司分页查询",
        "description": (
            "读取一页 HubSpot 公司（limit/after 游标分页），返回 companies 与 next_after。"
            "只读，不创建记录；需要 crm.objects.companies.read。"
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 100,
                    "default": 10,
                    "description": "每页条数（1-100），默认 10",
                },
                "after": {
                    "type": "string",
                    "maxLength": 512,
                    "description": "上一页返回的 next_after 游标；不传则取第一页",
                },
            },
            "additionalProperties": False,
        },
        "allowed_purposes": ["crm.company.read", "crm.enrichment"],
        "max_data_class": "sensitive_personal",
        "allow_raw_sensitive": False,
        "retention_days": 30,
    },
    {
        "id": CREATE_CONTACT,
        "title": "HubSpot 创建联系人",
        "description": (
            "按 email 创建 HubSpot 联系人，可选 firstname/lastname/phone/company/jobtitle，"
            "返回联系人 id 与 properties。仅在调用时写入；需要 crm.objects.contacts.write。"
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "email": {
                    "type": "string",
                    "format": "email",
                    "maxLength": 254,
                    "description": "联系人邮箱（必填）",
                },
                "firstname": {"type": "string", "maxLength": 1000, "default": ""},
                "lastname": {"type": "string", "maxLength": 1000, "default": ""},
                "phone": {"type": "string", "maxLength": 1000, "default": ""},
                "company": {"type": "string", "maxLength": 1000, "default": ""},
                "jobtitle": {"type": "string", "maxLength": 1000, "default": ""},
            },
            "required": ["email"],
            "additionalProperties": False,
        },
        "allowed_purposes": ["crm.contact.create", "crm.lead.capture"],
        "max_data_class": "sensitive_personal",
        "allow_raw_sensitive": True,
        "retention_days": 30,
    },
]


class ConnectorError(RuntimeError):
    """A provider call failed; the runtime records it and fails closed."""


class ConnectorInputError(ConnectorError, ValueError):
    """The payload or capability id violates the declared contract."""


class ConnectorUnavailableError(ConnectorError):
    """Required configuration/credential is missing; no request was sent."""

    code = "CAPABILITY_UNAVAILABLE"

    def __init__(self, message: str) -> None:
        super().__init__(f"CAPABILITY_UNAVAILABLE: {message}")


def _require_object(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ConnectorInputError("payload must be a JSON object")
    return payload


def _reject_unknown(payload: dict[str, Any], allowed: set[str] | frozenset[str]) -> None:
    unknown = sorted(set(payload) - set(allowed))
    if unknown:
        raise ConnectorInputError(f"unknown field(s): {', '.join(unknown)}")


def _limit(
    payload: dict[str, Any], name: str, *, default: int, minimum: int, maximum: int
) -> int:
    raw = payload.get(name)
    if raw is None:
        return default
    if isinstance(raw, bool):
        value: Any = None
    elif isinstance(raw, int):
        value = raw
    elif isinstance(raw, str) and raw.isdigit() and len(raw) <= 6:
        value = int(raw)
    else:
        value = None
    if value is None or not minimum <= value <= maximum:
        raise ConnectorInputError(
            f"{name} must be an integer between {minimum} and {maximum}"
        )
    return value


def _base_url() -> str:
    raw = os.environ.get("HUBSPOT_BASE_URL", "").strip() or DEFAULT_BASE_URL
    parts = urllib.parse.urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ConnectorUnavailableError("HUBSPOT_BASE_URL must be an http(s) URL")
    if parts.query or parts.fragment:
        raise ConnectorUnavailableError("HUBSPOT_BASE_URL must not contain a query or fragment")
    host = (parts.hostname or "").lower()
    if parts.scheme == "http" and host not in _LOOPBACK_HOSTS:
        raise ConnectorUnavailableError(
            "HUBSPOT_BASE_URL must use https unless it targets a loopback test server"
        )
    return raw.rstrip("/")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects so the bearer token is never replayed elsewhere."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


def _request(
    method: str,
    path: str,
    *,
    params: list[tuple[str, str]] | None = None,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    token = os.environ.get("HUBSPOT_TOKEN", "").strip()
    if not token:
        raise ConnectorUnavailableError(
            "hubspot connector is not configured: set HUBSPOT_TOKEN"
        )
    url = _base_url() + path
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    data = None
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            status = response.status
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise ConnectorError(
            f"hubspot HTTP {exc.code}; check token scopes, permissions and provider limits"
        ) from None
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException):
        raise ConnectorError(
            "hubspot network request failed; delivery may be unknown, check before retrying"
        ) from None
    if not 200 <= status < 300:
        raise ConnectorError(
            f"hubspot HTTP {status}; check token scopes, permissions and provider limits"
        )
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ConnectorError("hubspot response exceeds the size limit")
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ConnectorError("hubspot returned an invalid JSON response") from None
    if not isinstance(parsed, dict):
        raise ConnectorError("hubspot returned an invalid JSON response")
    return parsed


def _get_companies(payload: Any) -> dict[str, Any]:
    body = _require_object(payload)
    _reject_unknown(body, {"limit", "after"})
    limit = _limit(body, "limit", default=10, minimum=1, maximum=100)
    after = body.get("after")
    if after is not None and (not isinstance(after, str) or len(after) > 512):
        raise ConnectorInputError("after must be a string of at most 512 characters")
    params = [
        ("limit", str(limit)),
        ("properties", COMPANY_PROPERTIES),
        ("archived", "false"),
    ]
    if after:
        params.append(("after", after))
    data = _request("GET", "/crm/v3/objects/companies", params=params)
    results = data.get("results")
    if not isinstance(results, list):
        raise ConnectorError("HubSpot returned an invalid company list")
    next_after = None
    paging = data.get("paging")
    if isinstance(paging, dict):
        following = paging.get("next")
        if isinstance(following, dict):
            next_after = following.get("after")
    return {"companies": results, "next_after": next_after}


def _create_contact(payload: Any) -> dict[str, Any]:
    body = _require_object(payload)
    _reject_unknown(body, {"email", *CONTACT_TEXT_FIELDS})
    email = body.get("email")
    if not isinstance(email, str) or len(email) > 254 or _EMAIL_RE.fullmatch(email) is None:
        raise ConnectorInputError("email must be a valid address of at most 254 characters")
    properties: dict[str, str] = {"email": email}
    for name in CONTACT_TEXT_FIELDS:
        value = body.get(name, "")
        if not isinstance(value, str):
            raise ConnectorInputError(f"{name} must be a string")
        if len(value) > 1000:
            raise ConnectorInputError(f"{name} must be at most 1000 characters")
        if value:
            properties[name] = value
    data = _request("POST", "/crm/v3/objects/contacts", body={"properties": properties})
    contact_id = data.get("id")
    if not contact_id:
        raise ConnectorError("HubSpot did not return a created contact ID")
    returned = data.get("properties")
    return {"id": contact_id, "properties": returned if isinstance(returned, dict) else {}}


class Connector:
    """The ACPs connector object referenced by the manifest entrypoint."""

    connector_id = CONNECTOR_ID
    version = VERSION

    def capabilities(self) -> list[dict[str, Any]]:
        """Return a defensive copy of the declared capabilities."""
        return copy.deepcopy(CAPABILITIES)

    def invoke(self, capability_id: str, payload: dict) -> dict[str, Any]:
        """Perform one HubSpot CRM capability against the official REST API."""
        if capability_id == GET_COMPANIES:
            return _get_companies(payload)
        if capability_id == CREATE_CONTACT:
            return _create_contact(payload)
        raise ConnectorInputError(f"unknown capability: {capability_id!r}")


CONNECTOR = Connector()
