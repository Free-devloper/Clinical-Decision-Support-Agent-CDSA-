from app.services.ingestion import InMemoryVectorIndexer, LiteratureIngestionPipeline


if __name__ == "__main__":
    pipeline = LiteratureIngestionPipeline()
    indexed = pipeline.run(InMemoryVectorIndexer())
    print(f"Indexed {indexed} document chunks into the configured vector store.")
