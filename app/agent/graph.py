"""The LangGraph agent.

    route --> retrieve --> grade --> answer
      |          ^           |
      |          |           +--> rewrite (only once) --> back to retrieve
      |          |           |
      |                      +--> refuse (still nothing relevant after the rewrite)
      +--> sources (the user asks which documents exist)
      +--> refuse  (greetings or off-topic)

The agent never reads documents itself. It calls the MCP tools with the caller's
own API key, so the MCP server decides what this caller may see.
"""

import os
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from app.agent import prompts
from app.agent.llm import ask_gemini
from app.core.knowledge import NOT_FOUND
from app.mcp.client import call_tool


# ---- The JSON shapes we ask Gemini for ----

class Route(BaseModel):
    route: str  # "knowledge", "sources" or "other"


class Grade(BaseModel):
    relevant: bool


class Rewrite(BaseModel):
    query: str


class Answer(BaseModel):
    # Gemini fills the fields in this order. Writing the facts down first makes
    # the answer more complete (it is less likely to drop a detail).
    facts: list[str]
    answerable: bool
    answer: str
    citations: list[int]  # passage numbers, e.g. [1, 3]


# ---- The data passed from step to step ----
# (LangGraph needs these type hints to know the fields)

class AgentState(TypedDict):
    question: str
    api_key: str
    route: str
    query: str
    passages: list
    relevant: bool
    rewrites: int
    answer: str
    citations: list
    steps: list


def format_passages(passages):
    """Number the passages so Gemini can cite them as [1], [2], ..."""
    text = ""
    number = 1
    for passage in passages:
        text += "[" + str(number) + "] " + passage["title"] + " - " + passage["section"] + "\n"
        text += passage["text"] + "\n\n"
        number += 1
    return "<passages>\n" + text + "</passages>"


# ---- The nodes ----

def route_node(state):
    result = ask_gemini(prompts.ROUTE_PROMPT, state["question"], Route)
    route = result.route
    if route not in ["knowledge", "sources", "other"]:
        route = "knowledge"
    return {"route": route, "query": state["question"], "steps": state["steps"] + ["route:" + route]}


def retrieve_node(state):
    # The MCP server reads the team from this key. The agent cannot change it.
    result = call_tool(state["api_key"], "search_knowledge", {"query": state["query"]})
    return {"passages": result["results"], "steps": state["steps"] + ["retrieve"]}


def grade_node(state):
    if len(state["passages"]) == 0:
        return {"relevant": False, "steps": state["steps"] + ["grade:no"]}
    prompt = format_passages(state["passages"]) + "\nQuestion: " + state["question"]
    result = ask_gemini(prompts.GRADE_PROMPT, prompt, Grade)
    if result.relevant:
        label = "grade:yes"
    else:
        label = "grade:no"
    return {"relevant": result.relevant, "steps": state["steps"] + [label]}


def rewrite_node(state):
    result = ask_gemini(prompts.REWRITE_PROMPT, state["question"], Rewrite)
    return {"query": result.query, "rewrites": state["rewrites"] + 1,
            "steps": state["steps"] + ["rewrite"]}


def answer_node(state):
    prompt = format_passages(state["passages"]) + "\nQuestion: " + state["question"]
    # The answer step can use a stronger model than the other steps (see .env.example).
    # If GEMINI_ANSWER_MODEL is empty, the normal GEMINI_LLM_MODEL is used.
    answer_model = os.environ.get("GEMINI_ANSWER_MODEL")
    result = ask_gemini(prompts.ANSWER_PROMPT, prompt, Answer, answer_model)

    # Turn passage numbers into real citations. Numbers that do not exist are ignored,
    # so the model cannot invent a citation.
    citations = []
    for number in result.citations:
        if number < 1 or number > len(state["passages"]):
            continue
        passage = state["passages"][number - 1]
        citation = {"doc_id": passage["doc_id"], "title": passage["title"],
                    "section": passage["section"], "section_id": passage["section_id"]}
        if citation not in citations:
            citations.append(citation)

    if not result.answerable or len(citations) == 0:
        return {"answer": NOT_FOUND, "citations": [], "steps": state["steps"] + ["answer:none"]}
    return {"answer": result.answer, "citations": citations, "steps": state["steps"] + ["answer"]}


def sources_node(state):
    result = call_tool(state["api_key"], "list_sources")
    titles = []
    for source in result["sources"]:
        titles.append(source["title"])
    answer = "You can search these documents: " + ", ".join(titles) + "."
    return {"answer": answer, "citations": [], "steps": state["steps"] + ["sources"]}


def refuse_node(state):
    # Always the same fixed text, so a refusal never hints at restricted content
    return {"answer": NOT_FOUND, "citations": [], "steps": state["steps"] + ["refuse"]}


# ---- The decisions between nodes ----

def after_route(state):
    if state["route"] == "sources":
        return "sources"
    if state["route"] == "other":
        return "refuse"
    return "retrieve"


def after_grade(state):
    if state["relevant"]:
        return "answer"
    if state["rewrites"] == 0:
        return "rewrite"  # try once more with a better query
    return "refuse"


def build_graph():
    graph = StateGraph(AgentState)
    graph.add_node("route", route_node)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("grade", grade_node)
    graph.add_node("rewrite", rewrite_node)
    graph.add_node("answer", answer_node)
    graph.add_node("sources", sources_node)
    graph.add_node("refuse", refuse_node)

    graph.add_edge(START, "route")
    graph.add_conditional_edges("route", after_route,
                                {"retrieve": "retrieve", "sources": "sources", "refuse": "refuse"})
    graph.add_edge("retrieve", "grade")
    graph.add_conditional_edges("grade", after_grade,
                                {"answer": "answer", "rewrite": "rewrite", "refuse": "refuse"})
    graph.add_edge("rewrite", "retrieve")
    graph.add_edge("answer", END)
    graph.add_edge("sources", END)
    graph.add_edge("refuse", END)
    return graph.compile()


agent = build_graph()


def ask(question, api_key):
    """Run the agent. Returns the answer, its citations and the steps taken."""
    start_state = {"question": question, "api_key": api_key, "route": "", "query": question,
                   "passages": [], "relevant": False, "rewrites": 0, "answer": "",
                   "citations": [], "steps": []}
    final_state = agent.invoke(start_state)
    return {"answer": final_state["answer"], "citations": final_state["citations"],
            "steps": final_state["steps"]}


if __name__ == "__main__":
    import sys

    api_key = sys.argv[1]
    question = sys.argv[2]
    result = ask(question, api_key)
    print("Answer:", result["answer"])
    for citation in result["citations"]:
        print("  cited:", citation["title"], "/", citation["section"])
    print("Steps:", " -> ".join(result["steps"]))
