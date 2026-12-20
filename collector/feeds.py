"""Read the companies' own feeds and article indexes."""

import hashlib
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit
from xml.etree import ElementTree

import requests
from bs4 import BeautifulSoup


SOURCES = {
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "google": "Google AI",
    "microsoft": "Microsoft Research",
    "qwen": "通义千问",
}

FEEDS = {
    "openai": ("https://openai.com/news/rss.xml",),
    "google": (
        "https://blog.google/innovation-and-ai/technology/ai/rss/",
        "https://blog.google/innovation-and-ai/models-and-research/google-deepmind/rss/",
        "https://deepmind.google/blog/rss.xml",
    ),
    "anthropic": (
        "https://www.anthropic.com/engineering",
        "https://www.anthropic.com/research",
        "https://claude.com/resources/articles",
        "https://claude.dev/sitemap.xml",
    ),
    "microsoft": ("https://www.microsoft.com/en-us/research/blog/feed/?s=agent",),
    "qwen": ("https://qwen.ai/research/rss?language=zh-CN",),
}

AGENT = re.compile(
    r"\b(?:agents?|agentic|multiagents?|subagents?|codex|claude code|mcp|"
    r"computer[- ]use|computer[- ]using|tool[- ](?:use|calling)|function calling|"
    r"context engineering|model context protocol|antigravity|agentkit|"
    r"agent[- ]skills?|agent[- ]harness(?:es)?|claude[- ]cowork|multi[- ]agent|"
    r"deep[- ]research|claude[- ]code|agent[- ]sdk|web[- ]automation|tool[- ]calling)\b|"
    r"智能体|多代理|工具调用|模型上下文协议|智能代理|上下文工程|自主编程", re.I
)

_sessions = threading.local()


@dataclass
class Candidate:
    source: str
    title: str
    url: str
    date: str
    summary: str = ""
    html: str = ""

    @property
    def uid(self):
        return hashlib.sha256(self.url.rstrip("/").encode()).hexdigest()[:20]


def download(url, *, image=False):
    """Keep connections per worker and bound both download time and size."""
    if not hasattr(_sessions, "http"):
        _sessions.http = requests.Session()
        _sessions.http.headers.update({
            "User-Agent": "AgentReader/1.0 (+https://github.com/rundongmsft/agent-reader)",
            "Accept-Language": "en-US,en;q=0.8",
        })
    limit = 18 * 1024 * 1024 if image else 10 * 1024 * 1024
    # The Windows TLS stack reaches some Google feeds more reliably than OpenSSL.
    curl = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/curl.exe"
    if urlsplit(url).hostname in ("blog.google", "storage.googleapis.com") and curl.is_file():
        try:
            return subprocess.check_output([
                str(curl), "--disable", "--fail", "--silent", "--location", "--globoff",
                "--proto", "=https", "--max-redirs", "5", "--connect-timeout", "7",
                "--max-time", "22", "--max-filesize", str(limit), "--url", url,
            ], timeout=25, creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            logging.info("使用备用连接读取 %s", url)
    for attempt in range(2):
        try:
            with _sessions.http.get(url, timeout=(6, 16), stream=True) as response:
                response.raise_for_status()
                if image and not response.headers.get("Content-Type", "").startswith("image/"):
                    raise ValueError("配图地址未返回图片")
                data = bytearray()
                for chunk in response.iter_content(65536):
                    data.extend(chunk)
                    if len(data) > limit:
                        raise ValueError("文件过大")
                return bytes(data)
        except requests.RequestException as exc:
            if attempt or image or (exc.response is not None and exc.response.status_code < 500):
                raise
            time.sleep(1)


def brief_error(exc):
    if isinstance(exc, requests.HTTPError):
        return f"网站返回 HTTP {exc.response.status_code}"
    if isinstance(exc, (requests.Timeout, subprocess.TimeoutExpired)):
        return "访问超时"
    if isinstance(exc, requests.RequestException):
        return "无法连接，请检查网络"
    if isinstance(exc, (ValueError, RuntimeError)):
        return str(exc)[:120]
    return "处理失败，详情见运行日志"


def as_date(value):
    value = value.strip()
    if re.match(r"\d{4}-\d{2}-\d{2}", value):
        return value[:10]
    try:
        return parsedate_to_datetime(value).date().isoformat()
    except (ValueError, TypeError):
        for pattern in ("%b %d, %Y", "%B %d, %Y"):
            try:
                return datetime.strptime(value, pattern).date().isoformat()
            except ValueError:
                continue
    return ""


def article_url(source, raw):
    parsed = urlsplit(raw.strip())
    site = urlsplit(FEEDS[source][0])
    if source == "google" and parsed.hostname == "deepmind.google" and parsed.path.startswith("/blog/"):
        site = parsed
    if parsed.hostname != site.hostname or parsed.scheme != "https":
        return ""
    path = parsed.path.rstrip("/")
    if source == "qwen":
        slug = parse_qs(parsed.query).get("id", [""])[0]
        if path != "/blog" or not re.fullmatch(r"[A-Za-z0-9_.+-]+", slug):
            return ""
        return f"https://qwen.ai/blog?id={slug}&lang=zh-CN"
    if source == "openai" and not path.startswith("/index/"):
        return ""
    if source == "anthropic":
        if not re.fullmatch(r"/(?:research|engineering|institute)/[a-zA-Z0-9_-]+", path):
            return ""
        path = path.replace("/engineering/", "/research/")
        return f"https://{site.hostname}{path}"
    if source == "microsoft" and "/research/blog/" not in path:
        return ""
    return f"https://{site.hostname}{path}/" if path else ""


def rss_items(source, data):
    items = ElementTree.fromstring(data).findall(".//item")
    if not items:
        raise ValueError("RSS 暂时没有返回文章")
    for item in items:
        title = (item.findtext("title") or "").strip()
        url = article_url(source, item.findtext("link") or "")
        if not url or not title:
            continue
        description = (item.findtext("description") or "").strip()
        if "<" in description:
            description = BeautifulSoup(description, "lxml").get_text(" ", strip=True)
        if not AGENT.search(title):
            if source == "openai" and item.findtext("category") not in {
                "Engineering", "Research", "Product", "Publication", "AI Adoption",
                "Developers", "Applied AI", "Safety",
            }:
                continue
            if source == "google" and re.search(r"\bfellowship|\bscholarship", title, re.I):
                continue
            if not AGENT.search(description):
                continue
        yield Candidate(source, title, url, as_date(item.findtext("pubDate") or ""),
                        description, item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or "")


def anthropic_items(data):
    soup = BeautifulSoup(data.decode("utf-8"), "lxml")
    main = soup.main or soup
    links = main.select("article h3 a[href], article h2 a[href], a[href]:has(h3), a[href]:has(h2)")
    if not links:
        links = main.select('a[href^="/engineering/"], a[href^="/research/"]')
    if not links:
        raise ValueError("没有找到文章列表")
    for link in links:
        url = article_url("anthropic", urljoin("https://www.anthropic.com", link["href"]))
        label = link.find(["h2", "h3"]) or link
        title = label.get_text(" ", strip=True)
        if not url or not AGENT.search(title):
            continue
        row = link.find_parent("article") or link.parent
        stamp = row.find("time")
        date = as_date(stamp.get("datetime") or stamp.get_text(strip=True)) if stamp else ""
        summary = row.select_one('[class*="metaDescription"]')
        yield Candidate("anthropic", title, url, date, summary.get_text(" ", strip=True) if summary else "")


def claude_articles(data):
    page = BeautifulSoup(data.decode("utf-8"), "lxml")
    for link in page.select('a[href^="/resources/articles/"]'):
        path = link["href"]
        if not re.fullmatch(r"/resources/articles/[\w-]+/?", path):
            continue
        label = link.get_text(" ", strip=True)
        time = link.find("time")
        published = as_date(time.get("datetime") or time.get_text(strip=True)) if time else ""
        if not published:
            match = re.search(r"\b[A-Z][a-z]{2,8} \d{1,2}, \d{4}", label)
            if match:
                published = as_date(match.group())
        if AGENT.search(label + " " + path):
            yield Candidate("anthropic", label, "https://claude.com" + path, published)


def developer_articles(data):
    for entry in ElementTree.fromstring(data):
        url = entry.findtext("{*}loc") or ""
        if re.fullmatch(r"https://claude\.dev/blog/[\w-]+/?", url):
            published = as_date(entry.findtext("{*}lastmod") or "")
            yield Candidate("anthropic", "", url, published)


def discover(source, limit):
    """Keep the individual feeds independent if a publisher is unreachable."""
    groups, errors = [], []
    for url in FEEDS[source]:
        try:
            data = download(url)
            if url.startswith("https://claude.com/"):
                items = claude_articles(data)
            elif url.startswith("https://claude.dev/"):
                items = developer_articles(data)
            elif source == "anthropic":
                items = anthropic_items(data)
            else:
                items = rss_items(source, data)
            distinct = {item.uid: item for item in items}
            groups.append(sorted(distinct.values(), key=lambda item: item.date, reverse=True)[:limit])
        except Exception as exc:
            logging.exception("无法读取 %s", url)
            errors.append(brief_error(exc))
    if not groups:
        raise RuntimeError("、".join(dict.fromkeys(errors)))
    unique = {item.uid: item for group in groups for item in group}
    return sorted(unique.values(), key=lambda item: item.date, reverse=True), errors


def render_qwen(url):
    """Qwen sends the article body only to JavaScript-enabled browsers."""
    roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    browsers = ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")
    executables = [Path(root) / name for name in browsers for root in roots
                   if root and (Path(root) / name).is_file()]
    linux_browser = shutil.which("google-chrome") or shutil.which("chromium")
    if linux_browser:
        executables.append(Path(linux_browser))
    if not executables:
        raise RuntimeError("读取千问博客需要 Edge 或 Chrome")
    for executable in executables:
        with tempfile.TemporaryDirectory(prefix="AgentReader-", ignore_cleanup_errors=True) as folder:
            try:
                result = subprocess.run([
                    str(executable), "--user-data-dir=" + folder, "--headless", "--no-first-run",
                    "--disable-extensions", "--disable-background-networking", "--lang=zh-CN",
                    "--virtual-time-budget=13000", "--dump-dom", url,
                ], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    timeout=45, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if b'post-content' in result.stdout:
                    return result.stdout
            except (OSError, subprocess.SubprocessError):
                logging.info("浏览器未能载入 %s", url, exc_info=True)
    raise RuntimeError("千问页面未加载完成，请稍后重新同步")
