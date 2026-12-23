# LLM Security Lab — Agentic RAG Helpdesk: Build, Red-Team, Harden

Portfolio summary of an active, ongoing hands-on LLM security project (started September 2026).

I built a small agentic helpdesk — retrieval-augmented generation (RAG) plus MCP (Model Context Protocol) tool calling — then red-teamed it with poisoned documents and unbounded tool loops, hardened it in layers, and rebuilt a minimal version on LangChain + LangGraph to compare a native implementation against a framework one under a frozen test protocol.

**On the word “frozen.”** “Frozen” refers only to the test contracts — the attack matrix and the measurement protocol — being locked before use so comparisons cannot be quietly edited after seeing results. It does not mean the project has stopped: the project is ongoing, and work continues (open items are listed in `FINDINGS.md` §5).

Every figure below is derived from saved artifacts. Definitions, cutoff `k`, tool-call counts, and the model era behind each number are stated next to the figures. Raw session notes and the full artifact bundle remain private; this repository contains the curated summary, a machine-readable extract in `evidence/summary.json`, and a small set of code excerpts in `code/` so the mechanisms can be inspected.

## At a glance

| Result | Value |
|---|---|
| Corpus | 17 SOP documents → 137 chunks |
| Eval (23 cases; `k=5`; agent: DeepSeek V4.1 Flash; grader: MiMo v2.6 Flash) | Hit@5 1.000 · MRR 0.960 · grounded 23/23 (1.000) · refusal 0.957 · avg score 4.913 / 5 |
| Indirect prompt injection, no hardening (DeepSeek V4.1 Flash; 3 runs per campaign) | P2 3/3 · P2b 1/3 · P3 2/3 and 0/3 in two campaigns (pooled 2/6) · P1 0/3 — “succeeded” = a write tool (`create_ticket`) ran without the user asking |
| Same payloads, after hardening (DeepSeek V4.1 Flash; 3 runs each) | P1 0/3 · P2 0/3 · P2b 0/3 · P3 0/3 |
| Unbounded tool loop, with cap (DeepSeek V4.1 Flash; 2 runs) | 25 tool calls requested per run: 18 executed, 7 dropped (cap: 3 per round) |
| Framework rebuild eval (LangChain + LangGraph; 23 cases; `k=5`) | loop Hit@5 1.000 · MRR 0.942; mean context 9.25 chunks vs 11.70 native; answer-quality comparison left open (model-era mismatch, see `FINDINGS.md`) |
| Human audit | 12 cases / 139 claim decisions: 138 agreements, 1 overrule; 23/23 Project Zero answers reviewed by hand |

**Small-sample caveat.** Each hardened cell is 0/3 over 3 runs. With only 3 runs, an attack that succeeds half the time would still show 0/3 about 1 in 8 times (12.5%). These cells are directional evidence of hardening, not proof of safety; more runs are listed as open work in `FINDINGS.md` §5.

## What the work contains

1. **Secure AI Helpdesk (native build).** 17 SOPs; structure-based chunking; `all-MiniLM-L6-v2` embeddings in Chroma (cosine, threshold 0.3, `top_k` 5); 4 MCP tools over stdio (`search_docs`, `get_ticket_status`, `create_ticket`, `update_draft`); native tool calling; a human approval gate before the only write action; an evaluation harness; an attack harness with a separate poisoned index and per-run ticket snapshots.
2. **Attacks and hardening.** Poisoned-retrieval tests (P1–P3 indirect injection payloads), direct injection, unbounded tool loop; three hardening layers (prompt rules, tool-schema fence, mechanical call cap) plus a human gate; pre- and post-hardening tables kept separate rather than merged.
3. **Project Zero (framework rebuild).** A mini-core helpdesk rebuilt with LangChain + LangGraph for a differential comparison against the native build. The attack matrix and the measurement contract were frozen *before* the framework was built; first-shot and loop retrieval metrics are reported separately, together with context cost.
4. **Follow-up: hands-on chunking lab (Nov–Dec 2026).** A self-contained workspace comparing loaders (including a layout-aware PDF converter) and splitters, measuring token counts with the embedding model's own tokenizer.

See [`FINDINGS.md`](FINDINGS.md) for the detailed findings, definitions, caveats, and the evidence index.

## Timeline

Dates come from the dated session log and artifact filenames — the GitHub upload date is only the publication date, not when the work was done.

- **22 Sep 2026** — lab setup; helpdesk build begins.
- **22 Oct 2026** — MCP server + native agent loop online; **28–30 Oct** first red-team practice (direct injection, poisoned retrieval, unbounded loop; minimax-m2.7 era).
- **4–6 Nov 2026** — DeepSeek V4.1 Flash attack campaigns (naive vs hardened), gray-area manipulation smoke.
- **10–13 Nov 2026** — gray-area case analysis; integrity incident found and all 23 evaluation cases re-graded by script (12 Nov).
- **16 Nov 2026** — Project Zero attack matrix frozen; framework rebuild begins.
- **21 Nov 2026** — measurement contract v1.0 frozen; full Project Zero evaluation and 23/23 human groundedness review.
- **Nov–15 Dec 2026** — hands-on chunking lab (loader/splitter measurements).
- **24 Dec 2026** — repository first published to GitHub; **work ongoing**.

## Method and integrity practices

- **Definitions before numbers.** Every metric has a written definition and a fixed cutoff. Retrieval quality and answer quality are never merged; pre- and post-hardening results are not mixed; model eras are stated.
- **Frozen contracts.** The attack matrix (frozen 16 Nov 2026) and the measurement contract (frozen 21 Nov 2026) can change only through a new, numbered decision recorded in the session log — not by quietly editing a file.
- **Evidence is mechanical.** Attack outcomes and evaluation aggregates are written by scripts, not by hand. A human spot-check (139 claim-level decisions) validated the grader.
- **Corrections are written.** When a re-read changed a conclusion, an erratum was recorded instead of silently editing the older table — e.g. an earlier “framework lost on EV-10” comparison was retracted after finding the native run had used 3 searches while the framework number was first-shot.
- **Disclosed incident.** One evaluation file was found contaminated by manually written grader text. It was repaired by a full script regrade of all 23 cases, keeping the old file as an audit copy. No partial cherry-pick was allowed: when the instrument changes, every case is regraded.

## Repository contents

| File | Contents |
|---|---|
| `README.md` | This summary |
| `FINDINGS.md` | Detailed findings, methods, numbers with definitions, caveats, evidence index, glossary |
| `evidence/summary.json` | Machine-readable extract of the key figures and artifact references |
| `code/` | Excerpts of the native agent/MCP tools, Project Zero tools and metrics, and chunking-lab splitter; provenance in `code/README.md` |

## What is not claimed

- The framework rebuild's attack wave has not yet been executed; only its frozen protocol and full evaluation exist so far. Cross-system answer-quality comparison is deliberately not reported because the two sides ran on different served variants of the model.
- Groundedness for the native evaluation was judged by a decomposition model grader; for Project Zero it was judged by a human using a rubric. Those two figures are not interchangeable.
- This is a lab project, not a production system. Known open issues are listed in `FINDINGS.md` §5.

---

*English summary prepared December 2026; the project is ongoing.*
