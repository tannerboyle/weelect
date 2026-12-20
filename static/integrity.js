/* Consistency Record (pilot): count-box filtering and #cr-... anchor links. Progressive enhancement only:
   without JavaScript every item is shown and the permalinks still jump to their item. No inline script (CSP-safe). */
(function () {
  "use strict";
  var root = document.querySelector(".cr");
  if (!root) return;
  var buttons = Array.prototype.slice.call(root.querySelectorAll("[data-cr-filter]"));
  var receipts = Array.prototype.slice.call(root.querySelectorAll("details.cr-receipt"));
  var bar = root.querySelector("[data-cr-filterbar]");
  var barText = root.querySelector("[data-cr-filter-text]");
  var showAll = root.querySelector("[data-cr-show-all]");
  var active = null;
  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function scrollTo(el) {
    if (el && el.scrollIntoView) el.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  }

  function clearFilter() {
    active = null;
    receipts.forEach(function (d) { d.hidden = false; d.classList.remove("cr-match"); });
    buttons.forEach(function (b) { b.setAttribute("aria-pressed", "false"); b.classList.remove("cr-active"); });
    if (bar) bar.hidden = true;
  }

  function applyFilter(key, label) {
    active = key;
    var first = null;
    receipts.forEach(function (d) {
      var match = d.getAttribute("data-cr-category") === key;
      d.hidden = !match;
      d.classList.toggle("cr-match", match);
      if (match) { d.open = true; if (!first) first = d; }
    });
    buttons.forEach(function (b) {
      var on = b.getAttribute("data-cr-filter") === key;
      b.setAttribute("aria-pressed", on ? "true" : "false");
      b.classList.toggle("cr-active", on);
    });
    if (bar) {
      bar.hidden = false;
      if (barText) barText.textContent = "Showing only: " + label + ".";
    }
    scrollTo(first || root.querySelector(".cr-list"));
  }

  buttons.forEach(function (b) {
    b.addEventListener("click", function () {
      var key = b.getAttribute("data-cr-filter");
      if (active === key) { clearFilter(); return; }
      var dt = b.parentNode && b.parentNode.previousElementSibling;
      applyFilter(key, dt ? dt.textContent.trim() : key);
    });
  });
  if (showAll) showAll.addEventListener("click", function () {
    clearFilter();
    var counts = root.querySelector(".cr-counts");
    scrollTo(counts);
  });

  function openHash() {
    var h = window.location.hash || "";
    if (h.indexOf("#cr-") !== 0) return;
    var el = document.getElementById(h.slice(1));
    if (!el || !root.contains(el)) return;
    if (active) clearFilter();
    var d = el.tagName === "DETAILS" ? el : el.closest("details");
    if (d) d.open = true;
    el.classList.add("cr-target");
    scrollTo(el);
  }
  window.addEventListener("hashchange", openHash);
  root.addEventListener("click", function (ev) {
    var a = ev.target.closest ? ev.target.closest("a.cr-permalink") : null;
    if (a && a.getAttribute("href") === window.location.hash) { ev.preventDefault(); openHash(); }
  });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", openHash); else openHash();
})();
