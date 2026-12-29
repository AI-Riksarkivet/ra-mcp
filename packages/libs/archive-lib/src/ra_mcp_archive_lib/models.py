"""Data models for archival object pages."""

from __future__ import annotations

from pydantic import BaseModel, Field


class AgentRef(BaseModel):
    """An agent linked to an archival object: creator (arkivbildare) or holding institution."""

    id: str
    uri: str
    name: str | None = None
    reference_code: str | None = None
    date: str | None = None


class ArchiveRef(BaseModel):
    """A short reference to another archival object (ancestor or child)."""

    id: str
    title: str
    reference_code: str | None = None
    level: str | None = None
    level_label: str | None = None
    date: str | None = None
    note: str | None = None
    digitised: bool = False


class Thumbnail(BaseModel):
    """A small preview of one digitised page."""

    image_id: str
    label: str | None = None
    thumbnail_url: str
    bildvisning_url: str


class ArchiveObject(BaseModel):
    """One archival object (fonds, series, volume, ...) parsed from its JSON-LD description."""

    id: str
    uri: str
    object_type: str = Field(description="'RecordSet' (fonds, series) or 'Record' (volume, dossier, ...)")
    level: str | None = Field(None, description="ArchiveUnitType, e.g. Fonds, Series, Volume")
    level_label: str | None = Field(None, description="Swedish label for the level, e.g. Arkiv, Serie, Volym")
    reference_code: str | None = None
    extra_id: str | None = None
    name: str | None = None
    note: str | None = None
    date_start: str | None = None
    date_end: str | None = None
    parent_id: str | None = None
    part_ids: list[str] = Field(default_factory=list)
    creator_ids: list[str] = Field(default_factory=list)
    holding_archive_ids: list[str] = Field(default_factory=list)
    manifest_url: str | None = None
    representation_types: list[str] = Field(default_factory=list)

    @property
    def digitised(self) -> bool:
        return bool(self.manifest_url)

    @property
    def date(self) -> str | None:
        start, end = (self.date_start or "").strip(), (self.date_end or "").strip()
        if start and end and start != end:
            return f"{start} \u2013 {end}"
        return start or end or None

    @property
    def title(self) -> str:
        """Display title: the name when there is one; units without a name (most volumes) get level + number."""
        if self.name:
            return " \u2013 ".join(line.strip() for line in self.name.splitlines() if line.strip())
        number = self.extra_id or (self.reference_code.rsplit("/", 1)[-1] if self.reference_code else None)
        label = self.level_label or self.level or "Arkivenhet"
        return f"{label} {number}" if number else label

    def to_ref(self) -> ArchiveRef:
        return ArchiveRef(
            id=self.id,
            title=self.title,
            reference_code=self.reference_code,
            level=self.level,
            level_label=self.level_label,
            date=self.date,
            note=self.note,
            digitised=self.digitised,
        )


class ObjectLinks(BaseModel):
    """Outbound links for an object page."""

    sok: str
    json_ld: str
    rdf_xml: str
    ead: str | None = None
    manifest: str | None = None
    bildvisning: str | None = None


class ObjectPage(BaseModel):
    """Everything needed to render an archival object page."""

    object: ArchiveObject
    title: str
    date: str | None = None
    ancestors: list[ArchiveRef] = Field(default_factory=list, description="Top-down: fonds first, direct parent last")
    creators: list[AgentRef] = Field(default_factory=list)
    holding_archives: list[AgentRef] = Field(default_factory=list)
    children: list[ArchiveRef] = Field(default_factory=list)
    children_total: int = 0
    children_offset: int = 0
    children_limit: int = 0
    children_sorted: bool = Field(True, description="False when the contents are too many to sort and are listed in API order")
    thumbnails: list[Thumbnail] = Field(default_factory=list)
    image_count: int | None = None
    links: ObjectLinks
