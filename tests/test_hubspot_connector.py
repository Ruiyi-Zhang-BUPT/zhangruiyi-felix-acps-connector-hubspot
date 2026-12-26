"""Behavior tests for the ACPs-native HubSpot CRM connector."""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path

import pytest

from acps_connector_hubspot import (
    CAPABILITIES,
    CONNECTOR,
    ConnectorError,
    ConnectorInputError,
    ConnectorUnavailableError,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
GET_COMPANIES = "deerflow.hubspot.get_companies"
CREATE_CONTACT = "deerflow.hubspot.create_contact"
TOKEN = "pat-test-token"


def _configure(monkeypatch, server, *, token: str = TOKEN) -> None:
    monkeypatch.setenv("HUBSPOT_TOKEN", token)
    monkeypatch.setenv("HUBSPOT_BASE_URL", f"http://127.0.0.1:{server.server_port}")


def _query(request: dict) -> dict[str, str]:
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(request["path"]).query))


def _body(request: dict) -> dict:
    return json.loads(request["body"].decode("utf-8"))


def test_capabilities_match_the_manifest_contract():
    manifest = json.loads((REPO_ROOT / "acps-connector.json").read_text(encoding="utf-8"))
    assert manifest["connector_id"] == "deerflow.hubspot"
    assert manifest["entrypoint"] == "acps_connector_hubspot:CONNECTOR"
    assert manifest["capabilities"] == CAPABILITIES == CONNECTOR.capabilities()
    ids = sorted(capability["id"] for capability in manifest["capabilities"])
    assert ids == [CREATE_CONTACT, GET_COMPANIES]
    for capability in manifest["capabilities"]:
        assert capability["id"].startswith("deerflow.hubspot.")
        assert capability["input_schema"]["type"] == "object"
        assert len(capability["allowed_purposes"]) >= 2
    by_id = {capability["id"]: capability for capability in manifest["capabilities"]}
    assert by_id[CREATE_CONTACT]["allow_raw_sensitive"] is True
    assert by_id[GET_COMPANIES]["allow_raw_sensitive"] is False


def test_capabilities_returns_a_defensive_copy():
    first = CONNECTOR.capabilities()
    first[0]["allowed_purposes"].append("tampered")
    first[0]["input_schema"]["properties"].clear()
    assert CONNECTOR.capabilities() == CAPABILITIES


def test_get_companies_reads_a_page(monkeypatch, http_server):
    companies = [{"id": "101", "properties": {"name": "Acme", "domain": "acme.example"}}]
    server = http_server(
        lambda n, r: (200, {"results": companies, "paging": {"next": {"after": "cursor-2"}}})
    )
    _configure(monkeypatch, server)

    result = CONNECTOR.invoke(GET_COMPANIES, {"limit": 5, "after": "cursor-1"})

    assert result == {"companies": companies, "next_after": "cursor-2"}
    assert len(server.requests) == 1
    request = server.requests[0]
    assert request["method"] == "GET"
    parts = urllib.parse.urlsplit(request["path"])
    assert parts.path == "/crm/v3/objects/companies"
    assert _query(request) == {
        "limit": "5",
        "properties": "name,domain,industry,phone,city,country",
        "archived": "false",
        "after": "cursor-1",
    }
    assert request["headers"]["authorization"] == f"Bearer {TOKEN}"
    assert request["headers"]["accept"] == "application/json"


def test_get_companies_defaults_and_no_next_page(monkeypatch, http_server):
    server = http_server(lambda n, r: (200, {"results": []}))
    _configure(monkeypatch, server)

    result = CONNECTOR.invoke(GET_COMPANIES, {})

    assert result == {"companies": [], "next_after": None}
    assert _query(server.requests[0]) == {
        "limit": "10",
        "properties": "name,domain,industry,phone,city,country",
        "archived": "false",
    }


def test_get_companies_rejects_an_invalid_response(monkeypatch, http_server):
    server = http_server(lambda n, r: (200, {"results": "not-a-list"}))
    _configure(monkeypatch, server)

    with pytest.raises(ConnectorError):
        CONNECTOR.invoke(GET_COMPANIES, {})


def test_http_failure_is_reported_without_leaking_the_token(monkeypatch, http_server):
    server = http_server(lambda n, r: (401, {"message": "invalid token"}))
    _configure(monkeypatch, server, token="pat-super-secret-token")

    with pytest.raises(ConnectorError) as excinfo:
        CONNECTOR.invoke(GET_COMPANIES, {})

    message = str(excinfo.value)
    assert "HTTP 401" in message
    assert "pat-super-secret-token" not in message


def test_redirect_is_not_followed(monkeypatch, http_server):
    server = http_server(lambda n, r: (302, {"results": []}))
    _configure(monkeypatch, server)

    with pytest.raises(ConnectorError):
        CONNECTOR.invoke(GET_COMPANIES, {})

    assert len(server.requests) == 1


@pytest.mark.parametrize(
    "payload",
    [
        {"limit": 0},
        {"limit": 101},
        {"limit": True},
        {"limit": "many"},
        {"limit": 10.5},
        {"limit": "9" * 5000},
        {"after": 5},
        {"after": "x" * 513},
        {"limit": 5, "extra": 1},
        "not a dict",
        None,
    ],
)
def test_get_companies_invalid_payloads_are_rejected(monkeypatch, http_server, payload):
    server = http_server(lambda n, r: (200, {"results": []}))
    _configure(monkeypatch, server)

    with pytest.raises(ConnectorInputError):
        CONNECTOR.invoke(GET_COMPANIES, payload)

    assert server.requests == []


def test_create_contact_sends_all_supplied_fields(monkeypatch, http_server):
    created = {"id": "9001", "properties": {"email": "ada@example.com", "firstname": "Ada"}}
    server = http_server(lambda n, r: (200, created))
    _configure(monkeypatch, server)
    payload = {
        "email": "ada@example.com",
        "firstname": "Ada",
        "lastname": "Lovelace",
        "phone": "+44 20 7946 0958",
        "company": "Analytical Engines",
        "jobtitle": "Mathematician",
    }

    result = CONNECTOR.invoke(CREATE_CONTACT, payload)

    assert result == {"id": "9001", "properties": created["properties"]}
    request = server.requests[0]
    assert request["method"] == "POST"
    assert urllib.parse.urlsplit(request["path"]).path == "/crm/v3/objects/contacts"
    assert request["headers"]["authorization"] == f"Bearer {TOKEN}"
    assert request["headers"]["content-type"].startswith("application/json")
    assert _body(request) == {"properties": payload}


def test_create_contact_omits_empty_optional_fields(monkeypatch, http_server):
    server = http_server(lambda n, r: (201, {"id": "9002", "properties": {}}))
    _configure(monkeypatch, server)

    result = CONNECTOR.invoke(
        CREATE_CONTACT, {"email": "grace@example.com", "firstname": "", "phone": ""}
    )

    assert result == {"id": "9002", "properties": {}}
    assert _body(server.requests[0]) == {"properties": {"email": "grace@example.com"}}


def test_create_contact_requires_a_created_id(monkeypatch, http_server):
    server = http_server(lambda n, r: (200, {"properties": {"email": "ada@example.com"}}))
    _configure(monkeypatch, server)

    with pytest.raises(ConnectorError):
        CONNECTOR.invoke(CREATE_CONTACT, {"email": "ada@example.com"})


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"email": ""},
        {"email": "not-an-email"},
        {"email": "a" * 250 + "@example.com"},
        {"email": 7},
        {"email": "ada@example.com", "firstname": 5},
        {"email": "ada@example.com", "firstname": "x" * 1001},
        {"email": "ada@example.com", "phone": "x" * 1001},
        {"email": "ada@example.com", "extra": "x"},
        "not a dict",
        None,
    ],
)
def test_create_contact_invalid_payloads_are_rejected(monkeypatch, http_server, payload):
    server = http_server(lambda n, r: (200, {"id": "9001"}))
    _configure(monkeypatch, server)

    with pytest.raises(ConnectorInputError):
        CONNECTOR.invoke(CREATE_CONTACT, payload)

    assert server.requests == []


def test_missing_token_is_capability_unavailable(monkeypatch, http_server):
    server = http_server(lambda n, r: (200, {"results": []}))
    _configure(monkeypatch, server)
    monkeypatch.delenv("HUBSPOT_TOKEN")

    with pytest.raises(ConnectorUnavailableError) as excinfo:
        CONNECTOR.invoke(GET_COMPANIES, {})

    assert excinfo.value.code == "CAPABILITY_UNAVAILABLE"
    assert str(excinfo.value).startswith("CAPABILITY_UNAVAILABLE:")
    assert server.requests == []


def test_plain_http_to_a_non_loopback_base_url_is_rejected(monkeypatch):
    monkeypatch.setenv("HUBSPOT_TOKEN", TOKEN)
    monkeypatch.setenv("HUBSPOT_BASE_URL", "http://api.hubapi.example.invalid")

    with pytest.raises(ConnectorUnavailableError):
        CONNECTOR.invoke(GET_COMPANIES, {})


def test_unknown_capability_is_rejected(monkeypatch, http_server):
    server = http_server(lambda n, r: (200, {"results": []}))
    _configure(monkeypatch, server)

    with pytest.raises(ConnectorInputError):
        CONNECTOR.invoke("deerflow.hubspot.not_a_capability", {})

    assert server.requests == []
