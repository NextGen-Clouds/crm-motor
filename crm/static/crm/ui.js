/* روانی برنامه: نوار پیشرفت رفتن به صفحه بعد، و جلوگیری از دو بار زدن دکمه‌های ثبت. بدون این فایل هم همه چیز کار می‌کند. */
(function () {
  "use strict";
  var bar = document.createElement("div");
  bar.className = "nav-progress";
  bar.setAttribute("aria-hidden", "true");
  document.body.appendChild(bar);
  var timer;
  function start() {
    bar.classList.add("on");
    clearTimeout(timer);
    timer = setTimeout(stop, 12000);  // دانلود یا لغو: خودش جمع شود
  }
  function stop() {
    clearTimeout(timer);
    bar.classList.remove("on");
    document.querySelectorAll(".is-busy").forEach(function (b) { b.classList.remove("is-busy"); b.removeAttribute("aria-busy"); });
    document.querySelectorAll("form[data-sent]").forEach(function (f) { delete f.dataset.sent; });
  }

  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[href]");
    if (!a || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    if (a.target && a.target !== "_self" || a.hasAttribute("download")) return;
    var url;
    try { url = new URL(a.href, location.href); } catch (err) { return; }
    if (url.origin !== location.origin || /\.(xlsx|csv|zip|sqlite3|apk|pdf)$|[?&]download=/.test(url.href)) return;
    if (url.pathname === location.pathname && url.search === location.search && url.hash) return;
    start();
  });

  document.addEventListener("submit", function (e) {
    var form = e.target, btn = e.submitter;
    if (e.defaultPrevented) return;
    if (form.dataset.sent) { e.preventDefault(); return; }  // بار دوم: همان فرم دوباره نرود
    if (form.target && form.target !== "_self") return;
    form.dataset.sent = "1";
    start();
    if (btn && btn.classList.contains("btn")) {
      btn.classList.add("is-busy");
      btn.setAttribute("aria-busy", "true");
    }
  });

  /* کپی لینک، و ثبت «پیامک رفت» وقتی پیامک از گوشی خود تعمیرگاه فرستاده می‌شود */
  document.addEventListener("click", function (e) {
    var c = e.target.closest && e.target.closest("[data-copy]");
    if (c) {
      var span = c.querySelector("span"), was = span && span.textContent;
      var done = function () { if (span && was !== "کپی شد ✔") { span.textContent = "کپی شد ✔"; setTimeout(function () { span.textContent = was; }, 1800); } };
      if (navigator.clipboard) navigator.clipboard.writeText(c.dataset.copy).then(done, function () { prompt("لینک:", c.dataset.copy); });
      else prompt("لینک:", c.dataset.copy);
      return;
    }
    var p = e.target.closest && e.target.closest("a[data-pickup]"), token = document.querySelector("[name=csrfmiddlewaretoken]");
    if (p && token) {
      fetch(p.dataset.pickup, { method: "POST", keepalive: true, headers: { "X-CSRFToken": token.value, "X-Requested-With": "fetch" } }).catch(function () {});
    }
  });

  window.addEventListener("pageshow", stop);  // برگشت با دکمه «قبلی»: دکمه‌ها دوباره آماده

  document.querySelectorAll(".nav-item.active, .bottom-nav a.active").forEach(function (a) { a.setAttribute("aria-current", "page"); });
})();
