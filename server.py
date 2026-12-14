"""
The Daily Chronicle — a tiny news server.

Pulls news RSS feeds for each edition (World, India), merges them into one
list (newest first, duplicates removed), keeps the last 24 hours, and serves
it in pages (at most 10) at /api/news?edition=world&page=N.

Standard library only:  python server.py   ->  http://localhost:8000
"""

import hashlib
import html
import json
import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PORT = 8000
MAX_PAGES = 10
PER_PAGE = 12
CACHE_SECONDS = 15 * 60
WINDOW_HOURS = 24  # "daily" news
PER_FEED = 25      # so one prolific outlet can't fill the whole paper

WORLD_FEEDS = [
    ("BBC News", "World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("Al Jazeera", "World", "https://www.aljazeera.com/xml/rss/all.xml"),
    ("The Guardian", "World", "https://www.theguardian.com/world/rss"),
    ("NPR", "World", "https://feeds.npr.org/1004/rss.xml"),
    ("DW", "World", "https://rss.dw.com/rdf/rss-en-world"),
    ("France 24", "World", "https://www.france24.com/en/rss"),
    ("The New York Times", "World", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml"),
    ("CBS News", "World", "https://www.cbsnews.com/latest/rss/world"),
    ("BBC News", "Business", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    ("BBC News", "Science", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"),
    ("BBC News", "Technology", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
]

INDIA_FEEDS = [
    ("The Hindu", "National", "https://www.thehindu.com/news/national/feeder/default.rss"),
    ("The Times of India", "India", "https://timesofindia.indiatimes.com/rssfeeds/-2128936835.cms"),
    ("The Indian Express", "India", "https://indianexpress.com/section/india/feed/"),
    ("NDTV", "India", "https://feeds.feedburner.com/ndtvnews-india-news"),
    ("Hindustan Times", "India", "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml"),
    ("News18", "India", "https://www.news18.com/commonfeeds/v1/eng/rss/india.xml"),
    ("BBC News", "India", "https://feeds.bbci.co.uk/news/world/asia/india/rss.xml"),
    ("Mint", "Business", "https://www.livemint.com/rss/news"),
    ("The Hindu", "Business", "https://www.thehindu.com/business/feeder/default.rss"),
]

EDITIONS = {"world": WORLD_FEEDS, "india": INDIA_FEEDS}

STATIC_DIR = Path(__file__).parent / "public"
NS = {
    "media": "http://search.yahoo.com/mrss/",
    "content": "http://purl.org/rss/1.0/modules/content/",
    "dc": "http://purl.org/dc/elements/1.1/",
    "atom": "http://www.w3.org/2005/Atom",
    "rss1": "http://purl.org/rss/1.0/",
}

_caches = {e: {"at": 0.0, "items": [], "sources": []} for e in EDITIONS}
_lock = threading.Lock()
_index = {}      # id -> article, every story seen this run (so old links keep working)
_articles = {}   # id -> scraped report (cached)
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


def _text(el):
    return (el.text or "").strip() if el is not None else ""


def _clean(raw):
    """Strip tags and entities from a feed summary."""
    raw = re.sub(r"<[^>]+>", " ", raw or "")
    raw = html.unescape(raw)
    return re.sub(r"\s+", " ", raw).strip()


def _parse_date(value):
    if not value:
        return None
    try:
        d = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def _image(item):
    best, best_w = "", -1
    for tag in ("media:content", "media:thumbnail", "media:group/media:content"):
        for m in item.findall(tag, NS):
            url = m.get("url", "")
            if not url or m.get("medium") in ("video", "audio"):
                continue
            w = int(m.get("width") or 0)
            if w > best_w:
                best, best_w = url, w
    if best:
        return best
    enc = item.find("enclosure")
    if enc is not None and (enc.get("type") or "").startswith("image"):
        return enc.get("url", "")
    body = _text(item.find("content:encoded", NS)) + _text(item.find("description"))
    m = re.search(r'<img[^>]+src="([^"]+)"', body)
    return m.group(1) if m else ""


def fetch_feed(source, section, url):
    req = urllib.request.Request(url, headers={"User-Agent": "DailyChronicle/1.0 (news reader)"})
    with urllib.request.urlopen(req, timeout=12) as r:
        root = ET.fromstring(r.read())
    items = root.findall(".//item") or root.findall(".//rss1:item", NS)
    out = []
    for it in items[:PER_FEED]:
        find = lambda t: it.find(t) if it.find(t) is not None else it.find("rss1:" + t, NS)
        title = _clean(_text(find("title")))
        link = _text(find("link"))
        if not title or not link:
            continue
        date = _parse_date(_text(it.find("pubDate")) or _text(it.find("dc:date", NS)))
        summary = _clean(_text(find("description")))
        if len(summary) > 600:
            summary = summary[:600].rsplit(" ", 1)[0] + "…"
        out.append({
            "id": hashlib.sha1(link.encode()).hexdigest()[:12],
            "title": title,
            "link": link,
            "summary": summary,
            "image": _image(it),
            "source": source,
            "section": section,
            "author": _clean(_text(it.find("dc:creator", NS))),
            "published": date.isoformat() if date else None,
        })
    return out


def _key(title):
    return re.sub(r"[^a-z0-9]", "", title.lower())[:60]


def load_news(edition="world", force=False):
    feeds = EDITIONS[edition]
    _cache = _caches[edition]
    with _lock:
        if not force and _cache["items"] and time.time() - _cache["at"] < CACHE_SECONDS:
            return _cache
        results, ok = [], []
        with ThreadPoolExecutor(max_workers=len(feeds)) as pool:
            futures = {pool.submit(fetch_feed, *f): f for f in feeds}
            for fut, f in futures.items():
                try:
                    results.extend(fut.result())
                    ok.append(f[0])
                except Exception as e:  # one bad feed shouldn't sink the paper
                    print(f"[feed] {f[0]} {f[1]} failed: {e}")
        seen, unique = set(), []
        for a in results:
            k = _key(a["title"])
            if k not in seen:
                seen.add(k)
                unique.append(a)
        unique.sort(key=lambda a: a["published"] or "", reverse=True)
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=WINDOW_HOURS)).isoformat()
        daily = [a for a in unique if a["published"] and a["published"] >= cutoff]
        if len(daily) < PER_PAGE * 3:  # quiet day: fall back to the latest items
            daily = unique
        items = daily[: MAX_PAGES * PER_PAGE]
        for a in unique:
            _index[a["id"]] = a
        if items or not _cache["items"]:
            _cache.update(at=time.time(), items=items, sources=sorted(set(ok)))
        return _cache


# ---------------------------------------------------------------- scraping

SKIP_TAGS = {"script", "style", "noscript", "nav", "footer", "header", "aside",
             "form", "button", "svg", "figcaption", "template", "iframe", "select"}
JUNK = re.compile(r"(cookie|subscribe|sign up|newsletter|all rights reserved|©|"
                  r"follow us|click here|advertisement|download the app|log in|"
                  r"javascript|your browser|read more:|watch:|listen:)", re.I)


class _Extractor(HTMLParser):
    """Collect <meta> tags and the visible text of <p> elements, noting
    which paragraphs sit inside an <article> or <main> element."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta, self.paras = {}, []
        self._skip = self._in_article = 0
        self._p = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta":
            k = (a.get("property") or a.get("name") or "").lower()
            if k and a.get("content") and k not in self.meta:
                self.meta[k] = a["content"]
        elif tag in SKIP_TAGS:
            self._skip += 1
        elif tag in ("article", "main"):
            self._in_article += 1
        elif tag == "p" and not self._skip:
            self._p = []
        elif tag == "br" and self._p is not None:
            self._p.append(" ")

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self._skip:
            self._skip -= 1
        elif tag in ("article", "main") and self._in_article:
            self._in_article -= 1
        elif tag == "p" and self._p is not None:
            text = re.sub(r"\s+", " ", "".join(self._p)).strip()
            if text:
                self.paras.append((text, self._in_article > 0))
            self._p = None

    def handle_data(self, data):
        if self._p is not None and not self._skip:
            self._p.append(data)


def scrape(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": BROWSER_UA,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-GB,en;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=12) as r:
        charset = r.headers.get_content_charset() or "utf-8"
        raw = r.read(3_000_000).decode(charset, errors="replace")
    ex = _Extractor()
    ex.feed(raw)
    paras = [t for t, inside in ex.paras if inside] or [t for t, _ in ex.paras]
    good, seen, total = [], set(), 0
    for t in paras:
        if len(t) < 70 or JUNK.search(t) or t in seen:
            continue
        seen.add(t)
        good.append(t)
        total += len(t)
        if len(good) >= 8 or total > 2400:
            break
    m = ex.meta
    return {
        "paragraphs": good,
        "description": html.unescape(m.get("og:description") or m.get("description") or ""),
        "image": m.get("og:image") or m.get("twitter:image") or "",
        "author": next((v for v in (m.get("author"), m.get("article:author"))
                        if v and not v.startswith("http")), ""),
    }


STOP = set("""a an the and or but of to in on at for from by with as is are was were be been
has have had it its this that these those after before over into about amid says said
will would could should can new more than not who what when where why how his her their
they them he she you your our we us out up down off under live""".split())


def _words(title):
    return {w for w in re.findall(r"[a-z0-9']+", title.lower()) if len(w) > 3 and w not in STOP}


def related(story, limit=5):
    base = _words(story["title"]) | _words(story.get("summary", ""))
    # Only coverage from around the same time (within 3 days of the story).
    when = _parse_date(story["published"]) or datetime.now(timezone.utc)
    lo, hi = (when - timedelta(days=3)).isoformat(), (when + timedelta(days=3)).isoformat()
    scored = []
    for a in _index.values():
        if a["id"] == story["id"] or not a["published"] or not lo <= a["published"] <= hi:
            continue
        overlap = len(_words(a["title"]) & base)
        if overlap >= 2:
            scored.append((overlap, a["published"] or "", a))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [{k: a[k] for k in ("id", "title", "source", "published", "summary")}
            for _, _, a in scored[:limit]]


def _report(aid):
    """Scrape a story once and remember the result."""
    if aid not in _articles:
        story = _index[aid]
        try:
            report = scrape(story["link"])
            report["error"] = None
        except Exception as e:
            print(f"[scrape] {story['link']} failed: {e}")
            report = {"paragraphs": [], "description": "", "image": "", "author": "",
                      "error": "This outlet does not allow its full story to be read here."}
        _articles[aid] = report
    return _articles[aid]


def get_article(aid):
    story = _index.get(aid)
    if not story:
        return None
    rel = related(story, limit=4)
    with ThreadPoolExecutor(max_workers=5) as pool:
        r = pool.submit(_report, aid)
        rel_reports = list(pool.map(lambda x: _report(x["id"]), rel))
    r = r.result()
    for x, rr in zip(rel, rel_reports):
        # One-paragraph take from each other outlet covering the story.
        x["excerpt"] = (rr["paragraphs"][0] if rr["paragraphs"] else
                        rr["description"] or x["summary"])
    return {
        **story,
        "image": story["image"] or r["image"],
        "author": story["author"] or r["author"],
        "overview": r["paragraphs"],
        "description": r["description"],
        "scrapeError": r["error"] if not r["paragraphs"] else None,
        "related": rel,
    }


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(STATIC_DIR), **kw)

    def _json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/article":
            if not _index:  # opened straight from a link after a restart
                for e in EDITIONS:
                    load_news(e)
            aid = parse_qs(u.query).get("id", [""])[0]
            art = get_article(aid)
            if art is None:
                self._json({"error": "That story has gone to the archives."}, 404)
            else:
                self._json(art)
            return
        if u.path == "/api/news":
            q = parse_qs(u.query)
            edition = q.get("edition", ["world"])[0]
            if edition not in EDITIONS:
                edition = "world"
            data = load_news(edition, force=q.get("refresh") == ["1"])
            items = data["items"]
            total_pages = max(1, min(MAX_PAGES, -(-len(items) // PER_PAGE)))
            try:
                page = int(q.get("page", ["1"])[0])
            except ValueError:
                page = 1
            page = max(1, min(page, total_pages))
            body = json.dumps({
                "edition": edition,
                "page": page,
                "totalPages": total_pages,
                "totalArticles": len(items),
                "updated": datetime.fromtimestamp(data["at"], timezone.utc).isoformat(),
                "sources": data["sources"],
                "articles": items[(page - 1) * PER_PAGE: page * PER_PAGE],
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def log_message(self, fmt, *args):
        if "/api/" in (args[0] if args else ""):
            super().log_message(fmt, *args)


if __name__ == "__main__":
    print(f"The Daily Chronicle → http://localhost:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
