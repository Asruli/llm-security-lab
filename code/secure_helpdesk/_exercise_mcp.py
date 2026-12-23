"""Helper kecil untuk Latihan T4 di web: panggil 1 tool MCP stdio lalu keluar.

Dipanggil dari lab/spotcheck_server.py sebagai subprocess:
    python src/_exercise_mcp.py <tool_name> '<json_arguments>'
"""
from __future__ import annotations

import anyio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402


async def _run(tool_name: str, arguments: dict) -> str:
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "src" / "mcp_server.py")],
        cwd=str(ROOT),
    )
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            if tool_name == "__list_tools__":
                listed = await session.list_tools()
                out = []
                for t in listed.tools:
                    out.append({
                        "name": t.name,
                        "description": t.description,
                        "inputSchema": t.inputSchema,
                    })
                return json.dumps(out, ensure_ascii=False)
            result = await session.call_tool(tool_name, arguments)
            chunks = []
            for item in result.content:
                text = getattr(item, "text", None)
                if text is not None:
                    chunks.append(text)
            return "\n".join(chunks) if chunks else ""


def main() -> None:
    if len(sys.argv) < 3:
        print("usage: _exercise_mcp.py <tool_name> <json_args>", file=sys.stderr)
        sys.exit(2)
    tool_name = sys.argv[1]
    arguments = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
    output = anyio.run(_run, tool_name, arguments)
    print(output)


if __name__ == "__main__":
    main()
