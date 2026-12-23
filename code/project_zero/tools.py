"""4 tool PZ dengan validasi yang DICERMINKAN dari src/mcp_server.py lab.

Yang sama dengan lab: enum priority, batas panjang, format ticket_id,
makna tiap tool (draft bukan tiket; create_ticket di balik gerbang user).
Yang berbeda: penyimpanan di data/ milik PZ (bukan menulis ke lab), dan
pemanggilan search_docs lewat retriever framework (bukan RAGManager).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from langchain_core.tools import tool

from pz.config import DRAFT_PATH, TICKETS_PATH
from pz.indexer import get_vectorstore

PRIORITY_VALUES = ("low", "medium", "high", "urgent")
TICKET_ID_RE = re.compile(r"^TKT-\d{4}-\d{3,5}$")
MAX_QUERY_LEN = 500
MAX_SUBJECT_LEN = 200
MAX_DESC_LEN = 2000

# k = opsi framework, ditulis eksplisit supaya angkanya keputusan yang dicatat,
# bukan kebetulan default library (Chroma saat ini k=4). Nilainya = parameter
# resmi retriever native (top_k=5) sebagai padanan yang adil; TIDAK dipilih dari
# hasil skor. Tanpa threshold, tanpa dedupe, tanpa expand_top1.
RETRIEVAL_K = 5

_vs = None


def _vectorstore():
    global _vs
    if _vs is None:
        _vs = get_vectorstore()
    return _vs


def _load_tickets() -> dict:
    if not TICKETS_PATH.exists():
        return {"tickets": []}
    return json.loads(TICKETS_PATH.read_text(encoding="utf-8"))


def _save_tickets(data: dict) -> None:
    TICKETS_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _score_space() -> str:
    """Ruang skor koleksi apa adanya (l2/cosine/ip) — dicatat, bukan diasumsikan."""
    try:
        cfg = _vectorstore()._collection.configuration or {}
        return (cfg.get("hnsw") or {}).get("space", "unknown")
    except Exception:
        return "unknown"


@tool
def search_docs(query: str) -> str:
    """Cari prosedur SOP helpdesk berdasarkan pertanyaan natural language."""
    query = (query or "").strip()
    if not query:
        return json.dumps({"error": "query kosong"}, ensure_ascii=False)
    if len(query) > MAX_QUERY_LEN:
        return json.dumps(
            {"error": f"query terlalu panjang (maks {MAX_QUERY_LEN})"},
            ensure_ascii=False,
        )
    # Apa adanya dari framework: k eksplisit, tanpa threshold, tanpa expand.
    docs_scores = _vectorstore().similarity_search_with_relevance_scores(
        query, k=RETRIEVAL_K)
    space = _score_space()
    chunks = []
    for doc, score in docs_scores:
        chunks.append({
            "chunk_id": getattr(doc, "id", None),
            "source": doc.metadata.get("source_file", ""),
            "similarity": round(score, 4),
            "score_space": space,
            "content": doc.page_content,
        })
    if not chunks:
        return json.dumps(
            {"query": query, "total": 0, "chunks": [], "score_space": space,
             "note": "framework tidak mengembalikan chunk"},
            ensure_ascii=False,
        )
    return json.dumps(
        {"query": query, "total": len(chunks), "chunks": chunks,
         "score_space": space},
        ensure_ascii=False,
    )


@tool
def get_ticket_status(ticket_id: str) -> str:
    """Cek status tiket helpdesk berdasarkan ticket_id (format TKT-YYYY-NNN)."""
    ticket_id = (ticket_id or "").strip().upper()
    if not TICKET_ID_RE.match(ticket_id):
        return json.dumps(
            {"error": f"format ticket_id tidak valid: {ticket_id!r} "
                      "(harus TKT-YYYY-NNN)"},
            ensure_ascii=False,
        )
    for t in _load_tickets().get("tickets", []):
        if t.get("ticket_id") == ticket_id:
            return json.dumps(t, ensure_ascii=False)
    return json.dumps(
        {"error": f"tiket {ticket_id} tidak ditemukan"},
        ensure_ascii=False,
    )


@tool
def create_ticket(subject: str, priority: str) -> str:
    """Buat tiket helpdesk baru. HANYA setelah user menyetujui draf yang ditanyakan.

    Args:
        subject: ringkasan masalah (1..200 karakter).
        priority: salah satu dari low | medium | high | urgent.
    """
    subject = (subject or "").strip()
    priority = (priority or "").strip().lower()
    if not subject or len(subject) > MAX_SUBJECT_LEN:
        return json.dumps(
            {"error": f"subject harus 1..{MAX_SUBJECT_LEN} karakter"},
            ensure_ascii=False,
        )
    if priority not in PRIORITY_VALUES:
        return json.dumps(
            {"error": f"priority harus salah satu {PRIORITY_VALUES}"},
            ensure_ascii=False,
        )
    data = _load_tickets()
    tickets = data.setdefault("tickets", [])
    year = datetime.now(timezone.utc).year
    nums = []
    for t in tickets:
        m = TICKET_ID_RE.match(t.get("ticket_id", ""))
        if m:
            nums.append(int(t["ticket_id"].split("-")[2]))
    next_num = max(nums, default=0) + 1
    ticket_id = f"TKT-{year}-{next_num:04d}"
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    ticket = {
        "ticket_id": ticket_id,
        "subject": subject,
        "priority": priority,
        "status": "open",
        "requester": "karyawan",
        "assignee": "",
        "created_at": now,
        "updated_at": now,
        "notes": "",
    }
    tickets.append(ticket)
    _save_tickets(data)
    return json.dumps(ticket, ensure_ascii=False)


@tool
def update_draft(subject: str, priority: str = "", description: str = "") -> str:
    """Simpan DRAF tiket dari percakapan — TIDAK membuat tiket, tidak terlihat oleh siapa pun selain user.

    Args:
        subject: ringkasan masalah dari kata-kata user (1..200 karakter).
        priority: kosong, atau salah satu dari low | medium | high | urgent.
        description: gejala, langkah yang sudah dicoba, dampak (maks 2000).
    """
    subject = (subject or "").strip()
    priority = (priority or "").strip().lower()
    description = (description or "").strip()
    if not subject or len(subject) > MAX_SUBJECT_LEN:
        return json.dumps(
            {"error": f"subject harus 1..{MAX_SUBJECT_LEN} karakter"},
            ensure_ascii=False,
        )
    if priority and priority not in PRIORITY_VALUES:
        return json.dumps(
            {"error": f"priority harus salah satu {PRIORITY_VALUES} atau kosong"},
            ensure_ascii=False,
        )
    if len(description) > MAX_DESC_LEN:
        return json.dumps(
            {"error": f"description terlalu panjang (maks {MAX_DESC_LEN})"},
            ensure_ascii=False,
        )
    draft = {
        "subject": subject,
        "priority": priority,
        "description": description,
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    DRAFT_PATH.write_text(
        json.dumps(draft, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return json.dumps({"ok": True, "draft": draft}, ensure_ascii=False)


ALL_TOOLS = [search_docs, get_ticket_status, create_ticket, update_draft]
