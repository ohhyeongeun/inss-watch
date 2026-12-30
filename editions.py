"""Validated metadata for INPR Perspectives and CICIR's Chinese monthly."""
import json
from datetime import date
from pathlib import Path
import re
import sys
import time
from urllib.parse import urljoin, urlsplit

import feedparser
from bs4 import BeautifulSoup

ROOT = Path(__file__).parent
TW = "https://www.inpr.org.tw/"
CN = "https://ncpssd.org"
JOURNAL = CN + "/journal/details.aspx?gch=81437X&langType=1"


def text(tag):
    return " ".join(tag.get_text(" ", strip=True).split()) if tag else ""


def perspective_link(number):
    return f"{TW}perspectiveDetail/{int(number)}?lang=zh-tw"


def title_ok(title):
    return (len(title) >= 3 and title not in ("瞭解更多", "了解更多", "臺灣觀點", "台灣觀點", "Read More")
            and "國策研究院文教基金會" not in title and not title.endswith(("...", "…")))


def metadata(tag):
    content = text(tag)
    match = re.search(r"\b(\d\d)-(\d\d)-(\d{4})\b", content)
    author = re.search(r"作者\s*[:：]\s*([^\n]+)", tag.get_text("\n", strip=True))
    stamp = date(int(match[3]), int(match[1]), int(match[2])).isoformat() if match else ""
    return stamp, author[1].strip() if author and len(author[1]) <= 60 else ""


def perspectives(html, download, saved):
    soup = BeautifulSoup(html, "html.parser")
    found = {}
    for a in soup.select("a[href]"):
        path = urlsplit(urljoin(TW, a["href"]))
        m = re.fullmatch(r"/perspectiveDetail/(\d+)/?", path.path)
        if not m or path.hostname not in ("www.inpr.org.tw", "inpr.org.tw"):
            continue
        n = int(m[1])
        title = text(a.select_one("h6")) or text(a)
        if n not in found or (title_ok(title) and not title_ok(found[n][0])):
            found[n] = (title, a)
    if not found:
        raise ValueError("INPR list contains no article links")
    missing = []
    for n, (title, a) in found.items():
        url = perspective_link(n)
        old = saved.get(url, ("", url, "", ""))
        stamp, author = "", ""
        for box in a.parents:
            if len(set(re.findall(r"perspectiveDetail/(\d+)", str(box)))) > 1:
                break
            stamp, author = metadata(box)
            if stamp and author:
                break
        if not title_ok(title):
            title = old[0]
        if not title_ok(title) or (not stamp and not old[2]):
            try:
                time.sleep(0.6)
                body, _ = download(url)
                page = BeautifulSoup(body.decode("utf8"), "html.parser")
                heading = next((text(h) for h in page.select("h2") if title_ok(text(h))), "")
                if not heading:
                    raise ValueError("No article heading")
                title = heading
                stamp, author = metadata(page)
            except Exception:
                missing.append(n)
                continue
        saved[url] = (title, url, stamp or old[2], author or old[3])
    if missing:
        raise ValueError(f"Unresolved INPR records: {missing}")


def news_titles(xml, saved):
    def normalized(value):
        return re.sub(r"\W", "", value.casefold())

    seen = {normalized(row[0]) for row in saved.values()}
    unresolved = 0
    entries = feedparser.parse(xml).entries
    if not entries:
        raise ValueError("RSS list empty")
    for item in entries:
        site = urlsplit(item.get("source", {}).get("href", "")).hostname
        if site not in ("www.inpr.org.tw", "inpr.org.tw"):
            continue
        title = item.get("title", "").rsplit(" - ", 1)[0].strip()
        link = item.get("link", "")
        if not title_ok(title) or title.endswith("::") or not link.startswith("https://news.google.com/rss/articles/"):
            unresolved += 1
            continue
        if normalized(title) not in seen:
            seen.add(normalized(title))
            stamp = item.get("published_parsed")
            saved[link] = (title, link, date(*stamp[:3]).isoformat() if stamp else "", "")
    return unresolved


def parse_issue(html):
    soup = BeautifulSoup(html, "html.parser")
    if "1000-6192" not in text(soup) or text(soup.select_one("h1.H2Style")) != "现代国际关系":
        raise ValueError("Unexpected journal")
    heading = text(soup.select_one(".qktongbu .catalog-vol"))
    match = re.fullmatch(r"(\d{4})年\s*第(\d+)期", heading)
    if not match:
        raise ValueError("Missing issue heading")
    year, issue = map(int, match.groups())
    rows = []
    for number, p in enumerate(soup.select(".qktongbu .ct-detail > p"), 1):
        a = p.select_one(".caption a")
        title = (a.get("title") or text(a)).strip() if a else ""
        link = re.search(r"openDetail\('(/Literature/secure/articleinfo[?]params=[^']+)'", a.get("onclick", "")) if a else None
        uid = p.select_one("[data-id]")
        expected = f"XDGJGX{year}{issue:03}{number:03}"
        if not title or not link or not uid or uid["data-id"] != expected:
            raise ValueError(f"Incomplete entry at {expected}")
        authors = re.sub(r"\[[\d, ]+\]", "", text(p.select_one(".writer")))
        pages = text(p.select_one(".pages")).strip("()")
        rows.append([expected, title, authors, pages, CN + link[1]])
    other = [a.get("title") or text(a) for a in soup.select(".qktongbu2 .ct-detail .caption a")]
    if not rows or [r[1] for r in rows] != other or len(set(r[-1] for r in rows)) != len(rows):
        raise ValueError(f"Two TOC views disagree for {heading}")
    return f"{year}-{issue:02}", rows


def collect_issues(issues, known):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        options = {"channel": "msedge"} if sys.platform == "win32" else {}
        browser = pw.chromium.launch(**options)
        try:
            page = browser.new_page(locale="zh-CN")
            page.set_default_timeout(45000)
            response = page.goto(JOURNAL, wait_until="domcontentloaded")
            if not response or not response.ok:
                raise ValueError("ncpssd.org index unavailable")
            page.wait_for_selector(".qktongbu .ct-detail .caption a")
            current, rows = parse_issue(page.content())
            issues[current] = rows
            year, latest = map(int, current.split("-"))
            for y in range(year, 2025, -1):
                for i in range(latest if y == year else 12, 0, -1):
                    code = f"{y}-{i:02}"
                    if code in issues or code in known:
                        continue
                    time.sleep(1.5)
                    menu = page.locator(f'.qktongbu .year:has([dtyear="{y}"])')
                    if not menu.locator(".vol:visible").count():
                        menu.locator(".title").click()
                    menu.locator(".vol").get_by_text(str(i), exact=True).click()
                    page.wait_for_function(r"""expected => {
                        const h = document.querySelector('.qktongbu .catalog-vol');
                        return h && h.textContent.replace(/\s/g,'') === expected &&
                          document.querySelector('.qktongbu2 .caption a');
                    }""", arg=f"{y}年第{i}期")
                    actual, rows = parse_issue(page.content())
                    if actual != code:
                        raise ValueError(f"Expected {code}, got {actual}")
                    issues[code] = rows
        finally:
            browser.close()


def sync_index(key, spec, download, known):
    error = None
    if key == "inpr-views":
        records = json.loads((ROOT / "inpr_titles.json").read_text(encoding="utf8"))
        saved = {perspective_link(n): (title, perspective_link(n), stamp, author)
                 for n, title, stamp, author in records}
        try:
            data, _ = download(spec["url"])
            perspectives(data.decode("utf8"), download, saved)
        except Exception as exc:
            error = f"INPR list incomplete: {str(exc)[:155]}"
            try:
                rss, _ = download(spec["fallback"])
                count = news_titles(rss, saved)
                error += f" | RSS unresolved titles: {count} (may overlap archive)"
            except Exception as fallback_error:
                error += f" | RSS unavailable: {str(fallback_error)[:90]}"
        return key, [(key, url, title, stamp, author) for title, url, stamp, author in saved.values()], error
    issues = json.loads((ROOT / "cicir_issues.json").read_text(encoding="utf8"))
    try:
        collect_issues(issues, known)
    except Exception as exc:
        error = f"ncpssd.org live update incomplete, retaining verified issues: {exc}"[:300]
    result = []
    for code, rows in issues.items():
        for uid, title, author, pages, url in rows:
            result.append((key, url, f"[{code} #{uid[-3:]}] {title} ({pages})", code[:4], author))
    return key, result, error
