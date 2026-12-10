"""FastMCP server definition for the archival object-page viewer."""

from fastmcp import FastMCP

from .view_tool import register_view_tool


archive_mcp = FastMCP(
    name="ra-archive-mcp",
    instructions=(
        "Render Riksarkivet archival object pages — fonds (arkiv), series (serie), volumes (volym) and other "
        "archival units — with their metadata read live from Riksarkivet's linked-data API. "
        "Use view_archive_object when the user asks about a specific archival unit, wants to see its details or "
        "where it sits in the hierarchy, or when one unit is central to your answer. Prefer it to sending the user a "
        "sok.riksarkivet.se/arkiv/... link: the page renders in the chat. It shows the object page: "
        "title, reference code, date, creator, holding institution, notes, the hierarchy, contents and image "
        "previews. There is no need to open a page for every unit you mention. Pass the sok.riksarkivet.se/arkiv/... "
        "link (the 'Object page' link in search results) or an object id when you have one; a reference code works too "
        "but needs an extra lookup."
    ),
)

register_view_tool(archive_mcp)
