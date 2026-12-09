"""Gemini embeddings.
gemini-embedding-2 merges a plain list of texts into ONE vector, so each text is sent as
its own Content. It also uses text prefixes instead of task_type."""

import os
import time

from google import genai
from google.genai import types

DIMENSIONS = 768
BATCH_SIZE = 50


def embed_texts(texts):
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    contents = []
    for text in texts:
        contents.append(types.Content(parts=[types.Part(text=text)]))
    config = types.EmbedContentConfig(output_dimensionality=DIMENSIONS)

    # Retry a few times when Gemini is busy (429) or unavailable (503)
    for attempt in range(5):
        try:
            result = client.models.embed_content(
                model=os.environ["GEMINI_EMBED_MODEL"], contents=contents, config=config)
            return [e.values for e in result.embeddings]
        except Exception as error:
            busy = "429" in str(error) or "503" in str(error)
            if not busy or attempt == 4:
                raise
            time.sleep(15 * (attempt + 1))


def embed_documents(items):
    """items is a list of (title, text). Returns one vector per item."""
    vectors = []
    for start in range(0, len(items), BATCH_SIZE):
        texts = []
        for title, text in items[start:start + BATCH_SIZE]:
            texts.append("title: " + title + " | text: " + text)
        vectors += embed_texts(texts)
    return vectors


# The same question always gives the same vector, so we remember the ones we made.
# This saves free-tier quota when the same questions are asked again (for example in the eval).
query_cache = {}


def embed_query(question):
    if question not in query_cache:
        query_cache[question] = embed_texts(["task: question answering | query: " + question])[0]
    return query_cache[question]
