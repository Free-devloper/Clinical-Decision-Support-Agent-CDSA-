from app.config import Settings
from app.services.ingestion import InMemoryVectorIndexer, LiteratureIngestionPipeline
from app.services.rag import LiteratureDocument


def test_literature_pipeline_produces_chunks():
    pipeline = LiteratureIngestionPipeline()
    indexer = InMemoryVectorIndexer()
    indexed = pipeline.run(indexer)
    assert indexed == len(indexer.chunks)
    assert indexed > 0


def test_literature_pipeline_can_include_live_pubmed_documents():
    settings = Settings(ncbi_email="test@example.com")
    pipeline = LiteratureIngestionPipeline(settings)
    pipeline.pubmed_client = type(
        "FakePubMedClient",
        (),
        {
            "search_ids": staticmethod(lambda query, max_results=10: ["12345"]),
            "fetch_documents": staticmethod(
                lambda ids: [
                    LiteratureDocument(
                        title="Live PubMed Article",
                        source="PubMed",
                        excerpt="Live ingestion content for testing.",
                        url="https://pubmed.ncbi.nlm.nih.gov/12345/",
                        keywords=("live", "pubmed", "testing"),
                    )
                ]
            ),
        },
    )()
    indexer = InMemoryVectorIndexer()
    indexed = pipeline.run(indexer, query_terms=["clinical decision support"], max_results=1)
    assert indexed > 0
    assert any(chunk.title == "Live PubMed Article" for chunk in indexer.chunks)
