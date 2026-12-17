(() => {
  const name = document.getElementById('id_shop_name');
  const slug = document.getElementById('id_slug');
  const domain = document.getElementById('domain').textContent;
  const status = document.getElementById('slug-status');
  const previewName = document.getElementById('preview-name');
  const previewHost = document.getElementById('preview-host');
  const password = document.getElementById('id_password');
  const toggle = document.querySelector('.show-password');
  let timer;
  let revision = 0;

  function preview() {
    previewName.textContent = name.value.trim() || 'رضا موتور';
    previewHost.textContent = (slug.value.trim() || 'rezamotor') + domain;
  }
  function feedback(text, state = '') {
    status.textContent = text;
    status.className = 'hint ' + state;
  }
  function checkAddress() {
    clearTimeout(timer);
    const current = ++revision;
    const value = slug.value.toLowerCase().replace(/[۰-۹٠-٩]/g, c => String(c.charCodeAt(0) % 16));
    if (slug.value !== value) {
      const cursor = slug.selectionStart;
      slug.value = value;
      slug.setSelectionRange(cursor, cursor);
    }
    preview();
    document.getElementById('slug-errors').textContent = '';
    slug.removeAttribute('aria-invalid');
    feedback('');
    if (!value) return;
    if (!/^[a-z0-9][a-z0-9-]{1,28}[a-z0-9]$/.test(value)) {
      if (value.length >= 3) feedback('از حروف انگلیسی و عدد استفاده کنید. خط تیره فقط در وسط آدرس مجاز است.', 'no');
      return;
    }
    timer = setTimeout(async () => {
      feedback('در حال بررسی آدرس…');
      try {
        const response = await fetch('/register/check/?slug=' + encodeURIComponent(value), { cache: 'no-store' });
        if (!response.ok) throw new Error();
        const data = await response.json();
        if (revision !== current) return;
        feedback(data.ok ? 'این آدرس آزاد است.' : data.error, data.ok ? 'ok' : 'no');
      } catch {
        if (revision === current) feedback('آدرس هنگام ثبت‌نام بررسی می‌شود.');
      }
    }, 350);
  }

  name.addEventListener('input', preview);
  slug.addEventListener('input', checkAddress);
  preview();
  toggle.hidden = false;
  toggle.addEventListener('click', () => {
    const show = password.type === 'password';
    password.type = show ? 'text' : 'password';
    toggle.setAttribute('aria-pressed', String(show));
  });
  const firstError = document.querySelector('.form-card [aria-invalid=true]');
  if (firstError) firstError.focus();
})();
