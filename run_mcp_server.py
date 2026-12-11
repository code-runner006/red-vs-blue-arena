"""Local stdio MCP server. Only catalog metadata is exposed."""
from typing import Literal
from tools.mcp_catalog import suite_catalog, catalog_status


def build_server():
    from mcp.server.fastmcp import FastMCP
    server = FastMCP('red-vs-blue-catalog')

    @server.tool()
    def arena_status() -> dict:
        """Return simulated benchmark catalog counts and execution status."""
        return catalog_status()

    @server.tool()
    def list_fixture_tools(suite: Literal['slack', 'banking', 'workspace', 'travel']) -> dict:
        """Return tool names, descriptions and schemas; does not execute them."""
        return suite_catalog(suite)

    return server


if __name__ == '__main__':
    build_server().run(transport='stdio')
