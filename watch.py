"""Unofficial INSS network publication reader."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timezone
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from urllib.parse import urljoin, urlsplit, parse_qs
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
import requests
import feedparser

from chinese import columns, indexed
from editions import sync_index
from partners import latest_issue, publications

CAT = json.loads(Path(__file__).with_name("catalog.json").read_text(encoding="utf8"))
SOURCES = CAT["sources"]


def clean(value):
    return " ".join(re.sub(r"[\x00-\x1f\ufffe\uffff]", " ", value).split())


def extract(spec, data, base):
    kind = spec["kind"]
    if kind == "zh_index":
        yield from indexed(spec, data)
    elif kind == "focus_cn":
        yield from columns(spec, data)
    elif kind not in ("inss", "html", "feed", "crossref"):
        yield from publications(spec, data)
    elif kind == "crossref":
        for item in json.loads(data)["message"]["items"]:
            parts = item.get("published", {}).get("date-parts", [[]])[0]
            if item.get("title") and item.get("DOI"):
                yield (BeautifulSoup(item["title"][0], "html.parser").get_text(),
                       "https://doi.org/" + item["DOI"],
                       "-".join(f"{v:02}" for v in parts if v),
                       ", ".join(a.get("family", a.get("name", "")) for a in item.get("author", [])))
    elif kind == "feed":
        for entry in feedparser.parse(data).entries:
            dt = entry.get("published_parsed") or entry.get("updated_parsed")
            yield (entry.get("title", ""), entry.get("link", ""),
                   time.strftime("%Y-%m-%d", dt) if dt else "", entry.get("author", ""))
    else:
        soup = BeautifulSoup(data.decode("utf8", "replace"), "html.parser")
        if kind == "inss":
            for box in soup.select(".txtBox"):
                a = box.select_one("a[onclick]")
                if not a:
                    continue
                match = re.search(r"setView\('(\d+)','(\w+)'", a["onclick"])
                if match:
                    num, board = match.groups()
                    fields = [x.get_text(strip=True).partition(":")[2].strip() for x in box.select("li")]
                    yield (a.get_text(strip=True), f"{board}_view.do?nttId={num}&bbsId={board}",
                           *(fields + ["", ""])[:2])
        else:
            for a in soup.select("a[href]"):
                href = a["href"]
                if re.search(spec["pattern"], href, re.I):
                    title = a.get_text(" ", strip=True) or a.get("title", "")
                    if not title and a.img:
                        title = a.img.get("alt", "")
                    if len(clean(title)) >= 5 and clean(title) not in ("자세히 보기", "자세히보기", "Read More"):
                        yield title[:350], re.sub(r";jsessionid=[\w.-]+", "", href, flags=re.I), "", ""


def fetch(key):
    result = request_items(key, SOURCES[key]["url"])
    if result[2] and SOURCES[key]["kind"] == "crossref":
        time.sleep(8)
        result = request_items(key, SOURCES[key]["url"].split("&select=")[0])
    return result


def download(endpoint):
    headers = {"User-Agent": "inss-watch/1.0 (+https://github.com/ohhyeongeun/inss-watch)"}
    with requests.get(endpoint, headers=headers, stream=True, timeout=(12, 30)) as r:
        r.raise_for_status()
        data = bytearray()
        for block in r.iter_content(65536):
            data.extend(block)
            if len(data) > 8_000_000:
                raise ValueError("Response exceeds 8 MB")
        return bytes(data), r.url


def request_items(key, endpoint):
    spec = SOURCES[key]
    try:
        if spec["kind"] == "openalex":
            cutoff = datetime.now(timezone.utc).date().isoformat()
            endpoint = endpoint.replace("filter=", f"filter=to_publication_date:{cutoff},", 1)
        data, base = download(endpoint)
        if spec["kind"] == "kci":
            data, base = download(latest_issue(data))
        items = {}
        for title, href, published, author in extract(spec, data, base):
            url = urljoin(base, href)
            parsed = urlsplit(url)
            if title != "Hello world!" and href and parsed.scheme in ("http", "https") and parsed.hostname and clean(title):
                items.setdefault(url, (key, url, clean(title), published, clean(author)))
        if not items:
            raise ValueError("No entries found. Check source or parser.")
        return key, list(items.values()), None
    except Exception as exc:
        return key, [], str(exc)[:250]


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS articles(
          source TEXT, url TEXT, title TEXT, published TEXT, author TEXT,
          first_seen TEXT, PRIMARY KEY(source,url));
        CREATE TABLE IF NOT EXISTS status(
          source TEXT PRIMARY KEY, checked TEXT, count INTEGER, error TEXT);
    """)
    return db


def refresh(db, keys):
    known = {row[0] for row in db.execute(
        "SELECT DISTINCT substr(title,2,7) FROM articles WHERE source='cicir-journal'")}
    groups = {}
    for key in keys:
        groups.setdefault(urlsplit(SOURCES[key]["url"]).hostname, []).append(key)

    def batch(group):
        results = []
        for i, key in enumerate(group):
            if i:
                time.sleep(1.2)
            if SOURCES[key]["kind"] == "edition":
                results.append(sync_index(key, SOURCES[key], download, known))
            else:
                results.append(fetch(key))
        return results

    success = 0
    with ThreadPoolExecutor(6) as pool:
        for results in pool.map(batch, groups.values()):
            for key, rows, error in results:
                now = datetime.now(timezone.utc).isoformat()
                with db:
                    if key == "cicir-journal":
                        db.executemany("""UPDATE OR IGNORE articles SET url=?
                            WHERE source='cicir-journal' AND substr(title,1,14)=?""",
                            [(url, title[:14]) for _, url, title, _, _ in rows])
                    if key == "inpr-views":
                        # Replace provisional RSS links when the official URL becomes available.
                        db.executemany("""DELETE FROM articles WHERE source='inpr-views'
                            AND url LIKE 'https://news.google.com/%' AND title=?""",
                            [(title,) for _, url, title, _, _ in rows if url.startswith("https://www.inpr.org.tw/")])
                        if error:
                            rows = [r for r in rows if not db.execute(
                                """SELECT 1 FROM articles WHERE source=? AND (url=? OR title=?)""",
                                r[:3]).fetchone()]
                    # The news index may rotate its redirect URL between syncs.
                    if SOURCES[key]["kind"] == "zh_index":
                        db.executemany("""UPDATE OR IGNORE articles SET url=?
                            WHERE source=? AND title=? AND published=?""",
                            [(url, key, title, pub) for _, url, title, pub, _ in rows])
                    db.executemany("""INSERT INTO articles VALUES(?,?,?,?,?,?)
                      ON CONFLICT(source,url) DO UPDATE SET title=excluded.title,
                      published=excluded.published, author=excluded.author""",
                                   [(*row, now) for row in rows])
                    db.execute("INSERT OR REPLACE INTO status VALUES(?,?,?,?)",
                               (key, now, len(rows), error))
                print(key, error or len(rows), flush=True)
                success += bool(rows) and not error
    return success


def select_keys(source):
    if not source:
        return list(SOURCES)
    if source in CAT["organizations"]:
        return CAT["organizations"][source]["sources"]
    if source in SOURCES:
        return [source]
    raise ValueError("Unknown source")


def query(db, source="", q="", limit=30, offset=0, sort="published", issue=""):
    if issue:
        if source not in ("", None, "cicir", "cicir-journal") or not re.fullmatch(r"20[0-9]{2}-(0[1-9]|1[0-2])", issue):
            raise ValueError("Expected CICIR issue YYYY-NN")
        source = "cicir-journal"
    keys = select_keys(source)
    if not 1 <= limit <= 500 or offset < 0:
        raise ValueError("limit 1..500, offset >= 0")
    db.create_function("matches", 1, lambda s: q.casefold() in s.casefold())
    if sort not in ("published", "seen"):
        raise ValueError("Unknown sort")
    order = "first_seen DESC"
    if sort == "published":
        order = "published DESC, CASE WHEN source='cicir-journal' THEN substr(title,2,7) END DESC, " + (
            "CASE WHEN source='cicir-journal' THEN title END, first_seen DESC")
    marks = ",".join("?" for _ in keys)
    issue_filter = " AND substr(title,2,7)=?" if issue else ""
    if issue:
        keys = [*keys, issue]
    sql = f"""SELECT * FROM articles WHERE source IN ({marks}){issue_filter} AND matches(title || ' ' || author)
              ORDER BY {order}, source,url LIMIT ? OFFSET ?"""

    result = []
    for r in db.execute(sql, [*keys, limit, offset]):
        item = dict(r, channel=SOURCES[r["source"]]["label"])
        if r["source"] == "cicir-journal":
            item["issue"] = r["title"][1:8]
        result.append(item)
    return result


def display_source(row):
    key = row["source"]
    if SOURCES[key]["kind"] in ("openalex", "zh_index", "focus_cn"):
        return key + " · " + SOURCES[key]["label"]
    return key


def rss(rows):
    root = ET.Element("rss", version="2.0")
    channel = ET.SubElement(root, "channel")
    for k, v in dict(title="INSS Watch", link=CAT["origin"], description="Unofficial publication index").items():
        ET.SubElement(channel, k).text = v
    for row in rows:
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = f"[{display_source(row)}] {row['title']}"
        ET.SubElement(item, "link").text = row["url"]
        ET.SubElement(item, "guid", isPermaLink="false").text = row["source"] + "|" + row["url"]
        try:
            dt = date.fromisoformat(row["published"])
        except ValueError:
            continue
        ET.SubElement(item, "pubDate").text = format_datetime(datetime(dt.year, dt.month, dt.day, tzinfo=timezone.utc))
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def dumps(value):
    return json.dumps(value, ensure_ascii=False, indent=2)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parts = urlsplit(self.path)
        p = {k: v[0] for k, v in parse_qs(parts.query).items()}
        mime = "application/json"
        try:
            with closing(connect(self.server.path)) as db:
                if parts.path in ("/articles", "/feed.xml"):
                    result = query(db, p.get("source", ""), p.get("q", ""),
                                   int(p.get("limit", 30)), int(p.get("offset", 0)),
                                   p.get("sort", "seen" if parts.path == "/feed.xml" else "published"), p.get("issue", ""))
                    if parts.path == "/feed.xml":
                        mime = "application/rss+xml"
                        result = rss(result)
                elif parts.path == "/sources":
                    result = CAT
                elif parts.path == "/status":
                    result = [dict(r) for r in db.execute("SELECT * FROM status ORDER BY source")]
                elif parts.path == "/":
                    result = ["/sources", "/articles", "/feed.xml", "/status"]
                else:
                    return self.send_error(404)
        except (ValueError, OverflowError):
            return self.send_error(400, "Invalid filter or pagination")
        body = result if isinstance(result, bytes) else dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def schedule(path, minutes):
    with closing(connect(path)) as db:
        while True:
            refresh(db, SOURCES)
            time.sleep(minutes * 60)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", default=os.environ.get("INSS_DB", "watch.sqlite3"))
    commands = cli.add_subparsers(dest="cmd", required=True)
    for cmd in ("sources", "status", "list", "sync", "serve"):
        parser = commands.add_parser(cmd)
        if cmd in ("list", "sync"):
            parser.add_argument("--source", choices=sorted(set(SOURCES) | set(CAT["organizations"])))
        if cmd == "list":
            parser.add_argument("--issue", default="", help="CICIR issue YYYY-NN, e.g. 2026-11")
            parser.add_argument("--limit", type=int, default=30)
            parser.add_argument("--offset", type=int, default=0)
            parser.add_argument("--sort", choices=["published", "seen"], default="published")
            parser.add_argument("-q", default="")
        if cmd == "serve":
            parser.add_argument("--refresh-minutes", type=int, default=0)
            parser.add_argument("--port", type=int, default=8787)
        if cmd in ("list", "sources", "status"):
            parser.add_argument("--json", action="store_true")
    args = cli.parse_args()
    if args.cmd == "sources":
        if args.json:
            print(dumps(CAT))
        else:
            for key, org in CAT["organizations"].items():
                print(key, org["country"], org["name"], ", ".join(org["sources"]) or "미연결")
        return
    with closing(connect(args.db)) as db:
        if args.cmd == "sync":
            keys = select_keys(args.source)
            if not keys:
                cli.error("No connected channel")
            count = refresh(db, keys)
            print(f"{count}/{len(keys)} channels succeeded")
            return 0 if count else 1
        if args.cmd == "serve":
            with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
                server.path = args.db
                if args.refresh_minutes:
                    if args.refresh_minutes < 15:
                        cli.error("Use a refresh interval of at least 15 minutes")
                    threading.Thread(target=schedule, args=(args.db, args.refresh_minutes),
                                     daemon=True).start()
                print(f"http://127.0.0.1:{args.port}", flush=True)
                server.serve_forever()
        elif args.cmd == "status":
            rows = [dict(r) for r in db.execute("SELECT * FROM status ORDER BY source")]
            print(dumps(rows) if args.json else "\n".join(
                f"{r['source']} {r['checked']} {r['error'] or r['count']}" for r in rows))
        else:
            try:
                rows = query(db, args.source, args.q, args.limit, args.offset, args.sort, args.issue)
            except (ValueError, OverflowError) as exc:
                cli.error(str(exc))
            print(dumps(rows) if args.json else "\n".join(
                f"{r['published'] or '날짜 미상'} [{display_source(r)}] {r['title']}\n  {r['url']}" for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())
