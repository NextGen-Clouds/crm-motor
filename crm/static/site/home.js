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
  const hero = document.querySelector('.hero, .pricing-intro');
  function onScroll() {
    const y = window.scrollY;
    nav.classList.toggle('scrolled', y > 10);
    if (!bar) return;
    const show = y > (hero ? hero.offsetHeight * .7 : 200) && window.innerHeight + y < document.body.scrollHeight - 120;
    bar.classList.toggle('show', show);
    bar.toggleAttribute('inert', !show);
    bar.setAttribute('aria-hidden', !show);
  }
  window.addEventListener('scroll', onScroll, { passive: true });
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
  tabs.forEach((tab, index) => {
    tab.addEventListener('click', () => selectTab(tab));
    tab.addEventListener('keydown', event => {
      const next = { ArrowLeft: index + 1, ArrowRight: index - 1, Home: 0, End: tabs.length - 1 }[event.key];
      if (next === undefined) return;
      event.preventDefault();
      const target = tabs[(next + tabs.length) % tabs.length];
      selectTab(target);
      target.focus();
    });
  });
  selectTab(tabs[0]);
  document.querySelectorAll('[data-screen]').forEach(link => {
    link.addEventListener('click', () => selectTab(document.getElementById('tab-' + link.dataset.screen)));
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
