/* تور آموزشی پیستون: یک بخش روشن، بقیه کم‌رنگ، توضیح کنارش، «بعدی» تا آخر.
   قدم‌ها از <script id="tour-steps" type="application/json"> می‌آیند (crm/tour.py). */
(function () {
  "use strict";
  var data = document.getElementById("tour-steps");
  if (!data) return;
  var cfg;
  try { cfg = JSON.parse(data.textContent); } catch (e) { return; }
  if (!cfg || !cfg.steps || !cfg.steps.length) return;

  var KEY = "piston-tour:" + cfg.id;
  function seen() { try { return localStorage.getItem(KEY) === "1"; } catch (e) { return false; } }
  function remember() { try { localStorage.setItem(KEY, "1"); } catch (e) {} }
  function fa(n) { return String(n).replace(/[0-9]/g, function (d) { return "۰۱۲۳۴۵۶۷۸۹"[d]; }); }

  /* اولین هدفی که واقعاً روی صفحه دیده می‌شود (منوی کنار در کامپیوتر، نوار پایین در گوشی) */
  function target(step) {
    if (!step.sel) return null;
    var list = document.querySelectorAll(step.sel);
    for (var i = 0; i < list.length; i++) {
      var r = list[i].getBoundingClientRect();
      var st = getComputedStyle(list[i]);
      if (r.width > 0 && r.height > 0 && st.visibility !== "hidden") return list[i];
    }
    return null;
  }

  var root, hole, tip, idx = -1, steps = [], current = null, raf = 0, lastFocus = null;

  function build() {
    root = document.createElement("div");
    root.className = "tour";
    root.innerHTML =
      '<div class="tour-shade"></div><div class="tour-hole"></div>' +
      '<div class="tour-tip" role="dialog" aria-modal="true" aria-labelledby="tour-title" aria-describedby="tour-body">' +
      '<div class="tour-top"><span class="tour-count" aria-live="polite"></span>' +
      '<button type="button" class="tour-skip">رد شدن</button></div>' +
      '<div class="tour-bar"><span></span></div>' +
      '<h3 id="tour-title"></h3><p id="tour-body"></p>' +
      '<div class="tour-actions"><button type="button" class="btn secondary sm tour-prev">قبلی</button>' +
      '<span class="grow"></span><a class="btn primary sm tour-cta" hidden></a>' +
      '<button type="button" class="btn primary sm tour-next">بعدی</button></div></div>';
    document.body.appendChild(root);
    hole = root.querySelector(".tour-hole");
    tip = root.querySelector(".tour-tip");
    root.querySelector(".tour-skip").addEventListener("click", finish);
    root.querySelector(".tour-prev").addEventListener("click", function () { go(idx - 1, -1); });
    root.querySelector(".tour-next").addEventListener("click", function () { go(idx + 1, 1); });
    root.querySelector(".tour-cta").addEventListener("click", remember);
    root.querySelector(".tour-shade").addEventListener("click", function (e) { e.preventDefault(); });
    document.addEventListener("keydown", onKey, true);
    window.addEventListener("resize", later);
    window.addEventListener("scroll", later, true);
  }

  function onKey(e) {
    if (!root) return;
    if (e.key === "Escape") { e.preventDefault(); finish(); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); go(idx + 1, 1); }   /* راست‌به‌چپ: چپ یعنی جلو */
    else if (e.key === "ArrowRight") { e.preventDefault(); go(idx - 1, -1); }
    else if (e.key === "Tab") {           /* فوکوس داخل کارت راهنما بماند */
      var f = Array.prototype.filter.call(tip.querySelectorAll("button, a[href]"), function (x) { return !x.hidden && x.offsetParent; });
      if (!f.length) return;
      var i = f.indexOf(document.activeElement);
      if (e.shiftKey && i <= 0) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && i === f.length - 1) { e.preventDefault(); f[0].focus(); }
    }
  }

  function later() { cancelAnimationFrame(raf); raf = requestAnimationFrame(place); }

  function place() {
    if (!root) return;
    var vw = window.innerWidth, vh = window.innerHeight, pad = 8, gap = 14;
    var mobile = vw < 640;
    var r = current && current.getBoundingClientRect();
    if (r) {
      var top = Math.max(4, r.top - pad), left = Math.max(4, r.left - pad);
      var w = Math.min(vw - 8, r.right + pad) - left, h = Math.min(vh - 4, r.bottom + pad) - top;
      hole.style.cssText = "top:" + top + "px;left:" + left + "px;width:" + Math.max(w, 0) + "px;height:" + Math.max(h, 0) + "px";
      hole.classList.remove("center");
    } else {
      hole.style.cssText = "top:" + vh / 2 + "px;left:" + vw / 2 + "px;width:0;height:0";
      hole.classList.add("center");
    }
    tip.classList.toggle("sheet", mobile);
    tip.style.top = tip.style.bottom = tip.style.left = "";
    var th = tip.offsetHeight, tw = tip.offsetWidth;
    if (!r) {
      tip.style.left = (vw - tw) / 2 + "px";
      tip.style.top = Math.max(12, (vh - th) / 2) + "px";
      tip.dataset.side = "center";
      return;
    }
    if (mobile) {
      /* گوشی: کارت پایین صفحه؛ اگر هدف پایین است، بالای صفحه */
      var low = (r.top + r.bottom) / 2 > vh * 0.55;
      if (low) tip.style.top = "12px"; else tip.style.bottom = "12px";
      tip.style.left = (vw - tw) / 2 + "px";
      tip.dataset.side = low ? "top" : "bottom";
      return;
    }
    /* منوی کنار (سمت راست): کارت کنار گزینه بیاید، نه روی بقیه گزینه‌ها */
    if (current.closest(".sidebar") && r.left - pad - gap - tw >= 12) {
      tip.style.left = (r.left - pad - gap - tw) + "px";
      tip.style.top = Math.min(Math.max(8, (r.top + r.bottom) / 2 - th / 2), vh - th - 8) + "px";
      tip.dataset.side = "side";
      return;
    }
    var below = r.bottom + pad + gap + th <= vh - 8 || r.top - pad - gap - th < 8;
    var y = below ? r.bottom + pad + gap : r.top - pad - gap - th;
    y = Math.min(Math.max(8, y), vh - th - 8);
    var x = (r.left + r.right) / 2 - tw / 2;
    x = Math.min(Math.max(12, x), vw - tw - 12);
    tip.style.top = y + "px";
    tip.style.left = x + "px";
    tip.dataset.side = below ? "below" : "above";
  }

  function go(n, dir) {
    if (n < 0) return;
    if (n >= steps.length) { finish(); return; }
    var el = target(steps[n]);
    /* بخشی که روی این صفحه/دستگاه نیست، رد می‌شود */
    if (steps[n].sel && !el) { if (dir < 0 && n === 0) return; go(n + dir, dir || 1); return; }
    idx = n;
    current = el;
    var s = steps[n], last = n === steps.length - 1;
    var shown = steps.filter(function (x) { return !x.sel || target(x); });
    var pos = shown.indexOf(s) + 1;
    root.querySelector(".tour-count").textContent = fa(pos) + " از " + fa(shown.length);
    root.querySelector(".tour-bar span").style.width = Math.round(100 * pos / shown.length) + "%";
    root.querySelector("#tour-title").textContent = s.title || "";
    root.querySelector("#tour-body").textContent = s.body || "";
    var prev = root.querySelector(".tour-prev"), next = root.querySelector(".tour-next"), cta = root.querySelector(".tour-cta");
    prev.hidden = pos <= 1;
    next.textContent = s.next || (last ? "تمام" : "بعدی");
    next.className = "btn sm tour-next " + (s.cta ? "secondary" : "primary");
    cta.hidden = !s.cta;
    if (s.cta) { cta.textContent = s.cta.label; cta.href = s.cta.href; }
    root.querySelector(".tour-skip").hidden = last;
    tip.classList.remove("in");
    if (el) reveal(el);
    place();
    setTimeout(function () { place(); tip.classList.add("in"); (s.cta ? cta : next).focus({ preventScroll: true }); }, el ? 320 : 30);
  }

  /* هدف را جایی می‌آورد که کارت راهنما رویش نیفتد */
  function reveal(el) {
    var r = el.getBoundingClientRect(), vh = window.innerHeight;
    if (window.innerWidth >= 640) {
      if (r.top < 70 || r.bottom > vh - 90) el.scrollIntoView({ block: "center", behavior: "smooth" });
      return;
    }
    if (el.closest(".bottom-nav, .topbar, .sticky-submit")) return;   /* ثابت‌اند؛ اسکرول کمکی نمی‌کند */
    /* گوشی: هدف بالای صفحه، کارت راهنما پایین (نوارهای پایین صفحه رویش نمی‌افتند) */
    var th = tip.offsetHeight || 240;
    if (r.top < 64 || r.bottom > vh - th - 24) window.scrollBy({ top: r.top - 76, behavior: "smooth" });
  }

  function start() {
    if (root) return;
    steps = cfg.steps.slice();
    lastFocus = document.activeElement;
    build();
    document.documentElement.classList.add("touring");
    go(0, 1);
  }

  function finish() {
    remember();
    if (!root) return;
    document.removeEventListener("keydown", onKey, true);
    window.removeEventListener("resize", later);
    window.removeEventListener("scroll", later, true);
    root.classList.add("out");
    var r = root;
    root = null;
    document.documentElement.classList.remove("touring");
    setTimeout(function () { r.remove(); }, 200);
    if (lastFocus && lastFocus.focus) try { lastFocus.focus({ preventScroll: true }); } catch (e) {}
  }

  window.pistonTour = { start: start };

  /* ?tour=1 را از آدرس برمی‌داریم تا با تازه‌کردن صفحه دوباره شروع نشود */
  if (cfg.force) {
    try {
      var u = new URL(location.href);
      u.searchParams.delete("tour");
      history.replaceState(history.state, "", u.pathname + (u.search || "") + u.hash);
    } catch (e) {}
  }
  if (cfg.force || (cfg.auto && !seen())) {
    if (document.readyState === "complete") setTimeout(start, 250);
    else window.addEventListener("load", function () { setTimeout(start, 250); });
  }
})();
