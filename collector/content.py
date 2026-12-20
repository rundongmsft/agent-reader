"""Extract structured reading material without storing or rendering site scripts."""

import copy
import html
import logging
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from feeds import as_date, download, render_qwen
from topics import classify


@dataclass
class Article:
    uid: str
    source: str
    url: str
    date: str
    title: str
    topic: str
    tags: list
    cover: str
    body: list
    chinese: str = ""
    translated: list = field(default_factory=list)
    mode: str = "pending"
    official_url: str = ""
    model: str = ""


def clean(value):
    text = re.sub(r"[\u200b\u2060\ufeff\x00]", "", value)
    text = re.sub(r"\s*\(opens in (?:a )?new (?:tab|window)\)", "", text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip()


def web_url(base, raw):
    if not raw or raw.startswith("#"):
        return ""
    url = urljoin(base, raw).split("#")[0]
    parsed = urlsplit(url)
    if parsed.scheme in ("https", "http") and parsed.hostname and not parsed.username:
        return url
    return ""


def prose(blocks):
    return " ".join(b["text"] for b in blocks if b["kind"] not in ("image", "code", "table"))


def needs_translation(text):
    if not re.search(r"[A-Za-z]{2}", text):
        return False
    return not re.fullmatch(r"(?:https?://\S+|[\w.+-]+@[\w.-]+|[A-Z0-9._+/-]{1,12})", text)


def translation_pairs(article):
    """Yield mutable target cells, keys and English text in reading order."""
    for original, target in zip(article.body, article.translated):
        if original["kind"] in ("image", "code"):
            continue
        if original["kind"] == "table":
            for row, translated_row in zip(original["rows"], target["rows"]):
                for index, text in enumerate(row):
                    if needs_translation(text):
                        yield translated_row, index, text
        elif needs_translation(original["text"]):
            yield target, "text", original["text"]


def make_pending(article):
    article.translated = copy.deepcopy(article.body)
    for target, key, _ in translation_pairs(article):
        target[key] = ""


def code_text(tag):
    numbered = tag.select("span.ln")
    if len(numbered) > 1:
        return "\n".join(line.get_text() for line in numbered)
    # OpenAI puts the line number and the actual code in separate elements.
    rows = tag.find_all("div", recursive=False)
    if rows and all(row.find("div", recursive=False) for row in rows) and not tag.code:
        return "\n".join(row.find("div", recursive=False).get_text() for row in rows).strip("\n")
    code = tag.code or tag
    lines = code.select("span.line")
    if lines:
        return "\n".join(line.get_text().rstrip("\n") for line in lines).strip("\n")
    return code.get_text().strip("\n")


def article_root(soup, source):
    if source == "anthropic":
        return soup.select_one("[data-article-body], .text-rich-text--article, .prose") or soup.article
    if source == "google":
        return soup.select_one("section.article-container, .article-body, .article__body") or soup.article
    if source == "qwen":
        return soup.select_one(".post-content")
    if source == "microsoft":
        return soup.select_one(".single-post__content, .entry-content") or soup.article or soup.body
    return soup.article or soup.main


def extract_blocks(soup, source, url):
    root = article_root(soup, source)
    if not root:
        raise ValueError("页面中没有找到正文")
    for hidden in root.select(
        "script, style, noscript, iframe, header, nav, aside, footer, form, button, "
        "uni-portal, .article-tags, .screen-reader-text, .sr-only, .code-block-header, "
        ".wp-block-social-links, .uni-article-newsletter, .post-tags, a.btn, "
        '[data-article-hero-copy-region="meta"], [data-article-hero-copy-region="support"]'
    ):
        hidden.decompose()
    for br in root.select("br"):
        br.replace_with("\n")
    if source == "openai":
        for number in root.select('li[id^="citation-bottom-"] > span:first-child'):
            number.replace_with(f"[{number.get_text()}] ")
        for tags in root.select("section ul"):
            if tags.find("li") and tags.find("li").find("a", recursive=False) and not tags.find("p"):
                tags.decompose()
    if source != "qwen" and root.h1:
        root.h1.decompose()

    blocks = []
    for tag in root.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "pre", "li",
                              "blockquote", "figcaption", "table", "img", "uni-inline-image"]):
        kind = tag.name
        if tag.find_parent(["table", "pre", "figcaption", "blockquote"]):
            continue
        if kind == "p" and tag.find_parent("li"):
            continue
        if kind == "pre":
            code = code_text(tag)
            if code:
                language = ""
                if blocks and blocks[-1]["kind"] == "h3" and re.fullmatch(
                    r"Python|TypeScript|JavaScript|TOML|JSON|HTML|Bash|Rust|Scheme|Plain text|纯文本",
                    blocks[-1]["text"], re.I
                ):
                    language = blocks.pop()["text"]
                blocks.append({"kind": "code", "text": code, "language": language})
            continue
        if kind == "table":
            rows = [[clean(cell.get_text(" ")) for cell in row.find_all(["th", "td"])]
                    for row in tag.find_all("tr")]
            if any(rows):
                blocks.append({"kind": "table", "rows": [row for row in rows if row]})
            continue
        if kind in ("img", "uni-inline-image"):
            src = web_url(url, tag.get("src") or tag.get("data-src") or tag.get("image-url") or tag.get("external-image"))
            if src and not re.search(r"\.(?:mp4|webm)(?:\?|$)", src, re.I):
                alt = clean(tag.get("alt") or tag.get("alt-text") or "")
                blocks.append({"kind": "image", "text": alt, "src": src})
            continue
        if kind == "li" and tag.find(["ul", "ol"]):
            tag = copy.copy(tag)
            for nested in tag.find_all(["ul", "ol"]):
                nested.decompose()
        text = clean(tag.get_text())
        if kind.startswith("h"):
            kind = "h2" if kind in ("h1", "h2") else "h3"
            text = text.removesuffix("#").strip()
            if text in ("Keep reading", "继续阅读", "Related stories", "Related articles",
                        "Get the latest news from Google in your inbox", "Author", "Authors", "作者"):
                break
        if not text or text in ("Copy link", "Share", "分享", "Download the PDF.", "Read more"):
            continue
        if source == "microsoft" and text.startswith("The post ") and "appeared first on" in text:
            continue
        block = {"kind": kind, "text": text}
        links = []
        for link in tag.find_all("a", href=True):
            target = web_url(url, link["href"])
            label = clean(link.get_text())
            if target and label:
                links.append([label, target])
        if links:
            block["links"] = links
        if not blocks or block != blocks[-1]:
            blocks.append(block)
    if len(prose(blocks)) < 240:
        raise ValueError("返回的正文过短，已留待下次重试")
    return blocks


def official_translation(article, soup):
    alternate = soup.select_one('link[hreflang^="zh-hans" i], link[hreflang="zh-CN" i]')
    if not alternate or not alternate.get("href"):
        return False
    url = web_url(article.url, alternate["href"])
    if urlsplit(url).hostname != urlsplit(article.url).hostname:
        return False
    try:
        page = BeautifulSoup(download(url).decode("utf-8"), "lxml")
        title = clean(page.h1.get_text()) if page.h1 else ""
        blocks = extract_blocks(page, article.source, url)
        chinese_count = len(re.findall(r"[\u4e00-\u9fff]", prose(blocks)))
        if not title or chinese_count < max(60, len(prose(article.body)) * 0.1):
            return False
        article.chinese = title
        article.translated = blocks
        article.mode = "official"
        article.official_url = url
        return True
    except Exception:
        logging.info("官方中文页不可用，改用本地翻译 %s", url, exc_info=True)
        return False


def get_article(entry):
    data = None
    if entry.source == "qwen":
        data = render_qwen(entry.url)
    else:
        try:
            data = download(entry.url)
        except Exception:
            if not entry.html:
                raise
            logging.info("改用官方 RSS 全文 %s", entry.url)
    return parse_article(entry, data)


def feed_code(match):
    # WordPress can send generic types such as Option<T> unescaped inside code.
    source = re.sub(r"<br\s*/?>", "\n", match.group(1), flags=re.I)
    source = html.unescape(source).replace("\xa0", " ")
    return "<pre><code>" + html.escape(source) + "</code></pre>"


def parse_article(entry, data):
    page = BeautifulSoup(data.decode("utf-8", "replace"), "lxml") if data else None
    host = urlsplit(entry.url).hostname
    if page and host in ("claude.com", "claude.dev", "deepmind.google"):
        if page.h1:
            entry.title = clean(page.h1.get_text(" ", strip=True))
        published = page.select_one('meta[property="article:published_time"]')
        if published:
            entry.date = as_date(published.get("content", "")) or entry.date
        if host == "deepmind.google" and page.main:
            page.main["class"] = ["article-body"]
            for element in page.main.select(".section-cover, .section--related, .share, .social-share, .cookie-notification"):
                element.decompose()
    # Microsoft supplies the complete post without sidebar or author profiles in its feed.
    body_page = page
    if entry.html:
        raw = re.sub(r"<p\b[^>]*>\s*<code\b[^>]*>((?:(?!</code>).)*)</code>\s*</p>",
                     feed_code, entry.html, flags=re.I | re.S)
        body_page = BeautifulSoup(raw, "lxml")
    body = extract_blocks(body_page, entry.source, entry.url)
    topic, tags = classify(entry, body)
    image = page.select_one('meta[property="og:image"]') if page else None
    cover = web_url(entry.url, image.get("content")) if image and entry.source != "qwen" else ""
    if not cover:
        cover = next((block["src"] for block in body if block["kind"] == "image"), "")
    date = entry.date
    if not date and page:
        published = page.select_one('meta[property="article:published_time"]')
        if published:
            date = as_date(published.get("content", ""))
    article = Article(entry.uid, entry.source, entry.url, date, entry.title, topic, tags, cover, body)
    if entry.source == "qwen":
        if len(re.findall(r"[\u4e00-\u9fff]", prose(body))) < 100:
            raise ValueError("千问中文正文暂时无法读取")
        article.mode = "native"
        article.chinese = entry.title
    elif not page or not official_translation(article, page):
        make_pending(article)
    return article
