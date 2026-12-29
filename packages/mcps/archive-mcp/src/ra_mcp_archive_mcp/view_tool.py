"""MCP App tools that render an archival object page.

- view_archive_object: model + app visible; opens the object page UI.
- load_archive_object: app-only; navigates within the page (breadcrumbs, contents, paging).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Annotated

from fastmcp import FastMCP
from fastmcp.apps import AppConfig, ResourceCSP
from fastmcp.tools import ToolResult
from mcp import types
from pydantic import Field

from ra_mcp_archive_lib import ArchiveOperations, ObjectPage, ReferenceCodeLookupError
from ra_mcp_archive_lib.config import DEFAULT_CHILDREN_LIMIT, MAX_CHILDREN_LIMIT
from ra_mcp_common.http_client import default_http_client
from ra_mcp_common.telemetry import mark_span_error, record_span_exception

from .formatter import format_object_page


logger = logging.getLogger("ra_mcp.archive.view_tool")

DIST_DIR = Path(__file__).parent / "dist"
RESOURCE_URI = "ui://archive-object-page/mcp-app.html"


def _page_payload(page: ObjectPage) -> dict:
    payload = page.model_dump(mode="json")
    payload["object"]["title"] = page.object.title
    payload["object"]["digitised"] = page.object.digitised
    return payload


async def _build_result(identifier: str, children_offset: int, children_limit: int) -> ToolResult:
    identifier = identifier.strip()
    if not identifier:
        mark_span_error("Empty identifier", error_type="validation")
        return ToolResult(content=[types.TextContent(type="text", text="Error: identifier must not be empty (give a reference code or object id).")])

    try:
        page = await ArchiveOperations(default_http_client).get_object_page(identifier, children_offset=children_offset, children_limit=children_limit)
    except ReferenceCodeLookupError as exc:
        mark_span_error(f"Reference code lookup failed: {exc!s}")
        return ToolResult(
            content=[
                types.TextContent(
                    type="text",
                    text=f"Error: could not look up '{identifier}' right now ({exc!s}). It may still exist: retry, or pass its object id from search results instead.",
                )
            ]
        )
    except Exception as exc:
        record_span_exception(logger, exc)
        mark_span_error(f"Failed to load archival object: {exc!s}")
        return ToolResult(content=[types.TextContent(type="text", text=f"Error: failed to load archival object '{identifier}' — {exc!s}")])

    if page is None:
        mark_span_error(f"No archival object found for {identifier}", error_type="validation")
        return ToolResult(
            content=[
                types.TextContent(
                    type="text",
                    text=f"No archival object found for '{identifier}'. Check the reference code, or pass the 'Object page' link (sok.riksarkivet.se/arkiv/...) or object id from search results.",
                )
            ]
        )

    return ToolResult(content=[types.TextContent(type="text", text=format_object_page(page))], structured_content=_page_payload(page))


def register_view_tool(mcp: FastMCP) -> None:
    """Register the object-page UI resource and its tools."""

    @mcp.resource(
        uri=RESOURCE_URI,
        app=AppConfig(csp=ResourceCSP(resource_domains=["https://lbiiif.riksarkivet.se"])),  # AppConfig: pydantic populate_by_name
    )
    def get_ui_resource() -> str:
        html_path = DIST_DIR / "mcp-app.html"
        if not html_path.exists():
            msg = f"UI resource not found: {html_path}. Run 'make build-ui' from the repository root"
            raise FileNotFoundError(msg)
        return html_path.read_text(encoding="utf-8")

    @mcp.tool(
        name="view_archive_object",
        tags={"archive", "metadata", "viewer"},
        annotations={"readOnlyHint": True, "openWorldHint": True},
        app=AppConfig(resource_uri=RESOURCE_URI),  # AppConfig: pydantic populate_by_name
        description=(
            "Show the Riksarkivet object page for an archival unit — a fonds (arkiv), series (serie), volume (volym), "
            "dossier, map or other unit — rendered from live metadata. The page shows title, reference code, level, date, "
            "creator (arkivbildare), holding institution, notes, the hierarchy above it, a paged list of its contents, "
            "and image previews when it is digitised. "
            "Use it when the user asks about a specific archival unit or wants to see or open it, its contents or its "
            "place in the hierarchy, or when one unit is central to your answer. Prefer it to sending the user a "
            "sok.riksarkivet.se/arkiv/... link: the page renders right in the chat and they can browse from there. "
            "It is not needed for every unit you mention. "
            "Accepts the sok.riksarkivet.se/arkiv/... 'Object page' link from search results or an object id "
            "(yGQHHgW0hQVANqVjuw6fZ1); both are preferred, as they need no lookup. A reference code (SE/RA/310187/1) "
            "also works. The text result also summarises the metadata for you."
        ),
    )
    async def view_archive_object(
        identifier: Annotated[
            str,
            Field(description="Reference code (e.g. 'SE/RA/310187/1'), object id (e.g. 'yGQHHgW0hQVANqVjuw6fZ1') or a Riksarkivet object URL."),
        ],
    ) -> ToolResult:
        """Open the object page for an archival unit."""
        return await _build_result(identifier, 0, DEFAULT_CHILDREN_LIMIT)

    @mcp.tool(
        name="load_archive_object",
        tags={"archive", "metadata", "viewer"},
        annotations={"readOnlyHint": True, "openWorldHint": True},
        app=AppConfig(resource_uri=RESOURCE_URI, visibility=["app"]),  # AppConfig: pydantic populate_by_name
        description="Load an archival object page into the viewer (app-only: hierarchy navigation and contents paging).",
    )
    async def load_archive_object(
        identifier: Annotated[str, Field(description="Object id or reference code to load.")],
        children_offset: Annotated[int, Field(ge=0, description="Offset into the object's contents list.")] = 0,
        children_limit: Annotated[int, Field(ge=1, le=MAX_CHILDREN_LIMIT, description="Contents rows per page.")] = DEFAULT_CHILDREN_LIMIT,
    ) -> ToolResult:
        """Load an object (or another page of its contents) in place."""
        return await _build_result(identifier, children_offset, children_limit)
