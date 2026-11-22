"""MCP stdio transport for stronghold-mcp (optional dependency)."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Mapping
from contextlib import AsyncExitStack
from typing import Any

from ..errors import StrongholdTransportError


class McpToolTransport:
    """Start a stdio MCP server and expose a minimal tool-call surface."""

    def __init__(
        self,
        command: str,
        args: list[str] | None = None,
        *,
        env: Mapping[str, str] | None = None,
        timeout_s: float = 30.0,
    ) -> None:
        self.command = command
        self.args = list(args or [])
        self.env = dict(env or {})
        self.timeout_s = timeout_s
        self._stack: AsyncExitStack | None = None
        self._session: Any = None

    async def __aenter__(self) -> McpToolTransport:
        await self.connect()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.close()

    async def connect(self) -> None:
        if self._session is not None:
            return
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError as exc:
            raise StrongholdTransportError(
                'MCP 依赖未安装；执行 `pip install -e ".[sandbox]"` 后重试'
            ) from exc

        merged_env = os.environ.copy()
        merged_env.update(self.env)
        params = StdioServerParameters(
            command=self.command,
            args=self.args,
            env=merged_env,
        )
        self._stack = AsyncExitStack()
        try:
            read_stream, write_stream = await self._stack.enter_async_context(stdio_client(params))
            self._session = await self._stack.enter_async_context(
                ClientSession(read_stream, write_stream)
            )
            await self._session.initialize()
        except Exception as exc:
            await self.close()
            raise StrongholdTransportError(f"无法启动 stronghold-mcp：{exc}") from exc

    async def list_tools(self) -> list[str]:
        if self._session is None:
            raise StrongholdTransportError("MCP transport is not connected")
        try:
            result = await asyncio.wait_for(self._session.list_tools(), timeout=self.timeout_s)
        except TimeoutError as exc:
            raise StrongholdTransportError("MCP list_tools timed out") from exc
        return [tool.name for tool in result.tools]

    async def call_tool(self, name: str, arguments: Mapping[str, Any]) -> Any:
        if self._session is None:
            raise StrongholdTransportError("MCP transport is not connected")
        try:
            result = await asyncio.wait_for(
                self._session.call_tool(name, dict(arguments)),
                timeout=self.timeout_s,
            )
        except TimeoutError as exc:
            raise StrongholdTransportError(f"MCP tool {name} timed out") from exc
        payload = _extract_result(result)
        if getattr(result, "isError", False) and not (
            isinstance(payload, Mapping) and "ok" in payload
        ):
            raise StrongholdTransportError(f"MCP tool {name} returned an error: {payload}")
        return payload

    async def close(self) -> None:
        if self._stack is not None:
            await self._stack.aclose()
        self._stack = None
        self._session = None


def _extract_result(result: Any) -> Any:
    for attribute in ("structuredContent", "structured_content"):
        structured = getattr(result, attribute, None)
        if structured is not None:
            return structured

    texts: list[str] = []
    for item in getattr(result, "content", None) or []:
        text = getattr(item, "text", None)
        if text is not None:
            texts.append(str(text))
    if not texts:
        return {"isError": bool(getattr(result, "isError", False))}
    if len(texts) == 1:
        return _parse_json(texts[0])
    return [_parse_json(text) for text in texts]


def _parse_json(text: str) -> Any:
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return text
