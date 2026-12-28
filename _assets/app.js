/* Aurora Ink — 최소 vanilla JS (외부 의존 0)
   1) 다크/라이트 테마 토글 + 기억
   2) (선택) 인덱스 페이지 키워드 필터 — 있으면 동작, 없으면 무시
   3) 마스터 인덱스 연도 탭 — 주소의 #year-2026 으로 바로 열 수 있다 */
(function () {
  "use strict";
  var KEY = "aipw-theme";
  var root = document.documentElement;

  // 초기 테마 (head 인라인 스니펫이 이미 적용했을 수 있으나 안전망)
  try {
    var saved = localStorage.getItem(KEY);
    if (saved) root.setAttribute("data-theme", saved);
  } catch (e) {}

  function bindToggle() {
    var btn = document.getElementById("themeToggle");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var next = root.getAttribute("data-theme") === "light" ? "dark" : "light";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem(KEY, next); } catch (e) {}
    });
  }

  // 인덱스 페이지용 키워드 필터(진보적 향상): 칩 클릭 → 매칭 카드만 표시
  function bindFilter() {
    var bar = document.querySelector("[data-filter-bar]");
    if (!bar) return;
    var cards = Array.prototype.slice.call(document.querySelectorAll("[data-tags]"));
    bar.addEventListener("click", function (ev) {
      var chip = ev.target.closest("[data-tag]");
      if (!chip) return;
      var tag = chip.getAttribute("data-tag");
      var active = chip.classList.toggle("is-active");
      bar.querySelectorAll("[data-tag]").forEach(function (c) {
        if (c !== chip) c.classList.remove("is-active");
      });
      cards.forEach(function (card) {
        if (!active || tag === "*") { card.style.display = ""; return; }
        var tags = (card.getAttribute("data-tags") || "").toLowerCase();
        card.style.display = tags.indexOf(tag.toLowerCase()) !== -1 ? "" : "none";
      });
    });
  }

  // 연도 탭: 고른 연도의 패널만 보이고, 주소에 남겨 뒤로 가기·링크로도 열린다
  function bindYearTabs() {
    var tabs = Array.prototype.slice.call(document.querySelectorAll('.year-tabs [role="tab"]'));
    if (!tabs.length) return;
    var first = tabs.filter(function (t) { return t.getAttribute("aria-selected") === "true"; })[0] || tabs[0];
    function show(tab) {
      tabs.forEach(function (t) {
        var on = t === tab;
        t.setAttribute("aria-selected", on ? "true" : "false");
        t.tabIndex = on ? 0 : -1;
        document.getElementById(t.getAttribute("aria-controls")).hidden = !on;
      });
    }
    function fromHash() {
      show(tabs.filter(function (t) { return t.getAttribute("href") === location.hash; })[0] || first);
    }
    tabs.forEach(function (tab, i) {
      tab.addEventListener("click", function (ev) {
        ev.preventDefault();
        if (location.hash !== tab.getAttribute("href")) history.pushState(null, "", tab.getAttribute("href"));
        show(tab);
      });
      tab.addEventListener("keydown", function (ev) {
        var step = ev.key === "ArrowRight" ? 1 : ev.key === "ArrowLeft" ? -1 : 0;
        if (!step) return;
        ev.preventDefault();
        var next = tabs[(i + step + tabs.length) % tabs.length];
        next.focus();
        next.click();
      });
    });
    window.addEventListener("popstate", fromHash);
    window.addEventListener("hashchange", fromHash);
    fromHash();
  }

  function init() { bindToggle(); bindFilter(); bindYearTabs(); }
  if (document.readyState !== "loading") init();
  else document.addEventListener("DOMContentLoaded", init);
})();
