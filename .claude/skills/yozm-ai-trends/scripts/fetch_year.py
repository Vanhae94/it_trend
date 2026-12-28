#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fetch_year.py — 한 해 전체 게재 목록 수집 (연간·월간 종합의 분모)

인기 목록은 인기 표시가 붙은 글만 보여 주므로, 어떤 주제가 줄었을 때 덜 게재된 것인지 덜 읽힌 것인지
가릴 수 없다. 이 스크립트는 그해 게재된 글 전부의 제목·날짜·조회수·인기 표시·분류·해시태그를 받아
_data/years/<연도>.articles.json 에 저장한다(본문은 저장하지 않는다). 다시 돌리면 최신 조회수로 덮어쓴다.

사용: py fetch_year.py --root "C:\\...\\요즘IT" --year 2026
"""
import argparse
import datetime
import json
import os
import sys

import fetch_trends as ft


def slim(item, detail):
    """목록 항목 + 상세 응답 → 저장할 최소 필드."""
    tags = (detail or {}).get("hash_tags") or []
    if isinstance(tags, str):
        tags = tags.split(",")
    return {
        "id": str(item.get("id")),
        "title": item.get("title") or "",
        "date": (item.get("date_published") or "")[:10],
        "view": int(item.get("view_count") or 0),
        "popular": bool(item.get("is_popular_news")),
        "cats": [c.get("flag") for c in (item.get("category") or []) if c.get("flag")],
        "author": (item.get("author") or {}).get("name") or "",
        "read_time": int(item.get("read_time") or 0),
        "hashtags": [t.strip().lstrip("#") for t in tags if t and t.strip().lstrip("#")],
    }


def dump(path, year, collected_at, articles):
    """글 하나를 한 줄에 — 다시 받았을 때 바뀐 글만 diff에 보인다."""
    head = json.dumps({"year": year, "collected_at": collected_at, "count": len(articles)}, ensure_ascii=False)[:-1]
    rows = ",\n".join(json.dumps(a, ensure_ascii=False) for a in sorted(articles, key=lambda a: (a["date"], int(a["id"]))))
    with open(path, "w", encoding="utf-8") as f:
        f.write(f'{head}, "articles": [\n{rows}\n]}}\n')


def main():
    ap = argparse.ArgumentParser(description="한 해 전체 게재 목록 수집")
    ap.add_argument("--root", required=True)
    ap.add_argument("--year", required=True, help="YYYY")
    args = ap.parse_args()

    items = [it for it in ft.collect_since(f"{args.year}-01-01") if (it.get("date_published") or "")[:4] == args.year]
    if not items:
        print(f"ERROR: {args.year}년 게재 글이 없습니다.", file=sys.stderr)
        sys.exit(1)
    print(f"{args.year}년 게재 {len(items)}건 — 해시태그를 받는 중(건당 약 0.3초)", flush=True)
    articles = [slim(it, ft.fetch_detail(it.get("id"))) for it in items]
    os.makedirs(os.path.join(args.root, "_data", "years"), exist_ok=True)
    path = os.path.join(args.root, "_data", "years", f"{args.year}.articles.json")
    dump(path, args.year, datetime.datetime.now().astimezone().isoformat(timespec="seconds"), articles)
    print(f"STATUS=ok year={args.year} articles={len(articles)} popular={sum(a['popular'] for a in articles)}")
    print(f"path={path}")


if __name__ == "__main__":
    main()
