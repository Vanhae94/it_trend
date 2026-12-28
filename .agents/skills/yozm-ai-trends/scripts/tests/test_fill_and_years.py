# -*- coding: utf-8 -*-
"""보충 트랙(인기 목록 밖)과 연도 탭·연간 종합."""
import datetime, json, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
sys.path.insert(0, SCRIPTS)
import candidates
import fetch_trends as ft
import fetch_year
import render


def _item(aid, views, popular=False):
    return {"id": aid, "title": f"글 {aid}", "view_count": views, "is_popular_news": popular,
            "date_published": "2026-12-20T09:00:00+09:00", "category": [{"flag": "ai", "name": "AI"}], "author": {"name": "필자"}}


def _card(aid, views, tags, track=None):
    a = {"id": aid, "title": f"글 {aid}", "url": f"https://x/{aid}", "author": "필자", "published_at": "2026-12-20", "selected": True,
         "raw": {"view_count": views, "keywords": []}, "links": [], "interest": {"view_count": views, "popular_rank": None if track else 1},
         "classify": {"primary_category": "ai", "topic_tags": tags}, "analysis": {"one_liner": "한 줄"}}
    if track:
        a.update(track=track, recent_rank=11, rank=None)
    else:
        a["rank"] = 1
    return a


def _run(script, *args):
    return subprocess.run([sys.executable, "-X", "utf8", os.path.join(SCRIPTS, script), *args], capture_output=True, text=True, encoding="utf-8")


def _site(tmp_path):
    d = tmp_path / "_data"
    (d / "weeks").mkdir(parents=True)
    (d / "taxonomy.json").write_text("{}", encoding="utf-8")
    week = lambda wid, folder, arts, fill=(): {"week_id": wid, "date_range_ko": "", "month_folder": folder, "articles": arts,
        "fill_articles": list(fill), "fill_stats": {"days": 28, "published": 48, "popular_flagged": 10, "since": "2026-11-30"} if fill else {},
        "pool_stats": {"pool_ai_share": 0.9}, "week_summary": {"headline_ko": wid}}
    for w in (week("2026-W53", "2026.12", [_card("1", 900, ["claude-code"])], [_card("2", 500, ["llm-wiki"], "fill")]),
              week("2027-W01", "2027.01", [_card("1", 950, ["claude-code"]), _card("3", 100, ["mcp"])])):
        (d / "weeks" / f"{w['week_id']}.json").write_text(json.dumps(w), encoding="utf-8")
    return tmp_path


def test_pick_fill_skips_popular_pool_and_analyzed():
    recent = [_item(1, 100), _item(2, 900, popular=True), _item(3, 800), _item(4, 700), _item(5, 600)]
    got = ft.pick_fill(recent, pool_ids=["3"], analyzed_ids={"4"}, top=5)
    assert [(n, it["id"]) for n, it in got] == [(4, 5), (5, 1)]      # 순위는 최근 게재분 전체에서 센다
    assert ft.pick_fill(recent, [], [], 1)[0][1]["id"] == 3


def test_collect_since_stops_at_cutoff_and_dedupes(monkeypatch):
    def page(url):
        n = int(url.split("page=")[1].split("&")[0])
        dates = {1: ["2026-12-20", "2026-12-10"], 2: ["2026-12-10", "2026-11-01"]}[n]
        ids = {1: [9, 8], 2: [8, 7]}[n]
        return {"ok": True, "data": {"next": "x", "results": [{"id": i, "date_published": d} for i, d in zip(ids, dates)]}}
    monkeypatch.setattr(ft, "fetch_json", page)
    monkeypatch.setattr(ft.time, "sleep", lambda s: None)
    assert [it["id"] for it in ft.collect_since("2026-12-01")] == [9, 8]


def test_rollup_counts_fill_card_but_not_in_pool_history(tmp_path):
    root = _site(tmp_path)
    r = _run("rollup.py", "--root", str(root))
    assert r.returncode == 0, r.stderr
    idx = json.loads((root / "_data" / "index.json").read_text(encoding="utf-8"))
    assert idx["per_week"]["2026-W53"]["selected_count"] == 2 and idx["per_week"]["2026-W53"]["fill_count"] == 1
    assert idx["per_week"]["2026-W53"]["total_views"] == 1400
    assert "2" not in idx["article_weeks"] and idx["analyzed_weeks"]["2"] == ["2026-W53"]
    assert idx["by_year"]["2026"]["selected"] == 2 and idx["by_year"]["2027"]["selected"] == 2
    assert set(idx["by_year"]["2027"]["keyword_freq"]) == {"claude-code", "mcp"}
    assert idx["keyword_freq"]["claude-code"]["count"] == 2      # 누적은 해를 넘어 이어진다


def test_merge_updates_fill_article(tmp_path):
    root = _site(tmp_path)
    patch = tmp_path / "p.json"
    patch.write_text(json.dumps({"week_id": "2026-W53", "articles": {"2": {"analysis": {"one_liner": "새 줄"}}}}), encoding="utf-8")
    r = _run("merge_analysis.py", "--root", str(root), "--patch", str(patch))
    assert r.returncode == 0 and "WARN" not in r.stderr
    w = json.loads((root / "_data" / "weeks" / "2026-W53.json").read_text(encoding="utf-8"))
    assert w["fill_articles"][0]["analysis"]["one_liner"] == "새 줄"


def test_render_marks_fill_and_splits_years(tmp_path):
    root = _site(tmp_path)
    assert _run("rollup.py", "--root", str(root)).returncode == 0
    r = _run("render.py", "--root", str(root), "--week", "2026-W53")
    assert r.returncode == 0, r.stderr
    page = (root / "2026.12" / "2026-W53_주간리포트.html").read_text(encoding="utf-8")
    assert page.count("badge--fill") == 1 and page.count("fill-note") == 1
    assert "최근 28일 게재 48건 중 조회수 11위" in page and "인기 소식 2선" not in page and "소식 2선" in page
    assert "index.html#year-2026" in page
    index = (root / "index.html").read_text(encoding="utf-8")
    p26, p27 = index.split('id="year-2026"')[1].split('id="year-2027"')
    assert "2026-W53" in p26 and "2027-W01" not in p26 and "2027-W01" in p27 and "2026-W53" not in p27
    assert p26.lstrip().split(">")[0].endswith("hidden") and not p27.split(">")[0].endswith("hidden")   # 최근 연도를 먼저 연다


def test_year_tabs_offer_empty_new_year_only_when_near():
    by_month = {"2026.12": []}
    soon = render.build_year_tabs(by_month, {}, {}, today=datetime.date(2026, 12, 28))
    assert 'id="year-2027"' in soon and "1월 4일(월)" in soon
    assert soon.index('id="tab-2026"') < soon.index('id="tab-2027"')
    assert 'id="year-2027"' not in render.build_year_tabs(by_month, {}, {}, today=datetime.date(2026, 12, 20))


def test_first_monday():
    assert render.first_monday(2027) == datetime.date(2027, 1, 4)
    assert render.first_monday(2029) == datetime.date(2029, 1, 1)


def test_linkify_escapes_and_links_ids():
    html = render.linkify("<b>[3613]</b> 2026년 [12]", {"3613": {"title": '앱 "1위"'}})
    assert "&lt;b&gt;" in html and "magazine/detail/3613" in html and "앱 &quot;1위&quot;" in html and "[12]" in html


def test_linkify_uses_given_words():
    html = render.linkify("[AI '비서'를 비교한 글|4101]과 [4102]", {"4101": {"title": "총정리"}})
    assert ">AI &#x27;비서&#x27;를 비교한 글</a>과" in html and ">원문</a>" in html and "4101]" not in html


def test_past_month_without_synthesis_points_to_annual(tmp_path):
    today = datetime.date(2026, 12, 28)
    past = render.build_monthly_synthesis(str(tmp_path), "2026.07", [], {"2026": {}}, today=today)
    assert "../2026/index.html" in past and "월말" not in past
    assert "월말" in render.build_monthly_synthesis(str(tmp_path), "2026.12", [], {}, today=today)


def test_theme_rows_counts_each_article_once():
    arts = [{"title": "클로드 코드 후기", "hashtags": ["클로드코드", "ClaudeCode"], "date": "2026-03-01", "popular": True},
            {"title": "다른 글", "hashtags": ["AI"], "date": "2026-03-02", "popular": True}]
    row = render.theme_rows([{"label": "클로드 코드", "pattern": r"클로드 ?코드|claude ?code"}], arts)[0]
    assert row["months"][2] == 1 and row["total"] == 1 and row["popular"] == 1


def test_candidate_notices():
    assert candidates.notices({"author": "요즘IT", "raw": {"body": "요즘IT 브랜디드 콘텐츠"}}) == ["⚠브랜디드(제외)", "⚠운영사 필자"]
    assert candidates.notices({"author": "요즘 프로덕트 메이커", "raw": {"body": "본문"}}) == []
    assert candidates.notices({"author": "요즘 세미나", "raw": {"body": "본문"}}) == ["⚠운영사 필자"]


def test_fetch_year_slim_and_dump_roundtrip(tmp_path):
    row = fetch_year.slim(_item(7, 5, True), {"hash_tags": ["#AI ", "", "MCP"]})
    assert row["hashtags"] == ["AI", "MCP"] and row["popular"] and row["cats"] == ["ai"]
    p = tmp_path / "y.json"
    fetch_year.dump(str(p), "2026", "t", [row])
    d = json.loads(p.read_text(encoding="utf-8"))
    assert d["count"] == 1 and d["articles"] == [row]
