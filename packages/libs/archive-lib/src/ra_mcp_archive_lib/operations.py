"""Assemble an archival object page: object, ancestor trail, children, agents and thumbnails."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Literal
from urllib.parse import quote

from ra_mcp_common.http_client import HTTPClient
from ra_mcp_common.telemetry import get_tracer
from ra_mcp_iiif_lib.client import IIIFClient

from .client import ArchiveClient
from .config import (
    ARCHIVE_DATA_BASE_URL,
    BILDVISNING_URL,
    CACHE_MAX_ENTRIES,
    CACHE_TTL_SECONDS,
    CHILD_FETCH_CONCURRENCY,
    DEFAULT_CHILDREN_LIMIT,
    DEFAULT_THUMBNAILS,
    MAX_ANCESTOR_DEPTH,
    MAX_CHILDREN_LIMIT,
    OAI_PMH_URL,
    SOK_ARKIV_URL,
    SORT_CHILDREN_MAX,
)
from .models import AgentRef, ArchiveObject, ArchiveRef, ObjectLinks, ObjectPage, Thumbnail


logger = logging.getLogger("ra_mcp.archive.operations")
_tracer = get_tracer("ra_mcp.archive_operations")

_OBJECT_ID_RE = re.compile(r"^[A-Za-z0-9]{16,32}$")
_URL_ID_RE = re.compile(r"riksarkivet\.se/(?:archive|arkiv)/([A-Za-z0-9]{16,32})")
_IMAGE_ID_RE = re.compile(r"!([A-Za-z0-9_]+?)(?:/|$)")

IdentifierKind = Literal["id", "reference_code"]


def normalize_identifier(identifier: str) -> tuple[IdentifierKind, str]:
    """Classify user input as an object id or a reference code.

    Accepts a bare object id (``yGQHHgW0hQVANqVjuw6fZ1``), a data.riksarkivet.se or
    sok.riksarkivet.se/arkiv URL, or a reference code (``SE/RA/310187/1``).
    """
    value = identifier.strip()
    match = _URL_ID_RE.search(value)
    if match:
        return "id", match.group(1)
    if _OBJECT_ID_RE.match(value) and not value.isdigit():
        return "id", value
    return "reference_code", " ".join(value.split())


def _thumbnail_url(image_url: str, size: int = 240) -> str:
    """Turn a IIIF full-size image URL into a bounded thumbnail URL."""
    return re.sub(r"/full/[^/]+/", f"/full/!{size},{size}/", image_url, count=1)


def natural_key(value: str | None) -> tuple:
    """Sort key that orders 'SE/RA/1/2' before 'SE/RA/1/10'."""
    parts = re.split(r"(\d+)", (value or "").casefold())
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in parts if p)


def _image_id(canvas_id: str, image_url: str) -> str:
    for source in (canvas_id, image_url):
        match = _IMAGE_ID_RE.search(source)
        if match:
            return match.group(1)
    return ""


class _TTLCache:
    def __init__(self, ttl: float, max_entries: int):
        self.ttl = ttl
        self.max_entries = max_entries
        self._data: dict[str, tuple[float, object]] = {}

    def get(self, key: str) -> object | None:
        entry = self._data.get(key)
        if entry is None:
            return None
        stored_at, value = entry
        if time.monotonic() - stored_at > self.ttl:
            self._data.pop(key, None)
            return None
        return value

    def set(self, key: str, value: object) -> None:
        if len(self._data) >= self.max_entries:
            # Drop the oldest entry (dicts keep insertion order).
            self._data.pop(next(iter(self._data)), None)
        self._data[key] = (time.monotonic(), value)


_object_cache = _TTLCache(CACHE_TTL_SECONDS, CACHE_MAX_ENTRIES)


class ArchiveOperations:
    """Builds :class:`ObjectPage` instances for the object-page viewer."""

    def __init__(self, http_client: HTTPClient):
        self.client = ArchiveClient(http_client)
        self.iiif = IIIFClient(http_client)

    async def resolve_id(self, identifier: str) -> str | None:
        kind, value = normalize_identifier(identifier)
        if kind == "id":
            return value
        return await self.client.resolve_reference_code(value)

    async def get_object(self, object_id: str) -> ArchiveObject | None:
        cached = _object_cache.get(f"obj:{object_id}")
        if isinstance(cached, ArchiveObject):
            return cached
        obj = await self.client.fetch_object(object_id)
        if obj is not None:
            _object_cache.set(f"obj:{object_id}", obj)
        return obj

    async def get_object_page(
        self,
        identifier: str,
        children_offset: int = 0,
        children_limit: int = DEFAULT_CHILDREN_LIMIT,
        thumbnails: int = DEFAULT_THUMBNAILS,
    ) -> ObjectPage | None:
        """Build the page for an object id, URL or reference code. Returns None when not found."""
        with _tracer.start_as_current_span("ArchiveOperations.get_object_page", attributes={"archive.identifier": identifier}) as span:
            object_id = await self.resolve_id(identifier)
            if not object_id:
                span.set_attribute("archive.result", "unresolved")
                return None
            obj = await self.get_object(object_id)
            if obj is None:
                span.set_attribute("archive.result", "not_found")
                return None

            children_limit = max(1, min(children_limit, MAX_CHILDREN_LIMIT))
            children_offset = max(0, min(children_offset, max(len(obj.part_ids) - 1, 0)))

            ancestor_objs, (children, children_sorted), (thumbs, image_count) = await asyncio.gather(
                self._ancestors(obj),
                self._children(obj, children_offset, children_limit),
                self._thumbnails(obj, thumbnails),
            )

            # Volumes and series usually inherit creator / holding institution from their fonds.
            creator_ids = obj.creator_ids or next((a.creator_ids for a in reversed(ancestor_objs) if a.creator_ids), [])
            holding_ids = obj.holding_archive_ids or next((a.holding_archive_ids for a in reversed(ancestor_objs) if a.holding_archive_ids), [])
            creators, holding = await asyncio.gather(self._agents(creator_ids), self._agents(holding_ids))

            span.set_attribute("archive.level", obj.level or "")
            span.set_attribute("archive.children_total", len(obj.part_ids))
            return ObjectPage(
                object=obj,
                title=obj.title,
                date=obj.date,
                ancestors=[a.to_ref() for a in ancestor_objs],
                creators=creators,
                holding_archives=holding,
                children=children,
                children_total=len(obj.part_ids),
                children_offset=children_offset,
                children_limit=children_limit,
                children_sorted=children_sorted,
                thumbnails=thumbs,
                image_count=image_count,
                links=self._links(obj),
            )

    async def _ancestors(self, obj: ArchiveObject) -> list[ArchiveObject]:
        """Walk up the isPartOf chain, root first. Stops at the first parent that is missing or fails to load."""
        chain: list[ArchiveObject] = []
        seen = {obj.id}
        parent_id = obj.parent_id
        while parent_id and parent_id not in seen and len(chain) < MAX_ANCESTOR_DEPTH:
            seen.add(parent_id)
            try:
                parent = await self.get_object(parent_id)
            except Exception as e:
                # The object itself loaded; show it with a shorter trail rather than fail the page.
                logger.warning("Failed to fetch ancestor %s of %s: %s", parent_id, obj.id, e)
                break
            if parent is None:
                break
            chain.append(parent)
            parent_id = parent.parent_id
        chain.reverse()
        return chain

    async def _ordered_part_ids(self, obj: ArchiveObject) -> tuple[list[str], bool]:
        """Part ids sorted by reference code, or in API order when there are too many to sort."""
        if len(obj.part_ids) <= 1:
            return obj.part_ids, True
        if len(obj.part_ids) > SORT_CHILDREN_MAX:
            return obj.part_ids, False
        cached = _object_cache.get(f"order:{obj.id}")
        if isinstance(cached, list):
            return [str(i) for i in cached], True
        semaphore = asyncio.Semaphore(CHILD_FETCH_CONCURRENCY)

        async def fetch(child_id: str) -> ArchiveObject | None:
            async with semaphore:
                return await self.get_object(child_id)

        results = await asyncio.gather(*(fetch(i) for i in obj.part_ids), return_exceptions=True)
        codes = {i: r.reference_code if isinstance(r, ArchiveObject) else None for i, r in zip(obj.part_ids, results, strict=True)}
        ordered = sorted(obj.part_ids, key=lambda i: natural_key(codes[i] or "\uffff" + i))
        _object_cache.set(f"order:{obj.id}", ordered)
        return ordered, True

    async def _children(self, obj: ArchiveObject, offset: int, limit: int) -> tuple[list[ArchiveRef], bool]:
        ordered, is_sorted = await self._ordered_part_ids(obj)
        ids = ordered[offset : offset + limit]
        if not ids:
            return [], is_sorted
        results = await asyncio.gather(*(self.get_object(i) for i in ids), return_exceptions=True)
        refs: list[ArchiveRef] = []
        for child_id, child in zip(ids, results, strict=True):
            if isinstance(child, ArchiveObject):
                refs.append(child.to_ref())
            else:
                if isinstance(child, BaseException):
                    logger.warning("Failed to fetch child %s: %s", child_id, child)
                refs.append(ArchiveRef(id=child_id, title=child_id))
        return refs, is_sorted

    async def _agents(self, agent_ids: list[str]) -> list[AgentRef]:
        if not agent_ids:
            return []
        agents: list[AgentRef] = []
        missing: list[str] = []
        for agent_id in agent_ids:
            cached = _object_cache.get(f"agent:{agent_id}")
            if isinstance(cached, AgentRef):
                agents.append(cached)
            else:
                missing.append(agent_id)
        fetched = await asyncio.gather(*(self.client.fetch_agent(a) for a in missing))
        for agent in fetched:
            if agent.name:
                _object_cache.set(f"agent:{agent.id}", agent)
        by_id = {a.id: a for a in [*agents, *fetched]}
        return [by_id[a] for a in agent_ids if a in by_id]

    async def _thumbnails(self, obj: ArchiveObject, count: int) -> tuple[list[Thumbnail], int | None]:
        if not obj.manifest_url or count <= 0:
            return [], None
        manifest = await self.iiif.fetch_manifest(obj.manifest_url)
        if manifest is None:
            return [], None
        thumbs: list[Thumbnail] = []
        for canvas in manifest.canvases[:count]:
            if not canvas.image_url:
                continue
            image_id = _image_id(canvas.id, canvas.image_url)
            thumbs.append(
                Thumbnail(
                    image_id=image_id,
                    label=canvas.label,
                    thumbnail_url=_thumbnail_url(canvas.image_url),
                    bildvisning_url=f"{BILDVISNING_URL}/{image_id}" if image_id else "",
                )
            )
        return thumbs, len(manifest.canvases)

    @staticmethod
    def _links(obj: ArchiveObject) -> ObjectLinks:
        bildvisning = None
        if obj.manifest_url:
            match = _IMAGE_ID_RE.search(obj.manifest_url)
            if match:
                bildvisning = f"{BILDVISNING_URL}/{match.group(1)}"
        ead = None
        if obj.reference_code:
            ead = f"{OAI_PMH_URL}?verb=GetRecord&identifier={quote(obj.reference_code, safe='/')}&metadataPrefix=oai_ra_ead"
        return ObjectLinks(
            sok=f"{SOK_ARKIV_URL}/{obj.id}",
            json_ld=f"{ARCHIVE_DATA_BASE_URL}/{obj.id}.jsonld",
            rdf_xml=f"{ARCHIVE_DATA_BASE_URL}/{obj.id}.rdfxml",
            ead=ead,
            manifest=obj.manifest_url,
            bildvisning=bildvisning,
        )
