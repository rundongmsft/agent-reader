"""Write the public catalogue and its lazily loaded reading files."""
import hashlib
import io
import json
import logging
import math
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image, ImageOps

from content import prose
from feeds import SOURCES, download
from topics import TOPICS

SITE = Path(__file__).resolve().parents[1] / "site"
DATA = SITE / "data"
COVERS = SITE / "covers"
IMAGES = SITE / "images"
MEDIA_DOMAINS = (
    "openai.com", "ctfassets.net", "anthropic.com", "claude.com", "sanity.io",
    "google.com", "blog.google", "googleapis.com", "googleusercontent.com",
    "microsoft.com", "wp.com", "qwen.ai", "aliyuncs.com", "alicdn.com",
)


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def save_json(path, value):
    # One record per line keeps data updates easy to review in Git.
    if isinstance(value, list):
        text = "[\n" + ",\n".join(map(encode, value)) + "\n]"
    else:
        text = "{\n" + ",\n".join(encode(key) + ":" + encode(row) for key, row in value.items()) + "\n}"
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = path.with_suffix(".tmp")
    temp.write_bytes((text + "\n").encode())
    os.replace(temp, path)


def read_json(path):
    return json.loads(path.read_bytes())


def image_file(url, folder, cache=None):
    if not url:
        return ""
    name = hashlib.sha256(url.encode()).hexdigest()[:24] + ".webp"
    dest = folder / name
    if dest.is_file():
        return name
    try:
        if cache:
            raw = (cache / name).read_bytes()
        else:
            host = urlsplit(url).hostname or ""
            if not url.startswith("https://") or not any(host == d or host.endswith("." + d) for d in MEDIA_DOMAINS):
                return ""
            raw = download(url, image=True)
        with Image.open(io.BytesIO(raw)) as image:
            if image.width * image.height > 36_000_000:
                return ""
            cover = folder == COVERS
            image.thumbnail((780, 640) if cover else (1440, 2160), Image.Resampling.LANCZOS)
            folder.mkdir(parents=True, exist_ok=True)
            compressed = io.BytesIO()
            ImageOps.exif_transpose(image).save(compressed, "WEBP", quality=81 if cover else 84, method=3)
            dest.write_bytes(compressed.getvalue())
        return name
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        logging.warning("Skipping image %s (%s)", name, type(exc).__name__)
        return ""


def public_article(article, cache=None):
    """Export reader fields. The index never needs any desktop preferences or reading state."""
    if article.source not in SOURCES or not re.fullmatch("[0-9a-f]{20}", article.uid):
        raise ValueError("Unknown article or publisher")
    if not article.url.startswith("https://") or article.mode not in ("native", "official", "local"):
        raise ValueError("Article is incomplete")
    if not article.chinese or not article.body or (article.mode != "native" and not article.translated):
        raise ValueError("Missing article text")
    preview = article.translated or article.body
    excerpt = next((b["text"] for b in preview if b["kind"] == "p"
                    and len(b["text"]) > 35 and re.search("[一-鿿]", b["text"])), "")
    text = prose(article.body)
    minutes = len(text) / 380 if article.mode == "native" else len(text.split()) / 225
    card = {
        "uid": article.uid, "source": article.source, "date": article.date,
        "title": article.title, "chinese": article.chinese, "url": article.url,
        "topic": article.topic, "tags": article.tags, "mode": article.mode,
        "minutes": max(1, math.ceil(minutes)), "excerpt": excerpt[:180],
        "cover": image_file(article.cover, COVERS, cache),
    }
    for block in article.body + article.translated:
        if block["kind"] == "image":
            block["file"] = image_file(block["src"], IMAGES, cache)
            if block["file"]:
                del block["src"]
    detail = {"official_url": article.official_url, "body": article.body, "translated": article.translated}
    return card, detail


def save_blogs(cards, details, checked):
    for prefix in {uid[0] for uid in details}:
        path = DATA / "posts" / (prefix + ".json")
        bucket = read_json(path) if path.exists() else {}
        bucket.update({uid: detail for uid, detail in details.items() if uid[0] == prefix})
        save_json(path, dict(sorted(bucket.items())))
    cards.sort(key=lambda c: (c["date"], c["uid"]), reverse=True)
    save_json(DATA / "blogs.json", {
        "sources": SOURCES,
        "topics": list(TOPICS),
        "updated": checked,
        "items": cards,
    })
