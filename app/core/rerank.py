"""Reranker: reads the question and a chunk together and scores how well they match."""

import os

from fastembed.rerank.cross_encoder import TextCrossEncoder

DEFAULT_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"

# Loading a model is slow, so keep the ones we already loaded
loaded_models = {}


def rerank(question, chunks, model_name=None):
    if model_name is None:
        model_name = os.environ.get("RERANK_MODEL", DEFAULT_MODEL)
    if model_name not in loaded_models:
        loaded_models[model_name] = TextCrossEncoder(model_name=model_name)
    model = loaded_models[model_name]

    texts = []
    for chunk in chunks:
        texts.append(chunk["title"] + " - " + chunk["section"] + "\n" + chunk["text"])
    scores = list(model.rerank(question, texts))

    results = []
    for chunk, score in zip(chunks, scores):
        result = dict(chunk)  # copy, so the original chunk is not changed
        result["rerank_score"] = float(score)
        results.append(result)

    results.sort(key=lambda r: r["rerank_score"], reverse=True)
    return results
