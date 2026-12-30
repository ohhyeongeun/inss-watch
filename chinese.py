"""Chinese-language publication indexes and attributed columns."""
from datetime import date
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
import feedparser


def matches(section, title):
    if section == "meetings":
        return "辦理情形" in title and "報名" not in title
    if title.startswith("【现代院报告】"):
        return section == "reports"
    if section != "articles" or len(title) < 8 or not re.search("[一-鿿]", title):
        return False
    return not re.search(
        r"研究院$|研究所$|研究中心$|来院|到访|座谈|代表团|举办|接待|招聘|征文|通知|公告|访问我院|研讨会", title
    )


def indexed(spec, data):
    seen = set()
    for entry in feedparser.parse(data).entries:
        publisher = urlsplit(entry.get("source", {}).get("href", "")).hostname
        if publisher not in (spec["domain"], "www." + spec["domain"]):
            continue
        link = entry.get("link", "")
        parsed = urlsplit(link)
        if (parsed.scheme != "https" or parsed.hostname != "news.google.com"
                or not parsed.path.startswith("/rss/articles/")):
            continue
        title = entry.get("title", "").rsplit(" - ", 1)[0].replace("\u200b", "")
        title = " ".join(title.split())
        dt = entry.get("published_parsed")
        if not dt or dt.tm_year < 2025 or not matches(spec["section"], title):
            continue
        if title in seen:
            continue
        seen.add(title)
        # Retain the RSS date for ordering. Issue information comes from the paper.
        paper = spec.get("papers", {}).get(title)
        if paper and str(dt.tm_year) == paper["year"]:
            link = paper["url"]
            title = f"{title} · {paper['issue']}"
        yield (title, spec.get("permalinks", {}).get(title, link), date(*dt[:3]).isoformat(), "")


def columns(spec, data):
    soup = BeautifulSoup(data.decode("utf8"), "html.parser")
    author = soup.select_one("a.name")
    role = author.find_next_sibling("i") if author else None
    if (not role or author.get_text(strip=True) != spec["author"]
            or "中国现代国际关系研究院" not in role.get_text()):
        raise ValueError("Columnist affiliation or name changed")
    for a in soup.select("li a.tit[href]"):
        stamp = a.find_parent("li").select_one("span.date")
        if not stamp or not re.fullmatch(r"/[a-z-]+/\d{8}/\d+[.]html", a["href"]):
            continue
        published = date.fromisoformat(stamp.get_text(strip=True)[:10])
        if published.year >= 2025:
            yield a.get_text(strip=True), a["href"], published.isoformat(), spec["author"]
