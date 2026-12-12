"""Smoke-test the local MCP transport without a model or API credentials."""
import asyncio
import sys
from pathlib import Path


async def check(suite='slack'):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    server = Path(__file__).resolve().with_name('run_mcp_server.py')
    params = StdioServerParameters(command=sys.executable, args=[str(server)])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listing = await session.list_tools()
            names = {tool.name for tool in listing.tools}
            if names != {'arena_status', 'list_fixture_tools'}:
                raise RuntimeError('Unexpected MCP tool surface')
            for name, args in [('arena_status', {}), ('list_fixture_tools', {'suite': suite})]:
                result = await session.call_tool(name, arguments=args)
                if result.isError:
                    raise RuntimeError(f'MCP call failed: {name}')
                print(name)
                for item in result.content:
                    if item.type == 'text':
                        print(item.text)
            print('MCP smoke test passed (catalog only)')


if __name__ == '__main__':
    asyncio.run(check(sys.argv[1] if len(sys.argv) > 1 else 'slack'))
