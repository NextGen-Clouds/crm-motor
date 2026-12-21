/* اسکن بارکد و QR با دوربین گوشی.
   از BarcodeDetector خود مرورگر استفاده می‌کند؛ اگر نبود (آیفون)، کتابخانه zxing همان لحظه از سرور خودمان می‌آید.
   دکمه‌ها: data-scan="go" (هر چه بود بازش کن) | data-scan="#شناسه" (در این فیلد بنویس)
   از کد: pistonScan({ title, many, onCode: (متن) => ({ ok, text }) | false }) */
(function () {
  "use strict";
  var LIB = document.currentScript.dataset.lib, SCAN_URL = document.currentScript.dataset.url;
  var FORMATS = ["qr_code", "ean_13", "ean_8", "upc_a", "upc_e", "code_128", "code_39", "itf"];
  var box, open = null;

  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; }

  function beep(ok) {
    if (navigator.vibrate) navigator.vibrate(ok ? 45 : [60, 60, 60]);
    try {
      var A = window.AudioContext || window.webkitAudioContext, ctx = beep.ctx || (beep.ctx = new A());
      var o = ctx.createOscillator(), g = ctx.createGain();
      o.frequency.value = ok ? 1250 : 330; g.gain.value = 0.05;
      o.connect(g); g.connect(ctx.destination); o.start(); o.stop(ctx.currentTime + (ok ? 0.09 : 0.2));
    } catch (e) { /* بدون صدا هم کار می‌کند */ }
  }

  function loadLib() {
    return loadLib.p || (loadLib.p = new Promise(function (resolve, reject) {
      var s = el("script"); s.src = LIB;
      s.onload = function () { resolve(window.ZXing); };
      s.onerror = function () { loadLib.p = null; reject(new Error("lib")); };
      document.head.appendChild(s);
    }));
  }

  async function makeReader() {
    if ("BarcodeDetector" in window) {
      try {
        var have = await window.BarcodeDetector.getSupportedFormats();
        var use = FORMATS.filter(function (f) { return have.indexOf(f) >= 0; });
        if (use.indexOf("qr_code") >= 0 && use.indexOf("ean_13") >= 0) {
          var d = new window.BarcodeDetector({ formats: use });
          return async function (video) { var r = await d.detect(video); return r.length ? { text: r[0].rawValue, qr: r[0].format === "qr_code" } : null; };
        }
      } catch (e) { /* برو سراغ کتابخانه */ }
    }
    var Z = await loadLib(), F = Z.BarcodeFormat, hints = new Map();
    hints.set(Z.DecodeHintType.POSSIBLE_FORMATS, [F.QR_CODE, F.EAN_13, F.EAN_8, F.UPC_A, F.UPC_E, F.CODE_128, F.CODE_39, F.ITF]);
    hints.set(Z.DecodeHintType.TRY_HARDER, true);
    var reader = new Z.MultiFormatReader(), canvas = el("canvas");
    reader.setHints(hints);
    return async function (video) {
      /* فقط قاب وسط تصویر، کوچک‌شده: سریع‌تر و دقیق‌تر */
      var side = Math.min(video.videoWidth, video.videoHeight) * 0.8;
      var w = Math.min(video.videoWidth, side * 1.35), h = side, k = Math.min(1, 800 / w);
      canvas.width = Math.round(w * k); canvas.height = Math.round(h * k);
      canvas.getContext("2d", { willReadFrequently: true })
        .drawImage(video, (video.videoWidth - w) / 2, (video.videoHeight - h) / 2, w, h, 0, 0, canvas.width, canvas.height);
      try {
        var r = reader.decodeWithState(new Z.BinaryBitmap(new Z.HybridBinarizer(new Z.HTMLCanvasElementLuminanceSource(canvas))));
        return { text: r.getText(), qr: r.getBarcodeFormat() === F.QR_CODE };
      } catch (e) { return null; }
    };
  }

  function build() {
    box = el("div", "scan-box"); box.hidden = true;
    box.setAttribute("role", "dialog"); box.setAttribute("aria-modal", "true"); box.setAttribute("aria-label", "اسکن با دوربین");
    box.innerHTML = '<video playsinline muted></video><div class="scan-frame" aria-hidden="true"><i></i></div>' +
      '<div class="scan-top"><b></b><button type="button" class="scan-close" aria-label="بستن">✕</button></div>' +
      '<div class="scan-bottom"><p class="scan-msg" role="status" aria-live="polite"></p>' +
      '<form class="scan-manual"><input type="text" aria-label="کد را دستی بنویسید" placeholder="یا کد را این‌جا بنویسید" autocomplete="off" dir="ltr"><button type="submit" class="btn primary">تأیید</button></form>' +
      '<button type="button" class="btn secondary sm scan-torch" hidden>چراغ قوه</button></div>';
    document.body.appendChild(box);
    box.querySelector(".scan-close").addEventListener("click", close);
    box.querySelector(".scan-manual").addEventListener("submit", function (e) {
      e.preventDefault(); e.stopPropagation();
      var i = this.querySelector("input"), v = i.value.trim();
      if (v) { i.value = ""; got(v); }
    });
    box.querySelector(".scan-torch").addEventListener("click", function () {
      if (!open || !open.track) return;
      open.torch = !open.torch;
      open.track.applyConstraints({ advanced: [{ torch: open.torch }] }).catch(function () {});
    });
    document.addEventListener("keydown", function (e) {
      if (!open) return;
      if (e.key === "Escape") close();
      if (e.key === "Tab") {  /* تمرکز داخل همین پنجره بماند */
        var f = Array.prototype.filter.call(box.querySelectorAll("button, input"), function (x) { return !x.hidden; });
        var first = f[0], last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    });
    window.addEventListener("pagehide", close);
    document.addEventListener("visibilitychange", function () { if (document.hidden) close(); });
  }

  function say(text, tone) {
    var m = box.querySelector(".scan-msg");
    m.textContent = text; m.className = "scan-msg" + (tone ? " " + tone : "");
  }

  function got(text) {
    if (!open) return;
    var me = open, out = me.o.onCode(text) || {};
    beep(out.ok !== false);
    if (out.text) say(out.text, out.ok === false ? "bad" : "good");
    if (!me.o.many && out.ok !== false) close();
  }

  function close() {
    if (!open) return;
    var me = open; open = null;
    if (me.stream) me.stream.getTracks().forEach(function (t) { t.stop(); });
    var v = box.querySelector("video"); v.srcObject = null;
    box.hidden = true; document.documentElement.classList.remove("scanning");
    if (me.back && me.back.focus) me.back.focus();
    if (me.o.onClose) me.o.onClose();
  }

  async function start(o) {
    if (!box) build();
    if (open) close();
    var me = open = { o: o, back: document.activeElement, last: "", lastAt: 0, seen: 0 };
    box.querySelector(".scan-top b").textContent = o.title || "اسکن با دوربین";
    box.querySelector(".scan-torch").hidden = true;
    box.classList.remove("no-cam");
    box.hidden = false; document.documentElement.classList.add("scanning");
    box.querySelector(".scan-close").focus();
    say("دوربین را روی کد بگیرید");
    var video = box.querySelector("video");
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) { box.classList.add("no-cam"); say("این مرورگر به دوربین دسترسی ندارد؛ کد را بنویسید.", "bad"); return; }
    try {
      var parts = await Promise.all([
        navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } } }),
        makeReader(),
      ]);
      if (open !== me) { parts[0].getTracks().forEach(function (t) { t.stop(); }); return; }
      me.stream = parts[0]; me.track = me.stream.getVideoTracks()[0];
      video.srcObject = me.stream;
      await video.play();
      var caps = me.track.getCapabilities ? me.track.getCapabilities() : {};
      if (caps.torch) box.querySelector(".scan-torch").hidden = false;
      loop(me, video, parts[1]);
    } catch (e) {
      if (open !== me) return;
      if (me.stream) me.stream.getTracks().forEach(function (t) { t.stop(); });
      box.classList.add("no-cam");
      say(e && e.name === "NotAllowedError" ? "اجازه دوربین داده نشد. از تنظیمات مرورگر روشنش کنید، یا کد را بنویسید."
        : e && e.message === "lib" ? "اینترنت قطع است؛ کد را بنویسید." : "دوربین باز نشد؛ کد را بنویسید.", "bad");
    }
  }

  async function loop(me, video, read) {
    while (open === me) {
      var hit = null;
      if (video.readyState >= 2 && video.videoWidth) { try { hit = await read(video); } catch (e) { hit = null; } }
      if (open !== me) return;
      var now = Date.now();
      if (hit && hit.text) {
        /* بارکد خطی گاهی یک رقم اشتباه خوانده می‌شود: دو بار پشت سر هم یکی باشد. QR خودش تصحیح خطا دارد */
        me.seen = hit.text === me.cand ? me.seen + 1 : 1;
        me.cand = hit.text;
        var again = hit.text === me.last && now - me.lastAt < 1800;
        if (again) me.lastAt = now - 600;
        else if (hit.qr || me.seen >= 2) { me.last = hit.text; me.lastAt = now; me.seen = 0; got(hit.text); }
      }
      await new Promise(function (r) { setTimeout(r, 110); });
    }
  }

  window.pistonScan = start;
  /* مقایسه بارکد: رقم فارسی و انگلیسی یکی است و UPC دوازده‌رقمی همان EAN سیزده‌رقمی با صفر اول است */
  var en = function (s) {
    return String(s || "").replace(/[۰-۹]/g, function (c) { return "۰۱۲۳۴۵۶۷۸۹".indexOf(c); }).replace(/[٠-٩]/g, function (c) { return "٠١٢٣٤٥٦٧٨٩".indexOf(c); });
  };
  var norm = function (s) { var c = en(s).trim().toLowerCase(); return /^\d{12}$/.test(c) ? "0" + c : c; };
  window.pistonCode = { en: en, find: function (list, code, of) {
    var c = norm(code);
    return c ? Array.prototype.find.call(list, function (x) { return of(x) && norm(of(x)) === c; }) : undefined;
  } };

  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-scan]");
    if (!b) return;
    e.preventDefault();
    var to = b.dataset.scan;
    if (to === "go") {
      start({ title: b.dataset.scanTitle || "برچسب موتور، رسید یا بارکد قطعه", onCode: function (t) { location.href = SCAN_URL + "?c=" + encodeURIComponent(t); } });
      return;
    }
    var input = document.querySelector(to);
    if (!input) return;
    start({ title: b.dataset.scanTitle || "بارکد قطعه", onCode: function (t) {
      input.value = t;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      if (b.dataset.scanSubmit !== undefined && input.form) input.form.requestSubmit();
    } });
  });
})();
