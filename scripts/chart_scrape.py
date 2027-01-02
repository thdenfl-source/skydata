#!/usr/bin/env python3
"""eAIP 차트(PDF) 자동 수집 — GitHub Actions(.github/workflows/chart.yml)가 돌린다.

무엇을 받는가
  항공정보통합관리(aim.koca.go.kr) eAIP 의 비행장 페이지(AD 2 · 공개 비행장 19곳)
  AD 2.24 '비행장 관련 차트' 표에 걸린 PDF(비행장도 · 주기장도 · SID · STAR · 계기접근 ·
  시계접근 · 장애물 …)와, 목차에 ENR 6(항로 차트) 페이지가 있으면 거기 걸린 PDF 를 받는다.
  AIM 에서 받는 AIRAC ZIP 과 같은 이름으로 둔다 — 'AD/RKSS/(2-1) AD CHART.pdf'.
  비행장 글(AD 2.1~2.23 — 위치 · 운영 시간 · 활주로 · 주파수 · 보고지점 · 지역 규정 …)도 함께 둔다 —
  'AD/RKSS/(TEXT) AD 2 TEXT.pdf'. 사이트는 이 글을 PDF 로 내지 않는다(페이지의 인쇄용 PDF 주소는 404).
  그래서 차트 표를 보려고 이미 받은 그 비행장 페이지(HTML)를 Chrome(헤드리스)으로 PDF 로 찍는다 —
  사이트에 더 묻는 것은 페이지 속 그림 · 꾸밈 파일뿐이다. 글이 그대로면(본문 sha1 이 같으면) 다시 찍지 않고 앞 파일을 옮긴다.
  앱은 이 PDF 를 차트 목록(TEXT)에 두고, 공항 설명창의 '공항 정보(AIP)'(ELEV · 활주로 · 주파수)도 여기서 읽는다.
  앱(shinesong · Flightsimulator 의 CHART 화면 '🔄 차트 갱신')이 charts.json 을 먼저 읽고
  바뀐 PDF 만 raw.githubusercontent.com(CORS 허용)에서 받아 기기에 넣는다.

어느 판을 받는가
  aip_scrape.py 와 같다 — 판 목록(history)에서 오늘(UTC) 이전에 발효한 가장 새 AIRAC.
  표의 각 PDF 주소에는 그 차트가 마지막으로 바뀐 판 날짜가 들어 있다
  (…/Package/2026-04-02/pdf/AD/RKSS/(2-40) VISUAL APCH CHART.pdf). 이 주소를 차트의 '판(ver)'으로 쓴다.

사이트 부담
  · 앞 자료(--prev)가 같은 AIRAC 이고 하루 안에 만든 것이면 판 목록 한 번만 보고 끝낸다(종료 코드 3).
  · 그 밖에는 목차 1 · 비행장 19 · ENR 6 몇 장을 보고, 주소(판)가 바뀐 PDF 만 받는다.
    안 바뀐 PDF 는 앞 가지(--prev-dir)의 파일을 그대로 옮긴다. 요청 사이 2초를 쉰다.
  · 받지 못한 PDF 는 앞 판 파일이 있으면 그것을 남긴다(빈칸으로 만들지 않는다).

출력
  --out 폴더에 charts.json 과 PDF 들. charts.json:
  { "format": 1, "published": "2026-11-25", "generated": "…Z", "source": "aim.koca.go.kr",
    "airac": { "eff": "2026-11-25", "next": "2026-12-23" },
    "charts": [ { "icao": "RKSS", "num": "2-1", "name": "AD CHART",
                  "file": "AD/RKSS/(2-1) AD CHART.pdf",
                  "src": "/eaipPub/Package/2026-09-30-AIRAC/pdf/AD/RKSS/(2-1) AD CHART.pdf",
                  "ver": "2026-09-30-AIRAC", "size": 123456, "sha1": "…" }, … ],
    "status": { "pages": "ok 19/19", "charts": 270, "fetched": 12, "kept": 258, "failed": 0, … } }
  95MB 가 넘는 PDF 는 'file.part1 · part2 …'(90MB 씩)로 나눠 두고 "parts": 조각 수를 적는다(size · sha1 은 온전한 파일).
  종료 코드: 0 올려도 됨 · 2 쓸 만하지 않음(올리지 않는다) · 3 바뀐 것 없음 · 4 앞 판보다 크게 줄었음(구조 변화 의심)
"""
import datetime as dt
import hashlib
import html as htmlmod
import json
import os
import re
import shutil
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import aip_scrape as A  # noqa: E402  — 같은 받기(Client) · 판 고르기를 쓴다

ROOT = A.ROOT
FRESH_HOURS = 20       # 같은 AIRAC 이면 이만큼 안에는 다시 보지 않는다(하루 한 번 깬다)
MAX_BYTES = 95 * 1024 * 1024   # GitHub 한 파일 한계(100MB) 아래 — 이보다 크면 조각으로 나눠 둔다
PART_BYTES = 90 * 1024 * 1024  # 조각 하나(…pdf.part1 · part2 …) — 앱이 받아 차례로 이어 붙인다(charts.json "parts")
MAX_TOTAL = 480 * 1024 * 1024  # 한 차트 한도(이보다 크면 받지 않는다 — 폰에서 열 수 없는 크기)
SAFE_NAME = re.compile(r'[\\:*?"<>|\x00-\x1f]')

PDF_HREF = re.compile(r'href\s*=\s*"([^"]+?\.pdf)"', re.I)

# 비행장 글(AD 2 TEXT) — 차트 목록의 한 줄로 둔다(앱의 _parseChartPath 가 '(TEXT)' 를 번호로 읽는다 · 갈래 TEXT)
TEXT_NUM, TEXT_NAME = "TEXT", "AD 2 TEXT"
TEXT_RENDER_S = 120                     # 한 비행장 찍기 한도(초)
TEXT_PAGE_CSS = "<style>@page{size:A4;margin:10mm}body{-webkit-print-color-adjust:exact;print-color-adjust:exact}</style>"


# ── 표에서 PDF 주소 고르기 ─────────────────────────────────────────────
def _path_of(href):
    """'http://aim.koca.go.kr/eaipPub/…pdf' · '/eaipPub/…pdf' → '/eaipPub/…pdf'(사이트 안 경로). 다른 꼴은 None."""
    h = htmlmod.unescape(href).strip()
    h = urllib.parse.unquote(h)
    m = re.search(r"(/eaipPub/Package/[^?#]+\.pdf)$", h, re.I)
    return m.group(1) if m else None


def _num_name(fname):
    """'(2-1) AD CHART.pdf' → ('2-1', 'AD CHART'). 괄호 번호가 없으면 None."""
    base = re.sub(r"\.pdf$", "", fname, flags=re.I).strip()
    m = re.match(r"^\(\s*([^)]+?)\s*\)\s*(.*)$", base)
    if not m:
        return None
    return m.group(1), (m.group(2).strip() or base)


def ad_charts(html, icao):
    """비행장 페이지에서 그 비행장 차트 PDF 들 — 번호마다 하나(먼저 나온 것)."""
    out, seen = [], set()
    for href in PDF_HREF.findall(html or ""):
        p = _path_of(href)
        if not p:
            continue
        m = re.search(r"/Package/([^/]+)/pdf/AD/([A-Z]{4})/([^/]+)$", p)
        if not m or m.group(2) != icao:
            continue
        nn = _num_name(m.group(3))
        if not nn or nn[0] in seen:
            continue
        seen.add(nn[0])
        fname = SAFE_NAME.sub("_", m.group(3))
        out.append({"icao": icao, "num": nn[0], "name": nn[1],
                    "file": f"AD/{icao}/{fname}", "src": p, "ver": m.group(1)})
    return out


def menu_enr6(menu_html):
    """목차에서 ENR 6(항로 차트) 페이지 이름들 — 'KR-ENR-6-en-GB.html' · 'KR-ENR-6.1-en-GB.html' …"""
    return sorted(set(re.findall(r"(KR-ENR-6(?:\.\d+)*-en-GB\.html)", menu_html or "")))


def enr_charts(html):
    """ENR 6 페이지에서 항로 차트 PDF 들 — 'ENR/(ENR 6-1) …pdf' 로 둔다."""
    out, seen = [], set()
    for href in PDF_HREF.findall(html or ""):
        p = _path_of(href)
        if not p:
            continue
        m = re.search(r"/Package/([^/]+)/pdf/ENR[^/]*/(?:[^/]+/)*([^/]+)$", p)
        if not m:
            continue
        fname = SAFE_NAME.sub("_", m.group(2))
        nn = _num_name(fname)
        num, name = nn if nn else (re.sub(r"\.pdf$", "", fname, flags=re.I)[:24], re.sub(r"\.pdf$", "", fname, flags=re.I))
        if num in seen:
            continue
        seen.add(num)
        out.append({"icao": "ENRT", "num": num, "name": name,
                    "file": f"ENR/{fname}", "src": p, "ver": m.group(1)})
    return out


# ── 받기 ──────────────────────────────────────────────────────────────
def get_bytes(cli, path):
    """Client 와 같은 host 순서 · 쉼으로 바이너리를 받는다."""
    if cli.n and cli.pause:
        time.sleep(cli.pause)
    cli.n += 1
    q = urllib.parse.quote(path, safe="/()-._,~")
    err = None
    for b in ([cli.base] if cli.base else list(A.HOSTS)):
        try:
            body = cli.open(b + q)
            cli.base = b
            return body
        except Exception as e:  # noqa: BLE001
            err = e
    raise err


def _sha1(b):
    return hashlib.sha1(b).hexdigest()


# ── 큰 PDF 는 조각으로 ─────────────────────────────────────────────────
# 장애물 차트(TYPE A)는 한 장이 100MB 를 넘기도 한다(RKPK 2-7 · 196MB, RKPU 2-3 · 135MB — 벡터 선이 많다).
# GitHub 는 100MB 넘는 파일을 받지 않는다. 원본을 고치지 않고(화질 그대로) 'file.part1 · part2 …' 로 나눠 두고
# charts.json 에 "parts": 조각 수를 적는다. size · sha1 은 이어 붙인 온전한 파일의 것이다.
def part_files(c):
    """이 차트가 실제로 놓인 파일들(가지 안 경로)"""
    n = int(c.get("parts") or 0)
    return [f"{c['file']}.part{i}" for i in range(1, n + 1)] if n > 1 else [c["file"]]


def _have(d, c):
    return bool(d) and all(os.path.isfile(os.path.join(d, f)) for f in part_files(c))


def _copy(src_dir, dst_dir, c):
    for f in part_files(c):
        dst = os.path.join(dst_dir, f)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(os.path.join(src_dir, f), dst)


def write_pdf(out_dir, c, b):
    """PDF 를 두고 목록에 더할 값을 돌려준다 — 크면 조각으로({"parts": n})"""
    dst = os.path.join(out_dir, c["file"])
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if len(b) <= MAX_BYTES:
        with open(dst, "wb") as f:
            f.write(b)
        return {}
    n = (len(b) + PART_BYTES - 1) // PART_BYTES
    for i in range(n):
        with open(f"{dst}.part{i + 1}", "wb") as f:
            f.write(b[i * PART_BYTES:(i + 1) * PART_BYTES])
    return {"parts": n}


# ── 비행장 글(AD 2 TEXT) → PDF ─────────────────────────────────────────
def text_entry(icao, eff):
    """비행장 글 한 줄 — src 는 그 비행장 eAIP 페이지(앱의 '원문 열기' 주소)"""
    return {"icao": icao, "num": TEXT_NUM, "name": TEXT_NAME, "file": f"AD/{icao}/({TEXT_NUM}) {TEXT_NAME}.pdf",
            "src": f"{ROOT}/{eff}-AIRAC/html/eAIP/KR-AD-2.{icao}-en-GB.html", "ver": eff, "kind": "text"}


def page_sha1(html):
    """글이 바뀌었나 — <head>(판 날짜 · 꾸밈) · 스크립트를 빼고 본문만 잰다"""
    b = re.sub(r"<head\b.*?</head>", "", html or "", flags=re.S | re.I)
    b = re.sub(r"<script\b.*?</script>", "", b, flags=re.S | re.I)
    return _sha1(re.sub(r"\s+", " ", b).strip().encode("utf-8"))


def print_html(html, base_url):
    """찍을 HTML — 스크립트를 빼고(펼침 메뉴 · 개정 표시 단추) 그림 · 꾸밈 파일은 사이트 주소에서 읽게 한다"""
    h = re.sub(r"<script\b.*?</script>", "", html or "", flags=re.S | re.I)
    h = re.sub(r"<script\b[^>]*/>", "", h, flags=re.I)
    head = f'<base href="{htmlmod.escape(base_url, quote=True)}">' + TEXT_PAGE_CSS
    h2, n = re.subn(r"(<head\b[^>]*>)", lambda m: m.group(1) + head, h, count=1, flags=re.I)
    return h2 if n else head + h


def find_chrome():
    """헤드리스로 PDF 를 찍을 Chrome · Chromium — CHART_CHROME 이 먼저. 없으면 None(글은 건너뛴다)"""
    for c in [os.environ.get("CHART_CHROME")] + ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"]:
        if c and (os.path.isfile(c) or shutil.which(c)):
            return c if os.path.isfile(c) else shutil.which(c)
    return None


def chrome_renderer(chrome):
    """render(html, base_url) → PDF 바이트. 임시 폴더에서 찍고 지운다"""
    import subprocess
    import tempfile

    def render(html, base_url):
        with tempfile.TemporaryDirectory() as td:
            src, dst = os.path.join(td, "page.html"), os.path.join(td, "page.pdf")
            with open(src, "w", encoding="utf-8") as f:
                f.write(print_html(html, base_url))
            subprocess.run([chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--no-first-run",
                            "--disable-background-networking", "--disable-component-update", "--disable-extensions",
                            "--no-pdf-header-footer", "--virtual-time-budget=15000", f"--user-data-dir={os.path.join(td, 'prof')}",
                            f"--print-to-pdf={dst}", "file://" + src],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=TEXT_RENDER_S, check=False)
            if not os.path.isfile(dst):
                raise RuntimeError("PDF 를 찍지 못했다")
            with open(dst, "rb") as f:
                return f.read()
    return render


def list_charts(cli, base, pages=None):
    """목차 → 비행장 페이지들 → 차트 목록. (charts, status) — pages(dict)를 주면 받은 비행장 페이지(HTML)를 담는다"""
    menu = cli.get(f"{base}/KR-menu-en-GB.html")
    ads = A.menu_aerodromes(menu)
    charts, fail = [], []
    for icao in ads:
        try:
            html = cli.get(f"{base}/KR-AD-2.{icao}-en-GB.html")
            if pages is not None:
                pages[icao] = html
            charts += ad_charts(html, icao)
        except Exception as e:  # noqa: BLE001
            fail.append(f"{icao}:{type(e).__name__}")
    st = {"pages": f"ok {len(ads) - len(fail)}/{len(ads)}" + (f" ({', '.join(fail)})" if fail else "")}
    enr = []
    for pg in menu_enr6(menu):
        try:
            enr += enr_charts(cli.get(f"{base}/{pg}"))
        except Exception as e:  # noqa: BLE001
            st.setdefault("enr", []).append(f"{pg}:{type(e).__name__}")
    seen = {c["file"] for c in charts}
    charts += [c for c in enr if c["file"] not in seen]
    st["enr6"] = len(enr)
    return charts, st, len(ads), len(ads) - len(fail)


def scrape(cli, today, out_dir, prev=None, prev_dir=None, now=None, force=False, progress=None, render=None):
    """차트 목록을 만들고 PDF 를 out_dir 에 모은다. 바뀐 것이 없으면 (None, eff).
    progress(dict) — 진행 상황(앱 '🔄 차트 갱신' 이 'chart-status' 가지로 본다):
      state 'listing' → 'fetching'(total · done · need · fetched · failed · bytes · eta_s)
    render(html, base_url) → PDF 바이트 — 주면 비행장 글(AD 2 TEXT)도 PDF 로 둔다(main 은 Chrome 으로 · 없으면 건너뜀)"""
    say = progress or (lambda d: None)
    say({"state": "listing"})
    hist = cli.get(f"{ROOT}/history-en-GB.html")
    eff, nxt = A.pick_airac(hist, today)
    if not eff:
        raise RuntimeError("판 목록에서 발효한 AIRAC 을 찾지 못했다")
    now = now or dt.datetime.now(dt.timezone.utc)
    if prev and not force and prev.get("published") == eff:
        try:
            g = dt.datetime.strptime(prev.get("generated", ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
            if (now - g).total_seconds() < FRESH_HOURS * 3600:
                return None, eff
        except ValueError:
            pass
    base = f"{ROOT}/{eff}-AIRAC/html/eAIP"
    say({"state": "listing", "published": eff})
    pages = {}
    charts, status, n_ads, n_ok = list_charts(cli, base, pages)

    old = {}
    for c in (prev or {}).get("charts", []):
        old[(c.get("icao"), c.get("num"))] = c

    def _same(c):
        o = old.get((c["icao"], c["num"]))
        return bool(o and o.get("src") == c["src"] and _have(prev_dir, o))
    texts = [(text_entry(icao, eff), html) for icao, html in pages.items()] if render else []

    def _text_same(c, h):
        o = old.get((c["icao"], c["num"]))
        return bool(o and o.get("html_sha1") == h and _have(prev_dir, o))
    need = sum(1 for c in charts if not _same(c)) + sum(1 for c, html in texts if not _text_same(c, page_sha1(html)))   # 새로 받거나 찍을 것(남은 시간)
    total = len(charts) + len(texts)
    os.makedirs(out_dir, exist_ok=True)
    done, fetched, kept, failed, fails, nbytes = [], 0, 0, 0, [], 0
    t0 = time.monotonic()

    def tell(i):
        tried = fetched + failed
        per = (time.monotonic() - t0) / tried if tried else (cli.pause + 1.0)
        say({"state": "fetching", "published": eff, "total": total, "done": i, "need": need,
             "fetched": fetched, "failed": failed, "bytes": nbytes, "eta_s": int(max(0, need - tried) * per)})

    tell(0)
    for i, c in enumerate(charts):
        if i and i % 5 == 0:
            tell(i)
        o = old.get((c["icao"], c["num"]))
        if _same(c):
            _copy(prev_dir, out_dir, o)                    # 안 바뀜 — 앞 파일(조각)을 그대로(같은 내용 · 같은 git blob)
            done.append({**c, "size": o.get("size"), "sha1": o.get("sha1"), **({"parts": o["parts"]} if o.get("parts") else {})})
            kept += 1
            continue
        try:
            b = get_bytes(cli, c["src"])
            if not b.startswith(b"%PDF"):
                raise ValueError("PDF 아님")
            if len(b) > MAX_TOTAL:
                raise ValueError(f"너무 큼 {len(b) // 1048576}MB")
            extra = write_pdf(out_dir, c, b)
            done.append({**c, "size": len(b), "sha1": _sha1(b), **extra})
            fetched += 1
            nbytes += len(b)
        except Exception as e:  # noqa: BLE001
            failed += 1
            fails.append(f"{c['icao']} ({c['num']}):{type(e).__name__}" + (f" {e}" if isinstance(e, ValueError) else ""))
            if o and _have(prev_dir, o):                       # 앞 판 파일이라도 남긴다
                _copy(prev_dir, out_dir, o)
                done.append({**o, "stale": True})
    # 비행장 글 — 차트 뒤에. 글(본문)이 그대로면 앞 파일을 옮기고, 바뀌었으면 받아 둔 페이지를 PDF 로 찍는다
    t_new, t_kept, t_fail = 0, 0, 0
    for j, (c, html) in enumerate(texts):
        if j % 5 == 0:
            tell(len(charts) + j)
        h = page_sha1(html)
        o = old.get((c["icao"], c["num"]))
        dst = os.path.join(out_dir, c["file"])
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if _text_same(c, h):
            _copy(prev_dir, out_dir, o)
            done.append({**c, "size": o.get("size"), "sha1": o.get("sha1"), "html_sha1": h})
            t_kept += 1
            continue
        try:
            b = render(html, f"http://aim.koca.go.kr{base}/")
            if not b or not b.startswith(b"%PDF"):
                raise ValueError("PDF 아님")
            if len(b) > MAX_BYTES:
                raise ValueError("너무 큼")
            with open(dst, "wb") as f:
                f.write(b)
            done.append({**c, "size": len(b), "sha1": _sha1(b), "html_sha1": h})
            t_new += 1
            nbytes += len(b)
        except Exception as e:  # noqa: BLE001
            t_fail += 1
            fails.append(f"{c['icao']} (TEXT):{type(e).__name__}")
            if o and _have(prev_dir, o):                       # 앞 판 글이라도 남긴다
                _copy(prev_dir, out_dir, o)
                done.append({**o, "stale": True})
    if texts:
        status["text"] = {"made": t_new, "kept": t_kept, "failed": t_fail}
    elif pages:
        status["text"] = "건너뜀(Chrome 없음)"
    status.update({"charts": len(done), "fetched": fetched, "kept": kept, "failed": failed,
                   "aerodromes": n_ads, "aerodromes_ok": n_ok, "requests": cli.n})
    if fails:
        status["fail"] = fails[:20]
    out = {"format": 1, "published": eff, "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "source": "aim.koca.go.kr", "airac": {"eff": eff, "next": nxt},
           "charts": done, "status": status}
    with open(os.path.join(out_dir, "charts.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    return out, eff


def write_progress(path, d):
    """진행 상황을 한 번에 갈아 끼운다(반쯤 쓴 파일을 올리지 않게)."""
    d = {**d, "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def good_enough(d):
    """올려도 되는가 — 비행장 절반 이상에서 차트를 찾고, 차트 40개 이상 · 받기 실패 1/5 미만일 때만."""
    try:
        s = d["status"]
        icaos = {c["icao"] for c in d["charts"] if c["icao"] != "ENRT"}
        return (s["aerodromes"] >= 5 and len(icaos) * 2 >= s["aerodromes"]
                and len(d["charts"]) >= 40 and s["failed"] * 5 < max(1, len(d["charts"])))
    except Exception:  # noqa: BLE001
        return False


def shrunk(d, prev):
    """사이트 구조가 바뀐 듯한가 — 앞 판보다 차트가 크게 줄었으면 까닭(글)을, 아니면 None.
    AIRAC 이 바뀌어 차트 몇 장이 빠지는 것은 흔하다. 그러나 전체가 30% 넘게 줄거나,
    앞 판에 차트가 5장 이상 있던 비행장에서 모두 사라지면 페이지 꼴이 바뀐 것으로 본다(올리지 않는다).
    비행장 글(TEXT)은 세지 않는다(Chrome 이 없으면 빠지므로)."""
    if not prev or not prev.get("charts"):
        return None
    def count(x):
        n = {}
        for c in x.get("charts", []):
            if c.get("num") != TEXT_NUM:
                n[c["icao"]] = n.get(c["icao"], 0) + 1
        return n
    a, b = count(prev), count(d)
    ta, tb = sum(a.values()), sum(b.values())
    if ta >= 20 and tb * 10 < ta * 7:
        return f"차트 수가 앞 판보다 크게 줄었습니다({ta} → {tb})"
    gone = sorted(k for k, v in a.items() if v >= 5 and not b.get(k))
    if gone:
        return "비행장 차트가 모두 사라졌습니다(" + " · ".join(gone) + ")"
    return None


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--prev", help="앞 charts.json")
    ap.add_argument("--prev-dir", help="앞 'chart-data' 가지를 풀어 둔 폴더")
    ap.add_argument("--out", required=True, help="새 charts.json · PDF 를 둘 폴더")
    ap.add_argument("--force", action="store_true", help="같은 판이어도 다시 본다")
    ap.add_argument("--progress", help="진행 상황을 적을 JSON 파일(chart_run.sh 가 'chart-status' 가지로 올린다)")
    a = ap.parse_args(argv[1:])
    prev = None
    if a.prev:
        try:
            with open(a.prev, encoding="utf-8") as f:
                prev = json.load(f)
        except Exception:  # noqa: BLE001
            prev = None
    today = dt.datetime.now(dt.timezone.utc).date()
    chrome = find_chrome()
    if not chrome:
        print("Chrome 이 없다 — 비행장 글(AD 2 TEXT)은 건너뛴다", file=sys.stderr)
    out, eff = scrape(A.Client(), today, a.out, prev, a.prev_dir, force=a.force,
                      progress=(lambda d: write_progress(a.progress, d)) if a.progress else None,
                      render=chrome_renderer(chrome) if chrome else None)
    if out is None:
        print(f"AIRAC {eff} — 앞 자료가 같은 판이고 새것이다. 보지 않는다.", file=sys.stderr)
        return 3
    print(json.dumps(out["status"], ensure_ascii=False), file=sys.stderr)
    if not good_enough(out):
        return 2
    why = None if os.environ.get("CHART_ALLOW_SHRINK") == "1" else shrunk(out, prev)
    if why:                                    # 사이트 구조 변화 의심 — 앞 자료를 그대로 두고 까닭을 남긴다
        print("올리지 않음 — " + why, file=sys.stderr)
        with open(os.path.join(a.out, "..", "chart.shrunk.txt"), "w", encoding="utf-8") as f:
            f.write(why)
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
