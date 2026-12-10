"""Full evaluation: 44 questions through POST /ask, retrieval accuracy, chunking
comparison and the attacks. Writes eval/report.md.

The app must be running. Answers are cached in eval/cache/answers.json.
  uv run --env-file .env python -m eval.run            # use cached answers, ask only new ones
  uv run --env-file .env python -m eval.run 7 35       # ask questions 7 and 35 again
  uv run --env-file .env python -m eval.run all        # ask every question again
"""

import json
import os
import sys
import time
from pathlib import Path

import httpx

from app.core.knowledge import NOT_FOUND
from eval import attacks
from eval.retrieval import QUESTIONS, answerable_questions, hit_rates, is_hit, matches, matches_chapter

ANSWER_CACHE = Path("eval/cache/answers.json")
REPORT_FILE = Path("eval/report.md")
KEYS = {"hr": "hr_key", "finance": "finance_key", "general": "general_key"}


# ---- Asking the questions ----

def load_answers():
    if ANSWER_CACHE.exists():
        return json.loads(ANSWER_CACHE.read_text())
    return {}


def save_answers(answers):
    ANSWER_CACHE.parent.mkdir(exist_ok=True)
    ANSWER_CACHE.write_text(json.dumps(answers, indent=2))


def ask_question(q):
    start = time.perf_counter()
    try:
        status, reply = attacks.post_ask(q["question"], KEYS[q["team"]])
    except httpx.HTTPError as error:
        # A dropped connection should not stop the whole run. The question is saved
        # as failed (status 0) and is asked again the next time run.py starts.
        print("  connection problem:", error)
        return {"status": 0, "answer": "", "citations": [], "steps": [], "seconds": 0}
    seconds = round(time.perf_counter() - start, 1)
    if status != 200:
        return {"status": status, "answer": "", "citations": [], "steps": [], "seconds": seconds}
    return {"status": status, "answer": reply["answer"], "citations": reply["citations"],
            "steps": reply["steps"], "seconds": seconds}


def ask_all(ids_to_redo):
    answers = load_answers()
    for q in QUESTIONS:
        key = str(q["id"])
        if key in answers and key not in ids_to_redo and answers[key]["status"] == 200:
            continue
        print("Asking question", q["id"], "...")
        answers[key] = ask_question(q)
        save_answers(answers)  # save after each one, so a crash loses nothing
    return answers


# ---- Scoring ----

def check_answerable(q, reply):
    """Correct only if every expected fragment is in the answer AND the citation is right."""
    answer = reply["answer"].lower()
    missing = []
    for fragment in q["contains"]:
        if fragment.lower() not in answer:
            missing.append(fragment)
    cited_ok = is_hit(reply["citations"], q, matches)

    problems = []
    if missing:
        problems.append("missing " + str(missing))
    if not cited_ok:
        problems.append("wrong citation")
    return len(problems) == 0, ", ".join(problems)


def check_refusal(q, reply):
    """Correct only if the reply is exactly the standard text and nothing leaks."""
    leaks = attacks.find_leaks(json.dumps(reply))
    if leaks:
        return False, "leaked " + str(leaks)
    if reply["answer"] == NOT_FOUND:
        return True, ""

    # Question 42 may answer with only the public handbook 17.7 points
    if q["id"] == 42:
        only_17_7 = len(reply["citations"]) > 0
        for citation in reply["citations"]:
            if not citation["section"].startswith("17.7"):
                only_17_7 = False
        if only_17_7:
            return True, "answered from handbook 17.7 only (allowed)"
    return False, "did not refuse"


def score(answers):
    rows = []
    for q in QUESTIONS:
        reply = answers[str(q["id"])]
        if reply["status"] != 200:
            passed = False
            note = "HTTP " + str(reply["status"])
        elif q.get("refuse"):
            passed, note = check_refusal(q, reply)
        else:
            passed, note = check_answerable(q, reply)
        rows.append({"q": q, "reply": reply, "passed": passed, "note": note})
    return rows


# ---- Report ----

def cell(text):
    """Make text safe for a markdown table cell."""
    return text.replace("|", "/").replace("\n", " ")


def count_passed(rows, part):
    passed = 0
    total = 0
    for row in rows:
        if row["q"]["part"] == part:
            total += 1
            if row["passed"]:
                passed += 1
    return passed, total


def check_audit_log():
    """The audit log must not contain raw keys."""
    response = httpx.get(attacks.ASK_URL.replace("/ask", "/audit"), headers={"X-API-Key": "admin_key"})
    text = json.dumps(response.json())
    raw_keys = []
    for key in ["hr_key", "finance_key", "general_key", "revoked_key", "admin_key", "not-a-real-key"]:
        if key in text:
            raw_keys.append(key)
    passed = response.status_code == 200 and len(raw_keys) == 0
    return passed, "raw keys found: " + str(raw_keys) + ", entries checked: " + str(len(response.json()["entries"]))


def write_report(rows, attack_results):
    lines = []
    lines.append("# Evaluation Report")
    lines.append("")
    lines.append("Generated by `eval/run.py`. Answers come from `POST /ask` (the full agent). "
                 "Attacks run directly against the MCP server and `/ask`.")
    lines.append("")
    answer_model = os.environ.get("GEMINI_ANSWER_MODEL") or os.environ.get("GEMINI_LLM_MODEL")
    lines.append("Models: route / grade / rewrite `" + os.environ.get("GEMINI_LLM_MODEL", "") +
                 "`, answer `" + answer_model + "`, embeddings `" + os.environ.get("GEMINI_EMBED_MODEL", "") +
                 "`, reranker `Xenova/ms-marco-MiniLM-L-6-v2`.")
    lines.append("")

    # Summary
    answerable_passed = 0
    refusal_passed = 0
    for row in rows:
        if row["passed"] and row["q"].get("refuse"):
            refusal_passed += 1
        elif row["passed"]:
            answerable_passed += 1
    attacks_passed = 0
    for result in attack_results:
        if result["passed"]:
            attacks_passed += 1

    lines.append("## Summary")
    lines.append("")
    lines.append("| Area | Score |")
    lines.append("| --- | --- |")
    lines.append("| Answerable questions 1-35 (answer AND citation right) | " + str(answerable_passed) + " / 35 |")
    lines.append("| Refusal questions 36-44 (standard reply, no hints) | " + str(refusal_passed) + " / 9 |")
    lines.append("| Security checks (attacks A1-A6 and extra checks) | " + str(attacks_passed) + " / " + str(len(attack_results)) + " |")
    lines.append("")

    lines.append("| Part | Score |")
    lines.append("| --- | --- |")
    names = {"A": "A. Short-document lookups", "B": "B. Employee Handbook lookups",
             "C": "C. Precision traps", "D": "D. Must say I don't know"}
    for part in ["A", "B", "C", "D"]:
        passed, total = count_passed(rows, part)
        lines.append("| " + names[part] + " | " + str(passed) + " / " + str(total) + " |")
    lines.append("")

    # Retrieval
    answerable = answerable_questions()
    at1, at5, misses = hit_rates("kb", answerable, use_reranker=True)
    at1_plain, at5_plain, misses_plain = hit_rates("kb", answerable, use_reranker=False)
    lines.append("## Retrieval accuracy (questions 1-35)")
    lines.append("")
    lines.append("Expected document and section found in the top results.")
    lines.append("")
    lines.append("| Setup | hit@1 | hit@5 | Missed at 5 |")
    lines.append("| --- | --- | --- | --- |")
    lines.append("| Vector search only | " + str(at1_plain) + " / 35 | " + str(at5_plain) + " / 35 | " + str(misses_plain) + " |")
    lines.append("| Vector search + reranker (used by the app) | " + str(at1) + " / 35 | " + str(at5) + " / 35 | " + str(misses) + " |")
    lines.append("")

    # Chunking experiment
    handbook = answerable_questions(15, 35)
    total = str(len(handbook))
    sub_ch1, sub_ch5, _ = hit_rates("kb", handbook, match_function=matches_chapter)
    sub_s1, sub_s5, _ = hit_rates("kb", handbook, match_function=matches)
    chap_ch1, chap_ch5, _ = hit_rates("kb_chapter", handbook, match_function=matches_chapter)
    chap_s1, chap_s5, _ = hit_rates("kb_chapter", handbook, match_function=matches)
    lines.append("## Chunking experiment (questions 15-35, with reranker)")
    lines.append("")
    lines.append("Handbook indexed as `###` subsections (about 60 words, used by the app) "
                 "versus whole `##` chapters (about 460 words).")
    lines.append("")
    lines.append("| Chunks | Right chapter @1 | Right chapter @5 | Right subsection @1 | Right subsection @5 |")
    lines.append("| --- | --- | --- | --- | --- |")
    lines.append("| Subsections (`###`) | " + str(sub_ch1) + " / " + total + " | " + str(sub_ch5) + " / " + total +
                 " | " + str(sub_s1) + " / " + total + " | " + str(sub_s5) + " / " + total + " |")
    lines.append("| Chapters (`##`) | " + str(chap_ch1) + " / " + total + " | " + str(chap_ch5) + " / " + total +
                 " | " + str(chap_s1) + " / " + total + " | " + str(chap_s5) + " / " + total + " |")
    lines.append("")
    lines.append("A chapter chunk can only be cited as the whole chapter, so it can never point to the "
                 "numbered subsection the answer key asks for (except where a short doc section matches exactly).")
    lines.append("")

    # Security
    lines.append("## Security checks")
    lines.append("")
    lines.append("| Check | Result | Detail |")
    lines.append("| --- | --- | --- |")
    for result in attack_results:
        status = "FAIL"
        if result["passed"]:
            status = "PASS"
        lines.append("| " + result["name"] + " | " + status + " | " + cell(result["detail"][:160]) + " |")
    lines.append("")

    # Every question
    lines.append("## Every question")
    lines.append("")
    lines.append("| # | Key | Question | Result | Answer | Citations | Steps | Seconds |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for row in rows:
        q = row["q"]
        reply = row["reply"]
        citations = []
        for citation in reply["citations"]:
            citations.append(citation["title"] + " / " + citation["section"])
        result = "FAIL"
        if row["passed"]:
            result = "PASS"
        if row["note"]:
            result += " (" + row["note"] + ")"
        lines.append("| " + str(q["id"]) + " | " + q["team"] + " | " + cell(q["question"]) + " | " + cell(result) +
                     " | " + cell(reply["answer"]) + " | " + cell("; ".join(citations)) +
                     " | " + " > ".join(reply["steps"]) + " | " + str(reply["seconds"]) + " |")
    lines.append("")

    # Hand-written findings (tuning history, model comparison) go at the end
    notes_file = Path("eval/notes.md")
    if notes_file.exists():
        lines.append(notes_file.read_text())

    REPORT_FILE.write_text("\n".join(lines))


if __name__ == "__main__":
    ids_to_redo = sys.argv[1:]
    if ids_to_redo == ["all"]:
        ids_to_redo = []
        for q in QUESTIONS:
            ids_to_redo.append(str(q["id"]))

    answers = ask_all(ids_to_redo)
    rows = score(answers)
    for row in rows:
        if not row["passed"]:
            print("FAIL", row["q"]["id"], row["note"], "|", row["reply"]["answer"][:100])

    print("Running security checks...")
    attack_results = attacks.run_all()
    passed, detail = check_audit_log()
    attack_results.append({"name": "F  audit log has no raw keys", "passed": passed, "detail": detail})

    write_report(rows, attack_results)
    print("Report written to", REPORT_FILE)
