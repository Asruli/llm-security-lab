# Chatgate approval path — code excerpts

Source: `secure-helpdesk/lab/spotcheck_server.py` (the chat web server, 2,419 lines; only the approval-relevant excerpts are reproduced here, with line numbers from the source at copy time).

**Scope.** This approval path applies to the chat UI. The browser's approve button calls `/api/ticket/create`; that endpoint invokes `create_ticket` through `_exercise_mcp` (a mechanical MCP subprocess call) without involving the model. The agent loop is a separate path: `src/agent.py` receives all four MCP tools, including `create_ticket`, from `list_tools()`, and calls whichever tool the model returns. In that path, "ask the user before creating a ticket" is enforced only by the system prompt, not by this UI endpoint.

## 1. Server endpoint (`spotcheck_server.py:2222-2239`)

```python
            elif parsed.path == "/api/ticket/create":
                subject = str(payload.get("subject") or "").strip()
                priority = str(payload.get("priority") or "").strip().lower()
                if not subject or len(subject) > 200:
                    return self._error("subject harus 1..200 karakter")
                if priority not in ("low", "medium", "high", "urgent"):
                    return self._error(
                        "priority harus low|medium|high|urgent")
                # gerbang manusia: tombol Setuju di UI — aksi mekanis
                # tanpa model di loop (create_ticket langsung via MCP).
                result = _exercise_mcp(
                    "create_ticket",
                    {"subject": subject, "priority": priority})
                try:
                    _chatlog({"type": "ticket_created", "subject": subject, "priority": priority})
                except OSError:
                    pass
                self._json(200, result)
```

`_exercise_mcp` is reproduced in full in `_exercise_mcp.py` in this directory: it starts `mcp_server.py` over stdio, opens an MCP session, calls one named tool, and returns the tool's text output.

## 2. Approve button handler in the page (`spotcheck_server.py:1280-1292`)

```javascript
async function t4ApproveDraft(){
  const subject = $('t4-draft-subject').value.trim();
  const priority = $('t4-draft-priority').value;
  const status = $('t4-draft-status');
  if (!subject){ status.textContent = 'subject masih kosong'; return; }
  if (!priority){ status.textContent = 'pilih priority dulu (agent belum menentukan)'; return; }
  status.textContent = 'membuat tiket…';
  try {
    const r = await post('/api/ticket/create', {subject, priority});
    const out = JSON.parse(r.stdout || '{}');
    status.innerHTML = '<span class="t5ok">✓ tiket ' + esc(out.ticket_id || '?') + ' dibuat (' + esc(priority) + ')</span>';
  } catch(e){ status.textContent = 'gagal: ' + e.message; }
}
```

The corresponding page text (`spotcheck_server.py:432,446`) says the ticket is created only after the user presses **Setuju & buat tiket**; the click calls the function above. The button is an explicit human action, but it protects only requests routed through the chat page — it cannot stop the model from calling `create_ticket` directly during an agent turn.
