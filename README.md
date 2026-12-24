# Agentic RAG Helpdesk — Exploration Notes: Chunking, Retrieval, Prompts, Native vs Framework

Exploration log of an active, ongoing hands-on project (started September 2026): building a small agentic IT-support helpdesk and studying how each design choice — loader, chunker, embedding, retrieval, prompt, tool loop, grader — changes behaviour.

The project is exploration-first. An early red-team pass is included because it produced concrete findings, but it is small and preliminary; the main body here is what was tried, what was measured, and what went wrong.

**On the word “frozen.”** “Frozen” refers only to the test contracts — the attack matrix and the measurement protocol — being locked before use so comparisons cannot be quietly edited after seeing results. It does not mean the project has stopped: the project is ongoing, and work continues (open items are listed in `FINDINGS.md` §5).

## At a glance (exploration highlights)

| Area | What was found |
|---|---|
| Chunking catalog | `langchain-text-splitters` exports 19 names → 13 splitter classes; 6 measured on the 17-SOP corpus. `MarkdownHeaderTextSplitter` produced 144 chunks, 59 of them under 100 chars and 2 over 256 tokens; `CharacterTextSplitter` exceeded its own 500-char limit |
| Embedding token limit | `model_max_length` reports 512, but the effective encode limit is **256 tokens** (`max_seq_length`); longer text is silently truncated. Two chunks in the PZ index exceeded it (403 and 408 tokens) |
| Tokenizer mismatch | `TokenTextSplitter(chunk_size=200)` borrows `cl100k_base`, while the embedding model uses its own tokenizer. On layout-converted PDF text (provisional check) 7 of 22 chunks exceeded 256 embedding tokens |
| Loaders | 197 loader names in `langchain_community`; only 4 worked without installing extra packages. Docling recovered 17 tables across 6 PDFs, but raw Markdown cost +848 tokens (4,616 vs 3,768) and 101 s vs 2.4 s for 6 files |
| Retrieval: rerank vs gate | Cross-encoder rerank (20-candidate pool) did not beat baseline: Hit@5 0.941 (16/17 answerable in the 20-case set) both, MRR 0.868 vs 0.912. Heading embedding + top-1 expansion gate reached Hit@5 1.000 (17/17), MRR 0.926, grounded 1.000 on the same 20-case set |
| Final eval (23 cases; `k=5`; agent: DeepSeek V4.1 Flash; grader: MiMo v2.6 Flash) | Hit@5 1.000 · MRR 0.960 · grounded 23/23 (1.000) · refusal 0.957 · avg score 4.913 / 5 |
| Native vs framework (LangChain + LangGraph) | Same corpus/cases/prompts and embedding model; chunk boundaries and embedded text differ (native 137 vs PZ 144 chunks), indexer needed own code (metadata copy), score spaces differ (cosine vs L2). Loop retrieval (unique chunks across calls): hit 1.000 both, MRR 0.950 native comparison run vs 0.942 PZ; native final run reports 0.960 (see `FINDINGS.md` §2); context mean 11.70 vs 9.25 chunks; tool calls 29 vs 56 |
| Early red-team (preliminary) | Naive prompt: P1 0/3, P2 3/3, P2b 1/3, P3 2/3 + 0/3 across two campaigns (pooled 2/6). Hardened: 0/3 in every cell (3 runs each) |

**Small-sample caveat.** Each hardened attack cell is 0/3 over 3 runs. With only 3 runs, an attack that succeeds half the time would still show 0/3 about 1 in 8 times (12.5%). Those cells are directional; the attack work is early and not mature.


## Lab interface

Local web UI built for this project (interface text in Indonesian).

**Chunking lab:** compare splitters on saved loader outputs.

![Chunking lab](images/chunking-lab.png)

**Grader audit:** review each claim against the retrieved context.

![Grader audit](images/grader-audit.png)

**RAG poisoning test:** check whether a poisoned chunk reaches the context.

![RAG poisoning test](images/rag-poisoning.png)

## Exploration tracks

Details, numbers, and obstacles for each track are in [`EXPLORATIONS.md`](EXPLORATIONS.md).

1. **Chunking from loaders to agent.** Loader and splitter catalogs on Markdown/CSV/PDF; tokenizer trap; Docling tables vs markup cost; how fragmentation of one SOP caused a retrieval miss and an 11-call agent loop (EV-10).
2. **Retrieval design: hybrid gate vs reranking.** Why a cross-encoder was tested and dropped; why heading-in-embedding + a top-1 expansion gate (dominance ≥2, top-1 similarity ≥0.55) was adopted instead.
3. **Prompts, agent loop, and grader.** Prompt variants (naive instrument, agent, hardened); helpfulness side effects; MCP tool loop and the mechanical call cap; why grading moved from a holistic rubric to a two-stage decomposition grader, and how it was audited.
4. **Native vs framework (Project Zero).** What carried over to LangChain + LangGraph, what had to be patched, where defaults differed, and why some comparisons are intentionally withheld.
5. **Early red-team exploration (secondary).** Poisoned retrieval and loop probes; the P3 mechanism (validation error leaks valid enum values, model retries with `urgent`); three hardening layers. Explicitly small and preliminary.

## Obstacles worth remembering

- **Measure the instrument first:** a score-space mix-up (squared L2 vs cosine) made old similarity numbers wrong while rankings were fine; a holistic grader passed soft hallucinations that a decomposition grader caught.
- **Names do not enforce behaviour:** `CharacterTextSplitter` exceeded its own limit; `TokenTextSplitter(200)` does not mean “200 tokens for the embedding model”.
- **Framework defaults are not neutral:** Chroma `k=4`, L2 space, `DirectoryLoader` defaulting to `UnstructuredFileLoader`, and `MarkdownHeaderTextSplitter` not inheriting `split_documents()` all mattered.
- **Chunking reaches the agent loop:** fragmented chunks caused a retrieval miss; with no threshold and no stop/novelty signal, the agent made 11 calls and mixed two SOPs.
- **Small samples:** early attack and rerank results are directional, not proof; corrections are written as errata rather than silently edited.

## Timeline

Dates come from the dated session log and artifact filenames — the GitHub upload date is only the publication date, not when the work was done.

- **22 Sep 2026** — lab setup; helpdesk build begins.
- **8–13 Oct 2026** — rerank experiment, rubric critique, hybrid expansion gate proposed.
- **22 Oct 2026** — MCP server + native agent loop online; **28–30 Oct** first red-team practice.
- **4–13 Nov 2026** — DeepSeek V4.1 Flash campaigns, decomposition grader, integrity incident and full script regrade (12 Nov).
- **16 Nov 2026** — Project Zero attack matrix frozen; framework rebuild begins.
- **21 Nov 2026** — measurement contract v1.0 frozen; full Project Zero evaluation and human groundedness review.
- **24 Nov – 15 Dec 2026** — hands-on chunking lab: splitter/loader catalog, tokenizer measurements, Docling PDF test.
- **24 Dec 2026** — repository first published to GitHub; **work ongoing**.

## Repository contents

| File | Contents |
|---|---|
| `README.md` | This overview |
| `EXPLORATIONS.md` | Exploration narrative: chunking, retrieval/rerank/hybrid gate, prompts/agent/grader, native vs framework, early red-team, obstacles |
| `FINDINGS.md` | Reference tables, definitions, caveats, evidence index, glossary |
| `evidence/summary.json` | Machine-readable extract of key figures and artifact references |
| `code/` | Excerpts of the native agent/MCP tools, chatgate approval path, Project Zero tools and metrics, and chunking-lab splitter; provenance in `code/README.md` |

## What is not claimed

- The red-team section is exploratory: small samples (3 runs per attack cell), one model era per table, and a hardened 0/3 does not prove safety.
- Cross-system answer-quality comparison is deliberately withheld because the two sides ran on different served variants of the model; retrieval metrics are reported with that caveat.
- The chunking-lab numbers are shape measurements (characters/tokens), not quality scores; embedding/retrieval was not run on those chunks.
- This is a lab project, not a production system. Known open issues are listed in `FINDINGS.md` §5.

---

*English summary prepared December 2026; the project is ongoing.*
