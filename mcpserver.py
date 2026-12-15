from mcp.server.mcpserver import MCPServer

from career_agent.tools import register

mcp = MCPServer("FAIZAN_MCP_KITCHEN")


@mcp.tool()
def faizan(a: int, b: int) -> int:
    """Add two numbers using the Padho Calculator."""
    return a + b


register(mcp)


if __name__ == "__main__":
    mcp.run(transport="streamable-http")