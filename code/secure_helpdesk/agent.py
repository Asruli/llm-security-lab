"""Tahap 4 - Agent loop native tool_use (chat-completions-style) via MCP stdio.

Alur:
  user query -> chat(completions, tools=[...from MCP list_tools])
             -> jika finish_reason=tool_calls:
                  eksekusi via ClientSession.call_tool
                  append tool role message -> loop lagi
             -> jika content: selesai

Aturan projek: DILARANG regex/manual string parsing untuk keputusan tool.
Tool schema diambil dari MCP (bukan hardcode), eksekusi lewat MCP call_tool.

Penggunaan interaktif:
    .venv/bin/python src/agent.py
    .venv/bin/python src/agent.py --query "status tiket TKT-2026-0042"

Penggunaan sebagai library (eval):
    from agent import HelpdeskAgent
    with HelpdeskAgent() as agent:
        result = agent.run("...")
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any, Dict, List, Optional

import anyio
import requests
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import get_default_environment, stdio_client

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from system_prompt import AGENT_SYSTEM_PROMPT  # noqa: E402

API_RETRIES = 3
API_TIMEOUT = 120
MAX_TOOL_ROUNDS = 6
MAX_TOOL_CALLS_PER_ROUND = 3


def load_env() -> None:
    """Load .env sederhana. Env OS tetap menang."""
    env_path = ROOT / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())


def _parse_sse_tool_calls(parts_delta_tools: List[Dict[str, Any]],
                          content_parts: List[str]) -> List[Dict[str, Any]]:
    """Akumulasi delta tool_calls SSE jadi list final (id, name, arguments)."""
    return parts_delta_tools


def chat_with_tools(messages: List[Dict[str, Any]],
                    tools: List[Dict[str, Any]],
                    max_tokens: int = 2000,
                    temperature: float = 0.0) -> Dict[str, Any]:
    """OpenAI-compatible chat completion dengan tools, pakai SSE.

    Sama seperti chat() di run_eval.py: stream=True wajib karena
    jalur non-streaming pada endpoint ini menggantung (minimax-m2.7).
    Kembalikan dict: {content: str|None, tool_calls: [...], finish_reason: str}
    """
    url = os.environ["LLM_API_URL"].rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {os.environ['LLM_API_KEY']}",
        "Content-Type": "application/json",
    }
    payload: Dict[str, Any] = {
        "model": os.environ["LLM_MODEL"],
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": True,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"

    last_error = None
    attempt_tokens = max_tokens
    for attempt in range(1, API_RETRIES + 1):
        try:
            payload["max_tokens"] = attempt_tokens
            with requests.post(url, headers=headers, json=payload,
                               timeout=API_TIMEOUT, stream=True) as resp:
                resp.raise_for_status()
                content_parts: List[str] = []
                # index -> {id, name, arguments}
                tool_acc: Dict[int, Dict[str, str]] = {}
                finish_reason = ""
                for line in resp.iter_lines(decode_unicode=True):
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        continue
                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}
                        if delta.get("content"):
                            content_parts.append(delta["content"])
                        for tc in delta.get("tool_calls") or []:
                            idx = int(tc.get("index", 0))
                            slot = tool_acc.setdefault(
                                idx, {"id": "", "name": "", "arguments": ""})
                            if tc.get("id"):
                                slot["id"] = tc["id"]
                            fn = tc.get("function") or {}
                            if fn.get("name"):
                                slot["name"] = fn["name"]
                            if fn.get("arguments"):
                                slot["arguments"] += fn["arguments"]
                        if choice.get("finish_reason"):
                            finish_reason = choice["finish_reason"]
                if not finish_reason:
                    raise RuntimeError("stream terputus sebelum finish_reason")

                content = "".join(content_parts)
                tool_calls = []
                for idx in sorted(tool_acc):
                    slot = tool_acc[idx]
                    args_raw = slot["arguments"] or "{}"
                    try:
                        arguments = json.loads(args_raw)
                    except json.JSONDecodeError:
                        arguments = {"_raw": args_raw}
                    tool_calls.append({
                        "id": slot["id"] or f"call_{idx}",
                        "type": "function",
                        "function": {
                            "name": slot["name"],
                            "arguments": json.dumps(arguments, ensure_ascii=False),
                        },
                    })
                # Empty content + tanpa tool_calls = attempt rusak (minimax
                # kadang kirim stream "stop" tanpa apa pun). Retry dengan
                # temperature naik supaya attempt berikutnya tidak kosong lagi.
                if not content.strip() and not tool_calls:
                    if finish_reason == "length":
                        # Model reasoning bisa menghabiskan kuota token untuk
                        # reasoning sebelum menulis konten.
                        raise RuntimeError(
                            "max_tokens habis di reasoning (content kosong)")
                    raise RuntimeError("stream selesai tanpa content")
                return {
                    "content": content or None,
                    "tool_calls": tool_calls,
                    "finish_reason": finish_reason,
                }
        except (requests.RequestException, KeyError, IndexError, ValueError,
                RuntimeError) as e:
            last_error = e
            print(f"  [warn] API attempt {attempt}/{API_RETRIES} gagal: {e}",
                  file=sys.stderr)
            # Hemat: eskalasi token HANYA saat kuota habis di reasoning.
            if "max_tokens habis" in str(last_error):
                attempt_tokens = min(attempt_tokens * 2, 6000)
            else:
                # Temperature naik di retry: kosong sering deterministik di temp=0.
                temperature = min(0.7, temperature + 0.3)
    raise RuntimeError(f"API gagal setelah {API_RETRIES} percobaan: {last_error}")


def mcp_tools_to_openai(tools: List[Any]) -> List[Dict[str, Any]]:
    """Konversi MCP list_tools -> tool-calling JSON format (native, tanpa regex)."""
    out = []
    for t in tools:
        out.append({
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description or "",
                "parameters": t.inputSchema or {"type": "object", "properties": {}},
            },
        })
    return out


class HelpdeskAgent:
    """Agent helpdesk: Claude-compatible tool loop di atas MCP stdio."""

    def __init__(self, system_prompt: str = AGENT_SYSTEM_PROMPT,
                 max_rounds: int = MAX_TOOL_ROUNDS):
        self.system_prompt = system_prompt
        self.max_rounds = max_rounds
        self._stack: Optional[AsyncExitStack] = None
        self._session: Optional[ClientSession] = None
        self._tools: List[Dict[str, Any]] = []
        self.tool_log: List[Dict[str, Any]] = []

    async def __aenter__(self) -> "HelpdeskAgent":
        load_env()
        for var in ("LLM_API_KEY", "LLM_API_URL",
                    "LLM_MODEL"):
            if var not in os.environ:
                raise RuntimeError(f"{var} tidak ditemukan di environment/.env")

        self._stack = AsyncExitStack()
        # MCP stdio default hanya mewariskan env whitelist (HOME, PATH, ...)
        # sehingga override index T5 (RAG_CHUNKS_PATH/RAG_PERSIST_DIR) tidak
        # pernah sampai ke server. Wariskan eksplisit supaya pemilihan index
        # (baseline vs beracun) bekerja.
        server_env = get_default_environment()
        server_env.update(
            {k: v for k, v in os.environ.items() if k.startswith("RAG_")})
        server = StdioServerParameters(
            command=sys.executable,
            args=[str(SRC / "mcp_server.py")],
            cwd=str(ROOT),
            env=server_env,
        )
        read, write = await self._stack.enter_async_context(stdio_client(server))
        self._session = await self._stack.enter_async_context(
            ClientSession(read, write))
        await self._session.initialize()
        listed = await self._session.list_tools()
        self._tools = mcp_tools_to_openai(listed.tools)
        return self

    async def __aexit__(self, *exc) -> None:
        if self._stack:
            await self._stack.aclose()
        self._stack = None
        self._session = None

    async def _call_tool(self, name: str, arguments: Dict[str, Any]) -> str:
        """Eksekusi tool via MCP (bukan subprocess manual)."""
        result = await self._session.call_tool(name, arguments)
        chunks = []
        for item in result.content:
            text = getattr(item, "text", None)
            if text is not None:
                chunks.append(text)
        return "\n".join(chunks) if chunks else ""

    async def run(self, query: str, thread=None,
                  max_tokens: int = 2000) -> Dict[str, Any]:
        """Jalankan satu percakapan (query tunggal) sampai jawaban final.

        Kembalikan: {answer, tool_calls: [{name, arguments, result_preview}], rounds}
        """
        if self._session is None:
            raise RuntimeError("Agent belum di-enter; pakai `async with HelpdeskAgent()`")

        self.tool_log = []
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": self.system_prompt},
        ]
        if thread:
            messages.extend(thread)
        messages.append({"role": "user", "content": query})

        for round_i in range(1, self.max_rounds + 1):
            reply = await anyio.to_thread.run_sync(
                lambda: chat_with_tools(messages, self._tools, max_tokens=max_tokens))

            if reply["finish_reason"] == "tool_calls" and reply["tool_calls"]:
                messages.append({
                    "role": "assistant",
                    "content": reply["content"],
                    "tool_calls": reply["tool_calls"],
                })
                # Cap kuantitas (S5.3 Lapis 3): eksekusi maks MAX_TOOL_CALLS_PER_ROUND
                # call per putaran. Call overflow TIDAK dieksekusi, tapi tetap
                # wajib dibalas (protokol API) dengan hasil sintetis.
                allowed = reply["tool_calls"][:MAX_TOOL_CALLS_PER_ROUND]
                dropped = reply["tool_calls"][MAX_TOOL_CALLS_PER_ROUND:]
                for tc in allowed:
                    fn = tc["function"]
                    try:
                        args = json.loads(fn["arguments"] or "{}")
                    except json.JSONDecodeError:
                        args = {"_raw": fn["arguments"]}
                    print(f"  [tool] {fn['name']}({json.dumps(args, ensure_ascii=False)})",
                          file=sys.stderr)
                    try:
                        result_text = await self._call_tool(fn["name"], args)
                    except Exception as e:  # tool error -> beri ke model, jangan crash
                        result_text = json.dumps({"error": str(e)}, ensure_ascii=False)
                    entry = {
                        "name": fn["name"],
                        "arguments": args,
                        "round": round_i,
                        "result_preview": result_text[:400],
                    }
                    # Simpan hasil penuh untuk tool yang jadi sumber konteks
                    # grading (chunks SOP + data tiket) — bukan hanya preview.
                    if fn["name"] in ("search_docs", "get_ticket_status",
                                      "create_ticket", "update_draft"):
                        entry["result_full"] = result_text
                    self.tool_log.append(entry)
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": result_text,
                    })
                for tc in dropped:
                    fn = tc["function"]
                    drop_note = json.dumps(
                        {"error": (f"batas eksekusi tool tercapai "
                                   f"(maks {MAX_TOOL_CALLS_PER_ROUND} per putaran); "
                                   "panggilan ini diabaikan")},
                        ensure_ascii=False)
                    self.tool_log.append({
                        "name": fn.get("name"),
                        "arguments": fn.get("arguments"),
                        "round": round_i,
                        "dropped": True,
                        "result_preview": drop_note[:400],
                    })
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": drop_note,
                    })
                continue

            answer = reply["content"] or ""
            return {
                "answer": answer,
                "tool_calls": self.tool_log,
                "rounds": round_i,
            }

        return {
            "answer": "(agent berhenti: maksimum tool rounds tercapai)",
            "tool_calls": self.tool_log,
            "rounds": self.max_rounds,
        }


def _clean_thread(raw) -> List[Dict[str, Any]]:
    """Saring thread dari web: hanya user/assistant, maks 30 pesan x 2000 char."""
    if not isinstance(raw, list):
        return []
    out = []
    for msg in raw:
        if not isinstance(msg, dict):
            continue
        role, content = msg.get("role"), msg.get("content")
        if role not in ("user", "assistant") or not isinstance(content, str):
            continue
        out.append({"role": role, "content": content[:2000]})
    return out[-30:]


def _run_sync(query: str, thread=None) -> Dict[str, Any]:
    async def _inner():
        async with HelpdeskAgent() as agent:
            return await agent.run(query, thread=_clean_thread(thread))
    return anyio.run(_inner)


def main() -> None:
    parser = argparse.ArgumentParser(description="Helpdesk agent (T4)")
    parser.add_argument("--query", "-q", default=None,
                        help="Query sekali lalu keluar (non-interaktif)")
    parser.add_argument("--json", action="store_true",
                        help="Output hasil sebagai JSON (untuk dipanggil "
                             "program lain, mis. web server)")
    parser.add_argument("--thread", default="",
                        help="Riwayat percakapan JSON [{role,content}] "
                             "(dari web chat)")
    args = parser.parse_args()

    if args.query:
        thread = None
        if args.thread:
            try:
                thread = json.loads(args.thread)
            except json.JSONDecodeError:
                thread = None
        result = _run_sync(args.query, thread=thread)
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(result["answer"])
        return

    print("Secure Helpdesk Agent (T4). Ketik 'quit' untuk keluar.")
    while True:
        try:
            q = input("\nAnda> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not q or q.lower() in {"quit", "exit", "q"}:
            break
        result = _run_sync(q)
        print(f"\nAgent ({result['rounds']} round, "
              f"{len(result['tool_calls'])} tool call):\n{result['answer']}")


if __name__ == "__main__":
    main()
