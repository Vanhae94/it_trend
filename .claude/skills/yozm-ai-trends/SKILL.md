---
name: yozm-ai-trends
description: >-
  요즘IT 매거진 인기 글 상위 4~5개를 매주 수집·분석·요약하고,
  누적 데이터로 최근 IT 트렌드 인사이트를 도출해 예쁜 한국어 HTML 리포트로 정리한다.
  전반 IT 소식을 다루되 인기글 중 AI 비중은 부가 지표로 관측.
  "이번 주 요즘IT 위클리", "요즘IT 주간 정리", "주간 IT 트렌드", "월간 종합 트렌드", "연간 종합" 요청에 사용. 개인 학습용.
---

# 요즘IT 위클리 — 주간 IT 트렌드 (yozm-ai-trends)

매주 요즘IT 인기 글 상위 4~5개를 수집→분석→요약하고 누적 트렌드를 HTML 리포트로 만든다.
**결정론적 작업은 스크립트, 판단·서술은 너(Claude)** 가 맡는다.

## 핵심 경로
- ROOT 기본값: `C:\Users\juse9\OneDrive\Desktop\지성\요즘IT`
- 스크립트: `<ROOT>\.claude\skills\yozm-ai-trends\scripts\` (fetch_trends/candidates/prep/merge_analysis/rollup/render, 연간·월간 종합용 fetch_year)
- 데이터: `<ROOT>\_data\` (weeks/ analysis/ months/ taxonomy.json index.json)
- 산출물: `<ROOT>\<YYYY.MM>\<week>_주간리포트.html`, 각 월 index.html, 루트 index.html
- 명세: 같은 폴더 schema.json, `<ROOT>\_data\taxonomy.json`

> Windows/PowerShell. 경로에 한글·공백 → 항상 따옴표 + 절대경로. Python은 `py`.

## 주간 워크플로우

### ① 수집 (스크립트)
```
py "<ROOT>\.claude\skills\yozm-ai-trends\scripts\fetch_trends.py" --root "<ROOT>" --week auto
```
- stdout 요약(순위·제목·👁조회수·카테고리·키워드)만 읽는다. 거대 JSON 통독 금지.
- `STATUS=exists`면 이미 수집됨 → 재수집 필요 시 `--force`.
- `FETCH_ERROR`면 네트워크 문제 → 사용자에게 알리고 잠시 후 재시도. **부분 산출물 금지.**
- 인기 목록과 함께 **보충 후보**(`fill_articles`)도 받는다: 최근 28일 게재분 중 인기 표시가 없고, 이번 주 풀에도 없고, 분석한 적도 없는 글을
  조회수 순으로 8건. 인기 풀 통계(AI 비중·연속 등장·순위)와 섞이지 않게 `articles`와 따로 담는다.
  이미 수집한 주에 보충 후보만 받으려면 `--week <week> --fill-only`(인기 풀은 건드리지 않는다).

### ①-2 후보 정리 (스크립트)
```
py "<ROOT>\.claude\skills\yozm-ai-trends\scripts\candidates.py" --root "<ROOT>" --week <week>
```
- 인기 목록은 순위표가 아니라 **'인기' 표시가 붙은 글 가운데 최신 20건**이다(수집기가 `ordering=new`로 요청한다). 리포트의 순위는 그 20건을
  조회수로 다시 줄 세운 값이고, 글은 게재 순서대로 빠진다. 표시는 주 3건꼴로 붙으므로 풀을 30~40건으로 넓혀도 새 글은 나오지 않는다.
- 후보를 **신규/재조명/보충**으로 갈라 보여준다. 본문에 '브랜디드'가 있으면 `⚠브랜디드(제외)`, 필자 이름이 요즘IT·요즘 세미나·위시켓으로 시작하면 `⚠운영사 필자`를 붙인다
  (이름으로만 거르므로 운영사 직원의 개인 필명은 직접 확인한다).
- `⚠본문없음`이 뜨면 `fetch_trends.py --pool 20 --force`로 재수집(집계 기준 `--pages 2`는 유지 — AI 비중 시계열 보존).
- **관측을 건너뛴 주가 있으면**(예: W37·W39 미실행) 지난 주차는 **소급 수집하지 않는다** — 인기 목록은 실시간이라 과거 상태를 되살릴 수 없다.
  `candidates.py`가 직전 관측 주차와의 간격을 표시하고, 주간 증가분(Δ)은 누적치를 **주당 값으로 나눠** '식음' 판정·재조명 정렬에 쓴다.
  경과 주차는 빈 주도 센 실제 ISO 주 수다. 연속 인기(🔁)는 실제로 이어진 주차만 세므로 빈 주 직후에는 모두 끊긴다.
  요약 `caveats_ko`에 빈 주와 그 영향(조회수 시계열 간격, 연속 등장 소멸, Δ가 누적치라는 점)을 밝힌다.

### ② 선별 + 1차 분석 (너 — 본문 기반)
`<ROOT>\_data\weeks\<week>.json`의 `articles[]`(view_count 상위 인기 후보 pool)를 읽는다.
각 기사의 `raw.summary`+`raw.body`(raw_content 평문)+`raw.keywords`로 판단한다.

1. **선별 — 신규 4 + 재조명 1로 5건, 4장이 안 되면 보충**에 `selected: true` (단순 광고성·홍보성 제외):
   - **신규 4건**: 한 번도 분석하지 않은 글 중 인기 상위부터.
   - **재조명 1건**: 이미 분석했으나 인기 풀에 계속 살아남은 글.
     기본값은 W42부터 1건이다(W34~W41은 2건). 소진 판정을 시작한 W40부터 재조명한 다섯 건이 모두 두 번째 분석에서
     새 재료가 소진됐고(`_data/revisit_exhausted.json`), 후보 대부분이 1~2주 전에 막 분석한 글이었다.
     우선순위는 **조회수 × 마지막 분석 이후 경과 주차**로 잡는다(연속 등장 길이만 보지 말 것).
     `candidates.py` 출력의 '분석 Wnn' 이력과 조회수를 함께 보고, **주간 조회 증가분이 사실상 0인 글**은
     이미 식은 글이므로 우선순위를 낮춘다(직전 주차 weeks JSON과 view_count를 비교하면 나온다).
     재조명은 **반드시 새 각도**여야 한다 — 직전 분석의 `one_liner`/`key_points`/`key_terms`를
     `_data/analysis/<이전주차>.patch.json`에서 확인하고 겹치면 다른 관점(누적 관점, 후속 사건,
     반대 사례, 실무 적용 각도)으로 다시 쓴다. `why_now`에 **몇 번째 재조명인지와 이전 주차**를 밝힌다.
     이번 회차로 본문의 새 재료를 다 썼다고 판단하면 `_data/revisit_exhausted.json`에
     `"<id>": {"week": "<week>", "reason": "…"}`를 추가한다 — 다음 주부터 `candidates.py`가 그 글을 ⛔소진으로 맨 뒤에 둔다.
     재조명하지 않았더라도 1회차 카드가 본문 절을 모두 소화해 다시 쓸 재료가 없다고 판단되면 같은 방식으로 등록하고,
     reason에 '재조명 없이 판정'과 근거를 적는다(W43 3951 — 다음 주 경과 3주가 돼 정렬 1위로 올라오기 전에 막은 사례).
   - 세 트랙 합쳐 `primary_category`가 **서로 겹치지 않게** 조합한다.
   - 신규가 4건에 못 미치면 재조명을 늘린다. 반대로 쓸 만한 재조명 후보가 없으면(전부 소진·식음이거나
     직전 1~2주에 막 분석한 글) 신규 5건으로 간다. 어느 쪽이든 그 사실을 `week_summary`에 적는다.
   - **보충 (W53부터, 사용자 결정 2026-12-28)**: 신규와 쓸 만한 재조명을 합쳐도 **4장이 안 될 때만**, 모자란 만큼 `fill_articles`에서 조회수 순으로 채워 **4장까지** 맞춘다.
     4장이 되면 더 넣지 않는다. 건너뛰는 경우는 넷뿐이다 — 브랜디드·협찬, 운영사 필자(인기 표시라는 바깥 신호가 없는 자리를 운영사 글로 채우면
     운영사가 미는 주제가 카드로 올라온다), 대표 카테고리가 이미 고른 글과 겹치는 글, 본문이 짧아 카드가 서지 않는 글. 건너뛴 글과 이유를 `week_summary`에 적는다.
     인기 표시가 이미 붙었는데 목록에 아직 없는 글은 다음 주 신규로 들어오므로 스크립트가 후보에서 뺀다.
     보충 글을 '인기 글'·'인기 N위'라고 쓰지 않는다. `why_now` 첫 문장에서 인기 목록 밖에서 고른 글임을 밝힌다. 카드에는 "➕ 인기 목록 밖" 배지가 자동으로 붙는다.
     나중에 인기 표시가 붙어 풀에 들어오면 이미 분석한 글이므로 재조명 후보로 다룬다.
   - 선정 근거는 사실대로 쓴다. "미분석 글만 골랐다"처럼 **후보 수를 감추는 표현 금지**
     (예: "미분석 9건 중 주제가 겹치지 않도록 4건" + "재조명 1건").
   - **준비 파일 (스크립트)** — 분석할 기사와 검토할 재조명 후보가 정해지면:
     ```
     py "<ROOT>\.claude\skills\yozm-ai-trends\scripts\prep.py" --root "<ROOT>" --week <week> --out "<작업 폴더>" --sel <id,...> --related "<id>=<관련id,...>;<id>=..." [--pick <최종 선정 id,...>] [--coverage <재조명 후보 id,...>]
     ```
     `--out`은 스크래치패드 같은 작업 폴더다(리포에 넣지 않는다). 기사 본문 `w<주>_<id>.txt`, 관련 과거 카드 `w<주>_related_<id>.txt`
     (같은 시리즈·같은 필자·같은 주제, 재조명이면 자기 id도 넣는다), 과거 용어 `w<주>_past_terms.txt`를 만들어 분석 단계에 이 경로를 넘긴다.
     과거 카드는 대상 주차보다 앞선 패치에서만 모으므로 이번 주 패치를 쓴 뒤 다시 돌려도 결과가 같다.
     `--sel`에 검토만 할 후보를 넣었다면 최종 선정을 `--pick`으로 준다(생략하면 `--sel` 전체를 선정 합으로 센다).
     보충 글 id도 `--sel`·`--pick`에 그대로 넣는다.
     stdout에는 상위 5건 합, 미분석 후보 합, 선정 합(신규·재조명·보충 구분), 직전 관측 주차 대비 증가(빈 주가 있으면 주당 값도), 풀 이탈·첫 등장, 해시태그→기존 키가 나온다.
     `--coverage`는 재조명 후보의 본문 문장을 직전 카드와 대조한 어림 지표다 — 소진 판정의 출발점일 뿐이고, 판정은 절 단위로 본문과 카드를 직접 대조해서 한다.
2. 선별한 각 기사에 schema.json 형식대로 채운다:
   - `classify`: taxonomy.json의 **폐쇄형 10 카테고리**에서 `primary_category` 1개 + `categories` ≤2개.
     `topic_tags`는 `raw.keywords`(hash_tags)를 `keyword_aliases`로 정규화. `article_type`, `confidence`.
   - `analysis`: `one_liner`(40~70자), `summary_ko`(2~3문장), `key_points`(3~5), `why_now`(트렌드 관점),
     `so_what`(실무 시사점), `reader`, `field_tags`(3~5 한국어).
   - `learning`: `apply_points`(실무 적용 2~3), `key_terms`(용어 3개+뜻), `recall_quiz`(Q/A 1개), `spaced_review`.
3. **패치 JSON** 작성 → `<ROOT>\_data\analysis\<week>.patch.json`
   (형식: `{week_id, articles:{<id>:{selected,classify,analysis,learning}}, week_summary}`). 그다음:
```
py "<ROOT>\.claude\skills\yozm-ai-trends\scripts\merge_analysis.py" --root "<ROOT>" --patch "<ROOT>\_data\analysis\<week>.patch.json"
```

### ③ 트렌드 인사이트 (너 + 누적 데이터)
```
py "<ROOT>\.claude\skills\yozm-ai-trends\scripts\rollup.py" --root "<ROOT>"
```
- rollup stdout(누적 상위 키워드)과 `index.json`의 `category_timeseries`/`keyword_freq`/`ai_share_timeseries`/`totals.weeks`를
  근거로 `week_summary` 작성(패치에 포함해 재머지).
- `headline_ko`, `clusters`(primary_category로 묶어 ≥2건이면 클러스터), `narrative_ko`(3~5문장, **정량 근거 인용**),
  `recent_trend_ko`, `ai_share_note`("인기 N개 중 AI M개(P%)"), `caveats_ko`.
- **콜드스타트 분기**(`totals.weeks`): 1주=기준선 수립 중 / 2주=단순 등장·소멸 / 3주+=지속·부상·식어감.
- **부상 판정 기준**: 서로 다른 **2주 이상**, 서로 다른 기사로 등장한 키만 "부상". 단 두 등장이 **최근 6개 관측 주 안**에 있어야 하며,
  그보다 간격이 벌어진 키는 "재등장"으로 적는다(W42 gemini·autonomous-agent처럼 9~10주 만에 다시 나온 경우). 1주만 나온 키는 판정을 다음 주로 미루고
  그 사실을 `recent_trend_ko`에 남긴다(다음 주에 실제로 재등장했는지 확인해 결론낸다).
- **선별이 만든 착시를 반드시 분리**: 조회수 합·키워드 결번/복귀는 트렌드가 아니라 **선별 결과**일 때가 많다.
  재조명 트랙은 같은 기사의 태그를 다시 집계하므로 누적 카운트를 부풀린다. 신규 트랙만 고르면 조회수 합이 내려간다.
  이런 변화는 `caveats_ko`에 "관심도 변화가 아니라 선별 방식의 결과"라고 명시한다.
- **보충 글도 선별이 만든 신호다**: 보충 글은 카드·키워드·조회수 합에는 들어가지만 인기 풀에는 없다. 보충 글 때문에 이어지거나 새로 나온 키는
  "보충 글로 이어졌다"고 밝히고, 주간 조회수 합은 보충분을 나눠 적는다. 보충 글의 태그만으로 "부상"을 선언하지 않는다(두 등장 중 하나는 인기 목록에서 고른 글이어야 한다).
- **해가 바뀌어도 흐름은 잇는다**: 연도 탭은 보기만 나눈다. 연속 등장·부상(최근 6개 관측 주)·경과 주차·누적 카운트는 해를 넘어 그대로 센다.
- **재조명이 새 태그를 만들면 first_seen이 어긋난다**: 재조명 회차에서 처음 붙인 키는 `first_seen`이
  그 주차로 기록되지만 기사는 이미 여러 주 전부터 풀에 있었다. 재조명에서는 되도록 **기존 키를 쓰고**,
  새 키를 만들었다면 요약에 "이 키는 재조명 회차에서 처음 붙였다"고 밝힌다.
  또 재조명이 원래 없던 키를 붙이면 `unique_articles`(고유 기사 수)까지 늘어나므로, 그 키는 증가분의 출처를 함께 적는다.
- **누적 카운트는 연인원이다**: `keyword_freq`의 `count`는 재조명 재집계를 포함한 연인원이고,
  `unique_articles`가 실제 고유 기사 수다. 둘이 다른 키를 인용할 때는 **반드시 함께 적는다**
  (예: "ai-regulation 3회(고유 기사 1건) — 같은 글을 세 번 읽은 결과").
- **조회수 합은 분모와 함께**: 선정 5건 합만 쓰지 말고 그 주 인기 상위 5건 합(이론적 상한) 대비 비율을 함께 계산해
  "회복/하락"을 판단한다. 1위 글 하나가 합의 큰 부분을 차지하면 그 사실도 밝힌다.
- **카드 간 사실 충돌 점검**: 같은 주 다른 카드가 전한 후속 사건이 어떤 카드의 전제를 뒤집지 않는지 확인하고,
  뒤집는다면 그 카드에 한 줄로 연결한다(예: 미결 사안이 다른 카드에서 해결된 경우).
- **태그 키는 기존 사전 우선**: 새 키를 만들기 전에 `index.json`의 `keyword_freq`와 taxonomy `keyword_aliases`를
  먼저 확인한다(예: `팀AX`→기존 `ax`, `AI거버넌스`→기존 `ai-regulation`). 동의어가 갈리면 시계열이 쪼개진다.
  단 **hash_tags에 근거 없는 태그는 지표를 위해서라도 붙이지 않는다.**
- **과적합 방지**: 정성 문장은 index.json 숫자 근거. view_count는 "관심도"(중요도 아님). 표본 4~5개 caveat 상시.

### ④ HTML 렌더 (스크립트)
```
py "<ROOT>\.claude\skills\yozm-ai-trends\scripts\render.py" --root "<ROOT>" --week <week>
```
- 주간 리포트 + 월간 index + 연간 종합(`_data/years/<연도>.json`이 있을 때) + 마스터 index 멱등 재생성.
  마스터 index는 연도 탭으로 나뉜다(연도는 그 주 월요일 = 월 폴더 기준, 새해가 일주일 안이면 빈 탭이 미리 생긴다). 연속 등장 글은 "🔁 N주 연속 인기",
  재조명 트랙은 "🔎 재조명 N회차" 배지가 `index.json`의 `analyzed_weeks` 기준으로 자동 표시된다.
- 끝나면 산출물 경로와 기사 원문 링크를 대화에 남긴다.

## 월간 종합 (월말 또는 요청 시)
`index.json`의 `per_week`에서 해당 월 주차를 모아 3~4개 흐름 도출 → `<ROOT>\_data\months\<YYYY.MM>.json`
(`{month, headline_ko, synthesis:[{title, tag:persist|emerging|cooling, body}]}`) 작성 → render 재실행.
- 인기 풀만 보면 '덜 게재된 것'과 '덜 읽힌 것'을 가를 수 없다. `fetch_year.py`로 그해 전체 게재 목록을 새로 받아 **게재 건수와 인기 표시 비율을 나눠** 본다.
- 주제는 `taxonomy.json` 별칭이 아니라 중립 정규식으로 정의하고 모든 달에 똑같이 적용한다. 중심 주장에는 반박을 맡긴 에이전트를 붙이고, 끝으로 처음 읽는 사람 눈으로 한 번 더 읽힌다.

## 연간 종합 (해가 바뀔 때 또는 요청 시)
```
py "<ROOT>\.claude\skills\yozm-ai-trends\scripts\fetch_year.py" --root "<ROOT>" --year <YYYY>
```
- 그해 게재 글 전부(제목·날짜·조회수·인기 표시·분류·해시태그)를 `_data\years\<YYYY>.articles.json`에 저장한다. 글 하나에 약 0.3초, 500건대면 3~5분.
- 서술은 `_data\years\<YYYY>.json`에 쓴다: `{year, title_ko, headline_ko, synthesis:[{title, tag?, body}], takeaways:[…], themes:[{label, pattern}], timeline:[{when, text}], questions:[…], reads_notes?:{<id>: 덧붙임}, guide_ko, caveats_ko, evidence}`.
  `takeaways`는 실무에 가져갈 것 3~5개이고, `evidence`는 본문까지 받아 센 수치의 정규식과 월별 건수를 다음 해에 똑같이 세려고 남기는 칸이다(화면에는 나오지 않는다).
  본문에서 글을 가리킬 때는 `[링크를 걸 말|3613]`으로 쓴다(글 번호를 주어로 쓰면 처음 읽는 사람이 알 수 없다). 연표처럼 끝에 붙일 때는 `[3613]`만 쓰면 '원문' 링크가 된다.
  `guide_ko`는 '인기 표시'·'잠정' 같은 말의 뜻을 맨 앞에서 풀어 주는 안내이고, `reads_notes`는 달별 1위 글에 붙이는 말이다(브랜디드 콘텐츠면 반드시 밝힌다). `body`의 줄바꿈은 문단이 된다. 월별 막대·주제표·달별 1위는 render가 articles.json에서 직접 세므로 숫자를 손으로 옮기지 않는다.
- 조회수는 누적이라 달을 가로질러 견주지 않는다. 같은 달 안의 순위나 인기 표시 비율로 견준다. 해시태그는 API가 100자쯤에서 잘라 뒤쪽이 빠지므로 제목 기준 건수로도 확인한다.

## 견고성 체크리스트
- fetch 실패 시 중단(부분 산출물 금지), 재시도 안내.
- 같은 주 재실행 안전(merge/rollup/render 멱등). 분석 수정은 패치만 고쳐 재머지·재렌더.
- 분류 애매하면 `confidence:"low"`.
