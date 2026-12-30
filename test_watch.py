import json
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen
from urllib.error import HTTPError
import xml.etree.ElementTree as ET

import watch


class Tests(unittest.TestCase):
    def test_catalog(self):
        orgs = watch.CAT["organizations"]
        self.assertEqual(len(orgs), 39)
        for key, spec in watch.SOURCES.items():
            self.assertIn(key, orgs[spec["organization"]]["sources"])
            self.assertTrue(spec["url"].startswith("https://"))

    def test_inss(self):
        data = """<div class="txtBox"><a onclick="javascript:setView('123','ib');">
        연구</a><ul><li>발행일 : 2025-01-01</li><li>저자 : 김</li></ul></div>"""
        row, = watch.extract({"kind": "inss"}, data.encode(), "")
        self.assertEqual(row, ("연구", "ib_view.do?nttId=123&bbsId=ib", "2025-01-01", "김"))

    def test_feed(self):
        data = b"<rss><channel><item><title>A</title><link>https://example.org/</link></item></channel></rss>"
        row, = watch.extract({"kind": "feed"}, data, "")
        self.assertEqual(row[:2], ("A", "https://example.org/"))

    def test_journal(self):
        data = {"message": {"items": [{"title": ["Review"], "DOI": "10.1/a",
                                       "published": {"date-parts": [[2025, 2]]}}]}}
        row, = watch.extract({"kind": "crossref"}, json.dumps(data), "")
        self.assertEqual(row[2], "2025-02")

    def test_html(self):
        data = b'<a href="/publication/123">Research</a><a href="/about">About</a>'
        row, = watch.extract(watch.SOURCES["aparc"], data, "")
        self.assertEqual(row[0], "Research")

    def test_refresh_and_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.sqlite3"
            rows = [("inss-ib", "https://example.org", "AI & 연구", "2025-04-01", "")]
            with closing(watch.connect(path)) as db, patch("watch.fetch") as mock:
                mock.return_value = ("inss-ib", rows, None)
                for _ in range(2):
                    watch.refresh(db, ["inss-ib"])
                mock.return_value = ("inss-ib", [], "timeout")
                self.assertEqual(watch.refresh(db, ["inss-ib"]), 0)
                self.assertEqual(len(watch.query(db)), 1)
            with watch.ThreadingHTTPServer(("127.0.0.1", 0), watch.Handler) as server:
                server.path = path
                threading.Thread(target=server.serve_forever, daemon=True).start()
                base = "http://127.0.0.1:" + str(server.server_port)

                def get(route):
                    with urlopen(base + route, timeout=3) as r:
                        return r.read()
                try:
                    self.assertEqual(len(json.loads(get("/articles?source=inss&q=ai"))), 1)
                    self.assertEqual(json.loads(get("/articles?offset=1")), [])
                    self.assertIn("연구", ET.fromstring(get("/feed.xml")).findtext("./channel/item/title"))
                    self.assertEqual(json.loads(get("/status"))[0]["error"], "timeout")
                    self.assertEqual(json.loads(get("/sources")), watch.CAT)
                    with self.assertRaises(HTTPError) as err:
                        get("/articles?limit=501")
                    self.assertEqual(err.exception.code, 400)
                finally:
                    server.shutdown()

class PartnerTests(unittest.TestCase):
    def test_all_connected(self):
        for org in watch.CAT["organizations"].values():
            self.assertTrue(org["sources"])
            self.assertTrue(set(org["sources"]) <= watch.SOURCES.keys())

    def test_affiliations(self):
        def titles(key, authors):
            doc = {"results": [{"title": "Study", "id": "https://openalex.org/W1",
                                "authorships": authors}]}
            return [r[0] for r in watch.extract(watch.SOURCES[key], json.dumps(doc), "")]
        name = "Institute for National Policy Research"
        self.assertEqual(titles("inpr", [{"raw_affiliation_strings": [name, "Taiwan"]}]), [])
        self.assertEqual(titles("inpr", [{"raw_affiliation_strings": [name + ", Taiwan"]}]), ["Study"])
        self.assertEqual(titles("inpr", [{"raw_affiliation_strings": ["Neaman " + name + ", Taiwan"]}]), [])
        authors = [{"institutions": [{"id": "https://openalex.org/I2799419631"}]}]
        self.assertEqual(titles("frs", authors), ["Study"])
        self.assertEqual(titles("ict", authors), [])

    def test_kci(self):
        issue = "/kciportal/landing/journalArticleList.kci?vol_isse_id=VOL123&sere_id=SER000006214"
        page = f'<ul data-pubi-year="2026"><li><a href="{issue}">v.5</a></li></ul>'
        paper = '<a class="tit" href="article.kci?arti_id=ART123">Study</a><p class="info">Kim | 2026.07 | v.5</p>'
        with patch("watch.download", side_effect=[(page.encode(), ""), (paper.encode(), "https://www.kci.go.kr"+issue)]) as mock:
            key, rows, error = watch.fetch("ssipu")
            self.assertIsNone(error)
            self.assertEqual(rows[0][2:], ("Study", "2026-07", "Kim"))
            self.assertEqual(rows[0][1], "https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART123")
            mock.assert_called_with("https://www.kci.go.kr" + issue)

    def test_publication_lists(self):
        cases = {
            "kai": ('<select id="pdf_select"><option value="2026_KAI_보고서.pdf"></option></select>', "2026"),
            "kdia": ("""<p class="tit"><a onclick="fn_goView('E123')">2026년11월573호</a></p>""", "2026-11"),
            "knda": ("""<ul class="board_list"><li><a onclick="fnCmdView('1','P07')">Study</a>
                      <span class="date"><em>2026-04-01</em></span></li></ul>""", "2026-04-01"),
            "nanet": ('<tr><td class="cell"><a href="https://dl.nanet.go.kr/1">Report</a></td>'
                      '<td class="data">2026-02-03</td></tr>', "2026-02-03"),
            "ieas": ('<div class="published">2026-03-10</div><div class="obj_article_summary">'
                     '<h3 class="title"><a href="/paper">Title</a></h3></div>', "2026-03-10")
        }
        for key, (html, date) in cases.items():
            with self.subTest(key=key):
                row, = watch.extract(watch.SOURCES[key], html.encode(), "")
                self.assertEqual(row[2], date)


class ChineseTests(unittest.TestCase):
    @staticmethod
    def items(key, title, domain="www.cicir.ac.cn"):
        item = f"""<item><title>{title} - publisher</title>
          <link>https://news.google.com/rss/articles/abc</link>
          <source url="https://{domain}">publisher</source>
          <pubDate>Wed, 09 Dec 2026 00:00:00 GMT</pubDate></item>"""
        data = f'<rss version="2.0"><channel>{item}{item}</channel></rss>'.encode()
        return list(watch.extract(watch.SOURCES[key], data, ""))

    def test_index(self):
        title = "「2026台灣地方大選結果」座談會辦理情形"
        self.assertEqual(self.items("inpr-zh", title, "inpr.org.tw.example.org"), [])
        self.assertEqual(self.items("inpr-zh", "歡迎報名座談會", "www.inpr.org.tw"), [])
        row, = self.items("inpr-zh", title, "www.inpr.org.tw")
        self.assertTrue(row[1].startswith("https://www.inpr.org.tw/activityDetail/"))
        self.assertEqual(row[2], "2026-12-09")

    def test_report_and_paper(self):
        report = "【现代院报告】全球形势分析"
        self.assertEqual(self.items("cicir-zh", report), [])
        self.assertEqual(len(self.items("cicir-reports", report)), 1)
        self.assertEqual(self.items("cicir-zh", "中国现代国际关系研究院"), [])
        self.assertEqual(self.items("cicir-zh", "代表团来院座谈交流"), [])
        paper, = self.items("cicir-zh", "中美建设性战略稳定关系的内涵、动因与路径探析")
        self.assertTrue(paper[1].endswith(".pdf"))
        self.assertIn("2026年第10期", paper[0])

    def test_column_affiliation(self):
        html = """<a class="name">李岩</a><i>中国现代国际关系研究院研究员</i>
        <li><span class="date">2026-12-15 08:43:16</span>
        <a class="tit" href="/foreign-policy/20261211/44529.html">评论</a></li>"""
        spec = watch.SOURCES["cicir-liyan"]
        row, = watch.extract(spec, html.encode(), "")
        self.assertEqual(row[2:], ("2026-12-15", "李岩"))
        with self.assertRaises(ValueError):
            list(watch.extract(spec, html.replace("李岩", "李艳").encode(), ""))

    def test_rotating_links(self):
        key = "cicir-zh"
        with closing(watch.connect(":memory:")) as db, patch("watch.fetch") as mock:
            for url in ("https://example.org/1", "https://example.org/2"):
                mock.return_value = key, [(key, url, "研究", "2026-01-01", "")], None
                watch.refresh(db, [key])
            row, = watch.query(db, "cicir")
            self.assertEqual(row["url"], url)
            self.assertIn("색인일", row["channel"])


class EditionTests(unittest.TestCase):
    def test_recover_title(self):
        import editions
        html = """<div><a href="/perspectiveDetail/999">瞭解更多</a>
            <a href="/perspectiveDetail/999">瞭解更多</a></div>"""
        saved = {}
        with patch("editions.time.sleep"):
            editions.perspectives(html, lambda url: (
                "<h2>政策研究專題</h2>12-03-2026".encode(), url), saved)
        self.assertEqual(saved[editions.perspective_link(999)][0], "政策研究專題")

    def test_rss(self):
        import editions
        xml = """<rss version="2.0"><channel><item><title>財團法人國策研究院文教基金會::</title>
        <source url="https://www.inpr.org.tw">INPR</source></item>
        <item><title>政策研究專題</title><source url="https://www.inpr.org.tw">INPR</source>
        <link>https://news.google.com/rss/articles/abc</link></item></channel></rss>"""
        saved = {}
        self.assertEqual(editions.news_titles(xml.encode(), saved), 1)
        self.assertEqual(len(saved), 1)

    def test_issue_validation(self):
        import editions
        html = """<h1 class="H2Style">现代国际关系</h1>1000-6192
        <div class="qktongbu"><h2 class="catalog-vol">2026年 第11期</h2>
        <div class="ct-detail"><p><span class="caption">
        <a onclick="openDetail('/Literature/secure/articleinfo?params=stub')">Paper</a>
        </span><span data-id="XDGJGX2026011001"></span></p></div></div>
        <div class="qktongbu2"><div class="ct-detail"><span class="caption">
        <a>Paper</a></span></div></div>"""
        self.assertEqual(editions.parse_issue(html)[0], "2026-11")
        for bad in (html.replace("1001", "1002"), html.replace("<a>Paper", "<a>Other")):
            with self.assertRaises(ValueError):
                editions.parse_issue(bad)

    def test_index_archive(self):
        with (closing(watch.connect(":memory:")) as db,
              patch("watch.download", side_effect=OSError("offline")),
              patch("editions.collect_issues", side_effect=OSError("offline"))):
            for _ in range(2):
                self.assertEqual(watch.refresh(db, ["cicir-journal", "inpr-views"]), 0)
            views = watch.query(db, "inpr-views", limit=500)
            self.assertGreaterEqual(len(views), 65)
            self.assertTrue(all(row["title"].strip() for row in views))
            for i, count in enumerate([7, 12, 6, 11, 6, 7, 6, 6, 6, 6, 6], 1):
                code = f"2026-{i:02}"
                rows = watch.query(db, issue=code)
                self.assertEqual(len(rows), count)
                self.assertTrue(all(row["issue"] == code for row in rows))
                self.assertEqual(len(ET.fromstring(watch.rss(rows)).findall("./channel/item")), count)
            with self.assertRaises(ValueError):
                watch.query(db, issue="2026-13")
