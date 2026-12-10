"""Tests for JSON-LD parsing and ArchiveClient."""

import asyncio
import time

import httpx
import pytest
import respx

from ra_mcp_archive_lib import client as client_module
from ra_mcp_archive_lib.client import ArchiveClient, ReferenceCodeLookupError, parse_agent, parse_archive_object, reference_code_query_text
from ra_mcp_archive_lib.config import REFERENCE_CODE_FACETS, SEARCH_API_URL
from ra_mcp_common.http_client import HTTPClient


VOLUME_ID = "yGQHHgW0hQVANqVjuw6fZ1"
FONDS_ID = "HIUNeBUQrH6d0002H087k3"


def test_parse_volume(volume_doc):
    obj = parse_archive_object(volume_doc, VOLUME_ID)

    assert obj is not None
    assert obj.id == VOLUME_ID
    assert obj.object_type == "Record"
    assert obj.level == "Volume"
    assert obj.level_label == "Volym"
    assert obj.reference_code == "SE/RA/310187/1"
    assert obj.extra_id == "1"
    assert obj.name is None
    assert obj.title == "Volym 1"
    assert obj.note == "Protokoll 30 juni 1676 - 3 juli 1677. Band"
    assert obj.date == "1676 \u2013 1677"
    assert obj.parent_id == FONDS_ID
    assert obj.part_ids == []
    assert obj.manifest_url == "https://lbiiif.riksarkivet.se/arkis!R0001203/manifest"
    assert obj.digitised
    assert obj.representation_types == ["Analog", "Image"]


def test_parse_fonds(fonds_doc):
    obj = parse_archive_object(fonds_doc, FONDS_ID)

    assert obj is not None
    assert obj.object_type == "RecordSet"
    assert obj.level_label == "Arkiv"
    assert obj.title == "Kommissorialrätt i Stockholm ang trolldomsväsendet"
    assert obj.extra_id == "ÄK187"
    assert obj.date == "1676"
    assert obj.parent_id is None
    assert len(obj.part_ids) == 6
    assert VOLUME_ID in obj.part_ids
    assert obj.creator_ids == ["iFeTA8hDrH646m3GjpvwY3"]
    assert obj.holding_archive_ids == ["nyzaW7QeDCHdbK0a2Umzd9"]
    assert not obj.digitised


def test_parse_multiline_name_is_joined(nested_fonds_doc):
    obj = parse_archive_object(nested_fonds_doc)

    assert obj is not None
    assert obj.title == "Svea Hovrätt \u2013 Huvudarkivet"
    assert obj.parent_id == "d4INeBUQrH6d0002H087k3"


def test_parse_returns_none_without_archive_node():
    assert parse_archive_object({"@graph": [{"@id": "http://example.org/x"}]}) is None


def test_parse_agent(agent_doc):
    agent = parse_agent(agent_doc, "iFeTA8hDrH646m3GjpvwY3")

    assert agent.name == "Kommissorialrätt i Stockholm ang trolldomsväsendet"
    assert agent.reference_code == "SE/RA/722"
    assert agent.date == "1676 \u2013"


@respx.mock(assert_all_called=False)
async def test_fetch_object_returns_none_on_404(respx_mock):
    respx_mock.get(f"https://data.riksarkivet.se/archive/{VOLUME_ID}.jsonld").mock(return_value=httpx.Response(404))
    http = HTTPClient()
    try:
        assert await ArchiveClient(http).fetch_object(VOLUME_ID) is None
    finally:
        await http.aclose()


@respx.mock(assert_all_called=False)
async def test_fetch_object_parses_document(respx_mock, volume_doc):
    respx_mock.get(f"https://data.riksarkivet.se/archive/{VOLUME_ID}.jsonld").mock(return_value=httpx.Response(200, json=volume_doc))
    http = HTTPClient()
    try:
        obj = await ArchiveClient(http).fetch_object(VOLUME_ID)
    finally:
        await http.aclose()
    assert obj is not None
    assert obj.reference_code == "SE/RA/310187/1"


def _search_items(*pairs: tuple[str, str]) -> dict:
    return {"totalHits": len(pairs), "items": [{"id": i, "metadata": {"referenceCode": code}} for i, code in pairs]}


@pytest.mark.parametrize(
    "code,expected",
    [
        pytest.param("SE/RA/310187", FONDS_ID, id="exact"),
        pytest.param("se/ra/310187", FONDS_ID, id="case-insensitive"),
        pytest.param("SE/RA/999", None, id="no-exact-match"),
    ],
)
@respx.mock(assert_all_called=False)
async def test_resolve_reference_code(respx_mock, code, expected):
    respx_mock.get(SEARCH_API_URL).mock(
        return_value=httpx.Response(200, json=_search_items(("Ll4xWwMXZ4g3eQsWDfx9b1", "SE/RA/310187/6"), (FONDS_ID, "SE/RA/310187")))
    )
    http = HTTPClient()
    try:
        assert await ArchiveClient(http).resolve_reference_code(code) == expected
    finally:
        await http.aclose()


@pytest.mark.parametrize(
    "code,expected",
    [
        pytest.param("SE/RA/420422/01", '"SE/RA/420422/01"', id="single-phrase"),
        pytest.param("SE/RA/420422/01/E VI a 3 aa", '"SE/RA/420422/01/E" "VI" "a" "3" "aa"', id="spaces"),
        pytest.param("SE/MSA/AA002101/A:I", '"SE/MSA/AA002101/A" "I"', id="colon"),
        pytest.param("  SE/GLA/15476/P  I/1 ", '"SE/GLA/15476/P" "I/1"', id="extra-whitespace"),
    ],
)
def test_reference_code_query_text(code, expected):
    assert reference_code_query_text(code) == expected


@respx.mock(assert_all_called=False)
async def test_resolve_reference_code_queries_each_level_facet(respx_mock):
    route = respx_mock.get(SEARCH_API_URL).mock(return_value=httpx.Response(200, json=_search_items()))
    http = HTTPClient()
    try:
        assert await ArchiveClient(http).resolve_reference_code("SE/RA/420422/01") is None
    finally:
        await http.aclose()
    sent = sorted(call.request.url.params["facet"] for call in route.calls)
    assert sent == sorted(REFERENCE_CODE_FACETS)
    assert {call.request.url.params["text"] for call in route.calls} == {'"SE/RA/420422/01"'}


@respx.mock(assert_all_called=False)
async def test_resolve_reference_code_returns_first_match_without_waiting_for_slow_facets(respx_mock, monkeypatch):
    monkeypatch.setattr(client_module, "REFERENCE_CODE_LOOKUP_TIMEOUT", 5)

    async def respond(request):
        if request.url.params["facet"] == "ObjectType:RecordSet;Type:Fonds":
            return httpx.Response(200, json=_search_items(("dKINeBUQrH6d0002H087k3", "SE/RA/420422/01")))
        await asyncio.sleep(30)
        return httpx.Response(200, json=_search_items())

    respx_mock.get(SEARCH_API_URL).mock(side_effect=respond)
    http = HTTPClient()
    try:
        started = time.monotonic()
        assert await ArchiveClient(http).resolve_reference_code("SE/RA/420422/01") == "dKINeBUQrH6d0002H087k3"
        assert time.monotonic() - started < 2
    finally:
        await http.aclose()


@respx.mock(assert_all_called=False)
async def test_resolve_reference_code_raises_on_timeout(respx_mock, monkeypatch):
    monkeypatch.setattr(client_module, "REFERENCE_CODE_LOOKUP_TIMEOUT", 0.2)

    async def slow(request):
        await asyncio.sleep(5)
        return httpx.Response(200, json=_search_items())

    respx_mock.get(SEARCH_API_URL).mock(side_effect=slow)
    http = HTTPClient()
    try:
        with pytest.raises(ReferenceCodeLookupError, match="timed out"):
            await ArchiveClient(http).resolve_reference_code("SE/RA/1")
    finally:
        await http.aclose()


@respx.mock(assert_all_called=False)
async def test_resolve_reference_code_raises_when_a_query_fails_without_a_match(respx_mock):
    def respond(request):
        if request.url.params["facet"] == "ObjectType:Record":
            return httpx.Response(400, json={"error": "bad"})
        return httpx.Response(200, json=_search_items())

    respx_mock.get(SEARCH_API_URL).mock(side_effect=respond)
    http = HTTPClient()
    try:
        with pytest.raises(ReferenceCodeLookupError, match="Search API failed"):
            await ArchiveClient(http).resolve_reference_code("SE/RA/1")
    finally:
        await http.aclose()
