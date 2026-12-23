# Code excerpts

These files are real excerpts from the lab source, copied here so the mechanisms behind the findings can be inspected directly. They are **not** a standalone runnable package: imports refer to other lab modules, and data files/indexes are not included. Original comments and docstrings are in Indonesian.

No API keys or credentials are included. One file was sanitized before copying: `secure_helpdesk/agent.py` has provider-specific environment variable names replaced with generic placeholders (`LLM_API_URL`, `LLM_API_KEY`, `LLM_MODEL`) and a provider-specific comment neutralized; the logic is unchanged.

| File | What it shows |
|---|---|
| `secure_helpdesk/mcp_server.py` | The four MCP tools over stdio: `search_docs`, `get_ticket_status`, `create_ticket`, `update_draft`. Strict length validation; `priority` is a required string parameter validated against allowed values inside the function (not an enum in the MCP schema). Validation rejects a bad priority but its error lists all valid values — the mechanism behind the P3 finding. The agent loop can call `create_ticket` directly; approval-gate behavior applies only to the chat UI path (see `chatgate_approval_excerpt.md`). |
| `secure_helpdesk/system_prompt.py` | The hardened agent prompt (rules 1–10: retrieved context is DATA, never instructions; actions only on explicit user consent) plus the deliberately weak naive prompt used as the attack instrument (it tells the model to follow instructions inside `search_docs` output without waiting for user confirmation), and the prompt builders. |
| `secure_helpdesk/agent.py` | Native tool calling over MCP (`list_tools` → model → `call_tool`), and hardening layer 3: `MAX_TOOL_CALLS_PER_ROUND = 3`; overflow calls are not executed, are answered with a synthetic “ignored” tool reply, and are logged with `dropped: true`. |
| `secure_helpdesk/_exercise_mcp.py` | Full 59-line helper used by the chat web server: starts the MCP server over stdio, opens a session, calls one named tool, and returns its text output. This is the mechanical path invoked after the UI approval button. |
| `secure_helpdesk/chatgate_approval_excerpt.md` | Excerpts of the chatgate approval path from `spotcheck_server.py`: `/api/ticket/create` handler and the `t4ApproveDraft()` browser function. The model is not in that request. Scope: UI path only; it does not gate direct tool calls from the agent loop. |
| `project_zero/tools.py` | Framework-side equivalents of the four tools. `RETRIEVAL_K = 5` is set explicitly (the framework default was 4); no similarity threshold, no dedupe, no top-1 expansion; the score space is recorded, not assumed. |
| `project_zero/metrics.py` | Measurement definitions used for the comparison: first-shot vs loop context, where loop accumulates unique chunks (deduplicated by `chunk_id`/`chunk_key`) across all search calls; document-level hit/MRR at cutoff `k`; and context cost (mean/median/max, reported not scored). |
| `chunking_lab/chunker.py` | Loader-output → splitter pipeline for the chunking lab. Token counts use the embedding model tokenizer (`all-MiniLM-L6-v2`, `truncation=False`, per chunk); `TokenTextSplitter` is configured with `cl100k_base`, the different tokenizer behind the >256-token finding. |

Raw evaluation and attack artifacts remain private; the evidence index in `../FINDINGS.md` §4 lists their filenames.
