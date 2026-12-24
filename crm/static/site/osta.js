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
  const lines = (...parts) => parts.filter(Boolean).join('\n');
  const trial = cfg.trial ? number(cfg.trial) + ' روز اول رایگان است و کارت بانکی نمی‌خواهد.' : '';
  const plans = cfg.plans.map(([months, price]) => ({1: 'یک‌ماهه', 2: 'دوماهه', 3: 'سه‌ماهه', 6: 'شش‌ماهه', 12: 'یک‌ساله'}[months] || number(months) + ' ماهه') + ': ' + number(price) + ' تومان').join('\n');
  const links = {
    demo: ['امتحان دمو', '/demo/'], signup: ['ثبت‌نام تعمیرگاه', '/register/'], access: ['صفحهٔ ورود', '/login/'],
    price: ['دیدن تعرفه‌ها', '/pricing/'], install: ['اپ اندروید', '/app/'], features: ['همهٔ امکانات', '/#features'],
    intake: ['راهنمای کارت کار', '/guide/job-card/'], reminder: ['راهنمای یادآوری', '/guide/service-reminder-sms/'],
    money: ['راهنمای حساب و کتاب', '/guide/shop-accounting/'], terms: ['قوانین و حریم خصوصی', '/terms/'],
  };
  const labels = {
    demo: ['امتحان دمو', 'play'], install: ['نصب روی گوشی', 'phone'], shortcut: ['میان‌بر روی گوشی', 'plus'],
    access: ['مشکل ورود', 'lock'], price: ['قیمت اشتراک', 'wallet'], staff: ['دسترسی شاگرد', 'users'],
    intake: ['پذیرش موتور', 'wrench'], signup: ['ثبت‌نام', 'plus'], sms: ['پیامک', 'message'],
    approval: ['تأیید هزینه', 'check-circle'], support: ['صحبت با پشتیبان', 'headset'], reminder: ['یادآوری سرویس', 'bell'],
    renew: ['تمدید اشتراک', 'undo'], paid: ['پرداخت کرده‌ام', 'card'], hello: ['سؤال‌های دیگر', 'message'],
    history: ['سابقهٔ موتور', 'history'], booking: ['نوبت آنلاین', 'calendar'], parts: ['انبار و قطعه', 'box'],
    status: ['خبر دادن به مشتری', 'message'], money: ['صندوق و سود', 'chart'], backup: ['نسخهٔ پشتیبان', 'shield'],
    scan: ['اسکن با گوشی', 'scan'], packages: ['پکیج آماده', 'layers'], bulk: ['تغییر یک‌جای قیمت', 'percent'],
    voice: ['یادداشت صوتی', 'mic'], evening: ['خلاصهٔ روز', 'moon'], warranty: ['گارانتی و برگشتی', 'shield'],
    invoice: ['رسید و فاکتور', 'file'], import: ['انتقال از اکسل', 'swap'], safety: ['امنیت اطلاعات', 'lock'],
    offline: ['کار بدون اینترنت', 'flash'], about: ['پیستون چیست؟', 'help'], cars: ['تعمیرگاه خودرو', 'store'],
  };
  const start = ({
    site_login: ['access', 'paid', 'shortcut', 'renew', 'signup', 'demo'],
    site_pricing: ['price', 'sms', 'paid', 'renew', 'demo', 'signup'],
    site_register: ['signup', 'access', 'price', 'demo', 'install', 'safety'],
    site_app: ['install', 'shortcut', 'access', 'offline', 'price', 'demo'],
  })[cfg.page] || ['price', 'demo', 'about', 'access', 'install', 'staff'];
  const greeting = 'سلام. من اوستا هستم، راهنمای خودکار پیستون.\n' + (cfg.page === 'site_login'
    ? 'برای ورود به تعمیرگاهتان مشکلی دارید؟' : 'سؤالتان را بنویسید یا یکی از موارد زیر را انتخاب کنید.');
  // جواب‌های ثابت و بررسی‌شده. نه نوشتهٔ کاربر و نه مدل اختیاری، متن یا لینک نمی‌سازند.
  // هر جواب: [متن، لینک‌ها، موضوع‌های بعدی]. اسم بخش‌ها همان اسم داخل برنامه است؛ اگر آن‌جا عوض شد، این‌جا هم عوض شود.
  const answers = {
    hello: [greeting, [], start],
    thanks: ['خواهش می‌کنم. سؤال دیگری داشتید، همین‌جا بنویسید.', [], []],
    about: ['پیستون نرم‌افزار تعمیرگاه موتورسیکلت است: پذیرش و کارت کار، نوبت آنلاین، پیامک به مشتری، انبار قطعه، صندوق و سود ماهانه. روی گوشی و کامپیوتر کار می‌کند.', ['features', 'demo'], ['price', 'signup']],
    demo: cfg.demo ? ['دمو بدون نصب و بدون ثبت‌نام باز می‌شود و همهٔ بخش‌ها را نشان می‌دهد. هر شب از نو ساخته می‌شود؛ اطلاعات واقعی مشتری در آن وارد نکنید.', ['demo'], ['price', 'signup', 'intake']]
      : ['دموی زنده الان در دسترس نیست. از صفحهٔ امکانات شروع کنید یا به پشتیبانی پیام بدهید.', ['features'], ['price', 'signup']],
    install: [lines('نصب لازم نیست. پیستون در مرورگر گوشی، تبلت و کامپیوتر باز می‌شود؛ اندروید، آیفون و ویندوز.',
      cfg.app ? 'برای اندروید، اپ هم دارد: از همین سایت دانلود می‌شود و نسخهٔ تازه را خودش خبر می‌دهد.' : ''), cfg.app ? ['install'] : [], ['shortcut', 'offline', 'demo']],
    shortcut: ['آدرس تعمیرگاه خودتان را باز کنید. در اندروید از منوی سه‌نقطهٔ مرورگر و در آیفون از دکمهٔ اشتراک‌گذاری، «افزودن به صفحهٔ اصلی» را بزنید.', [], ['install', 'access']],
    price: [lines(plans || 'مبلغ اشتراک‌ها در صفحهٔ تعرفه است.', trial, 'همهٔ امکانات در یک اشتراک است. اعتبار پیامک جدا حساب می‌شود.'), ['price', 'signup'], ['sms', 'renew', 'demo']],
    access: [lines('در صفحهٔ ورود، آدرس تعمیرگاه یا موبایل مدیر را بنویسید تا تعمیرگاهتان پیدا شود. دوباره ثبت‌نام نکنید.',
      cfg.code ? 'رمز را فراموش کرده‌اید؟ اگر نام کاربری‌تان شمارهٔ موبایل است، در صفحهٔ ورود تعمیرگاه «کد پیامکی» را بزنید.' : '',
      'رمز شاگردها را مدیر از بخش «کاربران» عوض می‌کند. اگر باز هم وارد نشدید، به پشتیبانی پیام بدهید و رمزتان را برای کسی ننویسید.'), ['access'], ['shortcut', 'support']],
    signup: cfg.signup ? [lines('نام، موبایل و یک آدرس برای تعمیرگاهتان می‌نویسید و همان لحظه آماده می‌شود.', trial, 'اگر قبلاً حساب ساخته‌اید، از «ورود» بروید و دوباره ثبت‌نام نکنید.'), ['signup', 'access'], ['price', 'import', 'demo']]
      : ['ثبت‌نام آنلاین الان بسته است. برای راه‌اندازی به پشتیبانی پیام بدهید.', [], ['support', 'price']],
    renew: ['مدیر در برنامه، بخش «اشتراک»، مدت را انتخاب می‌کند و آنلاین یا کارت‌به‌کارت می‌پردازد. اگر اشتراک تمام شود، ورود محدود می‌شود ولی اطلاعات تعمیرگاه باقی می‌ماند.', ['access', 'price'], ['paid', 'support']],
    paid: ['پرداخت آنلاینِ موفق همان لحظه اعمال می‌شود. در کارت‌به‌کارت، کد پیگیری را در بخش «اشتراک» ثبت کنید تا بعد از دیدن واریز تأیید شود.\nاگر پرداخت ناموفق بود و مبلغی کم شد، بانک معمولاً تا ۷۲ ساعت آن را برمی‌گرداند. برای پیگیری، کد پیگیری را به پشتیبانی بدهید؛ شمارهٔ کامل کارت لازم نیست.', ['access'], ['support', 'renew']],
    sms: [lines('پیامک پذیرش، آماده تحویل و یادآوری، خودکار و با نام تعمیرگاه خودتان می‌رود. متن‌ها رسمی و تأییدشده‌اند و ثابت می‌مانند.',
      (cfg.smsUnit ? 'هر پیامک ' + number(cfg.smsUnit) + ' تومان است و از ' : 'هزینه از ') + '«کیف پول پیامک» کم می‌شود. بدون اعتبار هم می‌توانید متن آماده را از گوشی خودتان بفرستید.',
      'اگر پیامک نمی‌رود، اول موجودی کیف پول و بعد بخش «پیامک‌ها» در تنظیمات را ببینید.'), [], ['reminder', 'status', 'support']],
    reminder: ['پیستون از روی کیلومتر و استفادهٔ روزانه، وقت سرویس بعدی هر موتور را حساب می‌کند. در «یادآوری و پیگیری» فهرست سررسیدها آماده است و با داشتن اعتبار پیامک، یادآوری خودکار می‌رود.', ['reminder'], ['sms', 'history']],
    staff: ['برای هر نفر یک کاربر جدا می‌سازید. شاگرد فقط کارها و سهم خودش را می‌بیند؛ نه مبلغ‌ها، نه فهرست و شمارهٔ مشتری‌ها، نه صندوق. برای مسئول پذیرش خودتان تعیین می‌کنید کدام بخش‌ها باز باشد.', [], ['money', 'signup', 'price']],
    intake: ['«پذیرش موتور» را بزنید و موبایل مشتری، موتور و مشکل را بنویسید. عکس بدنه و خط و خش‌ها را همان‌جا ثبت کنید تا بعداً اختلافی پیش نیاید. مشتری رسید و لینک پیگیری می‌گیرد.', ['intake', 'demo'], ['approval', 'scan', 'history']],
    approval: ['اجرت و قطعه را در کارت کار بنویسید و پیامک برآورد را بفرستید. مشتری مبلغ را در لینک خودش می‌بیند و همان‌جا تأیید می‌کند.', ['intake'], ['status', 'sms']],
    status: ['وضعیت کار را که عوض کنید، مشتری در لینک پیگیری می‌بیند. با زدن «آماده تحویل» و داشتن اعتبار، پیامک با مبلغ و لینک فاکتور هم برایش می‌رود.', ['intake'], ['approval', 'sms']],
    history: ['پلاک، موبایل یا نام مشتری را در جستجو بنویسید یا برچسب موتور را اسکن کنید. همهٔ کارهای قبلی با قطعه و کیلومتر می‌آید.', ['demo'], ['scan', 'reminder']],
    parts: ['در «قطعات»، موجودی و حداقل هر قطعه را تعیین می‌کنید. با خرید زیاد و با فروش یا مصرف در کارت کار کم می‌شود و قطعه‌های رو به اتمام در «لیست خرید» می‌آیند.', ['demo'], ['scan', 'bulk']],
    bulk: ['در منو، «گرانی یک‌جا» قیمت یک دسته قطعه یا اجرت را با یک درصد عوض می‌کند. اول پیش‌نمایش می‌بینید و بعداً هم می‌توانید برگردانید.', [], ['parts', 'packages']],
    packages: ['در تنظیمات، «پکیج‌های آماده»، چند اجرت و قطعه را با یک نام مثل «سرویس کامل» می‌سازید. بعد در کارت کار با یک لمس همه با هم اضافه می‌شوند.', ['demo'], ['intake', 'bulk']],
    scan: ['دکمهٔ «اسکن» با دوربین گوشی، برچسب موتور، رسید و بارکد قطعه را می‌خواند؛ دستگاه جدا لازم نیست. برچسب QR هر موتور از صفحهٔ همان موتور چاپ می‌شود.', ['demo'], ['parts', 'history']],
    voice: ['در کارت کار، بخش «یادداشت صوتی»، دکمهٔ میکروفون را نگه دارید و حرف بزنید. فقط همکاران آن را می‌شنوند؛ در لینک مشتری نیست.', ['demo'], ['intake', 'staff']],
    money: ['صندوق، هزینه‌ها، بدهکاران، پورسانت و سود ماهانه در بخش حساب و کتاب است و فقط مدیر آن را می‌بیند. آخر شب با «بستن صندوق» پول کشو را با برنامه مقایسه می‌کنید.\nمن به عددهای تعمیرگاه شما دسترسی ندارم.', ['money', 'demo'], ['evening', 'staff']],
    evening: ['«خلاصه امروز» در منوی مدیر، موتورهای پذیرش و تحویل، دریافتی، بدهکار، موتورهای جامانده و نوبت‌های فردا را یک‌جا نشان می‌دهد.', ['demo'], ['money', 'booking']],
    warranty: ['بعد از تحویل، مهلت گارانتی با تاریخ و کیلومتر روی کارت کار می‌ماند. اگر موتور برگشت، «ثبت برگشتی» را بزنید؛ در مهلت گارانتی، کار برای مشتری رایگان حساب می‌شود.', ['demo'], ['invoice', 'history']],
    invoice: ['در هر کارت کار دو دکمه هست: «رسید» و «فاکتور رسمی». هر دو چاپ می‌شوند و مشتری فاکتورش را در لینک خودش هم می‌بیند.', ['demo'], ['status', 'warranty']],
    import: ['در تنظیمات، «مشتری‌های قبلی از اکسل» فهرست مشتری‌ها را از هر فایل اکسل وارد می‌کند و قبل از ثبت پیش‌نمایش می‌دهد. برای انتقال کامل از برنامهٔ قبلی به پشتیبانی پیام بدهید.', ['signup'], ['support', 'backup']],
    booking: ['در تنظیمات، «نوبت آنلاین» را روشن کنید و لینکش را در اینستاگرام یا واتساپ بگذارید. مشتری روز و ساعت را انتخاب می‌کند و تا شما تأیید نکنید، نوبت قطعی نمی‌شود. روزها و ساعت‌های کاری را خودتان تعیین می‌کنید.', ['demo'], ['sms', 'evening']],
    backup: ['مدیر از تنظیمات، بخش «پشتیبان»، نسخهٔ اطلاعات تعمیرگاه را دانلود می‌کند. فایل را جای امن نگه دارید. اگر گوشی‌تان خراب شود هم اطلاعات روی سرور می‌ماند.', [], ['safety', 'support']],
    safety: ['اطلاعات هر تعمیرگاه در پایگاه دادهٔ جداست و تعمیرگاه‌های دیگر آن را نمی‌بینند. ورود با حساب خودتان است و با تمام شدن اشتراک، اطلاعات پاک نمی‌شود.', ['terms'], ['backup', 'staff']],
    offline: [lines('پیستون به اینترنت نیاز دارد.', cfg.app ? 'در اپ اندروید، اگر اینترنت قطع شود، پذیرش ساده در گوشی می‌ماند و بعد از وصل شدن خودش فرستاده می‌شود. ثبت پول بدون اینترنت ممکن نیست.' : ''), cfg.app ? ['install'] : [], ['install', 'safety']],
    cars: ['پیستون برای تعمیرگاه موتورسیکلت ساخته شده و فهرست مدل‌ها و سرویس‌هایش مال موتور است. برای تعمیرگاه خودرو پیشنهادش نمی‌کنیم.', [], ['about', 'demo']],
    support: ['برای صحبت با پشتیبان، یکی از این راه‌ها را بزنید. متن این گفت‌وگو همراهش فرستاده نمی‌شود.', [], []],
    private: ['این پیام را نمایش ندادم. رمز، کد تأیید و شمارهٔ افراد را این‌جا ننویسید. برای ورود از خود صفحهٔ ورود استفاده کنید.', ['access'], ['access', 'support']],
    unknown: ['جواب مطمئنی برای این سؤال پیدا نکردم. من فقط دربارهٔ برنامهٔ پیستون جواب می‌دهم؛ سؤال را طور دیگری بنویسید یا با پشتیبان صحبت کنید.', [], ['support', 'about', 'price']],
    maybe: ['مطمئن نیستم درست متوجه شدم. منظورتان یکی از این‌هاست؟', [], []],
  };
  const calm = matchMedia('(prefers-reduced-motion: reduce)');
  let last = '', pending, later;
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
  // جوابی که هنوز در مکث است همین حالا نشان داده می‌شود؛ سؤال بعدی هیچ جوابی را گم نمی‌کند.
  function settle() {
    if (!later) return;
    clearTimeout(later.timer);
    const {done} = later;
    later = null;
    done();
  }
  function show(topic, question = '', retry = false) {
    stop();
    settle();
    log.querySelector('.osta-choice')?.remove();
    const near = retry ? window.PistonOsta.guess(question) : [];
    if (near.length) topic = 'maybe';
    const [answer, actions, more] = answers[topic];
    const choices = near.length ? [...near, 'support'] : more;
    if (question && topic !== 'private') add(log, 'div', 'osta-msg osta-me', question);
    last = topic === 'maybe' ? 'unknown' : topic;
    const done = () => reply(topic, answer, actions, choices, question, retry);
    if (!question || calm.matches) return done();
    // مکث کوتاه با سه نقطه، بعد جواب
    const dots = add(log, 'div', 'osta-msg osta-wait');
    dots.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < 3; i++) add(dots, 'i', '');
    log.scrollTop = log.scrollHeight;
    later = {timer: setTimeout(settle, 700), done: () => { dots.remove(); done(); }};
  }
  function reply(topic, answer, actions, choices, question, retry) {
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
      for (const id of ['intake', 'about', 'sms']) if (ids.length < 6 && !ids.includes(id)) ids.push(id);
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
    while (log.childElementCount > 45) log.firstElementChild.remove();
    log.scrollTop = log.scrollHeight;
    const above = msg.offsetTop - log.offsetTop - log.scrollTop; // بدون اثر انیمیشن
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
      button.textContent = 'پاسخی نرسید. از پشتیبانی بپرسید.';
      button.classList.remove('osta-ask');
    } else show(id);
  }

  function reset() { clearTimeout(later?.timer); later = null; log.replaceChildren(); input.value = ''; show('hello'); }
  form.addEventListener('submit', event => {
    event.preventDefault();
    const value = input.value.trim();
    if (!value) return;
    input.value = '';
    const id = window.PistonOsta.detect(value, last);
    show(id, value, id === 'unknown');
  });
  chat.querySelector('[data-reset]').onclick = reset;
  chat.querySelector('[data-close]').onclick = () => chat.close();
  chat.addEventListener('click', event => {
    if (event.target !== chat) return;
    const r = chat.getBoundingClientRect();
    if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) chat.close();
  });
  chat.addEventListener('close', () => {
    stop();
    clearTimeout(later?.timer); // جواب نیمه‌کاره با باز شدن دوباره نشان داده می‌شود
    input.value = '';
    launch.setAttribute('aria-expanded', 'false');
    launch.focus({preventScroll:true});
  });
  launch.addEventListener('click', event => {
    event.preventDefault();
    chat.showModal();
    launch.setAttribute('aria-expanded', 'true');
    if (last) settle(); else reset();
  });
})();
