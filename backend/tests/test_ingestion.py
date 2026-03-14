from app.services.ingestion import InMemoryVectorIndexer, LiteratureIngestionPipeline


def test_literature_pipeline_produces_chunks():
    pipeline = LiteratureIngestionPipeline()
    indexer = InMemoryVectorIndexer()
    indexed = pipeline.run(indexer)
    assert indexed == len(indexer.chunks)
    assert indexed > 0
