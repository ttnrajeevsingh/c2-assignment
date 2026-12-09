"""Retrieval check: is the expected section in the top results?
Also compares rerankers, and chapter-sized chunks with subsection-sized chunks.
Run: uv run --env-file .env python -m eval.retrieval"""

import json
from pathlib import Path

from app.core.rerank import rerank
from app.core.search import vector_search

QUESTIONS = json.loads(Path("eval/questions.json").read_text())
CACHE_DIR = Path("eval/cache")
MODELS = ["none", "Xenova/ms-marco-MiniLM-L-6-v2", "Xenova/ms-marco-MiniLM-L-12-v2",
          "BAAI/bge-reranker-base"]


def matches(chunk, doc_id, section):
    """Does this chunk match the expected document and section?
    Handbook sections look like '5.3 Title', so '5.3' must match the start."""
    if chunk["doc_id"] != doc_id:
        return False
    return chunk["section"] == section or chunk["section"].startswith(section + " ")


def matches_chapter(chunk, doc_id, section):
    """Like matches(), but for handbook numbers only the chapter must match:
    expected '5.3' matches chunk '5. Remote and Hybrid Working' and '5.3 Working ...'."""
    if chunk["doc_id"] != doc_id:
        return False
    if section[0].isdigit():
        chapter = section.split(".")[0]
        return chunk["section"].startswith(chapter + ".")
    return chunk["section"] == section


def is_hit(top_chunks, question, match_function=matches):
    """True if the expected citation is among the chunks."""
    found = []
    for doc_id, section in question["cite"]:
        found_this_one = False
        for chunk in top_chunks:
            if match_function(chunk, doc_id, section):
                found_this_one = True
        found.append(found_this_one)

    if question.get("cite_all"):  # every expected citation must be found
        return all(found)
    return any(found)  # one of the acceptable citations is enough


def load_candidates(collection="kb"):
    """Vector search results (top 20) for every question. Saved to disk so we only
    call Gemini once per question."""
    cache_file = CACHE_DIR / ("candidates_" + collection + ".json")
    if cache_file.exists():
        return json.loads(cache_file.read_text())

    candidates = {}
    for q in QUESTIONS:
        candidates[str(q["id"])] = vector_search(q["question"], q["team"], collection=collection)
    CACHE_DIR.mkdir(exist_ok=True)
    cache_file.write_text(json.dumps(candidates))
    return candidates


def answerable_questions(first_id=1, last_id=35):
    selected = []
    for q in QUESTIONS:
        if "cite" in q and first_id <= q["id"] <= last_id:
            selected.append(q)
    return selected


def hit_rates(collection, questions, use_reranker=True, match_function=matches):
    """Returns (hits at 1, hits at 5, list of question ids missed at 5)."""
    candidates = load_candidates(collection)
    hits_at_1 = 0
    hits_at_5 = 0
    misses = []
    for q in questions:
        chunks = candidates[str(q["id"])]
        if use_reranker:
            chunks = rerank(q["question"], chunks)
        if is_hit(chunks[:1], q, match_function):
            hits_at_1 += 1
        if is_hit(chunks[:5], q, match_function):
            hits_at_5 += 1
        else:
            misses.append(q["id"])
    return hits_at_1, hits_at_5, misses


def compare_rerankers():
    candidates = load_candidates("kb")
    answerable = answerable_questions()
    refusals = []
    for q in QUESTIONS:
        if q.get("refuse"):
            refusals.append(q)

    for model in MODELS:
        misses = []
        top_scores = []
        for q in answerable:
            chunks = candidates[str(q["id"])]
            if model != "none":
                chunks = rerank(q["question"], chunks, model)
                top_scores.append(chunks[0]["rerank_score"])
            if not is_hit(chunks[:5], q):
                misses.append(q["id"])
        print(model, ": hit@5 =", len(answerable) - len(misses), "/", len(answerable), " misses:", misses)

        if model != "none":
            refusal_scores = []
            for q in refusals:
                chunks = rerank(q["question"], candidates[str(q["id"])], model)
                refusal_scores.append(chunks[0]["rerank_score"])
            print("    top score, answerable questions: lowest", round(min(top_scores), 2),
                  "| refusal questions: highest", round(max(refusal_scores), 2))


if __name__ == "__main__":
    compare_rerankers()
