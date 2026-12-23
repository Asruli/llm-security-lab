"""Tab Chunk — potong hasil loader (skema 3) memakai splitter dari splitter.json.

Input: hasil/<job>.json dengan "text_clean" (bukan "text", yang hanya rekaman).
Keluaran: hasil/<job>__chunk_<splitter>.json, berisi potongan + ukuran + log.

Dijalankan oleh runner.py dengan venv ruang ini. Tidak pernah menimpa hasil
loader, tidak menulis ke project_zero/ maupun secure-helpdesk/.

Pemakaian (langsung, kalau perlu):
    venv/bin/python chunker.py --job 163070edf4ce --splitter md_header \
        --out /tmp/chunk.json
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "manifest.json"
SPLITTERS = HERE / "splitter.json"
HASIL = HERE / "hasil"
TOKENIZER_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
# >>> LATIHAN-05 skema 2: tiap potongan membawa jumlah token model embedding
# (tokenizer all-MiniLM-L6-v2), bukan hanya char. Skema 1 hanya char; job lama
# TIDAK diubah, dibedakan lewat tidak adanya "tokens" per potongan.
SCHEMA = 2
# <<< LATIHAN-05


def emit(event: str, **fields: Any) -> None:
    sys.stdout.write(json.dumps({"ev": event, "t": time.time(), **fields},
                                ensure_ascii=False) + "\n")
    sys.stdout.flush()


def load_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def pick_splitter(splitter_id: str, fmt: str):
    spec = next((s for s in load_json(SPLITTERS)["splitters"]
                 if s["id"] == splitter_id), None)
    if spec is None:
        raise ValueError(f"splitter tidak dikenal: {splitter_id!r}")
    if fmt not in spec["format"]:
        raise ValueError(
            f"splitter {splitter_id!r} tidak berlaku untuk format {fmt!r} "
            f"(pilihan: {spec['format']})")
    return spec


def build_splitter(spec: Dict[str, Any]):
    from langchain_text_splitters import (
        MarkdownHeaderTextSplitter,
        MarkdownTextSplitter,
        RecursiveCharacterTextSplitter,
        TokenTextSplitter,
    )

    impl = spec["impl"]
    p = spec["params"]
    if impl == "markdown_header":
        return MarkdownHeaderTextSplitter(
            headers_to_split_on=[tuple(h) for h in p["headers_to_split_on"]])
    if impl == "markdown_header_keep":
        return MarkdownHeaderTextSplitter(
            headers_to_split_on=[tuple(h) for h in p["headers_to_split_on"]],
            strip_headers=False)
    if impl == "markdown_recursive":
        return MarkdownTextSplitter(chunk_size=p["chunk_size"],
                                    chunk_overlap=p["chunk_overlap"])
    if impl == "recursive":
        return RecursiveCharacterTextSplitter(
            chunk_size=p["chunk_size"], chunk_overlap=p["chunk_overlap"])
    if impl == "token":
        return TokenTextSplitter(chunk_size=p["chunk_size"],
                                 chunk_overlap=p["chunk_overlap"],
                                 encoding_name="cl100k_base")
    raise ValueError(f"impl splitter tidak dikenal: {impl!r}")


def split_all(spec, docs, fmt):
    splitter = build_splitter(spec)
    can_split_documents = hasattr(splitter, "split_documents")
    # >>> LATIHAN-05 tokenizer model embedding dihitung per potongan; dimuat
    # sekali di luar loop supaya tidak menagih tokenizer tiap potongan.
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(TOKENIZER_MODEL)

    def n_tokens(text: str) -> int:
        return len(tok(text, add_special_tokens=True,
                       truncation=False)["input_ids"])
    # <<< LATIHAN-05
    out: List[Dict[str, Any]] = []
    for d in docs:
        text = d.get("text_clean")
        if not isinstance(text, str):
            raise ValueError("job ini bukan skema 3: tidak ada text_clean")
        if can_split_documents:
            try:
                from langchain_core.documents import Document
                wrapper = Document(page_content=text,
                                   metadata=dict(d.get("metadata") or {}))
            except ImportError:
                wrapper = None
            parts = (splitter.split_documents([wrapper]) if wrapper is not None
                     else splitter.split_text(text))
        else:
            parts = splitter.split_text(text)
        for j, part in enumerate(parts, 1):
            if hasattr(part, "page_content"):
                content = part.page_content
                meta = dict(part.metadata or {})
            else:
                content = str(part)
                meta = {}
            # >>> LATIHAN-04 jejak asal: potongan tanpa source_file tidak bisa
            # dibaca ulang sebagai "dari SOP mana". Salinan ini mengikuti
            # pola pz/indexer.py:50, ditandai supaya jelas bukan bawaan.
            meta["source_file"] = (d.get("metadata") or {}).get(
                "source_file") or d.get("source") or ""
            meta["source_doc"] = d.get("source") or ""
            meta["doc_i"] = d.get("i")
            meta["format"] = fmt
            if fmt != "md":
                meta["comparable"] = False
            # <<< LATIHAN-04
            out.append({"i": len(out) + 1, "doc_i": d.get("i"),
                        "part": j, "chars": len(content),
                        "tokens": n_tokens(content),
                        "text": content, "metadata": meta})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--splitter", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    result: Dict[str, Any] = {
        "schema": SCHEMA, "job": args.job, "splitter": args.splitter,
        "ok": False, "error": None, "source": None, "format": None,
        "n_chunks": 0, "chunks": [], "stats": {}, "notes": [],
        "elapsed_s": None,
    }
    t0 = time.time()
    try:
        src_path = HASIL / f"{args.job}.json"
        src = load_json(src_path)
        if src.get("schema", 1) < 3:
            raise ValueError("job lama (skema < 3): tidak ada text_clean")
        fmt = (src.get("format") or
               {"part1_md": "md", "part2_pdf": "pdf",
                "part3_csv": "csv"}.get(src.get("dataset")))
        spec = pick_splitter(args.splitter, fmt)
        emit("start", job=args.job, dataset=src.get("dataset"), format=fmt,
             loader=src.get("loader"), splitter=args.splitter,
             n_docs=src.get("n_docs"))
        result["source"] = {"job": args.job, "dataset": src.get("dataset"),
                            "loader": src.get("loader"),
                            "format": fmt, "n_docs": src.get("n_docs"),
                            "clean_chars": src.get("totals", {}).get(
                                "clean_chars")}
        result["format"] = fmt
        result["splitter_spec"] = spec
        chunks = split_all(spec, src.get("docs", []), fmt)
        result["chunks"] = chunks
        result["n_chunks"] = len(chunks)
        sizes = [c["chars"] for c in chunks]
        toks = [c["tokens"] for c in chunks]
        result["stats"] = {
            "min": min(sizes) if sizes else 0,
            "median": statistics.median(sizes) if sizes else 0,
            "max": max(sizes) if sizes else 0,
            "under_100": sum(1 for s in sizes if s < 100),
            "total_chars": sum(sizes),
            # >>> LATIHAN-05 ringkasan token model embedding per potongan.
            "tokens_min": min(toks) if toks else 0,
            "tokens_median": statistics.median(toks) if toks else 0,
            "tokens_max": max(toks) if toks else 0,
            "tokens_over_256": sum(1 for t in toks if t > 256),
            "total_tokens": sum(toks),
            # <<< LATIHAN-05
        }
        result["measure"] = {
            "input": "text_clean",
            "tokenizer": TOKENIZER_MODEL,
            "token_count_method": "add_special_tokens=True, truncation=False",
            "token_limit_effective": 256,
            "tokenizer_note": "tokens per potongan dihitung dengan tokenizer "
                              "model embedding; splitter token_200 sendiri "
                              "memakai cl100k_base (lihat splitter.json), jadi "
                              "angkanya bisa berbeda",
        }
        if fmt != "md":
            result["notes"].append(
                f"Format {fmt} bukan jalur produksi (T34-11); potongan "
                "tidak sebanding langsung dengan markdown.")
        for n in result["notes"]:
            emit("note", text=n)
        emit("chunk", n=result["n_chunks"], stats=result["stats"])
        result["ok"] = True
        emit("summary", n_chunks=result["n_chunks"], stats=result["stats"],
             elapsed_s=round(time.time() - t0, 2))
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["traceback"] = traceback.format_exc()[-2000:]
        emit("error", text=result["error"])
    result["elapsed_s"] = round(time.time() - t0, 2)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    emit("done", out=str(out_path))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
