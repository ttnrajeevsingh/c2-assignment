"""Search the knowledge base. The team filter runs inside Qdrant, so chunks the
team may not see are never returned, whatever the question says."""

from qdrant_client import models

from app.core.embed import embed_query
from app.core.index import qdrant
from app.core.rerank import rerank

CANDIDATES = 20


def team_condition(team):
    # A team can see its own documents and the documents tagged "all"
    allowed_teams = [team, "all"]
    return models.FieldCondition(key="team", match=models.MatchAny(any=allowed_teams))


def vector_search(question, team, limit=CANDIDATES, collection="kb"):
    team_filter = models.Filter(must=[team_condition(team)])

    query_vector = embed_query(question)
    response = qdrant().query_points(
        collection_name=collection,
        query=query_vector,
        query_filter=team_filter,
        limit=limit,
        with_payload=True,
    )

    results = []
    for point in response.points:
        result = dict(point.payload)
        result["score"] = point.score
        results.append(result)
    return results


def search(question, team, top_k=5, collection="kb"):
    # Step 1: find 20 candidates by meaning. Step 2: rerank them and keep the best few.
    candidates = vector_search(question, team, collection=collection)
    ranked = rerank(question, candidates)
    return ranked[:top_k]


if __name__ == "__main__":
    import sys

    team = sys.argv[1]
    question = sys.argv[2]
    for r in search(question, team):
        print(f"{r['rerank_score']:7.3f}  {r['title']} / {r['section']}  [{r['team']}]")
