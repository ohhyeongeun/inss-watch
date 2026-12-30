# INSS Watch

[INSS 글로벌 네트워크](https://www.inss.re.kr/introduction/PageContent/20200922175242994.do)에 실린 기관의 공개 발간물과 소식을 한곳에서 검색하고 RSS로 구독하는 비공식 Python 도구입니다. INSS와 독립적으로 운영합니다. API 키가 필요 없고 자료는 로컬 SQLite에 저장합니다.

## 시작하기

Python 3.11 이상을 권장합니다. Windows PowerShell에서는 아래처럼 실행합니다.

```powershell
git clone https://github.com/ohhyeongeun/inss-watch.git
cd inss-watch
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe watch.py sync
.\.venv\Scripts\python.exe watch.py list -q 북한 --limit 10
.\.venv\Scripts\python.exe watch.py serve --refresh-minutes 120
```

macOS와 Linux에서는 가상환경을 만든 다음 `source .venv/bin/activate`를 실행하고 위의 실행 파일 경로를 `python`으로 바꿉니다. 아래 예제는 가상환경을 활성화한 상태를 가정합니다.

```sh
python watch.py sources
python watch.py sources --json
python watch.py sync --source inss
python watch.py list --source inss-joeaa
python watch.py list --source rusi-journal --json
python watch.py list --sort seen -q China
python watch.py status
python -m unittest
```

`sync`는 한 번 수집합니다. 일부 채널만 성공해도 종료 코드는 0입니다. 실패 내역은 `status`에서 확인합니다. `serve`만 실행하면 저장한 자료를 제공합니다. `--refresh-minutes 120`을 붙이면 시작할 때 수집한 뒤 완료 시점부터 2시간마다 다시 수집합니다. 종료는 Ctrl+C입니다. 다른 저장 경로는 `python watch.py --db my.sqlite3 sync`처럼 명령 앞에 지정합니다.

## 로컬 API와 RSS

| GET 경로 | 기능 |
|---|---|
| [분류 및 근거](http://127.0.0.1:8787/sources) | 기관, 국가, 협약일, 수집 채널, 근거 URL |
| [검색](http://127.0.0.1:8787/articles?source=inss&q=AI) | 제목·저자 부분 일치 검색 |
| [통합 RSS](http://127.0.0.1:8787/feed.xml?limit=500) | 같은 컴퓨터의 RSS 리더에서 구독 |
| [학술지 RSS](http://127.0.0.1:8787/feed.xml?source=icwa-journal) | India Quarterly 구독 |
| [수집 상태](http://127.0.0.1:8787/status) | 마지막 시도 시각, 수집 건수, 오류 |

`/articles`와 `/feed.xml`은 `source`, `q`, `limit`(기본 30, 최대 500), `offset`, `sort`를 받습니다. 기관 ID는 해당 기관의 모든 채널을 포함합니다. 예를 들어 `rusi`는 기관과 학술지를 함께 조회하고 `rusi-journal`은 학술지만 조회합니다. 기본 정렬은 JSON에서 발행일순(`published`), RSS에서 최초 수집순(`seen`)입니다. HTML 목록은 발행일 미상으로 처리합니다. JSON의 `first_seen`은 UTC 기준입니다. RSS는 일자까지 알려진 경우에만 pubDate를 제공합니다.

서버는 127.0.0.1에만 바인딩합니다. 외부 공개용 호스팅이나 인증은 포함하지 않습니다.

## 수집 범위와 한계

2026-12-30 기준 국외 26곳과 국내 12곳을 [catalog.json](catalog.json)에 기록했습니다. 이 중 협력기관 26곳과 INSS 자체를 합쳐 34개 채널을 설정했습니다.

- INSS 6종은 이슈브리프, 전략보고, 국가전략연구, 국가안보와 전략, JOEAA, 정세 포커스입니다. 학술지 목록은 호 단위일 수 있습니다.
- Crossref는 International Affairs, The RUSI Journal, India Quarterly, World Economy and International Relations, China Quarterly of International Strategic Studies, The Korean Journal of Defense Analysis를 ISSN으로 조회합니다. 각 기관과 학술지를 연결한 근거는 채널의 `evidence`에 있습니다. 최신 등록분 10건을 발행일 기준으로 조회하며 서평이나 사설도 포함됩니다. 과거 자료만 등록된 학술지도 있습니다.
- 나머지 22개 채널은 RSS와 공개 웹 목록에서 연구, 논평, 소식, 행사를 수집합니다. 사이트가 제공하는 최근 목록 위주이며 과거 전체 자료를 수집하지 않습니다. 제목에 분류나 요약이 섞일 수 있습니다.
- 미연결 기관은 INPR, IEAS, FRS, ICT, CICIR, 한국방위산업진흥회, 한국항공우주산업, 국회도서관, 강남세브란스병원, 국가보안기술연구소, 숭실평화통일연구원, 국립외교원입니다. 링크 불일치, 접근 제한, 적합한 목록 미확인 등이 원인입니다.
- 수집 실패 시 기존 자료를 유지합니다. 중복 기준은 채널 ID와 URL의 조합입니다. 원문 파일을 저장하지 않으며 원문 접근 조건과 저작권은 각 제공처에 따릅니다.

## 관계 해석

협약 체결만으로 정보기관 소속이나 편집 관여를 추정할 수 없습니다. 기관별 `intelligence` 필드는 다음 기준을 사용합니다.

| 값 | 의미 |
|---|---|
| historical | [국립국어원 자료](https://kli.korean.go.kr/term/trgtWord/indexTrgtWord.do?trgtWordNo=2060612)에 기재된 INSS 전신의 설립 배경 |
| external_assessment | [미국 USCC 2023년 보고서](https://www.uscc.gov/sites/default/files/2023-11/2023_Annual_Report_to_Congress.pdf#page=543)가 평가한 CICIR과 중국 국가안전부의 관계 |
| unassessed | 판단 보류. 관계 유무를 확정하지 않음 |

기관에 관한 평가를 개별 논문, 저자, 학술지에 적용하지 않습니다. 새 채널은 공식 근거를 확인하고 카탈로그의 sources 및 해당 기관의 sources 배열에 함께 추가하세요. 테스트는 외부 통신 없이 실행됩니다.

## 라이선스

코드는 [MIT](LICENSE)로 배포합니다. 제3자 발간물의 권리는 각 권리자에게 있습니다.
