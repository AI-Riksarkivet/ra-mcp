"""Client for Riksarkivet's linked-data descriptions of archival objects.

Each archival object (fonds, series, volume, ...) is published as JSON-LD at
``https://data.riksarkivet.se/archive/{id}.jsonld`` using RiC-O and schema.org
terms. The document is a flat ``@graph``: the object node plus helper nodes
(identifiers, dates, instantiations, relations) referenced by ``@id``.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import cast

from opentelemetry.trace import StatusCode

from ra_mcp_common.http_client import HTTPClient
from ra_mcp_common.telemetry import get_tracer, record_span_exception

from .config import (
    AGENT_DATA_BASE_URL,
    ARCHIVE_DATA_BASE_URL,
    LEVEL_LABELS_SV,
    REFERENCE_CODE_FACETS,
    REFERENCE_CODE_LOOKUP_LIMIT,
    REFERENCE_CODE_LOOKUP_TIMEOUT,
    REQUEST_TIMEOUT,
    SEARCH_API_URL,
)
from .models import AgentRef, ArchiveObject


logger = logging.getLogger("ra_mcp.archive.client")
_tracer = get_tracer("ra_mcp.archive.client")

_ARCHIVE_URI_PREFIX = "http://data.riksarkivet.se/archive/"
_EXTRA_ID_TYPE = "IdentifierType/ExtraId"
_REFERENCE_CODE_SEPARATORS = re.compile(r"[\s:]+")


JsonNode = dict[str, object]


def _as_list(value: object) -> list[object]:
    if value is None:
        return []
    return cast("list[object]", value) if isinstance(value, list) else [value]


def _ref_ids(value: object) -> list[str]:
    """``{"@id": ...}`` or a list of them -> list of URIs."""
    ids: list[str] = []
    for v in _as_list(value):
        if isinstance(v, dict):
            ref = cast("JsonNode", v).get("@id")
            if isinstance(ref, str):
                ids.append(ref)
    return ids


def _first_ref(value: object) -> str | None:
    ids = _ref_ids(value)
    return ids[0] if ids else None


def _first_text(value: object) -> str | None:
    for v in _as_list(value):
        if isinstance(v, dict):
            v = cast("JsonNode", v).get("@value")
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _last_segment(uri: str) -> str:
    return uri.rstrip("/").rsplit("/", 1)[-1].split("#", 1)[0]


def _graph_nodes(doc: dict) -> list[dict]:
    graph = doc.get("@graph")
    if isinstance(graph, list):
        return [n for n in graph if isinstance(n, dict)]
    return [doc]


def parse_archive_object(doc: dict, object_id: str | None = None) -> ArchiveObject | None:
    """Parse a JSON-LD document from ``/archive/{id}.jsonld`` into an :class:`ArchiveObject`.

    Returns None when the document has no archival object node.
    """
    nodes = _graph_nodes(doc)
    by_id = {n.get("@id"): n for n in nodes if n.get("@id")}

    main = by_id.get(f"{_ARCHIVE_URI_PREFIX}{object_id}") if object_id else None
    if main is None:
        main = next((n for n in nodes if "#" not in str(n.get("@id", "")) and str(n.get("@id", "")).startswith(_ARCHIVE_URI_PREFIX)), None)
    if main is None:
        return None

    uri = str(main["@id"])
    types = _as_list(main.get("@type"))
    object_type = "RecordSet" if "rico:RecordSet" in types else "Record"

    level_uri = _first_ref(main.get("schema:additionalType")) or _first_ref(main.get("rico:hasContentOfType"))
    level = _last_segment(level_uri) if level_uri else None

    extra_id = None
    for ident_uri in _ref_ids(main.get("rico:hasOrHadIdentifier")):
        ident = by_id.get(ident_uri, {})
        ident_type = _first_ref(ident.get("rico:hasIdentifierType")) or ""
        if ident_type.endswith(_EXTRA_ID_TYPE):
            extra_id = _first_text(ident.get("rico:textualValue"))

    date_start = date_end = None
    for date_uri in _ref_ids(main.get("dct:coverage")) or _ref_ids(main.get("rico:isAssociatedWithDate")):
        date_node = by_id.get(date_uri, {})
        textual = [t for t in _as_list(date_node.get("rico:textualValue")) if isinstance(t, str)]
        date_start = _first_text(date_node.get("schema:startDate")) or (textual[0].strip() or None if textual else None)
        date_end = _first_text(date_node.get("schema:endDate")) or (textual[1].strip() or None if len(textual) > 1 else None)
        break

    representation_types = []
    for inst_uri in _ref_ids(main.get("rico:hasInstantiation")):
        rep = _first_ref(by_id.get(inst_uri, {}).get("rico:hasRepresentationType"))
        if rep:
            representation_types.append(_last_segment(rep))

    parent_uri = _first_ref(main.get("schema:isPartOf"))

    return ArchiveObject(
        id=_last_segment(uri),
        uri=uri,
        object_type=object_type,
        level=level,
        level_label=LEVEL_LABELS_SV.get(level, level) if level else None,
        reference_code=_first_text(main.get("schema:identifier")),
        extra_id=extra_id,
        name=_first_text(main.get("schema:name")) or _first_text(main.get("rico:name")),
        note=_first_text(main.get("skos:note")) or _first_text(main.get("rico:descriptiveNote")),
        date_start=date_start,
        date_end=date_end,
        parent_id=_last_segment(parent_uri) if parent_uri else None,
        part_ids=[_last_segment(u) for u in _ref_ids(main.get("schema:hasPart"))],
        creator_ids=[_last_segment(u) for u in _ref_ids(main.get("schema:creator"))],
        holding_archive_ids=[_last_segment(u) for u in _ref_ids(main.get("schema:holdingArchive"))],
        manifest_url=_first_ref(main.get("schema:image")),
        representation_types=representation_types,
    )


def parse_agent(doc: dict, agent_id: str) -> AgentRef:
    """Parse a JSON-LD document from ``/agent/{id}.jsonld`` into an :class:`AgentRef`."""
    node = next((n for n in _graph_nodes(doc) if str(n.get("@id", "")).endswith(agent_id)), doc)
    start = _first_text(node.get("schema:startDate"))
    end = _first_text(node.get("schema:endDate"))
    date = f"{start or ''} \u2013 {end or ''}".strip() if (start or end) else None
    return AgentRef(
        id=agent_id,
        uri=f"http://data.riksarkivet.se/agent/{agent_id}",
        name=_first_text(node.get("schema:name")),
        reference_code=_first_text(node.get("schema:identifier")),
        date=date,
    )


def _normalize_code(code: str) -> str:
    return " ".join(code.split()).casefold()


class ReferenceCodeLookupError(Exception):
    """The Search API failed or timed out, so it is unknown whether the reference code exists."""


def reference_code_query_text(reference_code: str) -> str:
    """Free-text form of a reference code for the Search API.

    The API tokenizes reference codes on whitespace and colons, so a single quoted phrase
    containing either finds nothing ("SE/RA/420422/01/E VI a 3 aa", "SE/MSA/AA002101/A:I").
    Each piece is quoted on its own instead; an unquoted query would also find these codes,
    but short pieces ("SE", "RA", "I") match millions of records and take 5-30 s.
    """
    return " ".join(f'"{piece}"' for piece in _REFERENCE_CODE_SEPARATORS.split(reference_code) if piece)


class ArchiveClient:
    """Fetches archival objects and agents from data.riksarkivet.se."""

    def __init__(self, http_client: HTTPClient):
        self.http_client = http_client

    async def fetch_object(self, object_id: str) -> ArchiveObject | None:
        """Fetch and parse one archival object. Returns None when it does not exist."""
        url = f"{ARCHIVE_DATA_BASE_URL}/{object_id}.jsonld"
        with _tracer.start_as_current_span("ArchiveClient.fetch_object", attributes={"archive.object_id": object_id}) as span:
            try:
                doc = await self.http_client.get_json(url, timeout=REQUEST_TIMEOUT)
            except Exception as e:
                if _is_not_found(e):
                    span.set_attribute("archive.result", "not_found")
                    return None
                span.set_status(StatusCode.ERROR, f"{type(e).__name__}: {e}")
                record_span_exception(logger, e)
                raise
            obj = parse_archive_object(doc, object_id)
            span.set_attribute("archive.result", "found" if obj else "unparseable")
            return obj

    async def fetch_agent(self, agent_id: str) -> AgentRef:
        """Fetch an agent's name. Falls back to a bare reference (no name) on failure."""
        url = f"{AGENT_DATA_BASE_URL}/{agent_id}.jsonld"
        try:
            doc = await self.http_client.get_json(url, timeout=REQUEST_TIMEOUT)
        except Exception as e:
            logger.warning("Failed to fetch agent %s: %s", agent_id, e)
            return AgentRef(id=agent_id, uri=f"http://data.riksarkivet.se/agent/{agent_id}")
        return parse_agent(doc, agent_id)

    async def resolve_reference_code(self, reference_code: str) -> str | None:
        """Find the object id for a reference code such as ``SE/RA/310187/1`` via the Search API.

        Returns None when no archival object has exactly this code. Raises
        :class:`ReferenceCodeLookupError` when the lookup timed out or every query failed,
        so callers can tell "does not exist" from "could not check".
        """
        with _tracer.start_as_current_span("ArchiveClient.resolve_reference_code", attributes={"archive.reference_code": reference_code}) as span:
            wanted = _normalize_code(reference_code)
            text = reference_code_query_text(reference_code)
            tasks = [asyncio.create_task(self._find_in_facet(text, facet, wanted)) for facet in REFERENCE_CODE_FACETS]
            errors: list[BaseException] = []
            try:
                async with asyncio.timeout(REFERENCE_CODE_LOOKUP_TIMEOUT):
                    for next_done in asyncio.as_completed(tasks):
                        try:
                            object_id = await next_done
                        except Exception as e:
                            errors.append(e)
                            continue
                        if object_id:
                            span.set_attribute("archive.result", "found")
                            return object_id
            except TimeoutError as e:
                span.set_status(StatusCode.ERROR, "TimeoutError: reference code lookup")
                span.set_attribute("archive.result", "timeout")
                raise ReferenceCodeLookupError(f"Looking up {reference_code} timed out after {REFERENCE_CODE_LOOKUP_TIMEOUT} s") from e
            finally:
                for task in tasks:
                    task.cancel()

            if errors:
                span.set_status(StatusCode.ERROR, f"{type(errors[0]).__name__}: {errors[0]}")
                record_span_exception(logger, errors[0])
                span.set_attribute("archive.result", "error")
                raise ReferenceCodeLookupError(f"Search API failed while looking up {reference_code}: {errors[0]}") from errors[0]
            span.set_attribute("archive.result", "not_found")
            return None

    async def _find_in_facet(self, text: str, facet: str, wanted: str) -> str | None:
        params: dict[str, str | int] = {"text": text, "facet": facet, "limit": REFERENCE_CODE_LOOKUP_LIMIT}
        data = await self.http_client.get_json(SEARCH_API_URL, params=params, timeout=REFERENCE_CODE_LOOKUP_TIMEOUT)
        for item in data.get("items", []):
            code = (item.get("metadata") or {}).get("referenceCode")
            if code and _normalize_code(code) == wanted:
                return item.get("id")
        return None


def _is_not_found(error: Exception) -> bool:
    response = getattr(error, "response", None)
    return getattr(response, "status_code", None) == 404
