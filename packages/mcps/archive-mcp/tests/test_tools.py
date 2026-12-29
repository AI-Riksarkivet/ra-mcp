"""In-process tests for the archive object-page MCP tools (mocked at the operations layer)."""

from typing import ClassVar

import pytest
from fastmcp import Client

from ra_mcp_archive_lib import ReferenceCodeLookupError
from ra_mcp_archive_lib.models import AgentRef, ArchiveObject, ArchiveRef, ObjectLinks, ObjectPage
from ra_mcp_archive_mcp import archive_mcp, view_tool


def _page() -> ObjectPage:
    obj = ArchiveObject(
        id="HIUNeBUQrH6d0002H087k3",
        uri="http://data.riksarkivet.se/archive/HIUNeBUQrH6d0002H087k3",
        object_type="RecordSet",
        level="Fonds",
        level_label="Arkiv",
        reference_code="SE/RA/310187",
        name="Kommissorialrätt i Stockholm ang trolldomsväsendet",
        date_start="1676",
        part_ids=["yGQHHgW0hQVANqVjuw6fZ1"],
    )
    return ObjectPage(
        object=obj,
        title=obj.title,
        date=obj.date,
        creators=[AgentRef(id="a", uri="http://data.riksarkivet.se/agent/a", name="Kommissorialrätt i Stockholm ang trolldomsväsendet")],
        children=[ArchiveRef(id="yGQHHgW0hQVANqVjuw6fZ1", title="Volym 1", reference_code="SE/RA/310187/1", date="1676 \u2013 1677")],
        children_total=1,
        children_limit=20,
        links=ObjectLinks(sok="https://sok.riksarkivet.se/arkiv/x", json_ld="j", rdf_xml="r"),
    )


class _FakeOps:
    calls: ClassVar[list[tuple]] = []

    def __init__(self, http_client):
        pass

    async def get_object_page(self, identifier, children_offset=0, children_limit=20):
        _FakeOps.calls.append((identifier, children_offset, children_limit))
        return _page() if identifier != "missing" else None


@pytest.fixture(autouse=True)
def _fake_ops(monkeypatch):
    _FakeOps.calls = []
    monkeypatch.setattr(view_tool, "ArchiveOperations", _FakeOps)


async def test_registers_view_and_app_only_load_tool():
    async with Client(archive_mcp) as client:
        tools = {t.name: t for t in await client.list_tools()}
    assert "view_archive_object" in tools
    assert "load_archive_object" in tools
    for tool in tools.values():
        assert tool.description
        assert tool.inputSchema is not None


async def test_view_returns_summary_and_structured_page():
    async with Client(archive_mcp) as client:
        result = await client.call_tool("view_archive_object", {"identifier": "SE/RA/310187"})
    text = result.content[0].text
    assert "Kommissorialrätt i Stockholm ang trolldomsväsendet" in text
    assert "**Referenskod:** SE/RA/310187" in text
    assert "SE/RA/310187/1" in text
    sc = result.structured_content
    assert sc["object"]["title"] == "Kommissorialrätt i Stockholm ang trolldomsväsendet"
    assert sc["object"]["digitised"] is False
    assert sc["children"][0]["id"] == "yGQHHgW0hQVANqVjuw6fZ1"


async def test_load_passes_paging_arguments():
    async with Client(archive_mcp) as client:
        await client.call_tool("load_archive_object", {"identifier": "HIUNeBUQrH6d0002H087k3", "children_offset": 20, "children_limit": 10})
    assert _FakeOps.calls == [("HIUNeBUQrH6d0002H087k3", 20, 10)]


async def test_view_reports_not_found():
    async with Client(archive_mcp) as client:
        result = await client.call_tool("view_archive_object", {"identifier": "missing"})
    assert "no archival object found" in result.content[0].text.lower()


async def test_view_rejects_empty_identifier():
    async with Client(archive_mcp) as client:
        result = await client.call_tool("view_archive_object", {"identifier": "  "})
    assert "empty" in result.content[0].text.lower()
    assert _FakeOps.calls == []


async def test_ui_resource_is_served_when_built():
    if not (view_tool.DIST_DIR / "mcp-app.html").exists():
        pytest.skip("UI not built (run make build-ui)")
    async with Client(archive_mcp) as client:
        contents = await client.read_resource(view_tool.RESOURCE_URI)
    assert "<html" in contents[0].text.lower()


async def test_view_reports_lookup_failure_as_not_not_found(monkeypatch):
    class _FailingOps(_FakeOps):
        async def get_object_page(self, identifier, children_offset=0, children_limit=20):
            raise ReferenceCodeLookupError("Looking up SE/RA/1 timed out after 15 s")

    monkeypatch.setattr(view_tool, "ArchiveOperations", _FailingOps)
    async with Client(archive_mcp) as client:
        result = await client.call_tool("view_archive_object", {"identifier": "SE/RA/1"})
    text = result.content[0].text
    assert "could not look up" in text
    assert "no archival object found" not in text.lower()
