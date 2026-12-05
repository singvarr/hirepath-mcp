import pytest
from mcp import Client

pytestmark = pytest.mark.anyio


async def test_ping_echoes_user_message(client: Client) -> None:
    result = await client.call_tool("ping", {"message": "hello"})

    assert not result.is_error
    assert result.structured_content is not None
    assert result.structured_content["message"] == "hello"
    assert result.structured_content["database_ok"] is True


async def test_ping_without_message_returns_default(client: Client) -> None:
    result = await client.call_tool("ping", {})

    assert not result.is_error
    assert result.structured_content is not None
    assert result.structured_content["message"] == "pong"
    assert result.structured_content["database_ok"] is True
