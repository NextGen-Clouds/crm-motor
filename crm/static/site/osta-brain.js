/* گفت‌وگوی عمومی پیستون. آموزش و پیش‌بینی روی دستگاه، بدون ذخیرهٔ پرسش‌ها. */
(() => {
  'use strict';
  // Small labelled corpus, not user messages. Examples used for fitting stay separate from the tests.
  const examples = {
    demo: ['قبل خرید ببینم چطوره', 'بدون ساختن حساب تست کنم', 'نسخه نمایشی رو از کجا ببینم', 'یه دور باهاش کار کنم', 'میخوام امتحانش کنم', 'دموی برنامه'],
    install: ['از کجا دانلودش کنم', 'باید برنامه بریزم', 'گوشیم آیفونه روش کار میکنه', 'نسخه اندروید دارید', 'روی کامپیوتر هم میشه', 'فایل نصبی رو میخوام'],
    shortcut: ['آیکونش بیاد روی گوشی', 'بذارم صفحه اصلی', 'میخوام دم دستم باشه', 'اضافه کردن میانبر'],
    access: ['اسم سایتم یادم رفته', 'چجوری برم تو تعمیرگاهم', 'من قبلا عضو شدم', 'صفحه مغازه بالا نمیاد', 'آدرس مغازه رو گم کردم', 'قبول نمیکنه', 'نمیتونم برم تو برنامه'],
    signup: ['تازه اومدم از کجا شروع کنم', 'میخوام عضو بشم', 'میخوام برای مغازه خودم بسازم', 'حساب جدید بسازم', 'تعمیرگاه خودمو راه بندازم', 'چجوری ثبت نام کنم'],
    price: ['ماهی چند درمیاد', 'اشتراک به چه قیمته', 'هزینش چطوره', 'پولش چقدره', 'چند تومنه', 'سالانه چنده', 'پولی یا رایگان', 'قبل خرید چند روز فرصت دارم'],
    renew: ['اشتراکم تموم شده', 'پول اشتراک رو کجا بریزم', 'پرداخت سالانه چطوریه', 'اگه تمدید نکنم چی میشه', 'مهلتم تموم شده', 'حسابم منقضی شده'],
    sms: ['اعتبار برای ارسال از کجا بخرم', 'پیامک دونه ای چند', 'چجوری پیام بفرستم', 'پنل ارسال باید بخرم', 'شارژ کیف پول پیامک'],
    reminder: ['مشتریام یادشون میره بیان', 'کی باید روغنشو عوض کنه', 'کی دوباره بیاد برای سرویس', 'خودش خبر میده وقت سرویسه', 'چجوری مشتری رو برگردونم', 'یادش بنداز سرویس بعدی', 'از کجا بفهمم مشتری برگشته'],
    staff: ['میشه به کمک دستم دسترسی بدم', 'مکانیکام دخل رو میبینن', 'شاگردم پولامو میبینه', 'چند نفر میتونن کار کنن', 'صندوق رو از پرسنل مخفی کنم', 'هر تعمیرکار فقط کار خودشو ببینه'],
    intake: ['موتور جدید اومده', 'اول کار چی وارد کنم', 'برای موتور پرونده باز کنم', 'خط و خش بدنه رو ثبت کنم', 'وسیله تحویل گرفتم عکس بگیرم', 'ثبت ایراد موتور', 'چطور پذیرش کنم'],
    approval: ['قبل تعمیر مشتری باید اوکی بده', 'قبل از شروع اجازه بگیرم', 'سر قیمت با مشتری دعوا نشه', 'مشتری تایید کنه چقدر خرج داره', 'اجرت رو بهش اعلام کنم', 'تایید فاکتور'],
    history: ['قبلا براش چی بسته بودم', 'دفعه پیش چه روغنی ریختم', 'همون قبلی رو بریز', 'آخرین بار کی اومده بود', 'تاریخچه این موتور کجاست', 'مشتری قدیمی رو با پلاک پیدا کنم'],
    parts: ['لنت چند تا مونده', 'قطعه رو به اتمامه', 'خرید لوازم ثبت کنم', 'قطعات که داره تموم میشه', 'از کجا بفهمم چی کم دارم', 'موجودی لوازم مغازه'],
    money: ['چقدر تهش برام مونده', 'امروز چقدر کار کردم', 'دخل آخر شب', 'سود آخر ماه', 'بدهی مشتریها', 'حساب کتاب مغازه', 'خرج و مخارج تعمیرگاه'],
    backup: ['از داده هام کپی بگیرم', 'پشتیبان گیری از اطلاعاتم', 'چطوری یه نسخه نگه دارم', 'دانلود اطلاعات تعمیرگاهم'],
    booking: ['مشتری خودش وقت بگیره', 'از تو اینستا وقت رزرو کنه', 'نوبت دهی اینترنتی', 'برای فردا وقت بدم'],
    status: ['مشتری هی زنگ میزنه آماده شد', 'چطوری بفهمه موتورش آماده است', 'صاحب موتور کارشو پیگیری کنه', 'بهش بگو بیا ببرش', 'لینک پیگیری تعمیر'],
    support: ['یکی جواب بده', 'میخوام با آدم حرف بزنم', 'شماره تماستون چیه', 'چجوری بهتون پیام بدم', 'راه ارتباط با شما'],
  };

  function normalize(s) {
    return s.normalize('NFKC').toLowerCase().replace(/ك/g, 'ک').replace(/[يى]/g, 'ی')
      .replace(/[أآإ]/g, 'ا').replace(/[ۀة]/g, 'ه').replace(/[ـ\u064b-\u065f\u200b-\u200f]/g, '')
      .replace(/[٠-٩۰-۹]/g, d => d.charCodeAt(0) % 16).replace(/[^a-z0-9ا-ی]+/g, ' ').trim();
  }

  // TF-IDF nearest neighbours on Persian character trigrams. Fit once on first use.
  function features(text) {
    const grams = new Set();
    for (const word of text.split(' ')) {
      if (/^(من|اوستا|سلام|میشه|چطور|چطوری|چی|میخوام|باید|رو|برام|چجوری|توی|پیستون|دارم|برای|یه|کنم|به|از|با|که|است|کجا|هم)$/.test(word)) continue;
      const s = ' ' + word + ' ';
      if (word.length >= 2) for (let i = 0; i + 2 < s.length; i++) grams.add(s.slice(i, i + 3));
    }
    return grams;
  }

  function fit() {
    const rows = [], counts = new Map();
    for (const [id, samples] of Object.entries(examples)) for (const sample of samples) {
      const grams = features(normalize(sample));
      rows.push({id, grams});
      for (const g of grams) counts.set(g, (counts.get(g) || 0) + 1);
    }
    const weight = g => (1 + Math.log((1 + rows.length) / (1 + (counts.get(g) || 0)))) ** 2;
    const length = grams => Math.sqrt([...grams].reduce((n, g) => n + weight(g), 0)) || 1;
    for (const row of rows) row.norm = length(row.grams);
    return text => {
      const query = features(text), size = length(query), scores = new Map();
      for (const row of rows) {
        let dot = 0;
        for (const g of row.grams) if (query.has(g)) dot += weight(g);
        scores.set(row.id, Math.max(scores.get(row.id) || 0, dot / (row.norm * size)));
      }
      const [[id, best], [, second]] = [...scores].sort((a, b) => b[1] - a[1]);
      return best >= 0.39 && best - second >= 0.085 ? id : 'unknown';
    };
  }

  let classify;
  function detect(raw, last = '') {
    const text = normalize(raw), s = text.replace(/ /g, '');
    if (/\d{4,}|https?|www|@/.test(s + raw) || /(?:رمز|پسورد|pass|کدورود|کدتایید).*?[0-9a-z]/.test(s)
        || /(?:رمز|پسورد|کد ورود|کد تأیید)\S*\s*[:=]/.test(raw)) return 'private';
    if (/بکاپ|پشتیبانگیر|نسخهپشتیبان|backup/.test(s)) return 'backup';
    if (/پشتیبان|تماسبا|اپراتور|support|واتساپ/.test(s)) return 'support';
    if (/دوبارهثبتنام|ثبتناممجدد|ورود.*پیامک|کد(ورود|تایید)|پیامک.*(نیومد|نمیاد)/.test(s)) return 'access';
    if (/رمز|پسورد|فراموش|بازنمیشه|بالانمیاد|بازنشد|کارنمیکنه|لینکم|واردنم|نمیتونموارد|ادرس.*(تعمیرگاه|یادم|گم)|ثبتنام(کرد|نمیش)|قبلاحساب|تاییدنشده|کدنیومد/.test(s)) return 'access';
    if (/شاگرد|کارمند|پرسنل|دسترسی/.test(s)) return 'staff';
    if (/تایید(هزینه|قیمت|مبلغ|مشتری)|براورد|اجرت|اوکیبده/.test(s)) return 'approval';
    if (/یاداوری|برگشتمشتری|سرویس(بعدی|دوره)|برگردون/.test(s)) return 'reminder';
    if (/اماده(شد|تحویل)|پیگیری(کار|تعمیر)/.test(s)) return 'status';
    if (/پیامک|اساماس|sms/.test(s)) return 'sms';
    if (/میانبر|صفحه(اصلی|خانه)|هومسکرین/.test(s)) return 'shortcut';
    if (/دمو|بدونثبتنام|demo|تستکن|امتحانکن|قبلخرید.*ببین/.test(s)) return 'demo';
    if (/ورود|لاگین|login/.test(s)) return 'access';
    if (/نصب|دانلوداپ|اندروید|ایفون|اپلیکیشن|apk/.test(s)) return 'install';
    if (/تمدید|انقضا|منقضی|اشتراک.*(تموم|تمام|پرداخت)/.test(s)) return 'renew';
    if (/پذیرش|کارتکار|ثبتموتور|خطوخش/.test(s)) return 'intake';
    if (/سوابق|سابقه|قبلیروبریز/.test(s)) return 'history';
    if (/انبار|موجودیقطعه|خریدقطعه/.test(s)) return 'parts';
    if (/نوبت|رزرو/.test(s)) return 'booking';
    if (/صندوق|حسابداری|سودماه/.test(s)) return 'money';
    if (/^(چند|چنده|چقدر|چقدره|قیمتش|هزینش|هزینهاش|چندتومن)(میشه|هست|ه|چی)?$/.test(s))
      return ['sms', 'reminder'].includes(last) ? 'sms' : 'price';
    if (/تعرفه|قیمت(اشتراک|برنامه|پیستون)|رایگان|ماهیچند|اشتراک|سالانه|^قیمت$/.test(s)) return 'price';
    if (/ثبتنام|ساختتعمیرگاه|تعمیرگاهبساز|حساببساز|ازکجاشروع/.test(s)) return 'signup';
    if (/^(سلام|سلاماوستا|درود|راهنما|شروع|منو|hello)$/.test(s)) return 'hello';
    if (/^(چجوری|چطوری?|چیکارکنم|ازکجا|لینکشکو)$/.test(s))
      return ({demo:'intake', install:'shortcut', price:'signup', reminder:'sms'})[last] || 'unknown';
    classify = classify || fit();
    return classify(text);
  }

  const brain = {detect, topics: Object.keys(examples)};
  if (typeof module !== 'undefined') module.exports = brain;
  else window.PistonOsta = brain;
})();
