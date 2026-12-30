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

2026-12-30 기준 국외 26곳과 국내 12곳을 [catalog.json](catalog.json)에 기록했습니다. 협력기관 38곳 전체와 INSS 자체를 합쳐 46개 채널을 설정했습니다.

- INSS 6종은 이슈브리프, 전략보고, 국가전략연구, 국가안보와 전략, JOEAA, 정세 포커스입니다. 학술지 목록은 호 단위일 수 있습니다.
- Crossref는 International Affairs, The RUSI Journal, India Quarterly, World Economy and International Relations, China Quarterly of International Strategic Studies, The Korean Journal of Defense Analysis를 ISSN으로 조회합니다. 각 기관과 학술지를 연결한 근거는 채널의 `evidence`에 있습니다. 최신 등록분 10건을 발행일 기준으로 조회하며 서평이나 사설도 포함됩니다. 과거 자료만 등록된 학술지도 있습니다.
- 기존 22개 채널은 RSS와 공개 웹 목록에서 연구, 논평, 소식, 행사를 수집합니다. 사이트가 제공하는 최근 목록 위주이며 과거 전체 자료를 수집하지 않습니다. 제목에 분류나 요약이 섞일 수 있습니다.
- 수집 실패 시 기존 자료를 유지합니다. 중복 기준은 채널 ID와 URL의 조합입니다. 원문 파일을 저장하지 않으며 원문 접근 조건과 저작권은 각 제공처에 따릅니다.

### 추가 연동한 12개 기관

2026-12-30 실시간 수집 검증에서 아래 12개 채널은 총 155건을 반환했습니다. 건수와 최신 발행일은 제공처의 색인 범위와 갱신 주기에 따라 달라집니다.

| ID | 기관 | 수집 경로 | 검증 건수 |
|---|---|---|---:|
| ssipu | 숭실평화통일연구원 | [KCI 평화통일논총](https://www.kci.go.kr/kciportal/landing/journalHome.kci?sere_id=SER000006214) 최신 호 논문 | 7 |
| ieas | 태국 탐마삿대 동아시아연구원 | [ThaiJO 학술지](https://so02.tci-thaijo.org/index.php/easttu/issue/current) 최신 호 논문 | 8 |
| knda | 국립외교원 | [외교안보연구소 발간자료](https://www.ifans.go.kr/knda/ifans/kor/pblct/PblctList.do?menuCl=P07) | 10 |
| nanet | 국회도서관 | [발간자료](https://www.nanet.go.kr/libintroduce/etc/selectDataPubList.do) 중 개별 뷰어 링크 | 9 |
| kdia | 한국방위산업진흥회 | [국방과 기술](https://kdia.or.kr/kdia/contents/magazine31.do) 호별 표지·목차 | 12 |
| kai | 한국항공우주산업 | [지속가능경영보고서](https://www.koreaaero.com/KO/Sustainability/ESGReportDownload.aspx) | 4 |
| frs | 프랑스 전략연구재단 | [OpenAlex 소속 ID](https://openalex.org/I2799419631) | 20 |
| ict | 이스라엘 대테러연구소 | [OpenAlex 소속 ID](https://openalex.org/I4405271597) | 20 |
| cicir | 중국 현대국제관계연구원 | [OpenAlex 소속 ID](https://openalex.org/I928283767) | 20 |
| nsr | 국가보안기술연구소 | [OpenAlex 소속 ID](https://openalex.org/I4387156240) | 20 |
| gs | 강남세브란스병원 | [OpenAlex 소속 ID](https://openalex.org/I4210144108) | 20 |
| inpr | 대만 국책연구원 | OpenAlex 영문 소속 문자열 일치 | 5 |

OpenAlex 채널은 저자 소속을 기준으로 수집합니다. 기관의 공식 발간 또는 입장 표명을 의미하지 않습니다. 저자 중 한 명 이상에게 해당 ID가 있는지 다시 확인하고 철회 표시 자료와 미래 발행일을 제외합니다. INPR은 같은 소속 표기에 `Institute for National Policy Research`와 `Taiwan`이 함께 있는 후보만 수집합니다. 동명 기관 오인과 누락 가능성이 있습니다. 이번 검증에서 INPR은 2011년, CICIR은 2024년 자료가 가장 최근이었습니다. 최신 소식은 [INPR 공식 출판 목록](https://www.inpr.org.tw/books?lang=zh-tw) 등 원 출처도 확인하세요.

기존 사용자는 `git pull --ff-only` 후 `python watch.py sync`를 실행합니다. 서버가 실행 중이면 다시 시작합니다. 개별 기관은 `python watch.py sync --source ssipu`로 갱신하고 `python watch.py list --source ssipu`로 조회합니다. JSON의 `channel`과 CLI·RSS의 소속 표기로 수집 경로를 확인할 수 있습니다.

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
