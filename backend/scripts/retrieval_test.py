"""Standalone test script for the KrishakBandhu retrieval layer."""

import sys
from pathlib import Path

# Allow importing `app.*` when run from repo root or backend/.
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.retrieval import build_index, search  # noqa: E402

TEST_QUERIES = [
    # 5 English scheme queries
    ("EN-1", "How much money do farmers get per year under PM-KISAN?"),
    ("EN-2", "Who is excluded from PM-KISAN eligibility?"),
    ("EN-3", "How can a farmer apply for PM-KISAN registration?"),
    ("EN-4", "What is the main objective of PMKSY irrigation scheme?"),
    ("EN-5", "Which ministries implement PMKSY and Per Drop More Crop?"),
    # Same 5 queries in Odia script
    ("OR-1", "ପିଏମ୍-କିଷାନ ଯୋଜନାରେ ଚାଷୀଙ୍କୁ ବର୍ଷକୁ କେତେ ଟଙ୍କା ମିଳେ?"),
    ("OR-2", "ପିଏମ୍-କିଷାନ ଯୋଜନା ପାଇଁ କିଏ ଅଯୋଗ୍ୟ?"),
    ("OR-3", "ପିଏମ୍-କିଷାନ ପାଇଁ ଚାଷୀ କିପରି ଆବେଦନ କରିବେ?"),
    ("OR-4", "ପ୍ରଧାନମନ୍ତ୍ରୀ କୃଷି ସିଞ୍ଚାଇ ଯୋଜନା (PMKSY) ର ମୁଖ୍ୟ ଉଦ୍ଦେଶ୍ୟ କଣ?"),
    ("OR-5", "PMKSY ଏବଂ ପ୍ରତି ବୁନ୍ଦା ଅଧିକ ଫସଲ କେଉଁ ମନ୍ତ୍ରଣାଳୟ ଦ୍ୱାରା ପରିଚାଳିତ?"),
    # 2 off-topic queries (should return nothing)
    ("OFF-1", "What is the latest India vs Australia cricket match score?"),
    ("OFF-2", "How to cook chicken biryani at home?"),
]


def main() -> None:
    print("Building local ChromaDB index from data/schemes/*.md ...")
    summary = build_index()

    print("\n=== Indexing Summary ===")
    for scheme, stats in summary["per_scheme"].items():
        note = " [NO USABLE CHUNKS]" if stats["indexed"] == 0 else ""
        print(
            f"- {scheme}: indexed={stats['indexed']}, "
            f"skipped_unverified={stats['skipped_unverified']}{note}"
        )
    print(f"Total chunks indexed: {summary['total_indexed']}")

    print("\n=== Retrieval Test Queries (top 3 hits each) ===")
    for label, query in TEST_QUERIES:
        print(f"\n[{label}] Query: {query}")
        hits = search(query, k=3)
        if not hits:
            print("  -> (no hits above threshold)")
            continue
        for idx, hit in enumerate(hits, start=1):
            preview = hit["text"].replace("\n", " ")[:140]
            print(
                f"  {idx}. score={hit['score']} | {hit['scheme']} | "
                f"{hit['section']} | {hit['source_url']} ({hit['last_verified']})"
            )
            print(f"     {preview}...")


if __name__ == "__main__":
    main()
