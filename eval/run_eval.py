"""Evaluation script computing Recall@1 and Recall@5 across keyword, semantic, and hybrid modes."""

from __future__ import annotations

import json
from pathlib import Path

from core.config import load_config
from core.embedder import Embedder
from core.indexer import index_folder
from core.search import search
from core.store import IndexStore


def _matches_expected(file_path: str, expected_list: list[str]) -> bool:
    name = Path(file_path).name
    return any(exp in name for exp in expected_list)


def evaluate_mode(
    queries: list[dict],
    mode: str,
    store: IndexStore,
    embedder: Embedder,
) -> tuple[float, float]:
    r1_hits = 0
    r5_hits = 0
    for item in queries:
        results = search(
            item["query"],
            k=5,
            store=store,
            embedder=embedder,
            mode=mode,
        )
        matched_ranks = [
            idx
            for idx, res in enumerate(results, start=1)
            if _matches_expected(res.file_path, item["expected"])
        ]
        if matched_ranks:
            if matched_ranks[0] == 1:
                r1_hits += 1
            r5_hits += 1

    n = max(len(queries), 1)
    return r1_hits / n, r5_hits / n


def main() -> None:
    cfg = load_config()
    demo_dir = Path("demo_files")
    if not demo_dir.exists():
        print("demo_files/ not found. Run: python scripts/make_demo_data.py")
        return

    queries_path = Path(__file__).parent / "queries.json"
    queries = json.loads(queries_path.read_text(encoding="utf-8"))

    store = IndexStore(cfg)
    embedder = Embedder(cfg)
    try:
        index_folder(demo_dir, store=store, embedder=embedder, cfg=cfg)
        print(f"Evaluated {len(queries)} queries on {demo_dir}:\n")
        print(f"{'Mode':<12} | {'Recall@1':>10} | {'Recall@5':>10}")
        print("-" * 38)
        for mode in ("keyword", "semantic", "hybrid"):
            r1, r5 = evaluate_mode(queries, mode, store, embedder)
            print(f"{mode:<12} | {r1:>9.1%} | {r5:>9.1%}")
    finally:
        store.close()


if __name__ == "__main__":
    main()
