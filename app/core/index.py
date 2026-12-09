"""Embed all chunks and store them in Qdrant.
Run: uv run --env-file .env python -m app.core.index"""

import os
import sys
import time
import uuid
from dataclasses import asdict

from qdrant_client import QdrantClient, models

from app.core.chunking import load_chunks
from app.core.embed import DIMENSIONS, embed_documents


def qdrant():
    return QdrantClient(url=os.environ.get("QDRANT_URL", "http://localhost:6333"))


def build_index(collection="kb", handbook_level="### "):
    chunks = load_chunks(handbook_level=handbook_level)

    # The document title and section name are embedded too, so they help matching
    items = []
    for chunk in chunks:
        items.append((chunk.title + " - " + chunk.section, chunk.text))
    vectors = embed_documents(items)

    client = qdrant()
    if client.collection_exists(collection):
        client.delete_collection(collection)
    client.create_collection(
        collection_name=collection,
        vectors_config=models.VectorParams(size=DIMENSIONS, distance=models.Distance.COSINE),
    )

    points = []
    for chunk, vector in zip(chunks, vectors):
        point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, chunk.doc_id + "/" + chunk.section))
        points.append(models.PointStruct(id=point_id, vector=vector, payload=asdict(chunk)))
    client.upsert(collection_name=collection, points=points)
    return len(chunks)


def index_if_missing(collection="kb"):
    """Used at startup: wait for Qdrant, then build the index only if it does not exist yet."""
    client = qdrant()
    connected = False
    exists = False
    for attempt in range(30):
        try:
            exists = client.collection_exists(collection)
            connected = True
            break
        except Exception:
            print("Waiting for Qdrant...")
            time.sleep(2)
    if not connected:
        raise SystemExit("Could not connect to Qdrant at " + os.environ.get("QDRANT_URL", ""))

    if exists:
        print("Index found, skipping indexing.")
        return
    print("No index yet. Indexing the documents (first start only)...")
    count = build_index(collection)
    print("Indexed", count, "chunks.")


if __name__ == "__main__":
    # Optional arguments: <collection name> <heading level>, e.g.  kb_chapter "## "
    collection = "kb"
    level = "### "
    if len(sys.argv) > 1:
        collection = sys.argv[1]
    if len(sys.argv) > 2:
        level = sys.argv[2]
    count = build_index(collection, level)
    print("Indexed", count, "chunks into", collection)
