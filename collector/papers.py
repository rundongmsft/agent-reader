"""Build the paper index and abstract bundles from matched conference records."""
import argparse
import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from catalogue import DATA, save_json


VENUES = {
    "neurips": "NeurIPS", "icml": "ICML", "iclr": "ICLR", "acl": "ACL",
    "emnlp": "EMNLP", "naacl": "NAACL", "eacl": "EACL", "cvpr": "CVPR",
    "aaai": "AAAI", "ijcai": "IJCAI", "aamas": "AAMAS",
}
TOPICS = (
    "智能体与协作", "推理与规划", "记忆与检索", "训练与对齐",
    "多模态与具身", "评测与安全", "效率与部署", "模型与应用",
)


def load_snapshot(path):
    """Read only public proceedings fields from the desktop paper library."""
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        for row in db.execute("""
            SELECT uid, source, date, track, title, chinese, authors, topic, tags, url, pdf,
                   work, citations, checked, preprint, abstract_source, abstract, translation
            FROM papers
        """):
            doc = dict(row)
            doc["tags"] = json.loads(doc["tags"])
            yield doc
    finally:
        db.close()


def first_pages(years, abstracts):
    """Keep the first results and their abstracts readable while the search indexes load."""
    items = [card for year in sorted(years, reverse=True) for card in years[year]]
    ranks = {"Oral": 0, "Spotlight": 1}

    def cited(item):
        return item["citations"] if item["citations"] is not None else -1

    ranked = sorted(items, key=lambda item: (ranks.get(item["track"], 2), -cited(item)))
    latest = sorted(ranked, key=lambda item: item["date"], reverse=True)
    first = {
        "latest": latest[:24],
        "oldest": sorted(ranked, key=lambda item: item["date"])[:24],
        "citations": sorted(latest, key=cited, reverse=True)[:24],
    }
    ids = {card["uid"] for page in first.values() for card in page}
    return {
        "first": first,
        "firstDetails": {uid: abstracts[uid[:2]][uid] for uid in sorted(ids)},
        "sourceCounts": Counter(item["source"] for item in items),
        "topicCounts": Counter(item["topic"] for item in items),
        "tagCounts": Counter(tag for item in items for tag in item["tags"]),
    }


def publish(docs):
    updated = ""
    years = defaultdict(list)
    abstracts = defaultdict(dict)
    ids = set()
    cited = 0
    for doc in docs:
        uid = doc["uid"]
        if not re.fullmatch("[a-f0-9]{20}", uid) or uid in ids:
            raise ValueError(f"Invalid or duplicate ID: {uid}")
        ids.add(uid)
        if doc["source"] not in VENUES or not re.fullmatch(r"\d{4}-\d{2}", doc["date"]):
            raise ValueError(f"Check conference for {uid}")
        if not all(doc[field].startswith("https://") for field in ("url", "pdf")):
            raise ValueError(f"Check links for {uid}")
        if not all(doc[key] for key in ("title", "chinese", "authors", "abstract", "translation")):
            raise ValueError(f"Incomplete: {uid}")
        if doc["citations"] is not None:
            if doc["citations"] < 0 or not re.fullmatch(r"W\d+", doc["work"]):
                raise ValueError(f"Unmatched citation data for {uid}")
            cited += 1
        if doc["topic"] not in TOPICS or not isinstance(doc["tags"], list):
            raise ValueError(f"Unknown topic or tags for {uid}")
        updated = max(updated, doc["checked"])
        card = {key: doc[key] for key in ("uid", "source", "date", "title", "chinese", "authors",
                                          "track", "work", "citations", "topic", "tags")}
        if doc["preprint"]:
            card["preprint"] = True
        years[doc["date"][:4]].append(card)
        abstracts[uid[:2]][uid] = {
            field: doc[field] for field in ("url", "pdf", "abstract", "translation", "abstract_source")
        }
    if not ids:
        raise ValueError("Empty paper library")
    for year, cards in years.items():
        cards.sort(key=lambda item: (item["date"], item["uid"]), reverse=True)
        save_json(DATA / "papers" / f"{year}.json", cards)
    for prefix, details in abstracts.items():
        save_json(DATA / "abstracts" / f"{prefix}.json", dict(sorted(details.items())))
    save_json(DATA / "papers.json", {
        "sources": VENUES, "topics": list(TOPICS), "years": sorted(years, reverse=True),
        "updated": updated, "count": len(ids), "cited": cited,
        **first_pages(years, abstracts),
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="Path to a bilingual papers.sqlite3 snapshot")
    args = parser.parse_args()
    publish(load_snapshot(args.database))
