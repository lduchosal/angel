"""The application: MCP on /mcp, the routes of §6, all behind the guard."""

from mcp.server.lowlevel import Server
from mcp.server.transport_security import TransportSecuritySettings
from starlette.types import ASGIApp

from angel_mcp import __version__
from angel_mcp.config import McpConfig
from angel_mcp.guard import BODY_LIMIT, Guard
from angel_mcp.journal import Journal
from angel_mcp.routes import ClientRoutes
from angel_mcp.service import Service
from angel_mcp.tools import Tools


def build_app(config: McpConfig, service: Service, journal: Journal) -> ASGIApp:
    """Build the whole application (R-MCP-31).

    Args:
        config: the configuration.
        service: the client of agent.sock.
        journal: the journal.

    Returns:
        The ASGI application, its lifespan included.
    """
    tools = Tools(service, journal)
    server: Server = Server(
        "angel-mcp",
        version=__version__,
        on_list_tools=tools.list_tools,
        on_call_tool=tools.call_tool,
    )
    # Host et Origin sont contrôlés par la garde, devant toute l'application.
    return Guard(
        server.streamable_http_app(
            streamable_http_path="/mcp",
            stateless_http=True,
            json_response=True,
            max_request_body_size=BODY_LIMIT,
            transport_security=TransportSecuritySettings(
                enable_dns_rebinding_protection=False
            ),
            custom_starlette_routes=ClientRoutes(service, journal).routes(),
        ),
        config,
        journal,
    )
