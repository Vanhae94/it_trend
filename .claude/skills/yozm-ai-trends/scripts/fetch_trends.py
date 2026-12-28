#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fetch_trends.py — 요즘IT 인기 글 주간 수집기 (멱등)

요즘IT 공개 JSON API에서 인기 목록을 받아 전반 IT 글을 수집하고,
view_count 상위 pool을 골라 각 글 본문(raw_content)까지 보강해
주차별 불변 기록(_data/weeks/YYYY-Wnn.json)으로 저장한다.
인기 목록은 '인기 표시가 붙은 글의 최신 20건'이라 새 글이 주 3건꼴뿐이다. 그래서 전체 글 목록에서
최근 4주 게재분 중 인기 표시 없이 많이 읽힌 글도 fill_articles(보충 후보)로 따로 담는다.
분석 필드(selected/classify/analysis/learning/week_summary)는 골격(null)만 만들고 Claude가 채운다.

표준 라이브러리만 사용(urllib + json). 사용:
  py fetch_trends.py --root "C:\\...\\요즘IT" [--week auto|2026-W27] [--pool 20] [--pages 2] [--force]
  py fetch_trends.py --root "C:\\...\\요즘IT" --week 2026-W53 --fill-only   # 이미 수집한 주에 보충 후보만 추가
"""
import argparse
import datetime
import json
import os
import sys
import time
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

LIST_URL = "https://yozm.wishket.com/api/articleListApi/?category=popular&page={page}&ordering=new"
ALL_URL = "https://yozm.wishket.com/api/articleListApi/?page={page}&ordering=new"
DETAIL_URL = "https://yozm.wishket.com/api/fetchContentsDetail/?id={id}&affectView=false"
ARTICLE_URL = "https://yozm.wishket.com/magazine/detail/{id}"
UA = "yozm-ai-trends/1.0 (personal study)"


def iso_week_id(d):
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def parse_week_id(week_id):
    y, w = week_id.split("-W")
    return int(y), int(w)


def monday_of_week(week_id):
    y, w = parse_week_id(week_id)
    return datetime.date.fromisocalendar(y, w, 1)


def month_folder_for_week(week_id):
    mon = monday_of_week(week_id)
    return f"{mon.year}.{mon.month:02d}"


def date_range_ko(week_id):
    mon = monday_of_week(week_id)
    sun = mon + datetime.timedelta(days=6)
    if mon.month == sun.month:
        return f"{mon.year}-{mon.month:02d}-{mon.day:02d} ~ {sun.month:02d}-{sun.day:02d}"
    return f"{mon.year}-{mon.month:02d}-{mon.day:02d} ~ {sun.year}-{sun.month:02d}-{sun.day:02d}"


def fetch_json(url, retries=2, timeout=20):
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.load(resp)
        except Exception as e:  # noqa: BLE001
            last_err = e
            if attempt < retries:
                time.sleep(2 ** attempt)
    print(f"FETCH_ERROR: {type(last_err).__name__}: {last_err}", file=sys.stderr)
    sys.exit(2)


def short(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "0"
    if n >= 1000:
        return f"{n/1000:.1f}k".replace(".0k", "k")
    return str(n)


def is_ai(item):
    return any((c or {}).get("flag") == "ai" for c in (item.get("category") or []))


def filter_ai(items):
    return [it for it in items if is_ai(it)]


def rank_by_view(items):
    return sorted(items, key=lambda it: int(it.get("view_count") or 0), reverse=True)


def display_category(cats):
    """대표 카테고리: ai 아닌 첫 항목, 없으면 첫 항목 이름."""
    cats = cats or []
    non_ai = next((c.get("name") for c in cats if c.get("flag") != "ai" and c.get("name")), None)
    if non_ai:
        return non_ai
    return (cats[0].get("name") or "") if cats else ""


def build_pool_stats(popular_fetched, ai_in_pool):
    return {
        "popular_fetched": popular_fetched,
        "ai_in_pool": ai_in_pool,
        "pool_ai_share": round(ai_in_pool / popular_fetched, 3) if popular_fetched else 0,
    }


def flatten(item, detail, rank):
    """list item + detail(data) -> schema.json 기사 객체."""
    detail = detail or {}
    aid = item.get("id")
    cats = item.get("category") or []
    flags = [c.get("flag") for c in cats if c.get("flag")]
    author = (item.get("author") or {}).get("name") or ""
    url = ARTICLE_URL.format(id=aid)
    view = int(item.get("view_count") or 0)
    raw = {
        "summary": item.get("description") or "",
        "keywords": detail.get("hash_tags") or [],
        "body": detail.get("raw_content") or "",
        "view_count": view,
        "read_time": int(item.get("read_time") or 0),
        "is_popular_news": bool(item.get("is_popular_news")),
        "category_flags": flags,
        "date_published": item.get("date_published"),
    }
    return {
        "id": str(aid),
        "title": item.get("title") or "",
        "url": url,
        "rank": rank,
        "published_at": item.get("date_published"),
        "category": display_category(cats),
        "category_flags": flags,
        "author": author,
        "raw": raw,
        "links": [{"rank": 1, "label": "원문", "url": url}],
        "selected": None,
        "classify": None,
        "analysis": None,
        "learning": None,
        "interest": {"view_count": view, "popular_rank": rank, "weeks_on_popular": None},
    }


def collect_pool(pages):
    """여러 페이지의 popular 목록을 합쳐 반환."""
    all_items = []
    for page in range(1, pages + 1):
        data = fetch_json(LIST_URL.format(page=page))
        if not (isinstance(data, dict) and data.get("ok")):
            print("FETCH_ERROR: 목록 응답 형식 오류", file=sys.stderr)
            sys.exit(2)
        results = (data.get("data") or {}).get("results") or []
        all_items.extend(results)
        if not (data.get("data") or {}).get("next"):
            break
    return all_items


def collect_since(since, max_pages=80):
    """전체 글 목록(최신순)에서 since(YYYY-MM-DD) 이후 게재분을 모두 모은다."""
    seen = {}
    for page in range(1, max_pages + 1):
        data = fetch_json(ALL_URL.format(page=page))
        results = ((data or {}).get("data") or {}).get("results") if isinstance(data, dict) and data.get("ok") else None
        if results is None:
            print("FETCH_ERROR: 전체 목록 응답 형식 오류", file=sys.stderr)
            sys.exit(2)
        for it in results:
            seen.setdefault(it.get("id"), it)
        if (not results or min((it.get("date_published") or "")[:10] for it in results) < since
                or not (data.get("data") or {}).get("next")):
            return [it for it in seen.values() if (it.get("date_published") or "")[:10] >= since]
        time.sleep(0.15)
    print(f"FETCH_ERROR: {max_pages}쪽을 넘겨도 {since}에 닿지 못함", file=sys.stderr)
    sys.exit(2)


def pick_fill(recent, pool_ids, analyzed_ids, top):
    """보충 후보: 최근 게재분 중 인기 표시가 없고, 이번 주 풀에도 없고, 분석한 적도 없는 글을 조회수 순으로.

    인기 표시가 이미 붙었는데 목록에 아직 없는 글은 다음 주 신규로 들어오므로 여기서 미리 쓰지 않는다.
    반환: [(최근 게재분 전체에서의 조회수 순위, item), ...]
    """
    skip = {str(i) for i in pool_ids} | {str(i) for i in analyzed_ids}
    out = [(n, it) for n, it in enumerate(rank_by_view(recent), 1)
           if not it.get("is_popular_news") and str(it.get("id")) not in skip]
    return out[:max(0, top)]


def fetch_detail(aid):
    resp = fetch_json(DETAIL_URL.format(id=aid))
    time.sleep(0.3)  # 예의상 간격
    return resp.get("data") if isinstance(resp, dict) else None


def analyzed_before(root, week_id):
    path = os.path.join(root, "_data", "index.json")
    if not os.path.exists(path):
        return set()
    with open(path, encoding="utf-8") as f:
        weeks = (json.load(f) or {}).get("analyzed_weeks") or {}
    return {aid for aid, ws in weeks.items() if any(w < week_id for w in ws)}


def build_fill(root, week_id, pool_ids, days, top, now):
    """보충 후보와 그 근거 수치를 만든다. 반환: (fill_articles, fill_stats, 최근 게재 목록 원본)"""
    since = (now.date() - datetime.timedelta(days=days)).isoformat()
    recent = collect_since(since)
    fill = []
    for n, item in pick_fill(recent, pool_ids, analyzed_before(root, week_id), top):
        art = flatten(item, fetch_detail(item.get("id")), None)
        art["track"] = "fill"
        art["recent_rank"] = n
        fill.append(art)
    stats = {"since": since, "days": days, "published": len(recent),
             "popular_flagged": sum(1 for it in recent if it.get("is_popular_news")),
             "collected_at": now.isoformat(timespec="seconds")}
    return fill, stats, recent


def print_fill(fill, stats):
    print(f"보충 후보 {len(fill)}건 — 최근 {stats['days']}일({stats['since']}~) 게재 {stats['published']}건 중 "
          f"인기 표시 {stats['popular_flagged']}건을 뺀 미분석 글, 조회수 순")
    for a in fill:
        print(f"  · {short(a['raw']['view_count'])} (최근 게재분 {a['recent_rank']}위) {a['title']} · id:{a['id']}")


def main():
    ap = argparse.ArgumentParser(description="요즘IT 인기 IT 글 수집 (전반 IT, 멱등)")
    ap.add_argument("--root", required=True)
    ap.add_argument("--week", default="auto", help="auto 또는 YYYY-Wnn")
    ap.add_argument("--date", default=None, help="기준 날짜 YYYY-MM-DD (week=auto)")
    ap.add_argument("--pool", type=int, default=20, help="저장할 후보 최대 수(2트랙 선별용으로 목록 전체 권장)")
    ap.add_argument("--pages", type=int, default=2, help="popular 목록 페이지 수")
    ap.add_argument("--ai-only", action="store_true", help="AI 관련 글만 수집(구 동작). 기본: 전반 IT")
    ap.add_argument("--fill-days", type=int, default=28, help="보충 후보를 찾을 게재 기간(일)")
    ap.add_argument("--fill-top", type=int, default=8, help="본문까지 받아 둘 보충 후보 수")
    ap.add_argument("--fill-only", action="store_true", help="이미 수집한 주차에 보충 후보만 추가·갱신(인기 풀은 그대로)")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    if args.week == "auto":
        base = datetime.date.fromisoformat(args.date) if args.date else datetime.date.today()
        week_id = iso_week_id(base)
    else:
        week_id = args.week

    root = args.root
    data_dir = os.path.join(root, "_data", "weeks")
    os.makedirs(data_dir, exist_ok=True)
    out_path = os.path.join(data_dir, f"{week_id}.json")
    raw_path = os.path.join(data_dir, f"{week_id}.raw.json")

    now = datetime.datetime.now().astimezone()

    if args.fill_only:
        if not os.path.exists(out_path):
            print(f"ERROR: {week_id}.json 없음 — --fill-only 없이 먼저 수집하세요.", file=sys.stderr)
            sys.exit(1)
        with open(out_path, encoding="utf-8") as f:
            record = json.load(f)
        done = [a["id"] for a in record.get("fill_articles") or [] if a.get("selected")]
        if done and not args.force:
            print(f"STATUS=exists week={week_id} — 보충 글 {', '.join(done)}을 이미 골랐습니다. 다시 받으려면 --force(고른 표시가 지워집니다).")
            return
        fill, stats, recent = build_fill(root, week_id, [a["id"] for a in record["articles"]], args.fill_days, args.fill_top, now)
        record["fill_articles"], record["fill_stats"] = fill, stats
        raw = {}
        if os.path.exists(raw_path):
            with open(raw_path, encoding="utf-8") as f:
                raw = json.load(f)
        raw["recent"] = recent
        with open(raw_path, "w", encoding="utf-8") as f:
            json.dump(raw, f, ensure_ascii=False, indent=2)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2)
        print(f"STATUS=ok week={week_id} fill_only")
        print_fill(fill, stats)
        return

    if os.path.exists(out_path) and not args.force:
        print(f"STATUS=exists week={week_id} path={out_path}")
        print("이미 수집된 주차입니다. 재수집하려면 --force 를 사용하세요.")
        return

    pool_items = collect_pool(args.pages)
    ai_items = filter_ai(pool_items)                    # AI 비중 지표용(부가)
    cand = ai_items if args.ai_only else pool_items     # 기본: 전반 IT 인기글
    ranked = rank_by_view(cand)[:max(0, args.pool)]

    # 받는 일을 모두 끝낸 뒤에 저장한다(도중에 실패하면 아무 파일도 남기지 않는다)
    articles = [flatten(item, fetch_detail(item.get("id")), i + 1) for i, item in enumerate(ranked)]
    fill, fill_stats, recent = build_fill(root, week_id, [it.get("id") for it in pool_items], args.fill_days, args.fill_top, now)

    # 원본 박제(감사·재현용)
    with open(raw_path, "w", encoding="utf-8") as f:
        json.dump({"list": pool_items, "recent": recent}, f, ensure_ascii=False, indent=2)

    popular_fetched = len(pool_items)
    ai_in_pool = len(ai_items)
    record = {
        "schema_version": 1,
        "week_id": week_id,
        "date_range_ko": date_range_ko(week_id),
        "month_folder": month_folder_for_week(week_id),
        "collected_at": now.isoformat(timespec="seconds"),
        "source": f"yozm articleListApi?category=popular (pages={args.pages}, {'ai-only' if args.ai_only else 'all'}) + fetchContentsDetail",
        "pool_stats": build_pool_stats(popular_fetched, ai_in_pool),
        "articles": articles,
        "fill_stats": fill_stats,
        "fill_articles": fill,
        "week_summary": None,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)

    print(f"STATUS=ok week={week_id} articles={len(articles)} "
          f"(인기 {popular_fetched}개 중 AI {ai_in_pool}개) month={record['month_folder']}")
    print(f"path={out_path}")
    print(f"기간: {record['date_range_ko']}")
    for a in articles:
        kws = ", ".join(a["raw"]["keywords"][:4])
        print(f"  {a['rank']}. {a['title']}")
        print(f"     👁 {short(a['raw']['view_count'])} · {a['raw']['read_time']}분 · {a['category']} · id:{a['id']}")
        if kws:
            print(f"     키워드: {kws}")
    print_fill(fill, fill_stats)


if __name__ == "__main__":
    main()
