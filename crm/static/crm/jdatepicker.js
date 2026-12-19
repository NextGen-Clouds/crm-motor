/*
 * تقویم شمسی برای همه فیلدهای تاریخ (input.jdate). بدون هیچ کتابخانه بیرونی.
 * با زدن روی فیلد باز می‌شود؛ تاریخ را با رقم فارسی (مثل ۱۴۰۵/۰۹/۲۸) در فیلد می‌نویسد.
 * فیلدی که data-future ندارد، روزهای آینده را غیرفعال نشان می‌دهد (سرور هم همین را چک می‌کند).
 * تبدیل تاریخ: الگوریتم jalaali-js (MIT).
 */
(function () {
  "use strict";

  // ---------- تبدیل شمسی ↔ میلادی ----------
  var BREAKS = [-61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181, 1210, 1635, 2060, 2097, 2192, 2262, 2324, 2394, 2456, 3178];
  function div(a, b) { return ~~(a / b); }
  function mod(a, b) { return a - ~~(a / b) * b; }
  function jalCal(jy) {
    var gy = jy + 621, leapJ = -14, jp = BREAKS[0], jm, jump = 0, n, i;
    for (i = 1; i < BREAKS.length; i += 1) {
      jm = BREAKS[i];
      jump = jm - jp;
      if (jy < jm) break;
      leapJ = leapJ + div(jump, 33) * 8 + div(mod(jump, 33), 4);
      jp = jm;
    }
    n = jy - jp;
    leapJ = leapJ + div(n, 33) * 8 + div(mod(n, 33) + 3, 4);
    if (mod(jump, 33) === 4 && jump - n === 4) leapJ += 1;
    var leapG = div(gy, 4) - div((div(gy, 100) + 1) * 3, 4) - 150;
    var march = 20 + leapJ - leapG;
    if (jump - n < 6) n = n - jump + div(jump + 4, 33) * 33;
    var leap = mod(mod(n + 1, 33) - 1, 4);
    if (leap === -1) leap = 4;
    return { leap: leap, gy: gy, march: march };
  }
  function g2d(gy, gm, gd) {
    var d = div((gy + div(gm - 8, 6) + 100100) * 1461, 4) + div(153 * mod(gm + 9, 12) + 2, 5) + gd - 34840408;
    return d - div(div(gy + 100100 + div(gm - 8, 6), 100) * 3, 4) + 752;
  }
  function d2g(jdn) {
    var j = 4 * jdn + 139361631;
    j = j + div(div(4 * jdn + 183187720, 146097) * 3, 4) * 4 - 3908;
    var i = div(mod(j, 1461), 4) * 5 + 308;
    var gd = div(mod(i, 153), 5) + 1, gm = mod(div(i, 153), 12) + 1;
    return { gy: div(j, 1461) - 100100 + div(8 - gm, 6), gm: gm, gd: gd };
  }
  function j2d(jy, jm, jd) {
    var r = jalCal(jy);
    return g2d(r.gy, 3, r.march) + (jm - 1) * 31 - div(jm, 7) * (jm - 7) + jd - 1;
  }
  function d2j(jdn) {
    var gy = d2g(jdn).gy, jy = gy - 621, r = jalCal(jy), k = jdn - g2d(gy, 3, r.march);
    if (k >= 0) {
      if (k <= 185) return { jy: jy, jm: 1 + div(k, 31), jd: mod(k, 31) + 1 };
      k -= 186;
    } else {
      jy -= 1;
      k += 179;
      if (r.leap === 1) k += 1;
    }
    return { jy: jy, jm: 7 + div(k, 30), jd: mod(k, 30) + 1 };
  }
  function monthLength(jy, jm) {
    if (jm <= 6) return 31;
    if (jm <= 11) return 30;
    return jalCal(jy).leap === 0 ? 30 : 29;
  }
  window.pistonJalali = { j2d: j2d, d2j: d2j, d2g: d2g, g2d: g2d, monthLength: monthLength };

  // ---------- نمایش ----------
  var FA = "۰۱۲۳۴۵۶۷۸۹", AR = "٠١٢٣٤٥٦٧٨٩";
  var MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"];
  var WEEK = ["ش", "ی", "د", "س", "چ", "پ", "ج"];
  function fa(n) { return String(n).replace(/\d/g, function (d) { return FA[d]; }); }
  function two(n) { return n < 10 ? "0" + n : String(n); }
  function format(j) { return fa(j.jy + "/" + two(j.jm) + "/" + two(j.jd)); }
  function todayJdn() { var d = new Date(); return g2d(d.getFullYear(), d.getMonth() + 1, d.getDate()); }
  function parse(value) {
    var v = (value || "").replace(/[۰-۹]/g, function (c) { return FA.indexOf(c); })
                         .replace(/[٠-٩]/g, function (c) { return AR.indexOf(c); });
    var m = v.match(/^\s*(\d{2,4})\s*[\/\-.]\s*(\d{1,2})\s*[\/\-.]\s*(\d{1,2})\s*$/);
    if (!m) return null;
    var y = +m[1], mo = +m[2], d = +m[3];
    if (y < 100) y += 1400;
    if (y < 1300 || y > 1500 || mo < 1 || mo > 12 || d < 1 || d > monthLength(y, mo)) return null;
    return { jy: y, jm: mo, jd: d };
  }
  function weekCol(jdn) {  // ستون هفته از شنبه (۰) تا جمعه (۶)
    var g = d2g(jdn);
    return (new Date(g.gy, g.gm - 1, g.gd).getDay() + 1) % 7;
  }

  var pop = null, veil = null, current = null, view = null;
  var touch = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;

  function close() {
    if (!pop) return;
    pop.remove();
    pop = null;
    if (veil) veil.remove();
    veil = null;
    if (current) current.setAttribute("aria-expanded", "false");
    current = null;
    document.removeEventListener("mousedown", outside, true);
    document.removeEventListener("touchstart", outside, true);
    window.removeEventListener("resize", place);
  }
  function outside(e) {
    // روی پرده پشت تقویم (گوشی) خود پرده با کلیک می‌بندد تا لمس به دکمه زیرش نرسد
    if (pop && !pop.contains(e.target) && e.target !== current && e.target !== veil) close();
  }
  function narrow() { return document.documentElement.clientWidth < 640; }
  function place() {
    if (!pop || !current) return;
    var vw = document.documentElement.clientWidth, vh = window.innerHeight;
    var sheet = narrow();
    pop.classList.toggle("sheet", sheet);
    if (veil) veil.hidden = !sheet;
    if (sheet) {  // گوشی: تقویم از پایین صفحه بالا می‌آید، روی منوی پایین؛ فیلد بالای آن دیده می‌شود
      pop.style.left = pop.style.top = "";
      var hidden = current.getBoundingClientRect().bottom + 12 - (vh - pop.offsetHeight);
      if (hidden > 0) window.scrollBy(0, hidden);
      return;
    }
    var r = current.getBoundingClientRect(), w = pop.offsetWidth, h = pop.offsetHeight;
    var left = Math.min(Math.max(8, r.right - w), vw - w - 8);  // راست‌چین با فیلد
    var top = r.bottom + 6;
    if (top + h > vh - 8 && r.top - h - 6 > 8) top = r.top - h - 6;  // جا نیست: بالای فیلد
    pop.style.left = left + window.scrollX + "px";
    pop.style.top = top + window.scrollY + "px";
  }
  function pick(jdn) {
    var input = current;
    input.value = format(d2j(jdn));
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
    close();
    if (!touch) input.focus();
  }
  function render() {
    var input = current, allowFuture = input.hasAttribute("data-future");
    var today = todayJdn(), chosen = parse(input.value), chosenJdn = chosen ? j2d(chosen.jy, chosen.jm, chosen.jd) : null;
    var first = j2d(view.jy, view.jm, 1), len = monthLength(view.jy, view.jm), lead = weekCol(first);
    var html = '<div class="jdp-head">' +
      '<button type="button" class="jdp-nav" data-step="-1" aria-label="ماه قبل">›</button>' +
      '<b>' + MONTHS[view.jm - 1] + " " + fa(view.jy) + "</b>" +
      '<button type="button" class="jdp-nav" data-step="1" aria-label="ماه بعد">‹</button></div>' +
      '<div class="jdp-week">' + WEEK.map(function (w, i) { return '<span' + (i === 6 ? ' class="fri"' : "") + ">" + w + "</span>"; }).join("") + "</div>" +
      '<div class="jdp-days">';
    for (var i = 0; i < lead; i += 1) html += "<span></span>";
    for (var d = 1; d <= len; d += 1) {
      var jdn = first + d - 1, cls = ["jdp-day"];
      if (jdn === today) cls.push("today");
      if (jdn === chosenJdn) cls.push("on");
      if ((lead + d - 1) % 7 === 6) cls.push("fri");
      var off = !allowFuture && jdn > today;
      html += '<button type="button" class="' + cls.join(" ") + '" data-jdn="' + jdn + '"' + (off ? " disabled" : "") +
        ' aria-label="' + d + " " + MONTHS[view.jm - 1] + " " + view.jy + '">' + fa(d) + "</button>";
    }
    html += '</div><div class="jdp-foot"><button type="button" class="jdp-today">امروز</button>' +
      (input.required ? "" : '<button type="button" class="jdp-clear">پاک کردن</button>') +
      '<button type="button" class="jdp-close">بستن</button></div>';
    pop.innerHTML = html;  // فقط عدد و نام ماه‌های ثابت؛ هیچ ورودی کاربر این‌جا نمی‌آید
    place();
  }
  function open(input) {
    if (current === input && pop) return;
    close();
    current = input;
    var chosen = parse(input.value), t = d2j(todayJdn());
    view = chosen ? { jy: chosen.jy, jm: chosen.jm } : { jy: t.jy, jm: t.jm };
    pop = document.createElement("div");
    pop.className = "jdp";
    pop.setAttribute("role", "dialog");
    pop.setAttribute("aria-label", "انتخاب تاریخ");
    pop.addEventListener("mousedown", function (e) { e.preventDefault(); });  // فیلد فوکوس را از دست ندهد
    pop.addEventListener("click", function (e) {
      var b = e.target.closest("button");
      if (!b || b.disabled) return;
      if (b.dataset.jdn) return pick(+b.dataset.jdn);
      if (b.dataset.step) {
        var m = view.jm + +b.dataset.step;
        view = m < 1 ? { jy: view.jy - 1, jm: 12 } : m > 12 ? { jy: view.jy + 1, jm: 1 } : { jy: view.jy, jm: m };
        return render();
      }
      if (b.classList.contains("jdp-today")) return pick(todayJdn());
      if (b.classList.contains("jdp-clear")) {
        current.value = "";
        current.dispatchEvent(new Event("change", { bubbles: true }));
      }
      close();
    });
    veil = document.createElement("div");
    veil.className = "jdp-veil";
    veil.hidden = true;
    veil.addEventListener("click", close);
    document.body.appendChild(veil);
    document.body.appendChild(pop);
    input.setAttribute("aria-expanded", "true");
    render();
    document.addEventListener("mousedown", outside, true);
    document.addEventListener("touchstart", outside, true);
    window.addEventListener("resize", place);
  }
  function setup(input) {
    if (input.dataset.jdpReady) return;
    input.dataset.jdpReady = "1";
    input.setAttribute("aria-haspopup", "dialog");
    input.setAttribute("aria-expanded", "false");
    input.classList.add("jdp-input");
    if (touch) input.setAttribute("inputmode", "none");  // روی گوشی به جای صفحه‌کلید، تقویم
    input.addEventListener("focus", function () { open(input); });
    input.addEventListener("click", function () { open(input); });
    input.addEventListener("keydown", function (e) {
      if (e.key === "Escape" || e.key === "Tab") close();
    });
    input.addEventListener("input", function () {  // تایپ دستی: تقویم همان ماه را نشان دهد
      var p = parse(input.value);
      if (pop && current === input && p) { view = { jy: p.jy, jm: p.jm }; render(); }
    });
  }
  function init(root) { (root || document).querySelectorAll("input.jdate").forEach(setup); }
  window.pistonDatePicker = { init: init, parse: parse, format: format };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { init(); });
  else init();
})();
