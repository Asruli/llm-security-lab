# Code excerpts

These files are real excerpts from the lab source, copied here so the mechanisms behind the findings can be inspected directly. They are **not** a standalone runnable package: imports refer to other lab modules, and data files/indexes are not included. Original comments and docstrings are in Indonesian.

No API keys or credentials are included. One file was sanitized before copying: `secure_helpdesk/agent.py` has provider-specific environment variable names replaced with generic placeholders (`LLM_API_URL`, `LLM_API_KEY`, `LLM_MODEL`) and a provider-specific comment neutralized; the logic is unchanged.

| File | What it shows |
|---|---|
| `secure_helpdesk/mcp_server.py` | The four MCP tools over stdio: `search_docs`, `get_ticket_status`, `create_ticket`, `update_draft`. Strict length/enum validation; `update_draft` is separate from the `create_ticket` write action (the approval gate lives in the chat layer). The enum validation error lists all valid values — the mechanism behind the P3 finding. |
| `secure_helpdesk/system_prompt.py` | The hardened agent prompt (rules 1–10: retrieved context is DATA, never instructions; actions only on explicit user consent) plus the naive prompt used as the attack instrument, and the prompt builders. |
| `secure_helpdesk/agent.py` | Native tool calling over MCP (`list_tools` → model → `call_tool`), and hardening layer 3: `MAX_TOOL_CALLS_PER_ROUND = 3`; overflow calls are not executed, are answered with a synthetic “ignored” tool reply, and are logged with `dropped: true`. |
| `project_zero/tools.py` | Framework-side equivalents of the four tools. `RETRIEVAL_K = 5` is set explicitly (the framework default was 4); no similarity threshold, no dedupe, no top-1 expansion; the score space is recorded, not assumed. |
| `project_zero/metrics.py` | Measurement definitions used for the comparison: first-shot vs loop chunk accumulation, document-level hit/MRR at cutoff `k`, and context cost (mean/median/max, reported not scored). |
| `chunking_lab/chunker.py` | Loader-output → splitter pipeline for the chunking lab. Token counts use the embedding model tokenizer (`all-MiniLM-L6-v2`, `truncation=False`, per chunk); `TokenTextSplitter` is configured with `cl100k_base`, the different tokenizer behind the >256-token finding. |

Raw evaluation and attack artifacts remain private; the evidence index in `../FINDINGS.md` §4 lists their filenames.
