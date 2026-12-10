# ra-mcp-archive-lib

Client for Riksarkivet's linked-data description of archival objects — fonds
(arkiv), series, volumes and other units — as served at
`https://data.riksarkivet.se/archive/{id}.jsonld`.

- `ArchiveClient` fetches and parses one object (JSON-LD / RiC-O + schema.org),
  an agent (arkivbildare / arkivinstitution), and resolves a reference code
  (`SE/RA/310187/1`) to an object id via the Search API.
- `ArchiveOperations.get_object_page()` assembles everything an object page
  needs: the object, its ancestor trail, a page of its children, the creator
  and holding institution names, and a few image thumbnails.
