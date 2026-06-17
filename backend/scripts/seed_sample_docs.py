"""
Seed script: ingests the sample documents in data/sample_docs using the
metadata manifest, so the pipeline has something real to query against
immediately after setup.

Run from backend/ with:
    python -m scripts.seed_sample_docs
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import get_settings
from app.core.models import DocumentMetadata
from app.core.pipeline import ingest_directory


def main():
    settings = get_settings()
    docs_dir = Path(settings.raw_docs_dir)
    manifest_path = docs_dir / "manifest.json"

    if not manifest_path.exists():
        print(f"No manifest found at {manifest_path}")
        return

    manifest = json.loads(manifest_path.read_text())
    metadata_lookup = {
        filename: DocumentMetadata(source_filename=filename, **meta)
        for filename, meta in manifest.items()
    }

    print(f"Ingesting {len(metadata_lookup)} documents from {docs_dir} ...")
    total_chunks = ingest_directory(str(docs_dir), metadata_lookup)
    print(f"Done. Created {total_chunks} chunks across {len(metadata_lookup)} documents.")
    print(f"Vector store persisted at: {settings.chroma_persist_dir}")


if __name__ == "__main__":
    main()
