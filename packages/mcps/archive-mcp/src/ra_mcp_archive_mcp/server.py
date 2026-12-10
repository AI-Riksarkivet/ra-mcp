"""Standalone dev server for the archive object-page MCP.

python -m ra_mcp_archive_mcp.server
python -m ra_mcp_archive_mcp.server --stdio
"""

from ra_mcp_common.dev_server import run_dev_server

from .tools import archive_mcp


def main() -> None:
    run_dev_server(archive_mcp, description="Archive Object Page MCP Server", default_port=3016)


if __name__ == "__main__":
    main()
