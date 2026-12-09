"""Read the markdown docs and split them into chunks with metadata."""

from dataclasses import dataclass
from pathlib import Path


@dataclass
class Chunk:
    doc_id: str
    title: str
    team: str
    date: str
    version: str
    section: str  # used in citations, e.g. "5.3 Working From Another Country"
    text: str


def parse_front_matter(raw):
    """Split '---\\nkey: value\\n---\\nbody' into (metadata dict, body text)."""
    parts = raw.split("---", 2)
    header = parts[1]
    body = parts[2].strip()

    meta = {}
    for line in header.strip().splitlines():
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip()
    return meta, body


def split_sections(body, level):
    """Split the body at headings that start with `level` (for example '## ').
    Returns a list of (heading, text). Text before the first heading is ignored."""
    sections = []
    heading = None
    lines = []
    for line in body.splitlines():
        if line.startswith(level):
            if heading is not None:
                sections.append((heading, "\n".join(lines).strip()))
            heading = line[len(level):].strip()
            lines = []
        elif heading is not None:
            lines.append(line)
    if heading is not None:
        sections.append((heading, "\n".join(lines).strip()))
    return sections


def chunk_document(meta, body, handbook_level="### "):
    """Short docs: one chunk per '## ' section.
    The handbook has '### ' subsections: one chunk per subsection (handbook_level='### ')
    or one chunk per whole chapter (handbook_level='## ')."""
    level = "## "
    if "\n### " in body:
        level = handbook_level

    chunks = []
    for heading, text in split_sections(body, level):
        if text == "":
            continue
        chunks.append(Chunk(meta["doc_id"], meta["title"], meta["team"],
                            meta["date"], meta["version"], heading, text))
    return chunks


def load_chunks(docs_dir="sample_docs", handbook_level="### "):
    """Chunk every doc. When two files share a doc_id, keep only the newest version."""
    newest = {}  # doc_id -> (meta, body)
    for path in sorted(Path(docs_dir).glob("*.md")):
        meta, body = parse_front_matter(path.read_text())
        doc_id = meta["doc_id"]
        if doc_id not in newest or float(meta["version"]) > float(newest[doc_id][0]["version"]):
            newest[doc_id] = (meta, body)

    chunks = []
    for meta, body in newest.values():
        chunks += chunk_document(meta, body, handbook_level)
    return chunks


if __name__ == "__main__":
    for level in ["### ", "## "]:
        chunks = load_chunks(handbook_level=level)
        handbook = []
        for chunk in chunks:
            if chunk.doc_id == "all-employee-handbook":
                handbook.append(chunk)
        total_words = 0
        for chunk in handbook:
            total_words += len(chunk.text.split())
        print("handbook_level", repr(level), ":", len(chunks), "chunks in total,",
              len(handbook), "handbook chunks, about", total_words // len(handbook), "words each")
