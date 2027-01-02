"""eAIP 차트 수집기 단위 검사 — 사이트를 부르지 않는다.

tests/fixtures/aip/ 의 실제 eAIP 비행장 페이지(AD 2.24 차트 표)로 고르기 · 받기 · 앞 파일 재사용을 본다.
  python3 -m unittest scripts/test_chart_scrape.py
"""
import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import aip_scrape as A  # noqa: E402
import chart_scrape as C  # noqa: E402

FIX = os.path.join(HERE, "..", "tests", "fixtures", "aip")
NOW = dt.datetime(2026, 12, 3, 1, 17, tzinfo=dt.timezone.utc)
TODAY = NOW.date()


def page(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


def opener(log, bad=()):
    """eAIP 페이지는 fixtures 에서, PDF 는 주소로 만든 가짜 내용으로 돌려준다."""
    def _open(url):
        log.append(url)
        if url.endswith("/history-en-GB.html"):
            return page("history-en-GB.html").encode()
        if url.lower().endswith(".pdf"):
            if any(b in url for b in bad):
                raise OSError("끊김 " + url)
            return b"%PDF-1.4\n" + url.encode()
        m = re.search(r"/(KR-[^/]+-en-GB\.html)$", url)
        if not m or not os.path.exists(os.path.join(FIX, m.group(1))):
            raise OSError("없는 페이지 " + url)
        return page(m.group(1)).encode()
    return _open


class Links(unittest.TestCase):
    def test_rkss_ad224(self):
        cs = C.ad_charts(page("KR-AD-2.RKSS-en-GB.html"), "RKSS")
        nums = [c["num"] for c in cs]
        self.assertIn("2-1", nums)
        self.assertIn("2-29", nums)
        self.assertGreaterEqual(len(cs), 10)
        ad = next(c for c in cs if c["num"] == "2-1")
        self.assertEqual(ad["name"], "AD CHART")
        self.assertEqual(ad["file"], "AD/RKSS/(2-1) AD CHART.pdf")
        self.assertTrue(ad["src"].startswith("/eaipPub/Package/"))
        self.assertTrue(ad["ver"])
        # 상대 주소('/eaipPub/…')도 고른다 · 비행장 본문 PDF(KR-AD-2.RKSS.pdf)는 뺀다
        self.assertIn("2-12", nums)
        self.assertFalse(any("KR-AD-2" in c["src"] for c in cs))

    def test_other_icao_ignored(self):
        self.assertEqual(C.ad_charts(page("KR-AD-2.RKSS-en-GB.html"), "RKSI"), [])

    def test_path_forms(self):
        self.assertEqual(C._path_of("http://aim.koca.go.kr/eaipPub/Package/X/pdf/AD/RKSS/(2-1)%20AD%20CHART.pdf"),
                         "/eaipPub/Package/X/pdf/AD/RKSS/(2-1) AD CHART.pdf")
        self.assertIsNone(C._path_of("../../pdf/KR-AD-2.RKSS.pdf"))
        self.assertEqual(C._num_name("(2-40) VISUAL APCH CHART.pdf"), ("2-40", "VISUAL APCH CHART"))
        self.assertIsNone(C._num_name("KR-AD-2.RKSS.pdf"))

    def test_enr(self):
        h = '<a href="http://aim.koca.go.kr/eaipPub/Package/2026-11-25-AIRAC/pdf/ENR/(ENR 6-1) ENROUTE CHART.pdf">x</a>'
        cs = C.enr_charts(h)
        self.assertEqual(len(cs), 1)
        self.assertEqual(cs[0]["icao"], "ENRT")
        self.assertEqual(cs[0]["file"], "ENR/(ENR 6-1) ENROUTE CHART.pdf")
        self.assertEqual(C.menu_enr6('href="KR-ENR-6-en-GB.html" href="KR-ENR-6.2-en-GB.html#x"'),
                         ["KR-ENR-6-en-GB.html", "KR-ENR-6.2-en-GB.html"])

    def test_quote(self):
        log = []
        cli = A.Client(opener=opener(log), pause=0)
        C.get_bytes(cli, "/eaipPub/Package/X/pdf/AD/RKSS/(2-1) AD CHART.pdf")
        self.assertTrue(log[-1].endswith("/pdf/AD/RKSS/(2-1)%20AD%20CHART.pdf"))


class Scrape(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run1(self, out, prev=None, prev_dir=None, bad=(), now=NOW, force=False):
        log = []
        cli = A.Client(opener=opener(log, bad), pause=0)
        d, eff = C.scrape(cli, TODAY, os.path.join(self.tmp, out), prev, prev_dir, now=now, force=force)
        return d, eff, log

    def test_first_and_reuse(self):
        d, eff, log = self.run1("a")
        self.assertEqual(d["format"], 1)
        self.assertEqual(d["published"], eff)
        n = len(d["charts"])
        self.assertGreaterEqual(n, 30)                       # fixtures 비행장 4곳
        self.assertEqual(d["status"]["fetched"], n)
        self.assertEqual(d["status"]["failed"], 0)
        f = d["charts"][0]
        p = os.path.join(self.tmp, "a", f["file"])
        self.assertTrue(os.path.isfile(p))
        with open(p, "rb") as fh:
            self.assertTrue(fh.read().startswith(b"%PDF"))
        self.assertEqual(f["size"], os.path.getsize(p))
        with open(os.path.join(self.tmp, "a", "charts.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["published"], eff)

        # 같은 판 · 하루 안 → 판 목록만 보고 끝
        d2, _, log2 = self.run1("b", prev=d, prev_dir=os.path.join(self.tmp, "a"), now=NOW + dt.timedelta(hours=3))
        self.assertIsNone(d2)
        self.assertEqual(len(log2), 1)

        # 하루 지나면 다시 보되, 주소가 같은 PDF 는 받지 않고 앞 파일을 옮긴다
        d3, _, log3 = self.run1("c", prev=d, prev_dir=os.path.join(self.tmp, "a"), now=NOW + dt.timedelta(days=1))
        self.assertEqual(d3["status"]["kept"], n)
        self.assertEqual(d3["status"]["fetched"], 0)
        self.assertFalse(any(u.lower().endswith(".pdf") for u in log3))
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "c", f["file"])))

    def test_changed_chart_refetched(self):
        d, _, _ = self.run1("a")
        prev = json.loads(json.dumps(d))
        prev["charts"][0]["src"] = prev["charts"][0]["src"].replace("/Package/", "/Package/OLD-")
        d2, _, log2 = self.run1("b", prev=prev, prev_dir=os.path.join(self.tmp, "a"), force=True)
        self.assertEqual(d2["status"]["fetched"], 1)
        self.assertEqual(sum(1 for u in log2 if u.lower().endswith(".pdf")), 1)

    def test_failed_keeps_old(self):
        d, _, _ = self.run1("a")
        prev = json.loads(json.dumps(d))
        c0 = prev["charts"][0]
        c0["src"] = c0["src"].replace("/Package/", "/Package/OLD-")
        # 바뀐 차트 받기가 끊기면 앞 판 파일을 남긴다(stale)
        d2, _, _ = self.run1("b", prev=prev, prev_dir=os.path.join(self.tmp, "a"), force=True,
                             bad=(d["charts"][0]["src"].split("/")[-1].replace(" ", "%20"),))
        self.assertEqual(d2["status"]["failed"], 1)
        st = [c for c in d2["charts"] if c.get("stale")]
        self.assertEqual(len(st), 1)
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "b", st[0]["file"])))

    def test_progress(self):
        seen = []
        log = []
        cli = A.Client(opener=opener(log), pause=0)
        d, _ = C.scrape(cli, TODAY, os.path.join(self.tmp, "p"), now=NOW, progress=seen.append)
        states = [x["state"] for x in seen]
        self.assertEqual(states[0], "listing")
        self.assertIn("fetching", states)
        f = [x for x in seen if x["state"] == "fetching"]
        self.assertEqual(f[0]["done"], 0)
        self.assertEqual(f[0]["total"], len(d["charts"]))
        self.assertEqual(f[0]["need"], len(d["charts"]))          # 처음이라 다 받아야 한다
        self.assertTrue(all(x["done"] <= x["total"] for x in f))
        self.assertTrue(all(x["eta_s"] >= 0 for x in f))
        self.assertEqual(f[-1]["published"], d["published"])
        # 파일로 — 반쯤 쓴 것이 남지 않는다
        pth = os.path.join(self.tmp, "st.json")
        C.write_progress(pth, f[-1])
        with open(pth, encoding="utf-8") as fh:
            j = json.load(fh)
        self.assertEqual(j["state"], "fetching")
        self.assertTrue(j["updated"].endswith("Z"))
        self.assertFalse(os.path.exists(pth + ".tmp"))

    def test_ad_text(self):
        """비행장 글(AD 2 TEXT) — 받아 둔 비행장 페이지를 PDF 로 찍어 차트 목록에 함께 둔다"""
        made = []

        def render(html, base_url):
            made.append(base_url)
            self.assertIn("<html", html.lower())                   # 받아 둔 그 페이지를 찍는다
            return b"%PDF-1.7\n" + html[:40].encode()
        log = []
        cli = A.Client(opener=opener(log), pause=0)
        d, eff = C.scrape(cli, TODAY, os.path.join(self.tmp, "t"), now=NOW, render=render)
        tx = [c for c in d["charts"] if c["num"] == "TEXT"]
        icaos = {c["icao"] for c in d["charts"] if c["icao"] != "ENRT" and c["num"] != "TEXT"}
        self.assertEqual({c["icao"] for c in tx}, icaos)          # 차트를 찾은 비행장마다 하나
        t0 = [c for c in tx if c["icao"] == "RKSS"][0]
        self.assertEqual(t0["file"], "AD/RKSS/(TEXT) AD 2 TEXT.pdf")
        self.assertEqual(t0["name"], "AD 2 TEXT")
        self.assertTrue(t0["src"].endswith(f"/{eff}-AIRAC/html/eAIP/KR-AD-2.RKSS-en-GB.html"))
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "t", t0["file"])))
        self.assertEqual(t0["size"], os.path.getsize(os.path.join(self.tmp, "t", t0["file"])))
        self.assertTrue(t0["html_sha1"] and t0["sha1"])
        self.assertTrue(all(b.startswith("http://aim.koca.go.kr/eaipPub/Package/") and b.endswith("/html/eAIP/") for b in made))
        self.assertEqual(d["status"]["text"], {"made": len(tx), "kept": 0, "failed": 0})
        # 비행장 페이지는 차트 표를 볼 때 한 번만 받는다(글 때문에 더 묻지 않는다)
        self.assertEqual(sum(1 for u in log if "KR-AD-2.RKSS-en-GB.html" in u), 1)

        # 다음 날 — 글이 그대로면 다시 찍지 않고 앞 파일을 옮긴다(sha1 그대로 → 앱이 다시 받지 않는다)
        made.clear()
        d2, _, _ = self.run1("t2", prev=d, prev_dir=os.path.join(self.tmp, "t"), now=NOW + dt.timedelta(days=1))
        self.assertEqual(d2["status"].get("text"), "건너뜀(Chrome 없음)")   # render 없이 돌리면 건너뛴다
        log = []
        cli = A.Client(opener=opener(log), pause=0)
        d3, _ = C.scrape(cli, TODAY, os.path.join(self.tmp, "t3"), d, os.path.join(self.tmp, "t"),
                         now=NOW + dt.timedelta(days=1), render=render)
        self.assertEqual(made, [])
        self.assertEqual(d3["status"]["text"], {"made": 0, "kept": len(tx), "failed": 0})
        t3 = [c for c in d3["charts"] if c["icao"] == "RKSS" and c["num"] == "TEXT"][0]
        self.assertEqual(t3["sha1"], t0["sha1"])

        # 글이 바뀌면 그 비행장만 다시 찍는다 · 찍기가 실패하면 앞 판 글을 남긴다
        prev = json.loads(json.dumps(d))
        for c in prev["charts"]:
            if c["num"] == "TEXT" and c["icao"] == "RKSS":
                c["html_sha1"] = "old"

        def flaky(html, base_url):
            raise RuntimeError("찍기 실패")
        d4, _ = C.scrape(A.Client(opener=opener([]), pause=0), TODAY, os.path.join(self.tmp, "t4"), prev,
                         os.path.join(self.tmp, "t"), now=NOW + dt.timedelta(days=1), render=flaky)
        self.assertEqual(d4["status"]["text"]["failed"], 1)
        self.assertEqual(d4["status"]["text"]["kept"], len(tx) - 1)
        st = [c for c in d4["charts"] if c.get("stale")]
        self.assertEqual([c["icao"] for c in st], ["RKSS"])
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "t4", st[0]["file"])))

    def test_text_helpers(self):
        h = page("KR-AD-2.RKSS-en-GB.html")
        # 판 날짜 · 스크립트(머리)만 바뀌면 같은 글
        h2 = re.sub(r'(<meta name="EM.year" content=")\d+', r"\g<1>2099", h)
        self.assertEqual(C.page_sha1(h), C.page_sha1(h2))
        self.assertNotEqual(C.page_sha1(h), C.page_sha1(h.replace("RUNWAY", "RUNWAX", 1)))
        p = C.print_html(h, "http://aim.koca.go.kr/eaipPub/Package/2026-12-23-AIRAC/html/eAIP/")
        self.assertNotIn("<script", p.lower())
        self.assertIn('<base href="http://aim.koca.go.kr/eaipPub/Package/2026-12-23-AIRAC/html/eAIP/">', p)
        self.assertIn("@page{size:A4", p)

    def test_big_split(self):
        """95MB 넘는 PDF(장애물 차트 TYPE A 135 · 196MB)는 조각으로 — 원본 그대로 이어 붙일 수 있게"""
        keep = (C.MAX_BYTES, C.PART_BYTES, C.MAX_TOTAL)
        try:
            big = "(2-11) AD OBSTACLE CHART TYPE B.pdf"
            def op(log):
                base = opener(log)
                def _o(url):
                    if url.lower().endswith(".pdf") and "OBSTACLE" in urllib.parse.unquote(url):
                        return b"%PDF-1.6\n" + bytes(range(256)) * 3        # 큰 차트(775바이트)
                    return base(url)
                return _o
            C.MAX_BYTES, C.PART_BYTES, C.MAX_TOTAL = 500, 300, 10 ** 6
            log = []
            d, _ = C.scrape(A.Client(opener=op(log), pause=0), TODAY, os.path.join(self.tmp, "s"), now=NOW)
            bigs = [c for c in d["charts"] if c.get("parts")]
            self.assertTrue(bigs)
            c0 = bigs[0]
            self.assertEqual(c0["parts"], 3)                               # 775 = 300 + 300 + 175
            root = os.path.join(self.tmp, "s")
            self.assertFalse(os.path.exists(os.path.join(root, c0["file"])))   # 온전한 파일은 두지 않는다(GitHub 한계)
            parts = C.part_files(c0)
            self.assertEqual(parts, [c0["file"] + ".part1", c0["file"] + ".part2", c0["file"] + ".part3"])
            whole = b""
            for f in parts:
                with open(os.path.join(root, f), "rb") as fh:
                    whole += fh.read()
            self.assertEqual(len(whole), c0["size"])
            self.assertEqual(C._sha1(whole), c0["sha1"])
            self.assertTrue(whole.startswith(b"%PDF-1.6"))
            self.assertTrue(all(os.path.getsize(os.path.join(root, f)) <= C.PART_BYTES for f in parts))
            small = [c for c in d["charts"] if not c.get("parts")][0]
            self.assertTrue(os.path.isfile(os.path.join(root, small["file"])))
            self.assertEqual(d["status"]["failed"], 0)
            # 다음 날 — 조각도 받지 않고 옮긴다
            log2 = []
            d2, _ = C.scrape(A.Client(opener=op(log2), pause=0), TODAY, os.path.join(self.tmp, "s2"), d, root, now=NOW + dt.timedelta(days=1))
            self.assertEqual(d2["status"]["fetched"], 0)
            c2 = [c for c in d2["charts"] if c["file"] == c0["file"]][0]
            self.assertEqual((c2["parts"], c2["sha1"]), (3, c0["sha1"]))
            self.assertTrue(all(os.path.isfile(os.path.join(self.tmp, "s2", f)) for f in parts))
            # 한도(MAX_TOTAL)를 넘으면 받지 않고 까닭을 적는다 — 앞 판 조각은 남긴다
            C.MAX_TOTAL = 700
            prev = json.loads(json.dumps(d))
            for c in prev["charts"]:
                if c.get("parts"):
                    c["src"] = c["src"].replace("/Package/", "/Package/OLD-")
            d3, _ = C.scrape(A.Client(opener=op([]), pause=0), TODAY, os.path.join(self.tmp, "s3"), prev, root, now=NOW, force=True)
            self.assertTrue(any("너무 큼" in f for f in d3["status"]["fail"]))
            st = [c for c in d3["charts"] if c.get("stale")]
            self.assertTrue(st and all(os.path.isfile(os.path.join(self.tmp, "s3", f)) for c in st for f in C.part_files(c)))
        finally:
            C.MAX_BYTES, C.PART_BYTES, C.MAX_TOTAL = keep

    def test_shrunk(self):
        """사이트 구조 변화 의심 — 앞 판보다 크게 줄면 올리지 않는다(까닭을 남긴다)"""
        def mk(spec):
            return {"charts": [{"icao": ic, "num": str(i)} for ic, n in spec.items() for i in range(n)]}
        prev = mk({"RKSS": 20, "RKSI": 20, "RKPC": 10})
        self.assertIsNone(C.shrunk(mk({"RKSS": 18, "RKSI": 20, "RKPC": 9}), prev))        # AIRAC 로 몇 장 빠짐 — 괜찮다
        self.assertIsNone(C.shrunk(mk({"RKSS": 20}), None))                                # 앞 판 없음
        self.assertIn("크게 줄었", C.shrunk(mk({"RKSS": 10, "RKSI": 10, "RKPC": 10}), prev))   # 50 → 30
        self.assertIn("RKPC", C.shrunk(mk({"RKSS": 22, "RKSI": 22}), prev))                 # 한 비행장이 통째로 사라짐
        # 비행장 글(TEXT)은 세지 않는다
        t = mk({"RKSS": 20, "RKSI": 20, "RKPC": 10})
        t["charts"] += [{"icao": "RKSS", "num": "TEXT"}] * 30
        self.assertIsNone(C.shrunk(mk({"RKSS": 20, "RKSI": 20, "RKPC": 10}), t))

    def test_good_enough(self):
        d, _, _ = self.run1("a")
        # fixtures 에는 비행장 페이지가 4곳뿐이라 목차 19곳의 절반이 안 된다 → 올리지 않는다
        self.assertFalse(C.good_enough(d))
        self.assertIn("ok 4/", d["status"]["pages"])
        ok = {"charts": [{"icao": f"RK{chr(65 + i // 26)}{chr(65 + i % 26)}"} for i in range(10)] * 5,
              "status": {"aerodromes": 19, "failed": 0}}
        self.assertTrue(C.good_enough(ok))
        self.assertFalse(C.good_enough({**ok, "charts": ok["charts"][:30]}))           # 40개 미만
        self.assertFalse(C.good_enough({**ok, "status": {"aerodromes": 19, "failed": 10}}))   # 실패 1/5 이상
        self.assertFalse(C.good_enough({**ok, "status": {"aerodromes": 25, "failed": 0}}))    # 비행장 절반 미만
        self.assertFalse(C.good_enough({}))


if __name__ == "__main__":
    unittest.main()
