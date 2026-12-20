"""Match public Hacker News submissions to original publisher URLs."""
import logging
import time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import parse_qs, unquote, urlsplit

import requests


SEARCH = "https://hn.algolia.com/api/v1/search_by_date"
# Some publishers have changed the directories of existing articles.
PUBLISHERS = {
    "openai.com": ("openai.com/index",),
    "anthropic.com": ("anthropic.com/engineering", "anthropic.com/research", "anthropic.com/institute"),
    "claude.com": ("claude.com/blog", "claude.com/resources/articles", "claude.dev/blog"),
    "blog.google": ("blog.google",),
    "antigravity.google": ("antigravity.google/blog",),
    "deepmind.google": ("deepmind.google",),
    "microsoft.com": ("microsoft.com/en-us/research/blog",),
    "qwen.ai": ("qwen.ai/blog", "qwenlm.github.io/blog"),
}


def article_key(url):
    """Ignore campaign parameters but retain Qwen's article identifier."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().removeprefix("www.")
    path = unquote(parts.path).strip("/").lower()
    if not path:
        return None
    if host == "qwen.ai" and path == "blog":
        slug = parse_qs(parts.query).get("id", [""])[0].lower()
        return (host, slug) if slug else None
    if host == "qwenlm.github.io" and path.startswith("blog/"):
        return "qwen.ai", path.removeprefix("blog/")
    if host in ("claude.com", "claude.dev") and path.startswith(("blog/", "resources/articles/")):
        return "claude.com", path.rsplit("/", 1)[-1]
    if host == "blog.google":
        return host, path.rsplit("/", 1)[-1]
    if host == "openai.com" and "/index/" in path:
        path = "index/" + path.split("/index/", 1)[1]
    return (host, path) if host in PUBLISHERS else None


def stories(session, query, start, end, stop):
    """Algolia limits pagination to 1,000 hits. Split busy periods at the midpoint."""
    page = 0
    while not stop.is_set():
        response = session.get(SEARCH, params={
            "query": query, "tags": "story", "restrictSearchableAttributes": "url",
            "typoTolerance": "false", "hitsPerPage": 500, "page": page,
            "attributesToRetrieve": "url,points,num_comments,created_at_i",
            "numericFilters": f"created_at_i>={start},created_at_i<{end}",
        }, timeout=(5, 16))
        response.raise_for_status()
        payload = response.json()
        if page == 0 and payload["nbHits"] >= 1000 and end - start > 86400:
            middle = (start + end) // 2
            yield from stories(session, query, start, middle, stop)
            yield from stories(session, query, middle, end, stop)
            return
        yield from payload["hits"]
        page += 1
        if page >= payload["nbPages"]:
            return


def discussions(articles, stop):
    """Return the highest scoring matching thread, including its own comments only."""
    urls = {}
    dates = {}
    for uid, url, published in articles:
        key = article_key(url)
        if not key:
            continue
        if key in urls and urls[key] != uid:
            urls[key] = None
        else:
            urls[key] = uid
        try:
            since = date.fromisoformat(published)
        except ValueError:
            since = date.today() - timedelta(days=730)
        site = key[0]
        dates[site] = min(since, dates.get(site, since))

    end = int(time.time()) + 1
    checked = date.today().isoformat()
    best = {}
    failed = []
    with requests.Session() as session:
        session.headers["User-Agent"] = "AgentReader/1.0 (+https://github.com/rundongmsft/agent-reader)"
        for site, earliest in dates.items():
            start = int(datetime.combine(earliest, datetime.min.time(), timezone.utc).timestamp()) - 7 * 86400
            for query in PUBLISHERS[site]:
                if stop.is_set():
                    return best, failed
                try:
                    for hit in stories(session, query, start, end, stop):
                        uid = urls.get(article_key(hit.get("url") or ""))
                        if not uid or hit.get("points") is None or hit.get("num_comments") is None:
                            continue
                        item = (int(hit["points"]), int(hit["num_comments"]), int(hit["objectID"]), checked)
                        if uid not in best or item > best[uid]:
                            best[uid] = item
                except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
                    failed.append(query)
                    logging.info("Hacker News 暂时无法查询 %s · %s", query, exc)
                    if isinstance(exc, requests.HTTPError) and exc.response.status_code == 429:
                        return best, failed
    return best, failed
