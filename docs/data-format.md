# 자료 형식 — 앱이 읽는 파일

앱(`thdenfl-source/Map`)은 `js/00-app.js`의 `relayFetch(가지, 파일)`로
`https://raw.githubusercontent.com/thdenfl-source/skydata/<가지>/<파일>`을 읽습니다.
**가지 · 파일 이름 · 아래 열쇠를 바꾸면 앱도 함께 고칩니다**(Map 저장소에 짝 PR).
새 열쇠를 **더하는** 것은 괜찮습니다(앱은 모르는 열쇠를 무시합니다). 열쇠를 빼거나 뜻을 바꾸지 않습니다.

시각은 모두 UTC ISO 8601(`2026-12-31T12:20:14Z`)입니다.

## 공통
| 열쇠 | 뜻 |
|---|---|
| `generated` | 수집기가 이 파일을 만든 시각 — 앱의 '자료 신선도' 판단에 씁니다 |
| `source` · `src` | 자료를 가져온 곳(표시용) |
| `status` | 수집 중 생긴 일(요청 수 · 실패 등). 앱은 보여 주기만 합니다 |

## `atis-data/atis.json` — 10분
| 열쇠 | 뜻 |
|---|---|
| `airports.<ICAO>` | 그 공항 D-ATIS 목록(배열) |
| `status.<ICAO>` | 그 공항 수집 결과 |

공항 목록은 `data/airports_kr.json`(앱 `js/04-map.js` `AIRPORTS_KR`와 같게)입니다.

## `wx-data/*.json` — 10분
| 파일 | 본문 |
|---|---|
| `metar.json` | `list[]`: `icao` · `raw` · `obs` |
| `taf.json` | `list[]`: `icao` · `raw` · `issued` · `from` · `to` |
| `sigmet.json` | `list[]`: `id` · `fir` · `haz` · `qual` · `from` · `to` · `base` · `top` · `raw` · `poly` |
| `lightning.json` | `strikes[]` · `note`(키가 없으면 빈 목록과 까닭) |
| `marine.json` | `warn`(해상 특보: `issued` · `list` · `src`) · `wave`(파고 격자: `t0` · `step` · `pts` · `src` · `at`) |

## `notam-data/notam.json` — 2시간
| 열쇠 | 뜻 |
|---|---|
| `window.from` · `window.to` | 모은 기간 |
| `total` · `count` | 사이트 전체 수 · 실은 수 |
| `notams[]` | `seq` · `no` · `series` · `kind` · `ref` · `fir` · `loc` · `qcode` · `qmean` · `from` · `to` · `est` · `issued` · `sched` · (있으면) 도형 |

## `aip-data/aip.json` — 하루 두 번
`format`(판 번호) · `published` · `airac{eff,next}` · `asOf{…}`(자료별 기준일) ·
`patches` · `add` · `remove` · `replace`(앱 내장 자료를 고치는 묶음) · `watch`(바뀜 감시) · `status`.
자세한 뜻은 `scripts/aip_scrape.py` 머리 주석입니다.

## `chart-data/charts.json` — 하루 한 번
| 열쇠 | 뜻 |
|---|---|
| `format` | 판 번호(지금 1) |
| `published` · `airac.eff` · `airac.next` | 이 차트 묶음의 AIRAC 발효일 · 다음 발효일 |
| `charts[]` | 차트 하나 — 아래 |
| `status` | `charts` · `fetched` · `kept` · `failed` · `fail[]` · `text{made,kept,failed}` 등 |

`charts[]` 한 줄:
| 열쇠 | 뜻 |
|---|---|
| `icao` · `num` · `name` | 비행장(ENR 6 은 `ENRT`) · 차트 번호 · 이름 |
| `file` | 가지 안 경로(`AD/RKSS/(2-1) AD CHART.pdf`) — 앱이 이 이름에서 번호 · 갈래를 읽습니다 |
| `src` · `ver` | 사이트 주소 · 판 |
| `size` · `sha1` | **온전한 파일**의 크기 · sha1 — 앱은 `sha1`이 바뀐 것만 다시 받습니다 |
| `parts` | (있을 때만) 조각 수. 95MB 가 넘는 PDF 는 `file.part1 · part2 …`(90MB 씩)로만 있고, 앱이 이어 붙입니다 |
| `kind: "text"` · `html_sha1` | 비행장 글(`num: "TEXT"`) — eAIP 비행장 페이지를 Chrome 으로 찍은 PDF, 본문 sha1 |
| `stale: true` | 이번에 받지 못해 앞 판 파일을 남긴 것 |

## `chart-status/status.json` — 수집 중 30초마다
| 열쇠 | 뜻 |
|---|---|
| `state` | `starting` → `listing` → `fetching` → `done` \| `failed` |
| `reason` | 실패 까닭(사람이 읽는 글) |
| `published` · `charts` · `generated` | 앱이 지금 쓸 수 있는 차트 판 · 수 · 만든 시각 |
| `repo_mb` · `repo_warn` | 저장소 크기(MB) · 3GB 가 넘으면 경고 글 |

## 안전장치
- **차트**: 비행장 절반 미만 · 차트 40개 미만 · 실패 1/5 이상이면 올리지 않습니다.
  앞 판보다 30% 넘게 줄거나 한 비행장 차트가 모두 사라져도 올리지 않습니다(사이트 구조 변화 의심 — `reason`).
  정말 빠진 것이면 Actions → 차트 수집 → Run workflow 에서 '차트가 크게 줄어도 올리기'를 켜고 돌립니다.
- **NOTAM**: 0건이거나 목록을 못 읽었으면 올리지 않습니다.
- 자료 가지는 늘 커밋 하나입니다(덮어쓰기). 손으로 올리지 않습니다.
