"""Tests for ArchiveOperations: identifier handling and object-page assembly."""

import httpx
import pytest
import respx

from ra_mcp_archive_lib import operations
from ra_mcp_archive_lib.operations import ArchiveOperations, natural_key, normalize_identifier
from ra_mcp_common.http_client import HTTPClient


VOLUME_ID = "yGQHHgW0hQVANqVjuw6fZ1"
FONDS_ID = "HIUNeBUQrH6d0002H087k3"
DATA = "https://data.riksarkivet.se"


@pytest.fixture(autouse=True)
def _fresh_cache(monkeypatch):
    monkeypatch.setattr(operations, "_object_cache", operations._TTLCache(60, 100))


@pytest.mark.parametrize(
    "value,expected",
    [
        pytest.param(VOLUME_ID, ("id", VOLUME_ID), id="bare-id"),
        pytest.param(f"https://sok.riksarkivet.se/arkiv/{VOLUME_ID}", ("id", VOLUME_ID), id="sok-url"),
        pytest.param(f"http://data.riksarkivet.se/archive/{VOLUME_ID}", ("id", VOLUME_ID), id="data-uri"),
        pytest.param("SE/RA/310187/1", ("reference_code", "SE/RA/310187/1"), id="refcode"),
        pytest.param("  SE/RA/420422/01/E VI  a 3 aa ", ("reference_code", "SE/RA/420422/01/E VI a 3 aa"), id="refcode-spaces"),
        pytest.param("12345678901234567", ("reference_code", "12345678901234567"), id="digits-not-id"),
    ],
)
def test_normalize_identifier(value, expected):
    assert normalize_identifier(value) == expected


def test_natural_key_orders_numbers_numerically():
    codes = ["SE/RA/1/10", "SE/RA/1/2", "SE/RA/1/A", "SE/RA/1/1"]
    assert sorted(codes, key=natural_key) == ["SE/RA/1/1", "SE/RA/1/2", "SE/RA/1/10", "SE/RA/1/A"]


def _volume_doc(object_id: str, number: int) -> dict:
    uri = f"http://data.riksarkivet.se/archive/{object_id}"
    return {
        "@graph": [
            {
                "@id": uri,
                "@type": ["schema:ArchiveComponent", "rico:Record"],
                "schema:additionalType": {"@id": "http://data.riksarkivet.se/concept/ArchiveUnitType/Volume"},
                "schema:identifier": f"SE/RA/310187/{number}",
                "schema:isPartOf": {"@id": f"http://data.riksarkivet.se/archive/{FONDS_ID}"},
            }
        ]
    }


@respx.mock(assert_all_called=False)
async def test_get_object_page_for_volume(respx_mock, volume_doc, fonds_doc, agent_doc):
    respx_mock.get(f"{DATA}/archive/{VOLUME_ID}.jsonld").mock(return_value=httpx.Response(200, json=volume_doc))
    respx_mock.get(f"{DATA}/archive/{FONDS_ID}.jsonld").mock(return_value=httpx.Response(200, json=fonds_doc))
    respx_mock.get(f"{DATA}/agent/iFeTA8hDrH646m3GjpvwY3.jsonld").mock(return_value=httpx.Response(200, json=agent_doc))
    respx_mock.get(f"{DATA}/agent/nyzaW7QeDCHdbK0a2Umzd9.jsonld").mock(
        return_value=httpx.Response(200, json={"@id": "http://data.riksarkivet.se/agent/nyzaW7QeDCHdbK0a2Umzd9", "schema:name": "Riksarkivet i Stockholm/Täby"})
    )
    manifest = {
        "id": "https://lbiiif.riksarkivet.se/arkis!R0001203/manifest",
        "items": [
            {
                "type": "Canvas",
                "id": f"https://lbiiif.riksarkivet.se/arkis!R0001203_{n:05d}/canvas",
                "label": {"sv": [f"Bild {n}"]},
                "items": [
                    {"items": [{"motivation": "painting", "body": {"id": f"https://lbiiif.riksarkivet.se/arkis!R0001203_{n:05d}/full/max/0/default.jpg"}}]}
                ],
            }
            for n in range(1, 4)
        ],
    }
    respx_mock.get("https://lbiiif.riksarkivet.se/arkis!R0001203/manifest").mock(return_value=httpx.Response(200, json=manifest))

    http = HTTPClient()
    try:
        page = await ArchiveOperations(http).get_object_page(f"https://sok.riksarkivet.se/arkiv/{VOLUME_ID}", thumbnails=2)
    finally:
        await http.aclose()

    assert page is not None
    assert page.title == "Volym 1"
    assert [a.id for a in page.ancestors] == [FONDS_ID]
    # Creator and holding archive are inherited from the fonds.
    assert [c.name for c in page.creators] == ["Kommissorialrätt i Stockholm ang trolldomsväsendet"]
    assert [h.name for h in page.holding_archives] == ["Riksarkivet i Stockholm/Täby"]
    assert page.children_total == 0
    assert page.image_count == 3
    assert [t.image_id for t in page.thumbnails] == ["R0001203_00001", "R0001203_00002"]
    assert page.thumbnails[0].thumbnail_url == "https://lbiiif.riksarkivet.se/arkis!R0001203_00001/full/!240,240/0/default.jpg"
    assert page.thumbnails[0].bildvisning_url == "https://sok.riksarkivet.se/bildvisning/R0001203_00001"
    assert page.links.bildvisning == "https://sok.riksarkivet.se/bildvisning/R0001203"
    assert page.links.sok == f"https://sok.riksarkivet.se/arkiv/{VOLUME_ID}"


@respx.mock(assert_all_called=False)
async def test_get_object_page_sorts_and_pages_children(respx_mock, fonds_doc, agent_doc):
    respx_mock.get(f"{DATA}/archive/{FONDS_ID}.jsonld").mock(return_value=httpx.Response(200, json=fonds_doc))
    respx_mock.get(url__regex=rf"{DATA}/agent/.*").mock(return_value=httpx.Response(200, json=agent_doc))
    part_ids = [p["@id"].rsplit("/", 1)[-1] for p in fonds_doc["@graph"][0]["schema:hasPart"]]
    # Children are listed out of order in the API; number them in API order reversed.
    for n, child_id in enumerate(reversed(part_ids), start=1):
        respx_mock.get(f"{DATA}/archive/{child_id}.jsonld").mock(return_value=httpx.Response(200, json=_volume_doc(child_id, n)))

    http = HTTPClient()
    try:
        ops = ArchiveOperations(http)
        first = await ops.get_object_page(FONDS_ID, children_limit=4)
        second = await ops.get_object_page(FONDS_ID, children_offset=4, children_limit=4)
    finally:
        await http.aclose()

    assert first is not None
    assert second is not None
    assert first.children_total == 6
    assert first.children_sorted
    assert [c.reference_code for c in first.children] == [f"SE/RA/310187/{n}" for n in range(1, 5)]
    assert [c.reference_code for c in second.children] == ["SE/RA/310187/5", "SE/RA/310187/6"]
    assert first.children[0].title == "Volym 1"


@respx.mock(assert_all_called=False)
async def test_get_object_page_stops_ancestors_at_failed_parent(respx_mock, nested_fonds_doc, fonds_doc, agent_doc):
    # A series whose parent fonds loads, but whose grandparent answers 503.
    nested_id = "dKINeBUQrH6d0002H087k3"
    grandparent_id = nested_fonds_doc["@graph"][0]["schema:isPartOf"]["@id"].rsplit("/", 1)[-1]
    series_id = "sErIeS0000000000000001"
    series_doc = {
        "@graph": [
            {
                "@id": f"http://data.riksarkivet.se/archive/{series_id}",
                "@type": ["schema:ArchiveComponent", "rico:RecordSet"],
                "schema:additionalType": {"@id": "http://data.riksarkivet.se/concept/ArchiveUnitType/Series"},
                "schema:identifier": "SE/RA/420422/01/A",
                "schema:isPartOf": {"@id": f"http://data.riksarkivet.se/archive/{nested_id}"},
            }
        ]
    }
    respx_mock.get(f"{DATA}/archive/{series_id}.jsonld").mock(return_value=httpx.Response(200, json=series_doc))
    respx_mock.get(f"{DATA}/archive/{nested_id}.jsonld").mock(return_value=httpx.Response(200, json=nested_fonds_doc))
    grandparent = respx_mock.get(f"{DATA}/archive/{grandparent_id}.jsonld").mock(return_value=httpx.Response(503))
    respx_mock.get(url__regex=rf"{DATA}/agent/.*").mock(return_value=httpx.Response(200, json=agent_doc))

    http = HTTPClient(max_retries=1, backoff_base=0)
    try:
        page = await ArchiveOperations(http).get_object_page(series_id)
    finally:
        await http.aclose()

    assert grandparent.called
    assert page is not None
    assert page.object.id == series_id
    assert [a.id for a in page.ancestors] == [nested_id]


@respx.mock(assert_all_called=False)
async def test_get_object_page_returns_none_for_unknown_reference_code(respx_mock):
    respx_mock.get(f"{DATA}/api/records").mock(return_value=httpx.Response(200, json={"totalHits": 0, "items": []}))
    http = HTTPClient()
    try:
        assert await ArchiveOperations(http).get_object_page("SE/RA/0/0") is None
    finally:
        await http.aclose()
