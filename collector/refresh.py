"""Incremental public-feed refresh for GitHub Actions."""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack
from datetime import date, timedelta

from catalogue import DATA, public_article, read_json, save_blogs
from content import get_article, prose
from discussions import article_key, discussions
from feeds import AGENT, SOURCES, discover
from translate import model_server, translate_article


def recent_posts(cards):
    """Overlap the previous update to catch late-indexed posts and transient failures."""
    since = date.fromisoformat(max(item["date"] for item in cards)) - timedelta(days=8)
    known = {article_key(card["url"]) for card in cards}
    entries = {}
    successful = 0
    with ThreadPoolExecutor(len(SOURCES)) as pool:
        feeds = {pool.submit(discover, name, 20): name for name in SOURCES}
        for job in as_completed(feeds):
            source = feeds[job]
            try:
                candidates, warnings = job.result()
            except Exception:
                logging.exception("Failed to query %s", source)
                continue
            successful += 1
            logging.info("%s · %d entries · %d feed errors", source, len(candidates), len(warnings))
            for entry in candidates:
                key = article_key(entry.url)
                if key and key not in known and (not entry.date or entry.date >= since.isoformat()):
                    entries[key] = entry
    if not successful:
        raise RuntimeError("All publisher requests failed")
    for entry in sorted(entries.values(), key=lambda entry: entry.date, reverse=True):
        try:
            article = get_article(entry)
            if not article.title or not article.date:
                continue
            if not since <= date.fromisoformat(article.date) <= date.today():
                continue
            if not AGENT.search(article.title) and not AGENT.search(prose(article.body)):
                continue
            yield article
        except Exception:
            logging.exception("Could not read %s", entry.url)


def update_heat(cards):
    articles = [(c["uid"], c["url"], c["date"]) for c in cards]
    best, errors = discussions(articles, threading.Event())
    for card in cards:
        hit = best.get(card["uid"])
        if hit:
            points, comments, story, checked = hit
            card["hn"] = {"points": points, "comments": comments, "id": story, "updated": checked}
    logging.info("Hacker News · %d matches · %d queries unavailable", len(best), len(errors))


def refresh():
    cards = read_json(DATA / "blogs.json")["items"]
    added = {}
    server = None
    with ExitStack() as stack:
        for article in recent_posts(cards):
            logging.info("New post · %s", article.url)
            if article.mode == "pending" and server is None:
                server = stack.enter_context(model_server())
            try:
                if article.mode == "pending":
                    translate_article(article, server)
                card, detail = public_article(article)
                added[card["uid"]] = detail
                cards.append(card)
            except Exception:
                logging.exception("Post deferred for retry: %s", article.url)
    update_heat(cards)
    save_blogs(cards, added, date.today().isoformat())
    logging.info("Saved %d posts, including %d new ones", len(cards), len(added))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    refresh()
