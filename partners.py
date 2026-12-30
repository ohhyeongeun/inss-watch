"""Parsers for partner publications and affiliation-based indexes."""
import json
import re
from urllib.parse import quote

from bs4 import BeautifulSoup


def latest_issue(data):
    soup = BeautifulSoup(data.decode("utf8"), "html.parser")
    for link in soup.select("ul[data-pubi-year] a[href]"):
        href = link["href"]
        if re.fullmatch(r"/kciportal/landing/journalArticleList[.]kci[?]vol_isse_id=VOL\d+&sere_id=SER000006214", href):
            return "https://www.kci.go.kr" + href
    raise ValueError("KCI issue link missing")


def affiliated(spec, author):
    if "institution" in spec:
        expected = "https://openalex.org/" + spec["institution"]
        return any(i.get("id") == expected for i in author.get("institutions", []))
    # Without an institution ID require both strings on one affiliation.
    for raw in author.get("raw_affiliation_strings", []):
        value = " ".join(raw.casefold().split())
        if (spec["affiliation"].casefold() in value and spec["region"].casefold() in value
                and "neaman" not in value):
            return True
    return False


def publications(spec, data):
    kind = spec["kind"]
    if kind == "openalex":
        for item in json.loads(data)["results"]:
            authors = item.get("authorships", [])
            if item.get("is_retracted") or not any(affiliated(spec, a) for a in authors):
                continue
            names = [a["author"]["display_name"] for a in authors if (a.get("author") or {}).get("display_name")]
            yield (item.get("title") or "", item.get("doi") or item["id"],
                   item.get("publication_date") or "", ", ".join(names))
        return

    soup = BeautifulSoup(data.decode("utf8", "replace"), "html.parser")
    if kind == "kci":
        for a in soup.select('a.tit[href^="article.kci?arti_id=ART"]'):
            info = a.find_next_sibling("p", class_="info")
            text = " ".join(info.get_text(" ", strip=True).split()) if info else ""
            date = re.search(r"\d{4}[.]\d{2}", text)
            author = text[:date.start()].strip(" |").replace(" | ", ", ") if date else ""
            yield a.get_text(strip=True), a["href"], date[0].replace(".", "-") if date else "", author
    elif kind == "thaijo":
        stamp = soup.select_one(".published")
        date = re.search(r"\d{4}-\d{2}-\d{2}", stamp.text) if stamp else None
        for article in soup.select(".obj_article_summary"):
            a = article.select_one(".title a[href]")
            authors = article.select_one(".authors")
            if a:
                yield a.get_text(strip=True), a["href"], date[0] if date else "", authors.get_text(strip=True) if authors else ""
    elif kind == "kai":
        for opt in soup.select("#pdf_select option[value]"):
            file = opt["value"]
            if re.fullmatch(r"\d{4}_KAI_[^/]+[.]pdf", file):
                yield file[:4] + " KAI 지속가능경영보고서", "../data_file/" + quote(file), file[:4], ""
    elif kind == "kdia":
        for a in soup.select("p.tit a[onclick]"):
            pid = re.search(r"fn_goView\('(E\d+)'", a["onclick"])
            date = re.search(r"(\d{4})년\s*(\d{1,2})월", a.text)
            if pid and date:
                yield ("국방과 기술 " + a.get_text(strip=True), "?schM=view&pubId=" + pid[1],
                       f"{date[1]}-{int(date[2]):02}", "")
    elif kind == "nanet":
        for a in soup.select('td.cell a[href^="https://dl.nanet.go.kr/"]'):
            date = a.find_parent("tr").select_one("td.data")
            yield a.get_text(strip=True), a["href"], date.get_text(strip=True) if date else "", ""
    elif kind == "ifans":
        for li in soup.select("ul.board_list > li"):
            a = li.select_one("a[onclick]")
            match = a and re.search(r"fnCmdView\('(\d+)','(\w+)'", a["onclick"])
            if match:
                href = f"PblctView.do?pblctDtaSn={match[1]}&clCode={match[2]}&menuCl=P07"
                date, author = li.select_one(".date em"), li.select_one(".write")
                yield (a.get_text(strip=True), href, date.get_text(strip=True) if date else "",
                       author.get_text(strip=True) if author else "")
    else:
        raise ValueError("Unknown source kind")
