"""Check that the public indexes, assets and reading files form a consistent snapshot."""
import json
import re
from collections import Counter
from pathlib import Path


SITE = Path(__file__).resolve().parents[1] / "site"
DATA = SITE / "data"


def read(path):
    return json.loads(path.read_bytes())


def validate_index(cards, meta):
    seen = set()
    for card in cards:
        uid = card["uid"]
        if not re.fullmatch("[a-f0-9]{20}", uid) or uid in seen:
            raise ValueError(f"Invalid or duplicate ID: {uid}")
        seen.add(uid)
        if not card["title"] or not card["chinese"] or not card["tags"]:
            raise ValueError(f"Missing title or tags: {uid}")
        if card["source"] not in meta["sources"] or card["topic"] not in meta["topics"]:
            raise ValueError(f"Bad navigation category: {uid}")
        if {"favorite", "position", "seen", "filename", "revision"} & card.keys():
            raise ValueError(f"Non-public field in index: {uid}")
    return seen


def image_exists(folder, name):
    if name and (not re.fullmatch(r"[0-9a-f]{24}\.webp", name) or not (SITE / folder / name).is_file()):
        raise ValueError(f"Missing image: {name}")


def validate_blogs():
    blogs = read(DATA / "blogs.json")
    ids = validate_index(blogs["items"], blogs)
    for item in blogs["items"]:
        image_exists("covers", item["cover"])
        if not item["url"].startswith("https://"):
            raise ValueError(item["uid"])
    details = set()
    for file in (DATA / "posts").glob("*.json"):
        for uid, post in read(file).items():
            if file.stem != uid[0] or not post["body"]:
                raise ValueError(f"Incomplete blog: {uid}")
            for block in post["body"] + post["translated"]:
                if block["kind"] == "image":
                    image_exists("images", block["file"])
            details.add(uid)
    if not ids or ids != details:
        raise ValueError("Blog index and reading files disagree")
    return ids


def validate_papers():
    papers = read(DATA / "papers.json")
    cards = [c for year in papers["years"] for c in read(DATA / "papers" / (year + ".json"))]
    ids = validate_index(cards, papers)
    by_id = {card["uid"]: card for card in cards}
    preview = set()
    for order in ("latest", "oldest", "citations"):
        page = papers["first"][order]
        page_ids = validate_index(page, papers)
        if len(page_ids) != min(24, len(cards)) or any(by_id.get(c["uid"]) != c for c in page):
            raise ValueError(f"Inconsistent first page: {order}")
        preview.update(page_ids)
    if preview != papers["firstDetails"].keys():
        raise ValueError("First page abstracts do not match the index")
    for field in ("source", "topic"):
        if papers[field + "Counts"] != Counter(c[field] for c in cards):
            raise ValueError(f"Inconsistent paper counts for {field}")
    if papers["tagCounts"] != Counter(tag for c in cards for tag in c["tags"]):
        raise ValueError("Inconsistent paper tag counts")
    cited = [c for c in cards if c["citations"] is not None]
    if len(cited) != papers["cited"] or not all(re.fullmatch(r"W\d+", c["work"]) for c in cited):
        raise ValueError("Inconsistent citation data")
    details = set()
    for file in (DATA / "abstracts").glob("*.json"):
        for uid, paper in read(file).items():
            if uid in preview and papers["firstDetails"][uid] != paper:
                raise ValueError(f"Inconsistent first page abstract: {uid}")
            if file.stem != uid[:2] or not paper["abstract"] or not re.search("[一-鿿]", paper["translation"]):
                raise ValueError(f"Missing bilingual abstract: {uid}")
            if not all(paper[key].startswith("https://") for key in ("url", "pdf")):
                raise ValueError(f"Missing conference or PDF link: {uid}")
            details.add(uid)
    if not ids or ids != details or len(ids) != papers["count"]:
        raise ValueError("Paper index and reading files disagree")
    return ids


if __name__ == "__main__":
    blogs = validate_blogs()
    papers = validate_papers()
    if blogs & papers:
        raise ValueError("A paper and a blog post share an ID")
    print(f"Verified {len(blogs)} blog posts and {len(papers)} papers")
