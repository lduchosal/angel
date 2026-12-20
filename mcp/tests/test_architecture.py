"""What angel-mcp is not allowed to be: R-MCP-1 to R-MCP-4, R-MCP-30."""

import ast
from pathlib import Path

import pytest
from fake_service import REQUEST_ID, FakeService, serving
from mcp_support import synchronous

import angel_mcp
from angel_mcp.service import Service

SOURCES = sorted(Path(angel_mcp.__file__).parent.glob("*.py"))
# Bibliothèque standard admise : ni base, ni processus, ni client réseau
# autre que httpx vers le socket du service (R-MCP-2, R-MCP-30).
ALLOWED = {
    "__future__",
    "argparse",
    "asyncio",
    "base64",
    "collections",
    "contextlib",
    "dataclasses",
    "datetime",
    "enum",
    "hashlib",
    "hmac",
    "json",
    "pathlib",
    "re",
    "secrets",
    "signal",
    "socket",
    "sys",
    "time",
    "tomllib",
    "typing",
    "angel_mcp",
    "httpx",
    "mcp",
    "starlette",
    "uvicorn",
}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


@pytest.mark.parametrize("path", SOURCES, ids=lambda path: path.name)
def test_r_mcp_1_r_mcp_30_imports(path: Path) -> None:
    imported = _imports(path)
    assert "angel_service" not in imported
    assert imported <= ALLOWED, imported - ALLOWED


@synchronous
async def test_r_mcp_2_r_mcp_30_only_the_service_socket(run_dir, monkeypatch) -> None:
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    fake = FakeService()
    socket = run_dir / "agent.sock"
    with serving(fake, socket):
        service = Service(socket, 5)
        answer = await service.call("GET", "/v1/health")
        await service.close()
    assert answer.status == 200
    assert [item.path for item in fake.received] == ["/v1/health"]


def test_r_mcp_4_nothing_that_decides(mcp) -> None:
    with mcp.http() as http:
        for path in ("approve", "reject", "challenge", "comment"):
            response = http.post(f"/client/v1/requests/{REQUEST_ID}/{path}")
            assert response.status_code in {404, 405}
        for path in ("/client/v1/login", "/client/v1/enroll", "/api/login"):
            assert http.post(path).status_code in {404, 405}
    assert mcp.fake.received == []


@synchronous
async def test_r_mcp_3_security_rules_left_to_the_service(mcp) -> None:
    arguments = {
        "task": "1400",
        "reason": "r",
        "template": "modèle-inconnu",
        "limit": ["*"],
        "extra_vars": {"ansible_become": True, "x": "{{ lookup('env', 'HOME') }}"},
    }
    async with mcp.client() as client:
        result = await client.call_tool("sema_run", arguments)
    assert not result.is_error
    (sent,) = mcp.fake.received
    assert sent.body["run"]["extra_vars"] == arguments["extra_vars"]
    assert sent.body["run"]["template"] == "modèle-inconnu"
