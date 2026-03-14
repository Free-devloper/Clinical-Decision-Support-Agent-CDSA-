from __future__ import annotations

import argparse

from app.config import get_settings
from app.services.ingestion import (
    InMemoryVectorIndexer,
    LiteratureIngestionPipeline,
    OpenSearchVectorIndexer,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest seeded and PubMed literature into the configured vector store.")
    parser.add_argument(
        "--query",
        action="append",
        dest="queries",
        default=[],
        help="PubMed search term to fetch and ingest. Repeat for multiple queries.",
    )
    parser.add_argument(
        "--max-results",
        type=int,
        default=10,
        help="Maximum PubMed results per query.",
    )
    parser.add_argument(
        "--backend",
        choices=["memory", "opensearch"],
        default="memory",
        help="Where to write the ingested chunks.",
    )
    args = parser.parse_args()

    settings = get_settings()
    pipeline = LiteratureIngestionPipeline(settings)
    indexer = OpenSearchVectorIndexer(settings) if args.backend == "opensearch" else InMemoryVectorIndexer()
    indexed = pipeline.run(indexer, query_terms=args.queries, max_results=args.max_results)
    print(f"Indexed {indexed} document chunks into the configured vector store.")


if __name__ == "__main__":
    main()
