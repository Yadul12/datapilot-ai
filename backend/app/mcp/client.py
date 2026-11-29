"""DataPilot AI - Official MCP Client Integration Layer.

Connects the LangGraph NL2SQL workflow, API inspection endpoints, and automated tests
to the official Python MCP Server (`mcp_server`) via:
1. Official `MCPServer.list_tools()` / `MCPServer.call_tool()` protocol dispatch (used in-process & sync worker bridge).
2. Official `mcp.client.stdio.stdio_client` + `mcp.ClientSession` subprocess JSON-RPC wire transport.
Records a structured execution trace for every MCP tool invocation.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import time
from typing import Any

from mcp import ClientSession, StdioServerParameters, stdio_client
from pydantic import BaseModel, Field

from app.mcp.server import mcp_server

_mcp_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="datapilot-mcp")


class MCPToolExecutionRecord(BaseModel):
    tool_name: str
    arguments: dict[str, Any]
    transport: str = "mcp_protocol"
    status: str = "success"
    duration_ms: float
    summary: str
    output_preview: dict[str, Any] = Field(default_factory=dict)


def _extract_mcp_result_dict(res: Any) -> dict[str, Any]:
    """Extracts typed JSON payload from MCP SDK v2 CallToolResult / tuple / dict."""
    if isinstance(res, dict):
        return res
    if hasattr(res, "structured_content") and isinstance(res.structured_content, dict):
        return res.structured_content
    if isinstance(res, tuple) and len(res) > 1 and isinstance(res[1], dict):
        return res[1]

    content_blocks = (
        res.content
        if hasattr(res, "content")
        else (res[0] if isinstance(res, tuple) else res)
    )
    if isinstance(content_blocks, list):
        for block in content_blocks:
            text_val = getattr(block, "text", None)
            if text_val:
                try:
                    return json.loads(text_val)
                except Exception:
                    return {"raw": text_val}
    return {}


class DataPilotMCPClient:
    """Official MCP Client invoking tools registered on `mcp_server` and tracking traces."""

    def __init__(self, user_role: str = "executive") -> None:
        self.user_role = user_role
        self.trace: list[MCPToolExecutionRecord] = []

    async def list_tools_protocol(self) -> list[dict[str, Any]]:
        """Lists tools directly from the official MCPServer protocol interface."""
        tools = await mcp_server.list_tools()
        return [
            {
                "name": t.name,
                "description": t.description or "",
                "inputSchema": getattr(t, "input_schema", None) or getattr(t, "inputSchema", {}),
            }
            for t in tools
        ]

    async def call_tool_protocol(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Invokes a tool via the official MCPServer `call_tool` protocol handler."""
        t0 = time.perf_counter()
        try:
            res = await mcp_server.call_tool(tool_name, arguments)
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            parsed = _extract_mcp_result_dict(res)
            self._record_trace(tool_name, arguments, "mcp_protocol", "success", duration_ms, parsed)
            return parsed
        except Exception as exc:
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self._record_trace(tool_name, arguments, "mcp_protocol", "error", duration_ms, {"error": str(exc)})
            raise

    def call_tool_sync(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Synchronous bridge invoking the official async `mcp_server.call_tool` protocol handler cleanly."""
        try:
            asyncio.get_running_loop()
            # Inside an active event loop (e.g., FastAPI async handler): execute in dedicated thread event loop
            fut = _mcp_executor.submit(asyncio.run, self.call_tool_protocol(tool_name, arguments))
            return fut.result(timeout=20.0)
        except RuntimeError:
            return asyncio.run(self.call_tool_protocol(tool_name, arguments))

    async def call_tool_over_stdio(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Spawns the official `python -m app.mcp.server --transport stdio` subprocess and calls a tool over JSON-RPC stdio."""
        backend_dir = Path(__file__).resolve().parents[2]
        server_params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "app.mcp.server", "--transport", "stdio"],
            cwd=str(backend_dir),
        )
        t0 = time.perf_counter()
        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, arguments)
                duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                parsed = _extract_mcp_result_dict(result)
                self._record_trace(tool_name, arguments, "stdio_jsonrpc", "success", duration_ms, parsed)
                return parsed

    def _record_trace(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        transport: str,
        status: str,
        duration_ms: float,
        result: dict[str, Any],
    ) -> None:
        summary = f"Executed MCP tool '{tool_name}' via {transport} ({duration_ms}ms)"
        if tool_name == "get_database_schema":
            summary = f"Inspected schema for {result.get('table_count', 0)} approved warehouse tables ({duration_ms}ms)"
        elif tool_name == "get_metric_definitions":
            summary = f"Retrieved {result.get('metric_count', 0)} governed semantic metric definitions ({duration_ms}ms)"
        elif tool_name == "get_available_time_ranges":
            summary = f"Resolved warehouse date boundaries (ref {result.get('reference_date')}) ({duration_ms}ms)"
        elif tool_name == "run_readonly_query":
            summary = (
                f"Executed read-only SQL via MCP returning {result.get('row_count', 0)} rows "
                f"in {result.get('execution_time_ms', duration_ms)}ms"
            )

        preview: dict[str, Any] = {}
        for k, v in result.items():
            if k == "rows" and isinstance(v, list):
                preview["rows_sample"] = v[:2]
            elif k == "tables" and isinstance(v, dict):
                preview["table_names"] = list(v.keys())
            else:
                preview[k] = v

        self.trace.append(
            MCPToolExecutionRecord(
                tool_name=tool_name,
                arguments=arguments,
                transport=transport,
                status=status,
                duration_ms=duration_ms,
                summary=summary,
                output_preview=preview,
            )
        )
