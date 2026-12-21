/* یادداشت صوتی کارت کار: دکمه را نگه دارید و حرف بزنید (یا یک بار بزنید تا شروع شود و دوباره بزنید تا تمام شود). */
(function () {
  "use strict";
  var fa = function (n) { return String(n).replace(/\d/g, function (d) { return "۰۱۲۳۴۵۶۷۸۹"[d]; }); };
  var clock = function (s) { s = Math.max(0, Math.round(s)); return fa(Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0")); };

  /* ---------- پخش ---------- */
  var audio = null, active = null;
  function reset() {
    if (!active) return;
    active.classList.remove("playing");
    active.querySelector(".bar span").style.width = "0";
    active.querySelector(".v-play").setAttribute("aria-label", "پخش");
    active.querySelector("time").textContent = clock(active.dataset.seconds);
    active = null;
  }
  document.querySelectorAll(".voice").forEach(function (row) {
    row.querySelector(".v-play").addEventListener("click", function () {
      if (active === row) { audio.pause(); reset(); return; }
      if (audio) audio.pause();
      reset();
      audio = new Audio(row.dataset.src); active = row;
      row.classList.add("playing");
      row.querySelector(".v-play").setAttribute("aria-label", "توقف");
      var total = Number(row.dataset.seconds) || 1;
      audio.addEventListener("timeupdate", function () {
        if (active !== row) return;
        row.querySelector(".bar span").style.width = Math.min(100, 100 * audio.currentTime / total) + "%";
        row.querySelector("time").textContent = clock(audio.currentTime);
      });
      audio.addEventListener("ended", reset);
      audio.addEventListener("error", function () { reset(); row.querySelector("time").textContent = "پخش نشد"; });
      audio.play().catch(function () { reset(); });
    });
  });

  /* ---------- ضبط ---------- */
  var form = document.getElementById("voice-form");
  if (!form) return;
  var btn = document.getElementById("voice-rec"), msg = document.getElementById("voice-msg"), cancel = document.getElementById("voice-cancel");
  var MAX = 180, HOLD = 450, idle = msg.textContent;
  var rec = null, chunks = [], stream = null, t0 = 0, timer = null, held = false, downAt = 0, drop = false, starting = false;

  if (!window.MediaRecorder || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    btn.disabled = true; msg.textContent = "این مرورگر ضبط صدا ندارد.";
    return;
  }
  function type() {
    return ["audio/mp4;codecs=mp4a.40.2", "audio/mp4", "audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus"]
      .find(function (t) { return MediaRecorder.isTypeSupported(t); }) || "";
  }
  function off() {
    clearInterval(timer);
    if (stream) stream.getTracks().forEach(function (t) { t.stop(); });
    stream = null; rec = null; starting = false;
    btn.classList.remove("on"); btn.setAttribute("aria-pressed", "false"); cancel.hidden = true;
  }
  async function begin() {
    if (rec || starting) return;
    starting = true; drop = false; chunks = [];
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }); }
    catch (e) { off(); msg.textContent = "اجازه میکروفون داده نشد؛ از تنظیمات مرورگر روشنش کنید."; return; }
    var t = type();
    rec = new MediaRecorder(stream, t ? { mimeType: t, audioBitsPerSecond: 32000 } : undefined);
    rec.ondataavailable = function (e) { if (e.data.size) chunks.push(e.data); };
    rec.onstop = function () { var s = (Date.now() - t0) / 1000, m = rec && rec.mimeType || t; off(); send(s, m); };
    rec.start(); t0 = Date.now(); starting = false;
    btn.classList.add("on"); btn.setAttribute("aria-pressed", "true"); cancel.hidden = false;
    var tick = function () {
      var s = (Date.now() - t0) / 1000;
      msg.textContent = "در حال ضبط " + clock(s) + (held ? " · رها کنید تا ذخیره شود" : " · برای ذخیره دوباره بزنید");
      if (s >= MAX) end();
    };
    tick(); timer = setInterval(tick, 250);
  }
  function end() { if (rec && rec.state !== "inactive") rec.stop(); }
  async function send(seconds, mime) {
    if (drop) { msg.textContent = idle; return; }
    if (seconds < 0.8 || !chunks.length) { msg.textContent = "خیلی کوتاه بود؛ دکمه را نگه دارید و حرف بزنید."; return; }
    msg.textContent = "در حال ذخیره…"; btn.disabled = true;
    var ext = mime.indexOf("mp4") >= 0 ? "m4a" : mime.indexOf("ogg") >= 0 ? "ogg" : "webm";
    var data = new FormData(form);
    data.append("audio", new Blob(chunks, { type: mime }), "voice." + ext);
    data.append("seconds", String(Math.max(1, Math.round(seconds))));
    try {
      /* redirect دنبال نمی‌شود تا پیام «ذخیره شد / نشد» در بارگذاری دوباره همین صفحه دیده شود */
      var res = await fetch(form.action, { method: "POST", body: data, redirect: "manual" });
      if (res.type !== "opaqueredirect" && !res.ok) throw new Error(res.status);
      location.hash = "voices"; location.reload();
    } catch (e) { btn.disabled = false; msg.textContent = "ذخیره نشد. اینترنت را بررسی کنید و دوباره بگویید."; }
  }
  btn.addEventListener("pointerdown", function (e) {
    if (e.button) return;
    e.preventDefault();
    if (rec) { end(); downAt = 0; return; }      // حالت «یک بار بزن»: ضربه دوم = پایان
    downAt = Date.now(); held = true; begin();
  });
  function up() {
    if (!downAt) return;
    var long = Date.now() - downAt > HOLD;
    downAt = 0; held = false;
    if (long && rec) end();                       // نگه داشته بود؛ رها شد = پایان
  }
  window.addEventListener("pointerup", up);
  window.addEventListener("pointercancel", up);
  btn.addEventListener("click", function (e) { if (e.detail === 0) { held = false; rec ? end() : begin(); } });  // صفحه‌کلید
  btn.addEventListener("contextmenu", function (e) { e.preventDefault(); });
  cancel.addEventListener("click", function () { drop = true; end(); });
  window.addEventListener("pagehide", function () { drop = true; end(); });
})();
