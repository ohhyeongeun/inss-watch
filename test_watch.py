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
