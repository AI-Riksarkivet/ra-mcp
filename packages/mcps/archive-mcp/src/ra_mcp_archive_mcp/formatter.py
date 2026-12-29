"""Plain-text rendering of an object page for the model."""

from __future__ import annotations

from ra_mcp_archive_lib import ObjectPage


def format_object_page(page: ObjectPage) -> str:
    """Summarise an object page as markdown so the model knows what the user is looking at."""
    obj = page.object
    lines = [f"## {page.title}"]
    if obj.level_label:
        lines.append(f"**Nivå:** {obj.level_label}")
    if obj.reference_code:
        lines.append(f"**Referenskod:** {obj.reference_code}")
    if page.date:
        lines.append(f"**Datering:** {page.date}")
    if page.creators:
        lines.append("**Arkivbildare:** " + "; ".join(a.name or a.id for a in page.creators))
    if page.holding_archives:
        lines.append("**Arkivinstitution:** " + "; ".join(a.name or a.id for a in page.holding_archives))
    if obj.note:
        lines.append(f"**Anmärkning:** {obj.note}")
    if page.ancestors:
        trail = " \u203a ".join(f"{a.title} ({a.reference_code})" if a.reference_code else a.title for a in page.ancestors)
        lines.append(f"**Del av:** {trail}")
    if page.image_count:
        lines.append(f"**Digitaliserad:** {page.image_count} bilder — {page.links.bildvisning or page.links.manifest}")
    if page.children_total:
        end = page.children_offset + len(page.children)
        lines.append(f"\n**Innehåll** ({page.children_offset + 1}\u2013{end} av {page.children_total}):")
        for child in page.children:
            parts = [child.reference_code or child.id, child.title]
            if child.date:
                parts.append(child.date)
            lines.append(f"- {' · '.join(parts)} (id: {child.id})")
    lines.append(f"\nObject id: {obj.id} · Riksarkivet: {page.links.sok}")
    return "\n".join(lines)
