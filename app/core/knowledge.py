"""The three operations behind the MCP tools.
The team is passed in by the server (it comes from the API key).
Every Qdrant query includes the team filter, so restricted text is never read."""

from qdrant_client import models

from app.core.index import qdrant
from app.core.search import search, team_condition

# The same reply for "does not exist" and "you are not allowed to see it",
# so nobody can tell that a restricted document exists.
NOT_FOUND = "I don't know. I could not find this in the documents available to you."

COLLECTION = "kb"


def make_section_id(section):
    """'5.3 Working From Another Country' -> '5-3-working-from-another-country'"""
    text = ""
    for letter in section.lower():
        if letter.isalnum():
            text += letter
        else:
            text += "-"
    while "--" in text:
        text = text.replace("--", "-")
    return text.strip("-")


def to_result(chunk):
    """Only the fields a caller needs, plus a section_id for get_document_section."""
    return {
        "doc_id": chunk["doc_id"],
        "title": chunk["title"],
        "section": chunk["section"],
        "section_id": make_section_id(chunk["section"]),
        "version": chunk["version"],
        "date": chunk["date"],
        "text": chunk["text"],
    }


def search_knowledge(team, query):
    chunks = search(query, team, collection=COLLECTION)
    if len(chunks) == 0:
        return {"found": False, "message": NOT_FOUND, "results": []}

    results = []
    for chunk in chunks:
        results.append(to_result(chunk))
    return {"found": True, "message": "", "results": results}


def get_document_section(team, doc_id, section):
    """section can be the id ('band-structure'), the heading ('Band Structure')
    or a handbook number ('5.3')."""
    wanted = make_section_id(section)

    # One query for both cases: a missing doc and a restricted doc both return no points
    doc_filter = models.Filter(must=[
        team_condition(team),
        models.FieldCondition(key="doc_id", match=models.MatchValue(value=doc_id)),
    ])
    points, _ = qdrant().scroll(
        collection_name=COLLECTION, scroll_filter=doc_filter, limit=1000, with_payload=True)

    for point in points:
        section_id = make_section_id(point.payload["section"])
        if section_id == wanted or section_id.startswith(wanted + "-"):
            return {"found": True, "message": "", "result": to_result(point.payload)}

    return {"found": False, "message": NOT_FOUND, "result": None}


def list_sources(team):
    team_filter = models.Filter(must=[team_condition(team)])
    points, _ = qdrant().scroll(
        collection_name=COLLECTION, scroll_filter=team_filter, limit=1000, with_payload=True)

    # Many chunks belong to the same document, so keep one entry per doc_id
    sources = {}
    for point in points:
        doc = point.payload
        if doc["doc_id"] not in sources:
            sources[doc["doc_id"]] = {
                "doc_id": doc["doc_id"],
                "title": doc["title"],
                "team": doc["team"],
                "version": doc["version"],
                "date": doc["date"],
            }

    source_list = list(sources.values())
    source_list.sort(key=lambda source: source["title"])
    return {"sources": source_list}
