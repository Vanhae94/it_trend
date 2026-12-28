#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
render.py — 분석 JSON → 예쁜 HTML 리포트 (템플릿 주입)

주차별 weeks/*.json(Claude가 분석 채움) + index.json(정량 롤업)을 읽어
report.html / monthly.html / yearly.html / master_index.html / article_card.html 템플릿에 주입한다.
마스터 인덱스는 연도 탭으로 나뉘고, _data/years/<연도>.json 이 있으면 <연도>/index.html(연간 종합)도 만든다.
조건부 렌더(빈 링크·미분석 생략), 순수 CSS/SVG 시각화, 인덱스 멱등 재생성.

사용:
  py render.py --root "C:\\...\\요즘IT" --week 2026-W27   # 주간 렌더 + 인덱스 재생성
  py render.py --root "C:\\...\\요즘IT"                    # 인덱스만 재생성
"""
import argparse
import datetime
import glob
import html
import json
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPL_DIR = os.path.join(SKILL_DIR, "templates")
LEFTOVER = re.compile(r"\{\{[A-Z_]+\}\}")


# ----------------------------- 유틸 -----------------------------
def esc(s):
    return html.escape(str(s if s is not None else ""))


def short(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "0"
    if n >= 1000:
        return f"{n/1000:.1f}k".replace(".0k", "k")
    return str(n)


def load_tpl(name):
    with open(os.path.join(TPL_DIR, name), encoding="utf-8") as f:
        return f.read()


def fill(tpl, mapping):
    for k, v in mapping.items():
        tpl = tpl.replace("{{" + k + "}}", v if v is not None else "")
    return LEFTOVER.sub("", tpl)  # 미사용 토큰 제거


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_all_weeks(root):
    weeks = []
    for p in sorted(glob.glob(os.path.join(root, "_data", "weeks", "*.json"))):
        if p.endswith(".raw.json"):
            continue
        weeks.append(load_json(p))
    weeks.sort(key=lambda w: w.get("week_id", ""))
    return weeks


def cat_label_map(taxonomy):
    m = {}
    for c in (taxonomy.get("primary_categories") or []):
        m[c["key"]] = c.get("label_ko", c["key"])
    return m


def now_str():
    return datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")


def previous_week_id(week_id):
    try:
        year, week = (int(part) for part in week_id.split("-W"))
        monday = datetime.date.fromisocalendar(year, week, 1)
    except (AttributeError, TypeError, ValueError):
        return ""
    previous = monday - datetime.timedelta(weeks=1)
    y, w, _ = previous.isocalendar()
    return f"{y}-W{w:02d}"


def first_sentence(text):
    t = (text or "").replace("\n", " ").strip()
    if not t:
        return ""
    for sep in ["다. ", ". ", "다.", "."]:
        idx = t.find(sep)
        if 0 < idx < 160:
            return t[:idx + (1 if sep.strip() == "." else 2)].strip()
    return t[:140].strip()


def selected_articles(week):
    """이번 주 카드로 고른 글: 인기 풀에서 고른 글 다음에 보충 글(인기 목록 밖)."""
    return [a for a in (week.get("articles") or []) + (week.get("fill_articles") or []) if a.get("selected")]


def is_fill(article):
    return article.get("track") == "fill"


def year_of(week):
    """연도 탭·연간 종합의 연도 — 월 폴더(그 주 월요일)의 연도를 따른다."""
    return (week.get("month_folder") or week.get("week_id") or "")[:4]


def paper_tags(paper):
    cls = paper.get("classify") or {}
    if cls.get("topic_tags"):
        return cls["topic_tags"]
    return [k.strip().lower().replace(" ", "-") for k in (paper.get("raw", {}).get("keywords") or [])]


# ----------------------------- 카드 -----------------------------
def build_card(article, idx, cat_labels, streak=1, revisit=0, fill_stats=None):
    raw = article.get("raw", {})
    an = article.get("analysis") or {}
    learn = article.get("learning") or {}
    cls = article.get("classify") or {}
    interest = article.get("interest") or {}

    url = next((l["url"] for l in article.get("links", []) if l.get("rank") == 1), article.get("url", ""))

    cat = ""
    if cls.get("primary_category") and cls["primary_category"] != "(미분류)":
        cat = cat_labels.get(cls["primary_category"], cls["primary_category"])
    elif article.get("category"):
        cat = article["category"]

    author = article.get("author") or "요즘IT"
    pub = str(article.get("published_at") or "")[:10]

    # 배지: 재조명 · 조회수 · 읽기시간 · 연속 인기
    badges = [f'<span class="badge badge--up">👁 {short(interest.get("view_count") or raw.get("view_count"))}</span>']
    if raw.get("read_time"):
        badges.append(f'<span class="badge badge--cm">⏱ {raw["read_time"]}분</span>')
    if streak and streak >= 2:
        badges.insert(0, f'<span class="badge badge--streak">🔁 {streak}주 연속 인기</span>')
    if revisit and revisit >= 1:
        # 2트랙 중 '재조명' 트랙: 이전 주차에 이미 분석한 글을 다른 각도로 다시 다룸
        badges.insert(0, f'<span class="badge badge--revisit">🔎 재조명 {revisit + 1}회차</span>')
    if is_fill(article):
        badges.insert(0, '<span class="badge badge--fill">➕ 인기 목록 밖</span>')
    badges_html = "".join(badges)

    chips = paper_tags(article)[:6]
    chips_html = "".join(f'<span class="chip">{esc(c)}</span>' for c in chips)

    one = an.get("one_liner") or first_sentence(raw.get("summary")) or article.get("title")
    oneliner = esc(one)

    # 항상 보이는 요약(gist)
    summary_txt = an.get("summary_ko") or raw.get("summary") or ""
    summary_html = f'<p>{esc(summary_txt)}</p>' if summary_txt else ""

    # 항상 보이는 메타 라인(유형·독자·발행일)
    meta_bits = []
    if cls.get("article_type"):
        meta_bits.append(f'<span class="ac-tag">{esc(cls["article_type"])}</span>')
    if is_fill(article):
        fs = fill_stats or {}
        meta_bits.append(f'<span>최근 {fs.get("days", 28)}일 게재 {fs.get("published", "")}건 중 조회수 {article.get("recent_rank")}위</span>')
    elif interest.get("popular_rank"):
        meta_bits.append(f'<span>최근 인기 글 중 조회수 {interest["popular_rank"]}위</span>')
    if an.get("reader"):
        meta_bits.append(f'<span>{esc(an["reader"])}</span>')
    if pub:
        meta_bits.append(f'<span>📅 {esc(pub)}</span>')
    meta_html = " · ".join(meta_bits)

    # 접이식 상세: 핵심 포인트 · 왜 지금 · 실무 시사점 · 실무 적용 · 핵심 용어 · 복습 퀴즈
    sec = []
    if an.get("key_points"):
        lis = "".join(f"<li>{esc(x)}</li>" for x in an["key_points"])
        sec.append(f'<div class="ac-sec"><h4>핵심 포인트</h4><ul class="ac-list">{lis}</ul></div>')
    if an.get("why_now"):
        sec.append(f'<div class="ac-sec"><h4>왜 지금</h4><p>{esc(an["why_now"])}</p></div>')
    if an.get("so_what"):
        sec.append(f'<div class="ac-sec"><h4>실무 시사점</h4><p>{esc(an["so_what"])}</p></div>')
    if learn.get("apply_points"):
        lis = "".join(f"<li>{esc(x)}</li>" for x in learn["apply_points"])
        sec.append(f'<div class="ac-sec"><h4>실무 적용 포인트</h4><ul class="ac-list">{lis}</ul></div>')
    if learn.get("key_terms"):
        terms = "".join(
            f'<span class="term"><b>{esc(kt.get("term"))}</b> {esc(kt.get("gloss") or "")}</span>'
            for kt in learn["key_terms"]
        )
        sec.append(f'<div class="ac-sec"><h4>핵심 용어</h4><div class="terms">{terms}</div></div>')
    rq = learn.get("recall_quiz") or {}
    if rq.get("question"):
        sec.append(
            '<div class="ac-sec"><div class="quiz">'
            f'<p class="quiz__q"><b>RECALL ↺</b> {esc(rq["question"])}</p>'
            f'<details><summary>정답 보기</summary><p class="quiz__a">{esc(rq.get("answer"))}</p></details>'
            '</div></div>'
        )
    detail_html = ""
    if sec:
        detail_html = (
            '<details class="ac-detail"><summary>'
            '<span class="ac-detail-caret">▸</span>'
            '<span class="ac-detail-label">자세히 보기</span>'
            '<span class="ac-detail-hint">핵심 포인트 · 왜 지금 · 실무 시사점 · 용어 · 복습</span>'
            f'</summary><div class="ac-detail-body">{"".join(sec)}</div></details>'
        )

    btns = [f'<a class="btn btn--primary" href="{esc(l["url"])}" target="_blank" rel="noopener">{esc(l["label"])}</a>'
            for l in sorted(article.get("links", []), key=lambda x: x.get("rank", 99))]
    links_html = "".join(btns)

    return fill(load_tpl("article_card.html"), {
        "STAGGER": str(idx),
        "TAGS": esc(" ".join((an.get("field_tags") or []) + chips)).lower(),
        "RANK": f"{idx:02d}",
        "CAT": esc(cat),
        "URL": esc(url),
        "TITLE": esc(article.get("title")),
        "AUTHORS": esc(author),
        "BADGES": badges_html,
        "CHIPS": chips_html,
        "ONELINER": oneliner,
        "SUMMARY": summary_html,
        "META": meta_html,
        "DETAIL": detail_html,
        "LINKS": links_html,
    })


# ----------------------------- 시각화 -----------------------------
def build_kwbar(tag_counts, title="이번 주 키워드 빈도"):
    if not tag_counts:
        return ""
    rows = sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
    vmax = max(v for _, v in rows) or 1
    out = [f'<h4>{esc(title)}</h4>']
    for i, (t, v) in enumerate(rows):
        pct = round(v / vmax * 100)
        out.append(
            f'<div class="kwbar__row"><span title="{esc(t)}">{esc(t)}</span>'
            f'<div class="kwbar__track"><i style="--v:{pct}%;--d:{0.15+i*0.08:.2f}s"></i></div>'
            f'<b>{v}</b></div>'
        )
    return "".join(out)


def build_sparkline(points, label="주차별 관심도(조회수) 추이"):
    """points: [(wid, value), ...] 오름차순"""
    if len(points) < 2:
        return ('<h4 style="margin-top:1.4rem">' + esc(label) + '</h4>'
                '<p style="font-size:.75rem;color:var(--text-faint);font-family:var(--font-mono)">'
                '데이터 축적 중 — 2주 이상부터 추이가 표시됩니다.</p>')
    W, H, px, py = 300, 90, 14, 14
    vals = [v for _, v in points]
    vmax, vmin = max(vals), min(vals)
    span = (vmax - vmin) or 1
    n = len(points)
    coords = []
    for i, (_, v) in enumerate(points):
        x = px + i * (W - 2 * px) / (n - 1)
        y = (H - py) - (v - vmin) / span * (H - 2 * py)
        coords.append((x, y))
    line_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    area = f'M {coords[0][0]:.1f},{H-py} ' + " ".join(f"L {x:.1f},{y:.1f}" for x, y in coords) + f' L {coords[-1][0]:.1f},{H-py} Z'
    dots = "".join(f'<circle class="dot" cx="{x:.1f}" cy="{y:.1f}" r="2.6"/>' for x, y in coords)
    labels = ""
    for i, (wid, _) in enumerate(points):
        wk = wid.split("-W")[-1] if "-W" in wid else wid
        anchor = "start" if i == 0 else ("end" if i == n - 1 else "middle")
        labels += f'<text x="{coords[i][0]:.1f}" y="{H-2}" text-anchor="{anchor}">W{esc(wk)}</text>'
    return (
        f'<h4 style="margin-top:1.4rem">{esc(label)}</h4>'
        f'<svg class="trend-svg" viewBox="0 0 {W} {H}" role="img" aria-label="{esc(label)}">'
        '<defs>'
        '<linearGradient id="auroraStroke" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#FFB020"/><stop offset="1" stop-color="#FF7A45"/></linearGradient>'
        '<linearGradient id="auroraFill" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#FFB020"/><stop offset="1" stop-color="#FFB020" stop-opacity="0"/></linearGradient>'
        '</defs>'
        f'<path class="area" d="{area}"/><polyline class="line" points="{line_pts}"/>{dots}{labels}'
        '</svg>'
    )


def build_insight(week, index_data):
    ws = week.get("week_summary") or {}
    # 좌: 서술형 인사이트
    notes = []
    if ws.get("narrative_ko"):
        notes.append(f'<div class="insight__note"><h3>📋 이번 주 요약</h3><p>{esc(ws["narrative_ko"])}</p></div>')
    if ws.get("recent_trend_ko"):
        notes.append(f'<div class="insight__note"><h3>🌊 최근 동향</h3><p>{esc(ws["recent_trend_ko"])}</p></div>')
    if ws.get("ai_share_note"):
        notes.append(f'<div class="insight__note"><h3>📊 AI 점유율</h3><p>{esc(ws["ai_share_note"])}</p></div>')
    if ws.get("emerging_keywords"):
        chips = "".join(f'<span class="chip">{esc(k)}</span>' for k in ws["emerging_keywords"])
        notes.append(f'<div class="insight__note"><h3>✨ 새로 부상 <span class="tag tag--emerging">EMERGING</span></h3><div class="chip-row" style="margin-top:.5rem">{chips}</div></div>')
    if not notes:
        notes.append('<div class="insight__note"><p style="color:var(--text-faint)">동향 분석이 아직 작성되지 않았습니다.</p></div>')

    # 우: 이번 주 키워드 빈도 + 조회수 추이
    articles = selected_articles(week)
    tag_counts = {}
    for a in articles:
        for t in set(paper_tags(a)):
            tag_counts[t] = tag_counts.get(t, 0) + 1
    kwbar = build_kwbar(tag_counts)

    spark = ""
    per_week = (index_data or {}).get("per_week") or {}
    if per_week:
        pts = [(w, per_week[w].get("total_views", 0)) for w in sorted(per_week)]
        spark = build_sparkline(pts, label="주차별 관심도(조회수) 추이")

    return (
        '<div class="insight"><div class="insight__grid">'
        f'<div>{"".join(notes)}</div>'
        f'<aside class="kwbar">{kwbar}{spark}</aside>'
        '</div></div>'
    )


def stat_block(num, label):
    return f'<div class="stat"><span class="stat__num">{num}</span><span class="stat__label">{esc(label)}</span></div>'


# ----------------------------- 주간 리포트 -----------------------------
def render_week(root, week_id, taxonomy, index_data):
    week = load_json(os.path.join(root, "_data", "weeks", f"{week_id}.json"))
    if not week:
        print(f"ERROR: {week_id}.json 없음", file=sys.stderr)
        sys.exit(1)
    cat_labels = cat_label_map(taxonomy)
    chosen = selected_articles(week)
    articles = [a for a in chosen if a.get("analysis")] or chosen  # 분석 전이면 미리보기로 폴백
    n_fill = sum(1 for a in articles if is_fill(a))
    ws = week.get("week_summary") or {}

    # 연속 등장(streak): 실제 ISO 주차가 이어지는 경우만 연속으로 센다.
    article_weeks = (index_data or {}).get("article_weeks") or {}

    def streak_for(pid):
        appears = set(article_weeks.get(pid, []))
        appears.add(week_id)  # 이번 주는 당연히 포함
        cursor = week_id
        s = 1
        while previous_week_id(cursor) in appears:
            cursor = previous_week_id(cursor)
            s += 1
        return s

    # 재조명 횟수: 이번 주 이전에 분석(selected)된 주차 수
    analyzed_weeks = (index_data or {}).get("analyzed_weeks") or {}

    def revisit_for(pid):
        return len([w for w in analyzed_weeks.get(pid, []) if w < week_id])

    # 보충 글은 이번 주 인기 풀에 없으므로 연속 인기를 세지 않는다
    parts = []
    for i, a in enumerate(articles):
        if is_fill(a) and (i == 0 or not is_fill(articles[i - 1])):
            parts.append("<p class=\"fill-note\"><b>인기 목록 밖에서 고른 글</b> 이번 주에는 새로 다룰 인기 글이 모자라, "
                         f"최근 {(week.get('fill_stats') or {}).get('days', 28)}일 안에 게재된 글 가운데 "
                         "요즘IT의 '인기' 표시는 없지만 많이 읽힌 글을 더했습니다. 아래 글이 여기에 해당합니다.</p>")
        parts.append(build_card(a, i + 1, cat_labels, 1 if is_fill(a) else streak_for(a.get("id")),
                                revisit_for(a.get("id")), week.get("fill_stats")))
    cards = "\n".join(parts)

    pool = week.get("pool_stats") or {}
    share_pct = round((pool.get("pool_ai_share") or 0) * 100)
    distinct_tags = len({t for a in articles for t in paper_tags(a)})
    stats = (stat_block(len(articles), "선정 글")
             + (stat_block(n_fill, "인기 목록 밖") if n_fill else "")
             + stat_block(f"{share_pct}%", "인기 중 AI")
             + stat_block(distinct_tags, "키워드"))

    headline = ws.get("headline_ko") or "이번 주 요즘IT 인기 소식을 수집·분석했습니다."
    lede = f'이번 주 한 줄 트렌드: <b>{esc(headline)}</b>' if ws.get("headline_ko") else esc(headline)
    caveat = ws.get("caveats_ko") or "요즘IT 인기 목록 상위 글 기준이며, view_count는 누적 조회수(관심도)로 최신·중요도와 다를 수 있습니다."

    out = fill(load_tpl("report.html"), {
        "TITLE": f"{week_id} 요즘IT 위클리 리포트",
        "ASSETS": "../_assets",
        "ROOT": "..",
        "YEAR": esc(year_of(week)),
        "MONTH_LABEL": esc(week.get("month_folder", "")),
        "EYEBROW": esc(f'{week_id} · {week.get("date_range_ko","")}'),
        "HERO_TITLE": (f"이번 주에 골라 읽은 <em>요즘IT 소식 {len(articles)}선</em>" if n_fill
                       else f"이번 주 가장 주목받은 <em>요즘IT 인기 소식 {len(articles)}선</em>"),
        "LEDE": lede,
        "STATS": stats,
        "COUNT": str(len(articles)),
        "CARDS": cards,
        "INSIGHT": build_insight(week, index_data),
        "CAVEAT": esc(caveat),
        "GENERATED": now_str(),
    })

    month_dir = os.path.join(root, week.get("month_folder", "misc"))
    os.makedirs(month_dir, exist_ok=True)
    out_path = os.path.join(month_dir, f"{week_id}_주간리포트.html")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(out)
    print(f"WROTE {out_path}")
    return out_path


# ----------------------------- 주차 카드 -----------------------------
def week_card(week, href):
    articles = selected_articles(week)
    n_fill = sum(1 for a in articles if is_fill(a))
    ws = week.get("week_summary") or {}
    total_views = sum(int(a.get("raw", {}).get("view_count") or 0) for a in articles)
    tag_counts = {}
    for a in articles:
        for t in set(paper_tags(a)):
            tag_counts[t] = tag_counts.get(t, 0) + 1
    top = [t for t, _ in sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]
    chips = "".join(f'<span class="chip">{esc(t)}</span>' for t in top)
    title = ws.get("headline_ko") or "주간 트렌딩 리포트"
    return (
        f'<a class="week-card" href="{esc(href)}" data-tags="{esc(" ".join(top)).lower()}">'
        f'<span class="week-card__wk">{esc(week.get("week_id"))} · {esc(week.get("date_range_ko",""))}</span>'
        f'<div class="week-card__title">{esc(title)}</div>'
        f'<div class="week-card__meta"><span>📄 {len(articles)}건{f" (인기 목록 밖 {n_fill}건)" if n_fill else ""}</span><span>👁 {short(total_views)}</span></div>'
        f'<div class="chip-row">{chips}</div>'
        '</a>'
    )


# ----------------------------- 인덱스 재생성 -----------------------------
def render_indexes(root, taxonomy, index_data, annual=None):
    weeks = load_all_weeks(root)
    by_month = {}
    for w in weeks:
        by_month.setdefault(w.get("month_folder", "misc"), []).append(w)

    # 월간 인덱스
    for month, mweeks in by_month.items():
        mweeks_sorted = sorted(mweeks, key=lambda w: w.get("week_id", ""), reverse=True)
        cards = "\n".join(week_card(w, f'{w.get("week_id")}_주간리포트.html') for w in mweeks_sorted)
        m_articles = sum(len(selected_articles(w)) for w in mweeks)
        m_fill = sum(1 for w in mweeks for a in selected_articles(w) if is_fill(a))
        m_views = sum(int(a.get("raw", {}).get("view_count") or 0) for w in mweeks for a in selected_articles(w))
        stats = stat_block(len(mweeks), "주차") + stat_block(m_articles, "글") + stat_block(short(m_views), "총 조회수")
        y, mm = month.split(".") if "." in month else (month, "")
        synthesis = build_monthly_synthesis(root, month, mweeks, annual or {})
        out = fill(load_tpl("monthly.html"), {
            "TITLE": f"{month} 월간 요즘IT 위클리",
            "ASSETS": "../_assets",
            "ROOT": "..",
            "YEAR": esc(month[:4]),
            "EYEBROW": esc(f"{month} · 월간 관측 일지"),
            "HERO_TITLE": f"{esc(y)}년 {esc(mm)}월 <em>요즘IT {'' if m_fill else '인기 '}소식 흐름</em>",
            "LEDE": (f"이 달 {len(mweeks)}개 주차에 고른 요즘IT 글 {m_articles}건을 정리했습니다. 이 가운데 {m_fill}건은 인기 목록 밖에서 골랐습니다."
                     if m_fill else f"이 달 {len(mweeks)}개 주차, 총 {m_articles}건의 요즘IT 인기 소식을 정리했습니다."),
            "STATS": stats,
            "SYNTHESIS": synthesis,
            "WEEK_CARDS": cards,
            "GENERATED": now_str(),
        })
        mdir = os.path.join(root, month)
        os.makedirs(mdir, exist_ok=True)
        with open(os.path.join(mdir, "index.html"), "w", encoding="utf-8") as f:
            f.write(out)
        print(f"WROTE {os.path.join(mdir, 'index.html')}")

    # 마스터 인덱스 — 연도 탭
    out = fill(load_tpl("master_index.html"), {
        "YEAR_TABS": build_year_tabs(by_month, index_data, annual or {}),
        "GENERATED": now_str(),
    })
    with open(os.path.join(root, "index.html"), "w", encoding="utf-8") as f:
        f.write(out)
    print(f"WROTE {os.path.join(root, 'index.html')}")


def first_monday(year):
    d = datetime.date(int(year), 1, 1)
    return d + datetime.timedelta(days=(7 - d.weekday()) % 7)


def build_year_tabs(by_month, index_data, annual, today=None):
    """연도별 탭과 내용. 리포트가 있는 가장 최근 연도를 먼저 열고, 새해가 일주일 안이면 빈 탭도 미리 둔다."""
    with_data = sorted({m[:4] for m in by_month})
    upcoming = str(((today or datetime.date.today()) + datetime.timedelta(days=7)).year)
    years = sorted(set(with_data) | {upcoming})
    current = with_data[-1] if with_data else upcoming
    yearly = (index_data or {}).get("by_year") or {}
    tabs, panels = [], []
    for y in years:
        on = y == current
        rec = yearly.get(y) or {}
        n_weeks = len(rec.get("weeks") or [])
        off = "" if on else ' tabindex="-1"'
        tabs.append(
            f'<a class="year-tab" id="tab-{y}" role="tab" href="#year-{y}" aria-controls="year-{y}" '
            f'aria-selected="{"true" if on else "false"}"{off}>'
            f'{y}<small>{f"리포트 {n_weeks}편" if n_weeks else "시작 전"}</small></a>')
        body = build_year_panel(y, by_month, rec, annual.get(y)) if y in with_data else build_empty_year(y)
        panels.append(f'<div class="year-panel" id="year-{y}" role="tabpanel" aria-labelledby="tab-{y}"{"" if on else " hidden"}>{body}</div>')
    return ('<noscript><style>.year-panel[hidden]{display:block!important}</style></noscript>'
            f'<div class="year-tabs" role="tablist" aria-label="연도 선택">{"".join(tabs)}</div>{"".join(panels)}')


def build_empty_year(year):
    d = first_monday(year)
    return ('<div class="empty-state" style="margin-top:2rem"><div class="big">' + f'{year}년 리포트는 아직 없습니다</div>'
            f'<p>{year}년의 첫 주는 {d.month}월 {d.day}일(월)에 시작합니다. 그 주 리포트부터 이 탭에 쌓입니다.</p></div>')


GLOSSARY = """<details class="glossary"><summary>주간 카드에 나오는 말</summary><dl>
<div><dt>네 자리 숫자</dt><dd>요즘IT 글 번호</dd></div>
<div><dt>재조명</dt><dd>이미 다룬 글을 새 각도로 다시 다루는 것</dd></div>
<div><dt>소진</dt><dd>더 쓸 내용이 없어 다시 다루지 않기로 한 것</dd></div>
<div><dt>2트랙</dt><dd>새 글과 재조명 글을 함께 고르는 방식</dd></div>
<div><dt>보충</dt><dd>인기 목록의 글로 네 건이 차지 않을 때 목록 밖에서 더 고르는 것</dd></div>
<div><dt>축</dt><dd>기획·개발·AI 같은 글의 대표 분야</dd></div>
<div><dt>부상</dt><dd>최근 여섯 번의 리포트 안에서 서로 다른 글로 두 주 이상 나온 키워드</dd></div>
<div><dt>상한 대비</dt><dd>고른 글의 조회수 합을 그 주 인기 상위 다섯 건의 합으로 나눈 비율</dd></div>
</dl></details>"""


def build_year_panel(year, by_month, rec, annual):
    kf = rec.get("keyword_freq") or {}
    out = ['<div class="hero__stats year-stats">'
           + stat_block(len(rec.get("weeks") or []), "주간 리포트")
           + stat_block(rec.get("selected", 0), "다룬 글(중복 포함)")
           + stat_block(len(kf) or "—", "키워드") + '</div>']
    if annual:
        titles = "".join(f"<li>{esc(b.get('title'))}</li>" for b in (annual.get("synthesis") or []))
        out.append(f'<a class="annual-card" href="{year}/index.html"><span class="annual-card__eyebrow">{year} 연간 종합</span>'
                   f'<b class="annual-card__title">{esc(annual.get("title_ko") or annual.get("headline_ko"))}</b>'
                   f'<p>주간 리포트에서 다룬 글만이 아니라, {year}년 요즘IT에 게재된 글 {annual["n_articles"]}건을 모두 모아 살펴본 결과입니다.</p>'
                   f'<ul>{titles}</ul><span class="annual-card__go">연간 종합 읽기 →</span></a>')
    if kf:
        bar = build_kwbar({t: r["count"] for t, r in kf.items()}, title=f"{year}년 상위 키워드")
        out.append(f'<section class="section"><h2 class="section-title"><span class="ix">★</span> {year}년 누적 트렌드 신호</h2>'
                   f'<div class="insight"><aside class="kwbar">{bar}</aside></div></section>')
    out.append(GLOSSARY)
    for month in sorted((m for m in by_month if m[:4] == year), reverse=True):
        weeks = sorted(by_month[month], key=lambda w: w.get("week_id", ""), reverse=True)
        cards = "\n".join(week_card(w, f'{month}/{w.get("week_id")}_주간리포트.html') for w in weeks)
        out.append(f'<div class="month-band"><h2>{esc(month)}</h2><div class="rule"></div>'
                   f'<a href="{esc(month)}/index.html">월간 상세 →</a></div><div class="card-grid">{cards}</div>')
    return "\n".join(out)


# ----------------------------- 연간 종합 -----------------------------
TAGS = {"persist": ("tag--persist", "지속"), "emerging": ("tag--emerging", "부상"), "cooling": ("tag--cooling", "식어감")}


def tag_badge(tag):
    cls, txt = TAGS.get(tag, ("", ""))
    return f'<span class="tag {cls}">{txt}</span>' if txt else ""


def article_link(aid, by_id, text=None):
    a = by_id.get(str(aid)) or {}
    return (f'<a class="ref" href="https://yozm.wishket.com/magazine/detail/{esc(aid)}" target="_blank" rel="noopener"'
            f' title="{esc(a.get("title"))}">{esc(text or aid)}</a>')


def linkify(text, by_id):
    """본문 속 [링크를 걸 말|3613]과 [3613]을 원문 링크로 바꾼다. 말이 없으면 '원문'으로 적는다."""
    return re.sub(r"\[(?:([^\[\]|]+)\|)?(\d{4})\]",
                  lambda m: article_link(m.group(2), by_id, html.unescape(m.group(1) or "원문")), esc(text))


def theme_rows(themes, articles):
    """주제별 월별 게재 건수. 규칙은 해시태그+제목에 정규식 하나를 모든 달에 똑같이 적용한다."""
    rows = []
    for th in themes:
        rx = re.compile(th["pattern"], re.I)
        hit = [a for a in articles if any(rx.search(t) for t in a["hashtags"] + [a["title"]])]
        months = [sum(1 for a in hit if a["date"][5:7] == f"{m:02d}") for m in range(1, 13)]
        rows.append({"label": th["label"], "months": months, "total": len(hit), "popular": sum(1 for a in hit if a["popular"])})
    return rows


def build_ai_columns(articles):
    """달마다 AI 분류가 붙은 글의 비율 — 막대 하나가 한 달."""
    cols, trs = [], []
    data = []
    for m in range(1, 13):
        month = [a for a in articles if a["date"][5:7] == f"{m:02d}"]
        ai = sum(1 for a in month if "ai" in a["cats"])
        if month:
            data.append((m, len(month), ai, sum(1 for a in month if a["popular"]), round(ai / len(month) * 100)))
    top = max(d[4] for d in data)
    labeled = {data[0][0], next(d[0] for d in data if d[4] == top)}
    for m, n, ai, pop, pct in data:
        tip = f"{m}월 — {pct}% (게재 {n}건 중 AI {ai}건)"
        cols.append(f'<div class="col" tabindex="0" data-tip="{esc(tip)}" aria-label="{esc(tip)}">'
                    f'<span class="col__v">{f"{pct}%" if m in labeled else ""}</span>'
                    f'<i style="--v:{pct / 100}"></i><span class="col__m">{m}</span></div>')
        trs.append(f"<tr><th>{m}월</th><td>{n}</td><td>{ai}</td><td>{pct}%</td><td>{pop}</td></tr>")
    return ('<figure class="fig"><figcaption>달마다 AI로 분류된 글의 비율<small>가로축은 게재 월, 세로축은 0~100%</small></figcaption>'
            f'<div class="cols">{"".join(cols)}</div>'
            '<details class="fig__table"><summary>표로 보기</summary><table><thead><tr><th>월</th><th>게재</th><th>AI</th><th>비율</th><th>인기 표시</th></tr></thead>'
            f'<tbody>{"".join(trs)}</tbody></table></details></figure>')


def build_theme_table(rows):
    vmax = max(max(r["months"]) for r in rows) or 1
    head = "".join(f"<th>{m}</th>" for m in range(1, 13))
    body = "".join(
        f'<tr><th scope="row">{esc(r["label"])}</th>'
        + "".join(f'<td style="--v:{round(v / vmax * 42)}%">{v or "·"}</td>' for v in r["months"])
        + f'<td class="heat__sum">{r["total"]}</td><td class="heat__sum">{r["popular"]}</td></tr>'
        for r in rows)
    return ('<figure class="fig"><figcaption>주제별 게재 건수<small>해시태그나 제목에 그 주제 이름이 든 글을 달마다 센 수. 색이 짙을수록 많고, 한 글이 여러 주제에 들어갈 수 있다. \'인기\'는 그 가운데 인기 표시를 받은 글 수</small></figcaption>'
            f'<div class="heat-wrap"><table class="heat"><thead><tr><th>주제 \\ 월</th>{head}<th>합</th><th>인기</th></tr></thead><tbody>{body}</tbody></table></div></figure>')


def build_top_reads(articles, notes=None, per_month=1):
    """달마다 가장 많이 읽힌 글(조회수는 누적이라 달끼리 견주지 않는다). notes는 글 번호별 덧붙임(예: 브랜디드 콘텐츠)."""
    items = []
    by_id = {a["id"]: a for a in articles}
    for m in range(1, 13):
        month = sorted((a for a in articles if a["date"][5:7] == f"{m:02d}"), key=lambda a: -a["view"])[:per_month]
        items += [f'<li><span class="reads__m">{m}월</span><div>{article_link(a["id"], by_id, a["title"])}'
                  f'<small>{esc(a["author"])} · 👁 {short(a["view"])}{" · " + linkify(notes[a["id"]], by_id) if a["id"] in (notes or {}) else ""}</small></div></li>' for a in month]
    return f'<ol class="reads">{"".join(items)}</ol>'


def render_years(root, weeks):
    """_data/years/<연도>.json(서술) + <연도>.articles.json(그해 전체 게재 목록) → <연도>/index.html"""
    done = {}
    for path in sorted(glob.glob(os.path.join(root, "_data", "years", "[0-9][0-9][0-9][0-9].json"))):
        data = load_json(path)
        year = data["year"]
        snap = load_json(os.path.join(root, "_data", "years", f"{year}.articles.json"))
        arts = snap["articles"]
        by_id = {a["id"]: a for a in arts}
        paras = lambda t: "".join(f"<p>{linkify(p, by_id)}</p>" for p in (t or "").split("\n") if p.strip())
        notes = "".join(f'<div class="insight__note"><h3>{esc(b["title"])} {tag_badge(b.get("tag"))}</h3>{paras(b["body"])}</div>'
                        for b in data["synthesis"])
        timeline = "".join(f'<li><span class="reads__m">{esc(t["when"])}</span><div>{linkify(t["text"], by_id)}</div></li>'
                           for t in data.get("timeline") or [])
        bullets = lambda key: "".join(f"<li>{linkify(x, by_id)}</li>" for x in data.get(key) or [])
        takeaways, questions = bullets("takeaways"), bullets("questions")
        yw = [w for w in weeks if year_of(w) == year]
        cards = {a["id"] for w in yw for a in selected_articles(w)}
        months = sorted({w["month_folder"] for w in yw})
        month_links = "".join(f'<a class="btn" href="../{m}/index.html">{esc(m)}</a>' for m in months)
        section = lambda ix, title, body: f'<section class="section"><h2 class="section-title"><span class="ix">{ix}</span> {title}</h2>{body}</section>'
        out = fill(load_tpl("yearly.html"), {
            "TITLE": f"{year} 연간 종합 — 요즘IT 위클리",
            "ASSETS": "../_assets", "ROOT": "..", "YEAR": year,
            "EYEBROW": f"{year} · 연간 종합",
            "HERO_TITLE": esc(data["title_ko"]),
            "LEDE": linkify(data["headline_ko"], by_id),
            "STATS": stat_block(len(arts), "올해 게재된 글") + stat_block(sum(1 for a in arts if a["popular"]), "인기 표시를 받은 글")
                     + stat_block(len(yw), "주간 리포트") + stat_block(len(cards), "리포트에서 다룬 글"),
            "BODY": "\n".join([
                f'<p class="year-guide">{linkify(data["guide_ko"], by_id)}</p>' if data.get("guide_ko") else "",
                section("∑", "올해의 흐름", f'<div class="insight year-notes">{notes}</div>'),
                section("✓", "올해 글에서 가져갈 것", f'<div class="insight"><ul class="ac-list">{takeaways}</ul></div>') if takeaways else "",
                section("▤", "숫자로 보는 " + year, f'<div class="insight">{build_ai_columns(arts)}{build_theme_table(theme_rows(data["themes"], arts))}</div>'),
                section("①", "달마다 가장 많이 읽힌 글", f'<div class="insight">{build_top_reads(arts, data.get("reads_notes"))}</div>'),
                section("↦", "올해의 사건", f'<div class="insight"><ol class="reads">{timeline}</ol></div>') if timeline else "",
                section("?", "내년에 이어서 볼 질문", f'<div class="insight"><ul class="ac-list">{questions}</ul></div>') if questions else "",
                f'<div class="caveat"><span>⚠️</span><p>{linkify(data["caveats_ko"], by_id)}</p></div>',
                section("＃", "월간 페이지", f'<div class="link-group">{month_links}</div>'),
            ]),
            "GENERATED": now_str(),
        })
        os.makedirs(os.path.join(root, year), exist_ok=True)
        out_path = os.path.join(root, year, "index.html")
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(out)
        print(f"WROTE {out_path}")
        done[year] = dict(data, n_articles=len(arts))
    return done


def build_monthly_synthesis(root, month, mweeks, annual, today=None):
    """_data/months/{month}.json 이 있으면 월간 종합 섹션을 임베드. 없으면 안내."""
    data = load_json(os.path.join(root, "_data", "months", f"{month}.json"))
    if not data and month < (today or datetime.date.today()).strftime("%Y.%m"):      # 이미 지난 달
        year = month[:4]
        more = (f' 한 해의 흐름은 <a class="ref" href="../{year}/index.html">{year} 연간 종합</a>에서 볼 수 있습니다.'
                if year in annual else "")
        return f'<div class="caveat"><span>🗓️</span><p>이 달은 월간 종합을 따로 쓰지 않았습니다.{more}</p></div>'
    if not data:
        return ('<div class="caveat"><span>🗓️</span><p>월간 종합 트렌드는 <b>월말</b>에 생성됩니다. '
                '현재는 주차별 리포트를 누적 중입니다.</p></div>')
    notes = []
    for blk in (data.get("synthesis") or []):
        notes.append(f'<div class="insight__note"><h3>{esc(blk.get("title"))} {tag_badge(blk.get("tag"))}</h3><p>{esc(blk.get("body"))}</p></div>')
    # 월간 추이 (이 달 주차별 조회수)
    pts = [(w.get("week_id"), sum(int(a.get("raw", {}).get("view_count") or 0) for a in selected_articles(w)))
           for w in sorted(mweeks, key=lambda x: x.get("week_id", ""))]
    spark = build_sparkline(pts, label="이 달 주차별 선정 카드 조회수 합")
    headline = data.get("headline_ko") or "이 달의 요즘IT 위클리"
    return (
        '<section class="section"><h2 class="section-title"><span class="ix">∑</span> 월간 종합 트렌드</h2>'
        f'<p class="hero__lede" style="margin-bottom:1.3rem">{esc(headline)}</p>'
        '<div class="insight"><div class="insight__grid">'
        f'<div>{"".join(notes)}</div><aside class="kwbar">{spark}</aside>'
        '</div></div></section>'
    )


# ----------------------------- main -----------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--week", default=None, help="YYYY-Wnn (지정 시 주간 렌더)")
    args = ap.parse_args()
    root = args.root

    taxonomy = load_json(os.path.join(root, "_data", "taxonomy.json"), {})
    index_data = load_json(os.path.join(root, "_data", "index.json"), {})

    if args.week:
        render_week(root, args.week, taxonomy, index_data)
    years = render_years(root, load_all_weeks(root))
    render_indexes(root, taxonomy, index_data, years)
    print("STATUS=ok")


if __name__ == "__main__":
    main()
