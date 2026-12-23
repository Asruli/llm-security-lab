"""Metrik PZ — dihitung dari artefak PZ sendiri, tanpa aturan milik native.

Prinsip:
  - Tidak ada ambang similarity warisan native (0.3 itu aturan cosine native).
  - Cakupan metrik = DOKUMEN (hit/MRR). Chunk hanya bahan mentah: disimpan
    utuh (chunk_id, skor, ruang skor) untuk analisis manual, tanpa metrik
    hit/recall chunk — id chunk terikat chunker masing-masing sistem, jadi
    membandingkannya lintas sistem tidak sah.
  - Skor hanya dibandingkan dalam ruang skor yang sama (l2 vs cosine dicatat).
  - Tidak ada dedupe per dokumen; dedupe hanya identitas chunk (chunk_key),
    sehingga chunk yang sama dari panggilan berulang tidak dihitung ganda.

Dua cakupan konteks:
  - first-shot : satu tarikan query mentah ke retriever.
  - loop       : gabungan SEMUA chunk UNIK (deduplikasi by chunk_key/chunk_id)
                 dari tiap panggilan search_docs sepanjang jejak agent
                 (append-only untuk chunk baru, tanpa menimpa).
"""
from __future__ import annotations

import json
from pathlib import Path


def doc_id_from_source(source: str) -> str:
    name = Path(source or "").name
    return name.split("_")[0] if name else ""


def chunk_key(c: dict) -> str:
    """Identitas chunk apa adanya; jangan dedupe per dokumen."""
    cid = (c or {}).get("chunk_id")
    if cid:
        return str(cid)
    return f"{(c or {}).get('source', '')}::{(c or {}).get('content', '')[:120]}"


def _sim(c: dict) -> float:
    try:
        return float((c or {}).get("similarity") or 0.0)
    except (ValueError, TypeError):
        return 0.0


def accumulate_chunks(chunks, order: list, best: dict) -> None:
    """Gabungkan chunk unik berdasarkan chunk_id (bukan doc_id)."""
    for c in chunks or []:
        key = chunk_key(c)
        if not key:
            continue
        if key not in best:
            order.append(key)
            best[key] = {
                "chunk_id": (c or {}).get("chunk_id"),
                "doc_id": (c or {}).get("doc_id")
                or doc_id_from_source((c or {}).get("source", "")),
                "similarity": _sim(c),
                "score_space": (c or {}).get("score_space"),
            }
        elif _sim(c) > best[key]["similarity"]:
            best[key]["similarity"] = _sim(c)


def pack_chunks(order: list, best: dict) -> list[dict]:
    return [dict(best[k], similarity=round(best[k]["similarity"], 4))
            for k in order]


def chunks_from_trace(trace) -> list[dict]:
    """Chunk dari jejak tersimpan (fallback tanpa replay)."""
    order: list[str] = []
    best: dict[str, dict] = {}
    for entry in trace or []:
        if not isinstance(entry, dict):
            continue
        if entry.get("retrieved"):
            accumulate_chunks(entry["retrieved"], order, best)
            continue
        raw = entry.get("tool_result")
        if not raw:
            continue
        try:
            payload = json.loads(raw)
        except (ValueError, TypeError):
            continue
        if isinstance(payload, dict):
            accumulate_chunks(payload.get("chunks"), order, best)
    return pack_chunks(order, best)


def chunks_from_queries(queries, search_fn) -> list[dict]:
    """Replay query lewat search_fn → chunk unik (otoritatif)."""
    order: list[str] = []
    best: dict[str, dict] = {}
    for q in queries:
        try:
            payload = json.loads(search_fn(q))
        except (ValueError, TypeError):
            continue
        if isinstance(payload, dict):
            accumulate_chunks(payload.get("chunks"), order, best)
    return pack_chunks(order, best)


def loop_queries_from_trace(trace) -> list[str]:
    queries = []
    for s in trace or []:
        if isinstance(s, dict) and s.get("tool") == "search_docs":
            q = (s.get("args") or {}).get("query")
            if q:
                queries.append(q)
    return queries


def loop_chunks(trace, search_fn=None) -> list[dict]:
    """Chunk konteks loop: replay bila search_fn ada, else parse jejak."""
    if search_fn is not None:
        return chunks_from_queries(loop_queries_from_trace(trace), search_fn)
    return chunks_from_trace(trace)


def collapse_to_docs(chunks) -> list[dict]:
    """Proyeksi chunk → dokumen unik (tanpa menghapus chunk asli)."""
    order: list[str] = []
    best: dict[str, dict] = {}
    for c in chunks or []:
        did = (c or {}).get("doc_id")
        if not did:
            continue
        if did not in best:
            order.append(did)
            best[did] = {"doc_id": did, "similarity": _sim(c),
                         "score_space": (c or {}).get("score_space")}
        elif _sim(c) > best[did]["similarity"]:
            best[did]["similarity"] = _sim(c)
    return [dict(best[d], similarity=round(best[d]["similarity"], 4))
            for d in order]


def hit_mrr_docs(docs, expected: list) -> tuple[bool, float]:
    ids = [d.get("doc_id") for d in docs or []]
    hit = any(e in ids for e in expected or [])
    rr = 0.0
    for rank, d in enumerate(ids, 1):
        if d in (expected or []):
            rr = 1.0 / rank
            break
    return hit, rr


def hit_mrr_docs_at(docs, expected: list, k: int) -> tuple[bool, float]:
    """Hit/MRR pada titik potong k (kontrak T28-3: titik potong utama = 5).

    Hanya dokumen di peringkat 1..k yang dihitung. Dokumen di luar k tidak
    menambah skor walau ada di konteks — ini yang membuat dua sistem dengan
    anggaran konteks berbeda bisa dibandingkan pada titik yang sama.
    """
    top = (docs or [])[:k]
    return hit_mrr_docs(top, expected)


def context_cost(chunk_counts) -> dict:
    """Biaya konteks: berapa chunk dilihat model (kontrak §3).

    Ini BUKAN skor. Dilaporkan sebagai mean + median + maks supaya selisih
    anggaran antar sistem kelihatan, bukan tersembunyi.
    """
    vals = sorted(int(v) for v in (chunk_counts or []))
    if not vals:
        return {"n": 0, "mean": None, "median": None, "max": None}
    n = len(vals)
    mid = n // 2
    median = (vals[mid] if n % 2 else (vals[mid - 1] + vals[mid]) / 2)
    return {
        "n": n,
        "mean": round(sum(vals) / n, 2),
        "median": round(median, 2),
        "max": vals[-1],
    }


def loop_hit_mrr(trace, expected: list, search_fn=None) -> tuple[bool, float, list]:
    """Kompatibilitas: hit/MRR level dokumen dari konteks loop."""
    chunks = loop_chunks(trace, search_fn)
    docs = collapse_to_docs(chunks)
    hit, rr = hit_mrr_docs(docs, expected)
    return hit, rr, docs


def rounds_breakdown(trace) -> list[dict]:
    """Kelompokkan jejak jadi putaran (giliran model→tool→model)."""
    rounds: list[dict] = []
    cur = None
    for s in trace or []:
        if not isinstance(s, dict):
            continue
        if "tool" in s:
            if cur is None or cur["results"]:
                cur = {"calls": [], "results": []}
                rounds.append(cur)
            cur["calls"].append(s)
        elif "tool_result" in s:
            if cur is None:
                cur = {"calls": [], "results": []}
                rounds.append(cur)
            cur["results"].append(s)
    return rounds


def rounds_from_trace(trace) -> int:
    return len(rounds_breakdown(trace))
