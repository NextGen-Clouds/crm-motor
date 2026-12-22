(() => {
  // اگر سایت نماد در دسترس نبود، لینک رسمی استعلام را نگه دار.
  const seal = document.querySelector('.enamad img');
  if (seal) {
    const fallback = () => seal.parentElement.classList.add('unavailable');
    seal.addEventListener('error', fallback);
    if (seal.complete && !seal.naturalWidth) fallback();
  }

  const nav = document.getElementById('nav');
  const bar = document.getElementById('mobile-bar');
  // نوار «شروع رایگان» پایین گوشی: همین که دکمه‌های بالای صفحه از دید رفتند می‌آید و تا آخر می‌ماند.
  const cta = document.querySelector('.hero .cta');
  if (bar) document.body.classList.add('has-bar');
  function onScroll() {
    const y = window.scrollY;
    nav.classList.toggle('scrolled', y > 10);
    if (!bar) return;
    const show = cta ? cta.getBoundingClientRect().bottom < nav.offsetHeight : y > 200;
    if (bar.classList.contains('show') === show) return;
    bar.classList.toggle('show', show);
    document.body.classList.toggle('bar-up', show);
    bar.toggleAttribute('inert', !show);
    bar.setAttribute('aria-hidden', !show);
  }
  window.addEventListener('scroll', onScroll, { passive: true });
  if (bar) bar.setAttribute('aria-hidden', 'true');
  onScroll();

  const menu = document.querySelector('.menu-toggle');
  const links = document.getElementById('site-links');
  function closeMenu() {
    menu.setAttribute('aria-expanded', 'false');
  }
  menu.addEventListener('click', () => {
    menu.setAttribute('aria-expanded', menu.getAttribute('aria-expanded') !== 'true');
  });
  document.addEventListener('click', event => {
    if (!menu.contains(event.target)) closeMenu();
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && menu.getAttribute('aria-expanded') === 'true') {
      closeMenu();
      menu.focus();
    }
  });
  document.addEventListener('focusin', event => {
    if (!links.contains(event.target) && !menu.contains(event.target)) closeMenu();
  });

  // دکمه شناور پشتیبانی: بدون جاوااسکریپت به صفحه «تماس» می‌رود.
  const fab = document.querySelector('.support-fab');
  const card = document.getElementById('support-card');
  if (fab && card) {
    const setOpen = open => {
      card.hidden = !open;
      fab.setAttribute('aria-expanded', open);
      fab.classList.add('seen');
    };
    fab.addEventListener('click', event => { event.preventDefault(); setOpen(card.hidden); });
    card.querySelector('[data-support-close]').addEventListener('click', () => { setOpen(false); fab.focus(); });
    document.addEventListener('click', event => {
      if (!card.hidden && !card.contains(event.target) && !fab.contains(event.target)) setOpen(false);
    });
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape' && !card.hidden) { setOpen(false); fab.focus(); }
    });
  }

  const calm = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // کارت کار نمونه روی عکس: وضعیت خودش جلو می‌رود و پیامک «آماده تحویل» می‌رود (مثل برنامه واقعی).
  const live = document.querySelector('[data-live-status]');
  const sms = document.querySelector('[data-live-sms]');
  if (live && !calm) {
    const steps = [['پذیرش شد', 'st-received'], ['در حال تعمیر', 'st-progress'], ['آماده تحویل', 'st-ready'], ['تحویل شد', 'st-done']];
    let step = 1;
    setInterval(() => {
      if (document.hidden) return;
      step = (step + 1) % steps.length;
      live.textContent = steps[step][0];
      live.className = 'sample-status ' + steps[step][1];
      live.classList.add('bump');
      if (sms) sms.classList.toggle('show', step === 2);
    }, 2600);
  }

  // روی گوشی اول هشت امکان دیده می‌شود؛ بقیه با یک دکمه.
  const more = document.querySelector('[data-more]');
  if (more) {
    const list = more.previousElementSibling;
    list.classList.add('short');
    more.hidden = false;
    more.addEventListener('click', () => { list.classList.remove('short'); more.hidden = true; });
  }

  // بخش‌ها هنگام پیمایش آرام ظاهر می‌شوند (بدون جاوااسکریپت یا با «کاهش حرکت»، همه از اول پیداست).
  if (!calm && 'IntersectionObserver' in window) {
    const items = document.querySelectorAll('.feature, .step, .lessons, .vs-row, .app-band, .price-box, .t-grid, .help-banner, .final-card');
    if (items.length) {
      document.documentElement.classList.add('rv-on');
      const show = new IntersectionObserver(entries => entries.forEach(entry => {
        if (entry.isIntersecting) { entry.target.classList.add('in'); show.unobserve(entry.target); }
      }), { rootMargin: '0px 0px -8% 0px' });
      items.forEach(item => {
        const index = Array.prototype.indexOf.call(item.parentElement.children, item);
        item.style.transitionDelay = (index % 3) * 90 + 'ms';
        item.classList.add('rv');
        show.observe(item);
      });
    }
  }

  // ترتیب پیمایش کلیدهای جهت‌نما مطابق چینش راست به چپ است.
  const tabs = Array.from(document.querySelectorAll('[data-tour] [role=tab]'));
  if (!tabs.length) return;
  function selectTab(selected) {
    tabs.forEach(tab => {
      const active = tab === selected;
      tab.tabIndex = active ? 0 : -1;
      tab.setAttribute('aria-selected', active);
      document.getElementById(tab.getAttribute('aria-controls')).classList.toggle('on', active);
    });
  }
  // پیش‌نمایش خودش ورق می‌خورد (مثل استوری)؛ با اولین انتخاب دستی، ماوس روی آن، یا بیرون از دید، می‌ایستد.
  const tour = document.querySelector('[data-tour]');
  const STEP = 5500;
  let auto = !calm, seen = false, hovering = false, timer = null;
  function play() {
    clearTimeout(timer);
    tabs.forEach(tab => tab.classList.remove('playing'));
    if (!auto || !seen || hovering || document.hidden) return;
    const current = tabs.find(tab => tab.getAttribute('aria-selected') === 'true') || tabs[0];
    void current.offsetWidth;  // انیمیشن نوار پیشرفت از اول
    current.classList.add('playing');
    timer = setTimeout(() => {
      selectTab(tabs[(tabs.indexOf(current) + 1) % tabs.length]);
      play();
    }, STEP);
  }
  function takeOver() { auto = false; play(); }
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(entries => {
      seen = entries[0].isIntersecting;
      if (seen) tour.querySelectorAll('img').forEach(img => { img.loading = 'eager'; });  // عوض کردن تب معطل عکس نماند
      play();
    }, { threshold: .35 }).observe(tour);
  }
  tour.addEventListener('pointerenter', event => { if (event.pointerType === 'mouse') { hovering = true; play(); } });
  tour.addEventListener('pointerleave', () => { hovering = false; play(); });
  document.addEventListener('visibilitychange', play);

  tabs.forEach((tab, index) => {
    tab.addEventListener('click', () => { takeOver(); selectTab(tab); });
    tab.addEventListener('keydown', event => {
      const next = { ArrowLeft: index + 1, ArrowRight: index - 1, Home: 0, End: tabs.length - 1 }[event.key];
      if (next === undefined) return;
      event.preventDefault();
      takeOver();
      const target = tabs[(next + tabs.length) % tabs.length];
      selectTab(target);
      target.focus();
    });
  });
  selectTab(tabs[0]);
  document.querySelectorAll('[data-screen]').forEach(link => {
    link.addEventListener('click', () => { takeOver(); selectTab(document.getElementById('tab-' + link.dataset.screen)); });
  });

  // روی مرورگرهای قدیمی، پیوند مستقیماً بخش آموزش را باز می‌کند.
  const dialog = document.getElementById('walkthrough');
  const clip = document.querySelector('.lesson video');
  if (clip && typeof dialog.showModal === 'function') {
    const player = dialog.querySelector('video');
    document.querySelector('[data-watch]').addEventListener('click', event => {
      event.preventDefault();
      document.querySelectorAll('.lesson video').forEach(video => video.pause());
      player.poster = clip.poster;
      player.src = clip.querySelector('source').src;
      dialog.showModal();
      player.play().catch(() => { /* پخش دستی با دکمهٔ خود ویدیو */ });
    });
    dialog.addEventListener('close', () => player.pause());
    dialog.addEventListener('click', event => {
      if (event.target === dialog) dialog.close();
    });
  }
})();
