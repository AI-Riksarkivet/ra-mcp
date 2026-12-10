# ra-mcp-archive-mcp

MCP App that renders a Riksarkivet **object page** for an archival unit — fonds
(arkiv), series (serie), volume (volym), dossier and so on — with metadata read
live from `data.riksarkivet.se`.

## MCP Tools

- **view_archive_object** (model + app): open the object page for a reference
  code (`SE/RA/310187/1`), an object id (`yGQHHgW0hQVANqVjuw6fZ1`) or a
  `sok.riksarkivet.se/arkiv/...` URL. The page shows title, level, reference
  code, date, creator, holding institution, notes, the hierarchy above it, a
  paged contents list and image thumbnails for digitised units.
- **load_archive_object** (app only): in-place navigation (breadcrumbs,
  contents rows, paging).

## UI

The page UI is a Svelte single-file app in `ui/`, built to
`src/ra_mcp_archive_mcp/dist/mcp-app.html`:

    npm install && npm run build      # or `make build-ui` from the repo root

## Standalone usage

    python -m ra_mcp_archive_mcp.server          # HTTP on port 3016
    python -m ra_mcp_archive_mcp.server --stdio   # stdio transport
