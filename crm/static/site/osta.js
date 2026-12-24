(() => {
  'use strict';
  const chat = document.getElementById('osta');
  // Without native dialog or JS the original link still opens /contact/.
  if (!chat || !chat.showModal || !window.PistonOsta) return;
  const cfg = JSON.parse(document.getElementById('osta-options').textContent);
  const launch = document.getElementById('osta-launch');
  const log = chat.querySelector('[role=log]');
  const form = chat.querySelector('form');
  const input = form.querySelector('input[type=text]');
  const number = n => new Intl.NumberFormat('fa-IR').format(n);
  const trial = cfg.trial ? 'از روز ثبت‌نام، ' + number(cfg.trial) + ' روز اول رایگانه.' : '';
  const plans = cfg.plans.map(([months, price]) => number(months) + ' ماه، ' + number(price) + ' تومان').join('\n');
  const demo = cfg.demo ? 'دمو بدون نصب و ثبت‌نام باز می‌شه. برای تمرین، اطلاعات واقعی مشتری رو وارد نکن.'
    : 'دموی زنده فعلاً در دسترس نیست. از راهنما شروع کن یا با پشتیبانی تماس بگیر.';
  const signup = cfg.signup ? 'برای اولین بار از فرم ثبت‌نام آدرس تعمیرگاهت رو بساز. ' + trial +
    '\nقبلاً حساب ساختی؟ از «ورود» برو، دوباره ثبت‌نام نکن.' : 'ثبت‌نام آنلاین فعلاً بسته است. برای راه‌اندازی با پشتیبانی تماس بگیر.';
  const links = {
    demo: ['امتحان دمو', '/demo/'], signup: ['ثبت‌نام تعمیرگاه', '/register/'], access: ['ورود به پیستون', '/login/'],
    price: ['دیدن تعرفه‌ها', '/pricing/'], install: ['صفحهٔ اندروید', '/app/'], guide: ['راهنمای برنامه', '/guide/'],
    intake: ['راهنمای کارت کار', '/guide/job-card/'], reminder: ['راهنمای یادآوری', '/guide/service-reminder-sms/'],
    money: ['راهنمای حسابداری', '/guide/shop-accounting/'],
  };
  const labels = {
    demo: ['امتحان دمو', 'play'], install: ['نصب روی گوشی', 'phone'], shortcut: ['میان‌بر گوشی', 'plus'],
    access: ['مشکل ورود', 'store'], price: ['قیمت اشتراک', 'wallet'], staff: ['دسترسی شاگرد', 'users'],
    intake: ['پذیرش موتور', 'wrench'], signup: ['ثبت‌نام', 'plus'], sms: ['هزینهٔ پیامک', 'message'],
    approval: ['تأیید هزینه', 'check-circle'], support: ['پشتیبانی', 'headset'], reminder: ['یادآوری سرویس', 'bell'],
    renew: ['تمدید اشتراک', 'undo'], hello: ['سؤال‌های دیگه', 'message'], history: ['سوابق موتور', 'wrench'],
    booking: ['نوبت آنلاین', 'check-circle'], parts: ['انبار قطعه', 'store'], status: ['پیگیری کار', 'message'],
  };
  const start = ({
    site_login: ['access', 'support', 'shortcut', 'demo', 'price', 'signup'],
    site_pricing: ['price', 'sms', 'renew', 'demo', 'signup', 'access'],
    site_register: ['signup', 'access', 'demo', 'price', 'install', 'support'],
  })[cfg.page] || ['demo', 'install', 'price', 'access', 'reminder', 'staff'];
  const greeting = cfg.page === 'site_login' ? 'سلام اوستا! آدرس تعمیرگاهت یادت رفته یا موقع ورود مشکلی داری؟'
    : 'سلام اوستا! می‌خوای پیستون رو امتحان کنی یا برای کار باهاش کمک می‌خوای؟';
  // Static, reviewed answers only. Neither user input nor the optional model supplies HTML or URLs.
  const answers = {
    hello: [greeting, [], start],
    demo: [demo, cfg.demo ? ['demo'] : ['guide'], ['intake', 'signup', 'price']],
    install: ['روی گوشی و کامپیوتر، پیستون توی مرورگر باز می‌شه. نصب لازم نیست. برای وضعیت نسخهٔ اندروید، صفحهٔ اندروید رو ببین.', ['demo', 'install'], ['shortcut', 'access']],
    shortcut: ['آدرس تعمیرگاه خودت رو باز کن. در کروم اندروید، سه‌نقطه و در سافاری آیفون، اشتراک‌گذاری رو بزن. بعد «افزودن به صفحهٔ اصلی» رو انتخاب کن.', ['access'], ['install']],
    price: [[plans || 'مبلغ‌های فعلی اشتراک رو در صفحهٔ تعرفه ببین.', trial, 'اعتبار پیامک جداست.'].filter(Boolean).join('\n'), ['price', 'signup'], ['sms', 'renew']],
    access: ['اگه ثبت‌نام کردی، دوباره تعمیرگاه نساز. در صفحهٔ ورود، آدرس تعمیرگاه یا شمارهٔ موبایل مدیر رو وارد کن. اگه رمز پذیرفته نشد یا سایتت باز نشد، با پشتیبانی تماس بگیر. رمزت رو اینجا ننویس.', ['access'], ['support', 'shortcut']],
    signup: [signup, ['signup', 'access'], ['support', 'price']],
    renew: ['مدیر از بخش «اشتراک» داخل برنامه مدت رو انتخاب می‌کنه و روش‌های پرداخت موجود رو می‌بینه. با پایان اشتراک دسترسی محدود می‌شه و اطلاعات تعمیرگاه باقی می‌مونه.', ['access', 'price'], ['support']],
    sms: ['ارسال خودکار از اعتبار کیف پول پیامک تعمیرگاه کم می‌کنه. از داخل برنامه شارژش کن. بدون اعتبار، می‌تونی متن آماده رو از گوشی خودت بفرستی.' + (cfg.smsUnit ? '\nهر پیامک ' + number(cfg.smsUnit) + ' تومان.' : ''), ['price'], ['reminder', 'status']],
    reminder: ['موقع ثبت سرویس، موعد بعدی رو مشخص کن. با فعال بودن ارسال خودکار و اعتبار کافی، پیستون خودش به مشتری پیامک می‌ده. ثبت کد موقع برگشت به پیگیری بازگشت کمک می‌کنه و به‌تنهایی نشونهٔ خواندن پیامک نیست.', ['reminder'], ['sms', 'history']],
    staff: ['شاگرد فقط کارها و سهم خودش رو می‌بینه. شمارهٔ مشتری‌ها، صندوق، سود و قیمت خرید براش نمایش داده نمی‌شه. برای مسئول پذیرش می‌تونی دسترسی‌ها رو تعیین کنی.', ['guide'], ['price', 'intake']],
    intake: ['«پذیرش موتور» رو بزن. موبایل مشتری، مدل موتور و مشکل رو وارد کن. خط و خش و وسایل همراه رو هم موقع تحویل گرفتن ثبت کن. برای تمرین در دمو فقط اطلاعات ساختگی بزن.', ['demo', 'intake'], ['approval', 'history']],
    approval: ['قیمت قطعه و اجرت رو در کارت کار ثبت کن. مشتری برآورد رو توی لینک کار می‌بینه و قبل از شروع تعمیر می‌تونه تأییدش کنه.', ['intake'], ['status', 'sms']],
    status: ['مشتری می‌تونه از لینک پیگیری، وضعیت کار رو ببینه. با فعال بودن پیامک و اعتبار کافی، موقع آماده شدن موتور هم براش پیام می‌ره.', ['intake'], ['approval', 'sms']],
    history: ['با پلاک یا موبایل در برنامه جست‌وجو کن و سوابق موتور رو باز کن. برای فهمیدن روغن یا قطعهٔ قبلی، آخرین کارت کار رو ببین.', ['guide'], ['intake', 'reminder']],
    parts: ['توی انبار، قطعه و حداقل موجودی رو مشخص کن. موقع خرید، ورودش و موقع فروش یا مصرف در کارت کار، خروجش ثبت می‌شه. فهرست کسری‌ها رو قبل از خرید ببین.', ['guide'], ['intake']],
    money: ['مدیر می‌تونه صندوق آخر شب و گزارش سود ماهانه رو داخل حساب تعمیرگاه ببینه. من به عددهای تعمیرگاه دسترسی ندارم.', ['money'], ['staff']],
    booking: ['لینک نوبت تعمیرگاهت رو به مشتری بده یا توی بیو بذار. مشتری درخواستش رو می‌فرسته و از صفحهٔ اصلی برنامه می‌تونی تأییدش کنی.', ['guide'], ['sms']],
    backup: ['مدیر از تنظیمات، بخش «پشتیبان»، نسخهٔ اطلاعات تعمیرگاه رو دانلود می‌کنه. اون فایل رو جای امن نگه دار و در چت نفرست.', ['guide'], ['support']],
    support: ['برای صحبت با پشتیبانی، راه ارتباطی رو انتخاب کن. متن این گفت‌وگو همراهش ارسال نمی‌شه.', [], []],
    private: ['این پیام رو در گفتگو نمایش ندادم. رمز، کد تأیید و مشخصات افراد رو اینجا وارد نکن. برای ورود از فرم خود سایت استفاده کن.', ['access'], ['support']],
    unknown: ['جواب مطمئنی پیدا نکردم. سؤالت رو با چند کلمهٔ دیگه بپرس یا به پشتیبانی وصل شو.', [], ['support', 'intake', 'booking', 'parts']],
  };
  let last = '', pending;
  function add(parent, tag, cls, text) {
    const n = document.createElement(tag);
    n.className = cls;
    if (text) n.textContent = text;
    parent.append(n);
    return n;
  }
  function stop() {
    if (pending) pending.abort();
    const askButton = log.querySelector('.osta-ask:disabled');
    if (askButton) {
      askButton.disabled = false;
      askButton.textContent = 'ارسال همین سؤال به مدل روی سرور پیستون';
    }
    pending = null;
  }
  function show(topic, question = '', retry = false) {
    stop();
    log.querySelector('.osta-choice')?.remove();
    const [answer, actions, choices] = answers[topic];
    if (question && topic !== 'private') add(log, 'div', 'osta-msg osta-me', question);
    const msg = add(log, 'div', 'osta-msg', answer);
    if (topic === 'support') log.append(chat.querySelector('template').content.cloneNode(true));
    const visible = id => (id !== 'signup' || cfg.signup) && (id !== 'demo' || cfg.demo);
    const items = actions.filter(visible);
    if (items.length) {
      const row = add(log, 'div', 'osta-actions');
      for (const id of items) {
        const [label, url] = links[id];
        const a = add(row, 'a', '', label);
        a.href = url;
        if (cfg.page === 'site_register' || cfg.page === 'site_login') {
          a.target = '_blank';
          a.rel = 'noopener noreferrer';
        }
      }
    }
    const group = add(log, 'div', 'osta-choice' + (topic === 'hello' ? ' start' : ''));
    if (retry && cfg.local && /^[آ-غف-يپچژگکی‌ ،؟!]{3,180}$/.test(question)
        && !/رمز|شماره|کد|پسورد|موبایل|تلفن|پلاک|نامکاربری|نشانی/.test(question.replace(/[\s‌]+/g, ''))) {
      const b = add(group, 'button', 'osta-topic osta-ask', 'ارسال همین سؤال به مدل روی سرور پیستون');
      b.onclick = () => ask(question, b);
    }
    const ids = choices.filter(visible);
    if (topic === 'hello') {
      for (const id of ['intake', 'approval', 'support']) if (ids.length < 6 && !ids.includes(id)) ids.push(id);
    } else ids.push('hello');
    for (const id of ids) {
      const [label, icon] = labels[id];
      const b = add(group, 'button', 'osta-topic', label);
      if (topic === 'hello') {
        const svg = launch.querySelector('svg').cloneNode(true), use = svg.querySelector('use');
        use.setAttribute('href', use.getAttribute('href').split('#')[0] + '#' + icon);
        b.prepend(svg);
      }
      b.onclick = () => show(id, label);
    }
    last = topic;
    while (log.childElementCount > 45) log.firstElementChild.remove();
    log.scrollTop = log.scrollHeight;
    const above = msg.getBoundingClientRect().top - log.getBoundingClientRect().top;
    if (above < 0) log.scrollTop += above - 8;
  }
  async function ask(question, button) {
    const controller = new AbortController();
    pending = controller;
    button.disabled = true;
    button.textContent = 'در حال بررسی…';
    const timeout = setTimeout(() => controller.abort(), 2800);
    let id = 'unknown';
    try {
      const result = await fetch('/osta/topic/', {
        method: 'POST', mode: 'same-origin', redirect: 'error', referrerPolicy: 'origin',
        signal: controller.signal, body: new URLSearchParams({question}),
        headers: {'X-CSRFToken': form.elements.csrfmiddlewaretoken.value},
      });
      if (result.ok) {
        const {topic} = await result.json();
        if (window.PistonOsta.topics.includes(topic)) id = topic;
      }
    } catch { /* No retry loop. Contact and local answers remain available. */ }
    clearTimeout(timeout);
    if (pending !== controller) return;
    pending = null;
    if (id === 'unknown') {
      button.textContent = 'پاسخی نرسید. از پشتیبانی بپرس.';
      button.classList.remove('osta-ask');
    } else show(id);
  }

  function reset() { log.replaceChildren(); input.value = ''; show('hello'); }
  form.addEventListener('submit', event => {
    event.preventDefault();
    const value = input.value.trim();
    if (!value) return;
    input.value = '';
    const id = window.PistonOsta.detect(value, last);
    show(id, value, id === 'unknown');
  });
  chat.querySelector('[data-reset]').onclick = reset;
  chat.querySelector('[data-help]').onclick = () => show('support', 'ارتباط با پشتیبانی');
  chat.querySelector('[data-close]').onclick = () => chat.close();
  chat.addEventListener('click', event => {
    if (event.target !== chat) return;
    const r = chat.getBoundingClientRect();
    if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) chat.close();
  });
  chat.addEventListener('close', () => {
    stop();
    input.value = '';
    launch.setAttribute('aria-expanded', 'false');
    launch.focus({preventScroll:true});
  });
  launch.addEventListener('click', event => {
    event.preventDefault();
    chat.showModal();
    launch.setAttribute('aria-expanded', 'true');
    if (!last) reset();
  });
})();
