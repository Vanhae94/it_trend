#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
candidates.py — 선별 보조 (신규 / 재조명 / 보충 후보 분류)

요즘IT 인기 목록은 '인기 표시가 붙은 글 가운데 최신 20건'이라 같은 글이 여러 주 남고,
새로 드는 글은 주 3건꼴이다. 그래서 주간 리포트는 세 트랙으로 고른다.

  · 신규(4건)   — 한 번도 분석하지 않은 글 중 상위
  · 재조명(1건) — 이미 분석했지만 인기 풀에 계속 살아남은 글을 다른 각도로 다시
                 (W34~W41은 3+2였다. 재조명 글이 모두 2회차에 소진돼 W42부터 4+1)
  · 보충        — 위 둘로 4장이 안 될 때만, 최근 4주 게재분 중 인기 표시 없이 많이 읽힌 글로 4장까지
                 (W53부터. fetch_trends.py가 fill_articles에 따로 담아 둔다)

이 스크립트는 판단하지 않고 후보만 정리해 보여준다(선별은 Claude가 한다).

사용: py candidates.py --root "C:\\...\\요즘IT" [--week auto|2026-W34]
"""
import argparse
import datetime
import json
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def iso_week_id(d):
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def short(n):
    n = int(n or 0)
    return f"{n/1000:.1f}k".replace(".0k", "k") if n >= 1000 else str(n)


def previous_week_id(week_id):
    try:
        year, week = (int(part) for part in week_id.split("-W"))
        monday = datetime.date.fromisocalendar(year, week, 1)
    except (AttributeError, TypeError, ValueError):
        return ""
    previous = monday - datetime.timedelta(weeks=1)
    y, w, _ = previous.isocalendar()
    return f"{y}-W{w:02d}"


def weeks_between(a, b):
    """ISO 주차 a→b 사이의 실제 주 수(관측하지 않은 빈 주차도 센다)."""
    try:
        ya, wa = (int(x) for x in a.split("-W"))
        yb, wb = (int(x) for x in b.split("-W"))
        da = datetime.date.fromisocalendar(ya, wa, 1)
        db = datetime.date.fromisocalendar(yb, wb, 1)
    except (AttributeError, TypeError, ValueError):
        return None
    return (db - da).days // 7


def streak_of(pid, week_id, weeks_covered, article_weeks):
    """실제 ISO 주차가 이어지는 인기 등장 횟수(render.py와 동일 규칙)."""
    appears = set(article_weeks.get(pid, []))
    appears.add(week_id)
    cursor = week_id
    s = 1
    while previous_week_id(cursor) in appears:
        cursor = previous_week_id(cursor)
        s += 1
    return s


OPERATOR_RE = re.compile(r"^(요즘IT|요즘 세미나|위시켓)")


def notices(article):
    """제외·표기 여부를 사람이 판단해야 하는 글에 붙이는 표시(운영사 필자는 이름으로만 거르므로 전부는 아니다)."""
    out = []
    if "브랜디드" in ((article.get("raw") or {}).get("body") or ""):
        out.append("⚠브랜디드(제외)")
    if OPERATOR_RE.match(article.get("author") or ""):
        out.append("⚠운영사 필자")
    return out


def main():
    ap = argparse.ArgumentParser(description="선별 후보 정리(신규/재조명/보충)")
    ap.add_argument("--root", required=True)
    ap.add_argument("--week", default="auto")
    ap.add_argument("--fresh", type=int, default=4, help="신규 트랙 목표 건수")
    ap.add_argument("--revisit", type=int, default=1, help="재조명 트랙 목표 건수")
    ap.add_argument("--min-cards", type=int, default=4, help="신규+재조명이 이보다 적으면 보충 트랙으로 채운다")
    args = ap.parse_args()

    week_id = iso_week_id(datetime.date.today()) if args.week == "auto" else args.week
    root = args.root

    wk = load_json(os.path.join(root, "_data", "weeks", f"{week_id}.json"))
    if not wk:
        print(f"ERROR: {week_id}.json 없음 — fetch_trends.py 를 먼저 실행하세요.", file=sys.stderr)
        sys.exit(2)
    idx = load_json(os.path.join(root, "_data", "index.json"), {}) or {}
    # 직전 주차 조회수 → 주간 증가분(Δ). 재조명 우선순위 판단 근거(SKILL.md ②).
    prev_views = {}
    prev_week, gap = None, 1
    covered = [w for w in (idx.get("weeks_covered") or []) if w < week_id]
    if covered:
        prev_week = max(covered)
        gap = weeks_between(prev_week, week_id) or 1   # 관측을 건너뛴 주가 있으면 2 이상
        prev = load_json(os.path.join(root, "_data", "weeks", f"{prev_week}.json"))
        if prev:
            prev_views = {a.get("id"): (a.get("raw") or {}).get("view_count") or 0
                          for a in (prev.get("fill_articles") or []) + (prev.get("articles") or [])}
    analyzed = idx.get("analyzed_weeks") or {}
    # 재조명 소진 목록: 새 재료가 없다고 판정한 글은 후보 맨 뒤로 보낸다
    exhausted = {k: v for k, v in (load_json(os.path.join(root, "_data", "revisit_exhausted.json"), {}) or {}).items()
                 if not k.startswith("_")}
    article_weeks = idx.get("article_weeks") or {}
    weeks_covered = [w for w in (idx.get("weeks_covered") or []) if w < week_id]

    arts = sorted(wk.get("articles") or [], key=lambda a: a.get("rank") or 999)
    fresh, revisit = [], []
    for a in arts:
        aid = a.get("id")
        hist = [w for w in analyzed.get(aid, []) if w < week_id]
        row = {
            "id": aid,
            "rank": a.get("rank"),
            "views": (a.get("raw") or {}).get("view_count") or 0,
            "title": a.get("title") or "",
            "cat": a.get("category") or "",
            "flags": (a.get("raw") or {}).get("category_flags") or [],
            "read": (a.get("raw") or {}).get("read_time") or 0,
            "hist": hist,
            "streak": streak_of(aid, week_id, weeks_covered, article_weeks),
            "has_body": bool(((a.get("raw") or {}).get("body") or "").strip()),
            "delta": (((a.get("raw") or {}).get("view_count") or 0) - prev_views[aid]) if aid in prev_views else None,
            "stale": weeks_between(max(hist), week_id) if hist else None,
        }
        row["exhausted"] = exhausted.get(aid)
        row["notices"] = notices(a)
        row["delta_pw"] = None if row["delta"] is None else row["delta"] / gap   # 주당 증가분
        (revisit if hist else fresh).append(row)

    pool = wk.get("pool_stats") or {}
    print(f"WEEK={week_id}  기간 {wk.get('date_range_ko','')}  "
          f"인기 {pool.get('popular_fetched')}건 중 AI {pool.get('ai_in_pool')}건 "
          f"({round((pool.get('pool_ai_share') or 0)*100)}%)")
    if gap > 1:
        print(f"⚠ 직전 관측 주차는 {prev_week}({gap}주 전) — 그사이 {gap - 1}주가 비어 Δ는 {gap}주 누적치이고, '식음' 판정·재조명 정렬은 주당 값으로 합니다.")
    print(f"후보 {len(arts)}건 = 신규 {len(fresh)} / 재조명 {len(revisit)}\n")

    def show(rows, title, want):
        print(f"── {title} (목표 {want}건, 후보 {len(rows)}건)")
        if not rows:
            print("   (없음)\n")
            return
        for r in rows:
            hist = ("분석 " + "·".join(w.replace(week_id[:5], "") for w in r["hist"])) if r["hist"] else "미분석"
            body = "" if r["has_body"] else "  ⚠본문없음(--pool 확대 필요)"
            if r["delta"] is None:
                dt = "  Δ신규"
            elif gap > 1:
                dt = f'  Δ{r["delta"]:+,}/{gap}주(주당 {r["delta_pw"]:+,.0f})'
            else:
                dt = f'  Δ{r["delta"]:+,}'
            if r["delta_pw"] is not None and r["delta_pw"] < 50:
                dt += "(식음)"
            stale = f' · 분석후 {r["stale"]}주 경과' if r["stale"] else ""
            if r.get("exhausted"):
                stale += f' · ⛔소진({r["exhausted"].get("week", "")})'
            if r["notices"]:
                body += "  " + " ".join(r["notices"])

            print(f'   {r["rank"]:>2}위 {short(r["views"]):>6}{dt} [{r["cat"]}] {hist}{stale}'
                  f' · 인기 {r["streak"]}주 연속 · {r["read"]}분 · id:{r["id"]}{body}')
            print(f'        {r["title"][:60]}')
        print()

    show(fresh, "① 신규 트랙 — 한 번도 분석하지 않은 글", args.fresh)
    # 재조명은 '조회수 × 마지막 분석 이후 경과 주차'로 정렬(SKILL.md ②). Δ<50은 식은 글로 후순위.
    revisit.sort(key=lambda r: -(r["views"] * max(1, r["stale"] or 1) * (0.2 if r["delta_pw"] is not None and r["delta_pw"] < 50 else 1) * (0 if r.get("exhausted") else 1)))
    show(revisit, "② 재조명 트랙 — 이미 분석했으나 인기 풀에 남은 글 (우선순위 정렬)", args.revisit)

    fill, fs = wk.get("fill_articles") or [], wk.get("fill_stats") or {}
    print(f"── ③ 보충 트랙 — 인기 목록 밖의 글 (①+②가 {args.min_cards}장 미만일 때만, 모자란 만큼)")
    if not fs:
        print(f"   (미수집 — fetch_trends.py --week {week_id} --fill-only)\n")
    else:
        print(f"   {fs['since']}~ 게재 {fs['published']}건 중 인기 표시 {fs['popular_flagged']}건 제외")
        for a in fill:
            r = a["raw"]
            print(f'   최근 게재분 {a["recent_rank"]:>2}위 {short(r["view_count"]):>6} [{a.get("category")}] {(a.get("published_at") or "")[:10]}'
                  f' · {a.get("author")} · {r.get("read_time")}분 · id:{a["id"]}  {" ".join(notices(a))}')
            print(f'        {a["title"][:60]}')
        print()

    nonai = [r for r in arts if "ai" not in [f.lower() for f in ((r.get("raw") or {}).get("category_flags") or [])]]
    print(f"참고: 요즘IT 원본 분류에 AI 플래그가 없는 글 {len(nonai)}건"
          f"{' — ' + ', '.join(str(r.get('rank')) + '위' for r in nonai) if nonai else ''}")
    missing = [r["id"] for r in fresh + revisit if not r["has_body"]]
    if missing:
        print(f"⚠ 본문 미수집 {len(missing)}건: {', '.join(missing)} "
              f"→ fetch_trends.py --week {week_id} --pool 20 --force 로 재수집")
    print("\n선별 기준(SKILL.md ②): 신규는 인기 상위부터, 재조명은 연속 등장이 길고 "
          "직전 분석 이후 새 각도가 있는 글. 보충은 최근 게재분 조회수 순. 대표 카테고리가 겹치지 않게 조합할 것.")


if __name__ == "__main__":
    main()
