// Kyiv Power Outlook: малює сторінку з data.json. Без бібліотек.
(function () {
  "use strict";
  var TZ = "Europe/Kyiv";
  var LEVEL = {
    low: { label: "Низький", lower: "низький", ring: "#B5D62A", text: "#4A5A00", bar: "#E4F59A", box: "#F2F8DC",
      note: "Найімовірніше, світло вимикатимуть лише в ці години." },
    medium: { label: "Середній", lower: "середній", ring: "#FFB547", text: "#8A4B00", bar: "#FFB547", box: "#FFF1DC",
      note: "Можливі відключення й у «сірі» години. Тримайте пристрої зарядженими." },
    high: { label: "Високий", lower: "високий", ring: "#FF5A36", text: "#C2410C", bar: "#FF5A36", box: "#FFF4EC",
      note: "Світло можуть вимкнути й у «сірі» години. Плануйте важливе з запасом." }
  };
  var ICONS = {
    alerts: '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#C2410C" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 9v4"/><path d="M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/></svg>',
    weather: '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#16181D" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 14.8V4a2 2 0 0 0-4 0v10.8a4 4 0 1 0 4 0z"/></svg>',
    schedule: '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#16181D" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/></svg>',
    official: '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#16181D" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 21V9l8-6 8 6v12"/><path d="M9 21v-6h6v6"/></svg>',
    damage: '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#C2410C" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2v6"/><path d="M5 12H2M22 12h-3"/><circle cx="12" cy="14" r="6"/></svg>',
    emergency: '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="#FFB547" stroke="#C2410C" stroke-width="1.6" stroke-linejoin="round"><path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z"/></svg>'
  };

  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function fmt(iso, opts) { return new Intl.DateTimeFormat("uk-UA", Object.assign({ timeZone: TZ }, opts)).format(new Date(iso)); }
  function hhmm(min) { var h = Math.floor(min / 60), m = min % 60; return (h < 10 ? "0" : "") + h + ":" + (m < 10 ? "0" : "") + m; }
  function temp(t) { t = Math.round(t); return t < 0 ? "−" + (-t) + "°" : t > 0 ? "+" + t + "°" : "0°"; }
  function plural(n, a, b, c) { var n10 = n % 10, n100 = n % 100; return n10 === 1 && n100 !== 11 ? a : n10 >= 2 && n10 <= 4 && (n100 < 12 || n100 > 14) ? b : c; }

  function renderHeader(d) {
    var ageMin = (Date.now() - new Date(d.updated_at).getTime()) / 60000;
    var sameDay = fmt(d.updated_at, { day: "numeric", month: "numeric" }) === fmt(new Date().toISOString(), { day: "numeric", month: "numeric" });
    $("updated").innerHTML = "<span class=\"w\">Оновлено </span><span class=\"full\">" + (sameDay ? "сьогодні" : esc(fmt(d.updated_at, { day: "numeric", month: "long" }))) + " о </span>" + esc(fmt(d.updated_at, { hour: "2-digit", minute: "2-digit" }));
    var stale = ageMin > 40;  // збір кожні 10 хв: 40 хв без нових даних — уже затримка
    document.querySelector(".status .dot").classList.toggle("stale", stale);
    if (stale) $("updated").insertAdjacentText("beforeend", " · застаріло");
    $("next").textContent = stale ? "затримується" : "о " + fmt(d.next_update_at, { hour: "2-digit", minute: "2-digit" });
  }

  function renderForecast(f) {
    var L = LEVEL[f.level], pct = Math.round(f.probability * 100);
    var target = new Date(f.target_date + "T12:00:00Z");
    $("target-date").textContent = "Завтра, " + fmt(target.toISOString(), { weekday: "long", day: "numeric", month: "long" }) + " · весь Київ";
    $("percent").textContent = "≈" + pct + "%";
    var iv = f.interval;
    $("ring-tip").dataset.tip = (f.method === "model" ? "Це оцінка моделі, а не офіційні дані: " : "Це оцінка за формулою, а не офіційні дані: ") + "шанс, що завтра світло вимикатимуть понад графік хоча б десь у Києві, близько " + pct + "%" +
      (iv ? ", можливі межі — від " + Math.round(iv[0] * 100) + " до " + Math.round(iv[1] * 100) + "%" : "") + ". Це прогноз для міста, а не для вашої адреси.";
    $("method").textContent = f.method === "model"
      ? (iv ? "від " + Math.round(iv[0] * 100) + " до " + Math.round(iv[1] * 100) + "%" : "оцінка моделі")
      : "оцінка за формулою";
    // Кнопка читається вголос як одне речення, а не «≈40%за моделлю?»
    $("ring-tip").setAttribute("aria-label", "≈" + pct + "%, " + (f.method === "model" ? "оцінка моделі" : "оцінка за формулою") +
      (iv ? ", можливі межі від " + Math.round(iv[0] * 100) + " до " + Math.round(iv[1] * 100) + "%" : "") + ". Пояснення");
    $("ring").setAttribute("aria-label", "Імовірність близько " + pct + " відсотків, ризик " + L.lower);
    var c = 2 * Math.PI * 70, arc = $("ring-arc");
    arc.setAttribute("stroke", L.ring);
    arc.setAttribute("stroke-dasharray", (c * pct / 100).toFixed(1) + " " + c.toFixed(1));
    $("level").textContent = L.label;
    $("level").style.color = L.text;
    $("hint").textContent = f.hint;
    $("reasons").innerHTML = f.reasons.map(function (r) {
      return '<button type="button" class="reason ' + esc(r.kind) + '" data-tip="' + esc(r.detail) + '"' + (r.link ? ' data-tip-href="' + esc(r.link) + '"' : "") + '><span class="ic">' + (ICONS[r.kind] || "") + "</span><span>" + esc(r.title) + "</span></button>";
    }).join("");
  }

  // «Що робити сьогодні»: поради з site/tips.json (вбудовані в сторінку під час збирання), до 3 на стан.
  // Лише відображення: рівень бере готовий з прогнозу. Перевірити стан вручну: ?tips=low|medium|high|special
  var TIPS;
  function tipsData() {
    if (TIPS === undefined) { try { TIPS = JSON.parse($("tips-data").textContent); } catch (e) { TIPS = null; } }
    return TIPS;
  }
  function kyivHour() {
    return +new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Kyiv", hour: "numeric", hourCycle: "h23" }).format(new Date());
  }
  function tipsState(d) {
    var force = (location.search.match(/[?&]tips=(low|medium|high|special)\b/) || [])[1];
    if (force) return force;
    var f = d.forecast || {}, off = f.official || {}, sig = f.signals || {}, T = tipsData() || {};
    var deadline = typeof T.plan_deadline_hour === "number" ? T.plan_deadline_hour : 21;   // година — у site/tips.json
    // екстрені відключення в Києві сьогодні: та сама ознака, що й попередження в блоці «Зараз»
    if (off.emergency || sig.emergency_today || sig.kyiv_emergency_announced) return "special";
    if (!off.plan && kyivHour() >= deadline) return "special";     // план на завтра «Ще не оголосили», а вже пізно
    return f.level;   // тижневе «ймовірні» картку не перемикає — воно окремим рядком під порадами
  }
  function tipLi(t) {
    var text = esc(t.text);
    if (t.link_text && t.href) text = text.replace(esc(t.link_text), '<a href="' + esc(t.href) + '">' + esc(t.link_text) + "</a>");
    return "<li><b>" + esc(t.title) + "</b> <span>" + text + "</span></li>";
  }
  function renderTips(d) {
    var T = tipsData(), st = tipsState(d), card = $("advice-card");
    if (!T || !card || !st) return;
    var sp = st === "special", list = sp ? T.special.tips : T[st];
    card.dataset.level = st;
    $("advice-h").textContent = T.heading || "Що робити сьогодні";
    $("advice-note").textContent = sp ? T.special.note : "";
    $("advice-note").hidden = !sp;
    $("advice").innerHTML = (list || []).slice(0, 3).map(tipLi).join("");
    var wk = d.week && d.week.week, wkHigh = /[?&]tips_week\b/.test(location.search) || !!(wk && wk.level === "high");
    var wn = T.week_note || "", i = wn.indexOf("«Тиждень наперед»");
    $("advice-week").innerHTML = i < 0 ? esc(wn) : esc(wn.slice(0, i)) + '<a href="#week">«Тиждень наперед»</a>' + esc(wn.slice(i + 17));
    $("advice-week").hidden = !(wkHigh && wn);
  }

  function q(x) { return String(x).replace(".", ","); }
  // Черг шість, тож N черг одночасно ≈ N/6 доби без світла для однієї групи (3,5 черги ≈ 14 год).
  function offHours(n) { return Math.round(n * 4); }
  function planText(p) {
    if (!p) return null;
    if (p.outages === false) return "Відключень не планують";
    if (p.outages) return "Світло вимикатимуть за графіком: одночасно від " + q(p.queues_min) + " до " + q(p.queues_max) + " черги" +
      (p.queues_max ? " — це до ≈" + offHours(p.queues_max) + " год без світла на добу" : "");
    return "Є повідомлення про завтра, але без кількості черг";
  }

  // «Що буде завтра»: три відповіді з різних джерел одна під одною
  // Тиждень наперед: список днів, як у прогнозі погоди.
  // Шкала 0–100%: зони рівнів (до 25 / 25–60 / понад 60), позначка — прогноз, смуга — межі.
  function renderWeek(w) {
    if (!w || !w.days || !w.days.length) return;
    $("week").hidden = false;
    var pc = function (p) { return Math.round(p * 100); };
    var TIP = { low: "Живіть за звичайним графіком", medium: "Тримайте павербанк зарядженим", high: "Готуйтеся до довших відключень" };
    // Один рядок на день: день · шкала ризику · відсоток з рівнем · шанс графіків (колонка, якщо є прогноз).
    var sc = (DATA && DATA.sched && DATA.sched.days) || [], scBy = {};
    sc.forEach(function (x) { scBy[x.date] = x; });
    var hasSc = sc.length > 0;
    $("wk-days").classList.toggle("no-sc", !hasSc); $("wk-hd").classList.toggle("no-sc", !hasSc);
    $("wk-days").innerHTML = w.days.map(function (d) {
      var L = LEVEL[d.level], lo = d.interval ? d.interval[0] : d.p, hi = d.interval ? d.interval[1] : d.p;
      var wd = fmt(d.date + "T12:00:00Z", { weekday: "long" }), dm = fmt(d.date + "T12:00:00Z", { day: "numeric", month: "long" });
      var t = d.t_min !== null && d.t_min !== undefined ? "Вночі " + temp(d.t_min) + ". " : "";
      var s = scBy[d.date], sp = s ? Math.min(99, Math.max(1, Math.round(s.p * 100))) : null;
      // Підказка дня: два різні шанси — назвати кожен прямо, щоб не плутали 29% і 83%
      var tip = "Шанс відключень понад графік: ≈" + pc(d.p) + "%" + (d.interval ? " (можливо від " + pc(lo) + " до " + pc(hi) + "%)" : "") + ". " +
        (s ? "Шанс, що світло взагалі вимикатимуть (за графіком або екстрено): ≈" + sp + "%. " : "") + t + TIP[d.level] + ".";
      return '<li class="wk-row' + (d.main ? " main" : "") + '" tabindex="0" data-tip="' + esc(tip) + '">' +
        '<div class="wk-day"><span class="strong">' + (d.main ? "Завтра" : esc(wd)) + '</span><span class="muted small">' + esc(dm) + "</span></div>" +
        '<div class="wk-scale" role="img" aria-label="' + esc(L.label + " ризик, близько " + pc(d.p) + "%" + (d.interval ? ", можливо від " + pc(lo) + " до " + pc(hi) + "%" : "")) + '">' +
        '<span class="z lo"></span><span class="z mid"></span><span class="z hi"></span>' +
        '<span class="wk-range" style="left:' + pc(lo) + "%;width:" + Math.max(1, pc(hi) - pc(lo)) + '%"></span>' +
        '<span class="wk-mark" style="left:' + pc(d.p) + '%"></span></div>' +
        '<div class="wk-pct"><span class="num">' + pc(d.p) + '%</span><span class="wk-lv" style="color:' + L.text + '">' + L.lower + "</span></div>" +
        (hasSc ? '<div class="wk-sc' + (s && s.p < 0.2 ? " low" : "") + '" aria-label="' + (s ? "світло взагалі вимикатимуть, шанс близько " + sp + "%" : "") + '">' +
          (s ? '<span class="num">' + sp + '%</span><span class="sc-bar"><i style="width:' + sp + '%"></i></span>' : "") + "</div>" : "") +
        "</li>";
    }).join("");
    if (w.week) {
      var lv = w.week.level, wp = pc(w.week.p);
      $("wk-sum-t").textContent = lv === "low" ? "Тиждень, найімовірніше, мине без екстрених відключень"
        : lv === "medium" ? "Цього тижня можливі екстрені відключення" : "Цього тижня екстрені відключення ймовірні";
      $("wk-info").dataset.tip = "Шанс, що хоча б один із 7 днів буде з відключеннями понад графік: ≈" + wp + "%" +
        (w.week.interval ? " (від " + pc(w.week.interval[0]) + " до " + pc(w.week.interval[1]) + "%)" : "") +
        ". Зазвичай у 2022–2026 роках так було в " + pc(w.week.base) + "% тижнів. Наведіть на день або торкніться його — покажемо межі, погоду й пораду.";
    }
    var st = w.state || {};
    $("wk-state").textContent = "На чому тримається прогноз: " + (st.emergency_today ? "сьогодні в Києві екстрені відключення" : "сьогодні екстрених не було") +
      "; за останній тиждень — " + st.emergency_days_week + " " + plural(st.emergency_days_week, "день", "дні", "днів") + " з екстреними" +
      (st.days_since !== null && st.days_since !== undefined ? "; останні були " + st.days_since + " " + plural(st.days_since, "день", "дні", "днів") + " тому" : "") +
      ". Ще модель дивиться, чи буде мороз, і зважає на пору року. Що далі в майбутнє, то ближче прогноз до звичайної частоти: сьогоднішній стан дедалі менше каже про той день.";
    // Brier skill на історії 2024–2026 — інша метрика й інші дні, ніж recall у таблиці точності
    // (живі перевірені дні). Щоб цифри не суперечили одна одній, поки живих днів мало — не показуємо.
    $("wk-skill").textContent = skillText((DATA && DATA.track) || {});
  }

  var LIVE_MIN = 30;   // скільки живих перевірених днів треба, щоб говорити про точність
  function skillText(t) {
    var n = t.checked || 0;
    return n < LIVE_MIN
      ? "Наскільки цьому вірити: оцінимо, коли буде " + LIVE_MIN + "+ перевірених днів (зараз — " + n + ")."
      : "Наскільки цьому вірити: метрика — recall, частка днів з екстреними відключеннями, про які попередили напередодні; рахуємо на " + n + " перевірених днях, ті самі цифри — у таблиці вище.";
  }

  // ---------- Чи будуть графіки відключень (src/forecast/sched.py) ----------
  function renderSched(s) {
    if (!s || !s.days || !s.days.length) return;
    $("sc").hidden = false;
    var pc = function (p) { return Math.min(99, Math.max(1, Math.round(p * 100))); };
    // Один короткий висновок. Сім плашок — лише коли дні різняться: однакові «81–89%» нічого не додають,
    // а час оголошення плану вже є в «Що відомо про завтра».
    var t = s.days[0], pl = s.plan || {};
    var ps = s.days.map(function (d) { return pc(d.p); }), lo = Math.min.apply(null, ps), hi = Math.max.apply(null, ps);
    var all = s.days.every(function (d) { return d.p >= 0.8; }), none = s.days.every(function (d) { return d.p < 0.2; });
    var range = lo === hi ? "≈" + lo + "%" : lo + "–" + hi + "%";
    var head, note;
    if (all) { head = "найімовірніше, так — увесь тиждень"; note = range + " щодня"; }
    else if (none) { head = "цього тижня, найімовірніше, ні"; note = range + " щодня"; }
    else {
      head = { sure: "завтра майже напевно", likely: "завтра ймовірно", maybe: "завтра можливо",
               unlikely: "завтра, найімовірніше, ні" }[t.level];
      note = "≈" + pc(t.p) + "%" + (s.week ? ", хоча б один день тижня ≈" + pc(s.week.p) + "%" : "");
    }
    if (pl.known) note = "на завтра вже оголосили" + (pl.hours >= 23.9 ? " на всю добу" : "") +
      (pl.link ? ' (<a href="' + esc(pl.link) + '" rel="noopener" target="_blank">допис</a>)' : "") + " · " + note;
    $("sc-sum").innerHTML = "<b>Чи вимикатимуть світло взагалі</b> (за графіком або екстрено): " + esc(head) + ' <span class="muted">· ' + note + "</span>";
    if (t.brier && t.brier_inertia) {
      $("sc-info").dataset.tip = "Чи вимикатимуть у Києві світло взагалі — за графіком або екстрено — хоча б частину доби. Це прогноз для міста, а не години вашої групи: їх показує блок «Ваш графік». " +
        "Модель дивиться, чи були графіки останні дні, чи оголосили план на завтра, на мороз і пору року. На 2024–2026 роках прогноз на завтра помилявся менше, ніж правило «завтра як сьогодні» (похибка " +
        String(t.brier).replace(".", ",") + " проти " + String(t.brier_inertia).replace(".", ",") + ").";
    }
  }

  // Група, яку людина обрала сама. Раніше сайт сам записував сюди першу зі списку (1.1), тож без
  // позначки kpo-group-set саме 1.1 не вважаємо вибором: чужий графік гірший за запитання.
  function myGroup() {
    var g = localStorage.getItem("kpo-group");
    return g && (g !== "1.1" || localStorage.getItem("kpo-group-set")) ? g : null;
  }
  function chooseGroup(name) {
    localStorage.setItem("kpo-group", name); localStorage.setItem("kpo-group-set", "1");
    $("group").value = name;
    if (window.KPO_REDRAW_SCHEDULE) window.KPO_REDRAW_SCHEDULE();
  }

  // ---------- «Зараз»: чи є світло за графіком і скільки до зміни ----------
  function isoKyiv(date) { return new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(date); }
  function minKyiv(date) { var p = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(date).split(":"); return +p[0] * 60 + +p[1]; }
  /** Хвилини — від сьогоднішньої півночі, завтра йде з 1440. null — графіка на сьогодні немає.
   *  until: коли зміниться (null — до кінця відомого графіка); then: коли зміниться знову. */
  function nowState(days, date) {
    var today = isoKyiv(date), t = days && days[today];
    if (!t) return null;
    var next = days[new Date(Date.parse(today + "T12:00:00Z") + 864e5).toISOString().slice(0, 10)];
    var m = minKyiv(date), end = next ? 2880 : 1440, spans = [];
    t.concat((next || []).map(function (o) { return [o[0] + 1440, o[1] + 1440]; })).sort(function (a, b) { return a[0] - b[0]; }).forEach(function (o) {
      var l = spans[spans.length - 1];
      if (l && o[0] <= l[1]) l[1] = Math.max(l[1], o[1]); else spans.push([o[0], o[1]]);
    });
    var i = spans.findIndex(function (o) { return o[1] > m; }), s = spans[i], off = !!s && s[0] <= m;
    var edge = function (x) { return x === undefined || x >= end ? null : x; };
    return { off: off, now: m, end: end, today: t, known: !!next,
      until: s ? edge(off ? s[1] : s[0]) : null,
      then: s ? edge(off ? (spans[i + 1] || [])[0] : s[1]) : null };
  }
  window.KPO_NOW = nowState;               // для перевірок у браузері
  function clock(m) { return (m >= 1440 ? "завтра о " : "о ") + hhmm(m % 1440); }
  function till(m) { return (m >= 1440 ? "завтра до " : "до ") + hhmm(m % 1440); }
  /** Порада: одна дія з часом. */
  function nowAdvice(s) {
    if (s.off) {
      if (s.until === null) return "Графіка на завтра ще немає, тож коли дадуть світло — поки невідомо. Бережіть заряд.";
      var win = (s.then === null ? s.end : s.then) - s.until;
      return "Світло буде " + (s.then === null ? "щонайменше " : "") + dur(win) + (s.then === null ? "" : ", " + till(s.then)) + ". " +
        (win >= 180 ? "Встигнете випрати, приготувати їжу й зарядити павербанк." : win >= 90 ? "Спершу поставте заряджати павербанк, тоді готуйте." : "Одразу поставте заряджати телефон і павербанк.");
    }
    if (s.until === null) return s.known ? "До кінця завтрашнього дня відключень за графіком немає." : "Графік на завтра зазвичай з'являється ввечері. Тримайте павербанк зарядженим.";
    var left = s.until - s.now, len = s.then === null ? null : s.then - s.until;
    return "Зарядіть павербанк " + till(s.until) + ": далі " + (len === null ? "світла не буде щонайменше " + dur(s.end - s.until) : dur(len) + " без світла") + "." +
      (left <= 60 ? " Часу мало — почніть з телефона." : len === null || len >= 180 ? " Їжу приготуйте теж заздалегідь." : "");
  }
  function renderNow() {
    var d = DATA, box = $("now");
    if (!d) { box.hidden = true; return; }
    // YASNO не віддало графіків: блок не ховаємо (на нього веде «Зараз» у меню), а чесно пояснюємо
    if (!d.schedule.groups.length) {
      box.className = "card now";
      box.innerHTML = '<p class="now-k">Зараз</p><h2 class="now-t">Графіки груп поки недоступні</h2>' +
        '<p class="now-a">YASNO зараз не віддає графіків — покажемо, щойно відповість (перевіряємо кожні 10 хвилин). ' +
        'Прогноз відключень понад графік — <a href="#forecast">нижче</a>, чергу за адресою можна <a href="#find">знайти вже зараз</a>.</p>';
      box.hidden = false;
      return;
    }
    var name = myGroup(), g = d.schedule.groups.filter(function (x) { return x.name === name; })[0], html, cls = "card now";
    if (!g) {
      // Кнопка — це нативний список, накритий кнопкою: на телефоні відкривається системний вибір
      html = '<div class="now-ask"><div><h2>Коли у вас вимкнуть і коли дадуть світло?</h2><p>Оберіть свою групу — покажемо графік на сьогодні й завтра та відлік. Її запам\'ятає лише цей браузер.</p></div>' +
        '<div class="now-pick"><label class="now-pickbtn"><span aria-hidden="true">Обрати групу</span><select id="now-group" aria-label="Обрати групу"><option value="">Обрати групу</option>' +
        d.schedule.groups.map(function (x) { return "<option>" + esc(x.name) + "</option>"; }).join("") + '</select></label><a href="#find">Не знаю — знайти за адресою</a></div></div>';
    } else {
      var s = nowState(g.days, new Date()), sig = d.forecast.signals || {}, age = (Date.now() - new Date(d.updated_at)) / 60000;
      var warn = sig.emergency_today || sig.kyiv_emergency_announced ? "У Києві повідомляли про екстрені відключення: графік зараз може не діяти."
        : age > 40 ? "Немає свіжих даних: показуємо графік, збережений " + fmt(d.updated_at, { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }) + "." : "";
      var head = '<p class="now-k">Зараз · група ' + esc(name) + ' <a href="#schedule">змінити</a></p>';
      if (!s) {
        html = head + '<h2 class="now-t">Графіка на сьогодні немає</h2><p class="now-a">YASNO не показує чинного графіка для вашої групи. Перевіряємо кожні 10 хвилин.</p>' + nowDays(g, new Date());
      } else {
        cls += s.off ? " is-off" : " is-on";
        var wait = s.until === null ? null : s.until - s.now;
        html = '<div class="now-main"><div>' + head + '<h2 class="now-t">' + (s.off ? "За графіком світла&nbsp;немає" : "За графіком світло&nbsp;є") + "</h2>" +
          '<p class="now-n">' + (wait === null ? (s.off ? "Щонайменше до півночі" : s.known ? "Відключень попереду немає" : "Сьогодні більше не вимикатимуть")
            : (s.off ? "Дадуть " : "Вимкнуть ") + clock(s.until)) + "</p></div>" +
          (wait === null ? "" : '<p class="now-c"><span>через</span><b>' + (wait >= 60 ? Math.floor(wait / 60) + "<small> год </small>" : "") + (wait % 60 || wait < 60 ? (wait % 60) + "<small> хв</small>" : "") + "</b></p>") + "</div>" +
          '<div class="now-bar" aria-hidden="true">' + s.today.map(function (o) { return '<span style="left:' + o[0] / 14.4 + "%;width:" + (o[1] - o[0]) / 14.4 + '%"></span>'; }).join("") +
          '<b style="left:' + s.now / 14.4 + '%"></b></div><div class="now-ax" aria-hidden="true"><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></div>' +
          nowDays(g, new Date()) + nowChanges(g, new Date()) +
          '<p class="now-a"><b>Порада.</b> ' + esc(nowAdvice(s)) + "</p>";
      }
      html += (warn ? '<p class="now-w">' + esc(warn) + "</p>" : "") + '<p class="now-f">Це графік YASNO, а не датчик: насправді можуть вимкнути чи дати в інший час.</p>';
      html += nowBot(d.bot, name);
    }
    box.className = cls; box.hidden = false;
    if (box.dataset.html === html) return;      // не перемальовуємо дарма: відкритий список груп не закриється
    box.dataset.html = html; $("now-body").innerHTML = html;
    var sel = $("now-group"); if (sel) sel.onchange = function () { if (sel.value) chooseGroup(sel.value); };
    var tg = $("now-tg-go"); if (tg) tg.onclick = function () { try { localStorage.setItem("kpo_tg_" + name, "1"); } catch (e) {} };
  }
  // Графік групи на сьогодні й завтра двома рядками — одразу на першому екрані.
  // «Немає графіка» і «немає відключень» — різні речі: статус YASNO кажемо прямо.
  function nowDays(g, date) {
    var today = isoKyiv(date), tom = isoKyiv(new Date(date.getTime() + 864e5)), days = g.days || {};
    // Діапазон часу не розриваємо між рядками (nowrap), тому HTML, а не текст
    var spans = function (off) { return off.length ? "без світла " + off.map(function (o) { return '<span class="now-tr">' + hhmm(o[0]) + "–" + hhmm(o[1]).replace("24:00", "00:00") + "</span>"; }).join(", ") : "відключень немає"; };
    var emerg = function (st) { return st === "EmergencyShutdowns"; };
    var tSt = g.day === "today" ? g.status : null;
    var row = function (label, iso, text, muted) {
      return '<li' + (muted ? ' class="is-none"' : "") + '><span class="now-dl">' + label + " · " + esc(fmt(iso + "T12:00:00Z", { weekday: "short", day: "numeric", month: "long" })) + "</span> <b>" + text + "</b></li>";
    };
    return '<ul class="now-days" aria-label="Графік групи ' + esc(g.name) + '">' +
      row("Сьогодні", today, days[today] ? spans(days[today]) : emerg(tSt) ? "графік не діє: екстрені відключення" : "чинного графіка немає", !days[today]) +
      row("Завтра", tom, days[tom] ? spans(days[tom]) : emerg(g.tomorrow_status) ? "графік не діє: екстрені відключення" : "ще не опублікували — зазвичай увечері", !days[tom]) +
      "</ul>";
  }
  // Опитування: 7 з 40 хочуть графік у календарі. build_site кладе cal/<група>.ics для кожної групи;
  // календар підписується на адресу й сам її перечитує.
  function renderCal(g) {
    var box = $("cal-add");
    if (!g || !g.days || location.protocol === "file:") { box.hidden = true; return; }
    var https = new URL("cal/" + g.name.replace(".", "-") + ".ics", location.href).href;
    var webcal = https.replace(/^https?:/, "webcal:");
    $("cal-g").textContent = g.name;
    $("cal-google").href = "https://calendar.google.com/calendar/r?cid=" + encodeURIComponent(webcal);
    $("cal-apple").href = webcal;
    $("cal-done").hidden = true;
    $("cal-copy").onclick = function () {
      var done = function (ok) { var p = $("cal-done"); p.hidden = false; p.textContent = ok ? "Посилання скопійовано. Додайте його в календарі як «підписку за URL»." : https; };
      try { navigator.clipboard.writeText(https).then(function () { done(true); }, function () { done(false); }); } catch (e) { done(false); }
    };
    box.hidden = false;
  }
  // Опитування: довіра до графіка — 2,9 з 5. Чесно кажемо, скільки разів графік групи на сьогодні
  // вже змінювали після публікації: що більше змін, то менше варто покладатися на відлік.
  function nowChanges(g, date) {
    var n = (g.changes || {})[isoKyiv(date)];
    if (n === undefined && !g.changes) return "";
    n = n || 0;
    var word = n % 10 === 1 && n % 100 !== 11 ? "раз" : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20) ? "рази" : "разів";
    return n ? '<p class="now-ch is-ch"><span><b>Графік на сьогодні змінювали ' + n + " " + word + ".</b> " +
        (n >= 2 ? "Час може зсунутися знову — тримайте павербанк зарядженим." : "Відлік уже враховує зміну, але вона може бути не останньою.") + "</span></p>"
      : '<p class="now-ch"><span>Графік на сьогодні не змінювали від публікації.</span></p>';
  }
  // Опитування: 28 з 36 дізналися про відключення, коли світло вже зникло, хоча бот попереджає
  // про зміну графіка й нагадує за 30 хв. Тому пропонуємо бота одразу після вибору групи —
  // посилання /start gX_Y підписує на цю групу без зайвих кроків. Після натискання — компактний рядок.
  function tgLinks(bot, group) {
    var start = "g" + group.replace(".", "_");
    var app = "https://t.me/" + encodeURIComponent(bot) + "?start=" + start;
    var web = "https://web.telegram.org/a/#?tgaddr=" + encodeURIComponent("tg://resolve?domain=" + bot + "&start=" + start);
    var phone = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent) || (navigator.maxTouchPoints > 1 && /Mac/.test(navigator.platform));
    return { main: phone ? app : web, alt: phone ? web : app, altText: phone ? "Немає Telegram? Відкрийте у браузері" : "Відкрити в застосунку Telegram" };
  }
  function nowBot(bot, group) {
    if (!bot) return "";
    var l = tgLinks(bot, group), done = false;
    try { done = localStorage.getItem("kpo_tg_" + group) === "1"; } catch (e) {}
    if (done) return '<p class="now-tg-s">Сповіщення для групи ' + esc(group) + ' — у <a href="' + esc(l.main) + '" rel="noopener" target="_blank">Telegram-боті</a>.</p>';
    return '<div class="now-tg"><a class="now-tg-go" id="now-tg-go" href="' + esc(l.main) + '" rel="noopener" target="_blank">' +
      '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><path d="M21.4 3.6 2.9 10.7c-1.3.5-1.2 1.2-.2 1.5l4.7 1.5 1.8 5.6c.2.6.4.8.9.8.4 0 .6-.2.9-.4l2.3-2.2 4.7 3.5c.9.5 1.5.2 1.7-.8l3.1-14.6c.3-1.3-.5-1.9-1.4-1.6Zm-3.6 3.2-8.6 7.8-.3 3.6-1.6-5 10.5-6.6Z"/></svg>' +
      "Сповіщати мене в Telegram</a>" +
      '<p><b>Бот напише сам</b>, коли графік групи ' + esc(group) + ' змінять, і нагадає за 30 хв до відключення. Підписка в один клік, без адреси.</p>' +
      '<div class="now-tg-altw"><a class="now-tg-alt" href="' + esc(l.alt) + '" rel="noopener" target="_blank">' + l.altText + "</a></div></div>";
  }

  // ---------- На головний екран ----------
  function initInstall() {
    var row = $("install"), btn = $("install-go"), note = $("install-note"), ask = null;
    var ua = navigator.userAgent, ios = /iPhone|iPad|iPod/.test(ua) || (navigator.maxTouchPoints > 1 && /Mac/.test(navigator.platform));
    var safari = /Safari/.test(ua) && !/Chrome|Chromium|CriOS|FxiOS|Edg|OPR/.test(ua);
    if (matchMedia("(display-mode: standalone)").matches || navigator.standalone) return;   // уже відкрито як застосунок
    window.addEventListener("beforeinstallprompt", function (e) { e.preventDefault(); ask = e; row.hidden = false; });
    window.addEventListener("appinstalled", function () { row.hidden = true; });
    if (ios || safari) row.hidden = false;      // Safari не має кнопки встановлення — лише своє меню
    btn.onclick = function () {
      if (ask) { ask.prompt(); ask.userChoice.then(function () { ask = null; row.hidden = true; }); return; }
      note.hidden = !note.hidden;
      btn.setAttribute("aria-expanded", String(!note.hidden));
      note.textContent = ios ? "Натисніть «Поділитися», тоді «На Початковий екран»." : "У меню Safari: «Файл» → «Додати в Dock».";
    };
  }
  if ("serviceWorker" in navigator && location.protocol !== "file:") navigator.serviceWorker.register("sw.js").catch(function () {});
  initInstall();

  // Висновок простими словами над картками: що все це означає для завтра (одне речення + до 3 фактів).
  function tmSummary(d) {
    var f = d.forecast, off = f.official || {}, s = f.signals || {}, p = off.plan, by = {};
    (d.news || []).forEach(function (n) { by[n.scope] = n; });
    var emerg = !!(s.emergency_today || s.kyiv_emergency_announced), hit = by.kyiv || by.kyiv_region;
    var tmin = s.t_min, frost = tmin !== null && tmin !== undefined && tmin <= -10;
    var head, tone;
    if (emerg) { head = "Сьогодні в Києві аварійні відключення, тож завтра вони можуть тривати"; tone = "hot"; }
    else if (by.kyiv) { head = "Була атака на енергетику Києва: завтра можливі відключення понад графік"; tone = "hot"; }
    else if (p && p.outages) { head = "Завтра діятимуть графіки відключень"; tone = "warm"; }
    else if (frost) { head = "Сильний мороз: мережа під більшим навантаженням"; tone = "warm"; }
    else if (p && p.outages === false) { head = "На завтра відключень не планують"; tone = "calm"; }
    else { head = "Поки нічого не вказує на відключення понад графік"; tone = "calm"; }
    var facts = [];
    var pt = off.plan_today;
    if (p) facts.push(p.outages === false ? "Укренерго не планує відключень на завтра." :
      p.outages ? "Укренерго вже оголосило графіки на завтра: до " + q(p.queues_max) + " черги одночасно, тобто до ≈" +
        offHours(p.queues_max) + " год без світла на добу для однієї групи." : "Укренерго написало про завтра, але без подробиць.");
    else if (pt && pt.outages && pt.queues_max)
      facts.push("Офіційного плану на завтра ще немає (зазвичай близько 19:30–20:00). Якщо буде як сьогодні: до " + q(pt.queues_max) +
        " черги одночасно, тобто до ≈" + offHours(pt.queues_max) + " год без світла на добу. Зазвичай завтра відрізняється від сьогодні не більш ніж на 1 чергу (≈4 год).");
    else facts.push("Офіційного плану на завтра ще немає: зазвичай його публікують близько 19:30–20:00." +
      (pt && pt.outages ? " Сьогодні графіки діяли." : ""));
    if (emerg && (p && p.outages || pt && pt.outages)) facts.push("У дні з екстреними світла буває менше, ніж за графіком.");
    if (tmin !== null && tmin !== undefined)
      facts.push("Вночі " + temp(tmin) + (tmin <= -10 ? ": сильний мороз, мережа під навантаженням." : tmin <= -3 ? ": мороз, навантаження трохи вище." : ": сильного морозу немає."));
    facts.push(hit ? "За останні 48 годин повідомляли про удар по енергетиці " + (by.kyiv ? "Києва" : "Київщини") + "."
      : "Про удари по енергетиці Києва й Київщини за 48 годин не повідомляли.");
    return { head: head, tone: tone, facts: facts };
  }

  function renderTomorrow(d) {
    var f = d.forecast, off = f.official || {};
    var sm = tmSummary(d);
    $("tm-sum").className = "tm-sum " + sm.tone;
    $("tm-sum-h").textContent = sm.head;
    $("tm-sum-l").innerHTML = sm.facts.map(function (x) { return "<li>" + esc(x) + "</li>"; }).join("");
    $("tm-sum").hidden = false; $("tm-more").hidden = false;

    var p = off.plan, t = off.plan_today;
    if (p) {
      $("tm-official-t").textContent = planText(p);
      $("tm-official-d").innerHTML = "Оголосили о " + esc(fmt(p.posted_at, { hour: "2-digit", minute: "2-digit" })) + ' · <a href="' + esc(p.link) + '" rel="noopener" target="_blank">допис Укренерго</a>';
    } else {
      $("tm-official-t").textContent = "Ще не оголосили";
      $("tm-official-d").innerHTML = "Зазвичай близько 19:30–20:00." + (t ? " Сьогодні " + (t.outages === false ? "відключень не планували" : t.outages ? "діяли графіки, до " + q(t.queues_max) + " черги одночасно" : "було повідомлення без подробиць") + ' · <a href="' + esc(t.link) + '" rel="noopener" target="_blank">допис</a>' : "");
    }

    var news = [];
    if (off.emergency) news.push(["Екстрені відключення в Києві", off.emergency]);
    if (off.damage) news.push(["Атака на енергетику", off.damage]);
    $("tm-news").innerHTML = news.length
      ? '<p class="strong">Офіційні повідомлення за добу</p>' + news.map(function (n) {
          return '<p class="tm-q"><b>' + esc(n[0]) + ".</b> «" + esc(n[1].quote) + '» <a href="' + esc(n[1].link) + '" rel="noopener" target="_blank">' + esc(n[1].source) + ", " + esc(fmt(n[1].posted_at, { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" })) + "</a></p>";
        }).join("")
      : "";

    // Удари по енергетиці з новин медіа за 48 год — три картки, без назв об'єктів.
    // Картка є завжди, навіть коли тихо: так одним поглядом видно, де щось сталося.
    var media = d.news || [], by = {};
    media.forEach(function (n) { by[n.scope] = n; });
    var STATE = {
      "Удар по енергетиці, є знеструмлення": ["Є знеструмлення", "hot"],
      "Удар по енергетиці, є пошкодження": ["Є пошкодження", "warm"],
      "Удар по енергетиці": ["Повідомляли про удар", "warm"]
    };
    function when(iso) {
      var day = fmt(iso, { year: "numeric", month: "2-digit", day: "2-digit" }), now = new Date();
      var today = fmt(now.toISOString(), { year: "numeric", month: "2-digit", day: "2-digit" });
      var yday = fmt(new Date(now - 864e5).toISOString(), { year: "numeric", month: "2-digit", day: "2-digit" });
      var t = fmt(iso, { hour: "2-digit", minute: "2-digit" });
      return (day === today ? "сьогодні" : day === yday ? "учора" : fmt(iso, { day: "numeric", month: "long" })) + " о " + t;
    }
    $("tm-media").innerHTML = '<div class="nw">' + [["kyiv", "Київ"], ["kyiv_region", "Київщина"], ["ukraine", "Інші області"]].map(function (a) {
        var n = by[a[0]];
        if (!n) return '<div class="nw-c calm"><p class="nw-where">' + a[1] + '</p><p class="nw-state">Не повідомляли</p></div>';
        var st = STATE[n.summary] || ["Повідомляли про удар", "warm"];
        var tone = a[0] === "ukraine" ? "far" : st[1];   // інші області — для контексту, не тривожимо червоним
        return '<div class="nw-c ' + tone + '"><p class="nw-where">' + a[1] + '</p><p class="nw-state">' + st[0] + '</p>' +
          '<p class="nw-meta">' + when(n.posted_at) + (n.count > 1 ? " · " + n.count + " " + plural(n.count, "повідомлення", "повідомлення", "повідомлень") : "") +
          '</p><p class="nw-meta"><a class="nw-src" href="' + esc(n.link) + '" rel="noopener" target="_blank">' + esc(n.source) + " ↗</a></p></div>";
      }).join("") + "</div>";
  }

  // Тривога зараз. КМДА пише допис тієї ж секунди, що й сирена, тож усе залежить від того, як часто
  // питаємо. Посередник (address_api + /alert) читає канал напряму; без нього — data.json (до 10 хв).
  var ALERT = { file: null, fileAt: 0, live: null, liveAt: 0, shown: undefined, lastPoll: 0, wait: false };
  var LIVE_FRESH_MS = 3 * 60000;                         // свіжа відповідь посередника важливіша за data.json
  var POLL_MS = 15000, POLL_BG_MS = 30000;               // відкрита вкладка / вкладка у фоні зі сповіщеннями

  /** Який стан показувати: { a: тривога або null, live: чи напряму }. Зник зв'язок — це не відбій:
   *  файл міг вийти після останньої відповіді посередника, але дані для нього зібрано раніше. Тому йому
   *  віримо, лише коли він новіший із запасом на збір і публікацію або знає про пізнішу тривогу. */
  var FILE_LAG_MS = 15 * 60000;
  function alertState(now) {
    var L = ALERT.live, F = ALERT.file;
    if (!L) return { a: F, live: false };
    var fresh = now - ALERT.liveAt < LIVE_FRESH_MS;
    var fileKnowsMore = ALERT.fileAt > ALERT.liveAt + FILE_LAG_MS || (F && new Date(F.since).getTime() > ALERT.liveAt);
    if (!fresh && fileKnowsMore) return { a: F, live: false };
    return { a: L.state === "active" ? { since: L.since, red: !!L.red } : null, live: fresh };
  }
  /** Що змінилося: "start" | "red" (загроза зросла) | "clear" | null. prev undefined — сторінку щойно відкрито. */
  function alertEvent(prev, a) {
    if (a && (!prev || prev.since !== a.since)) return "start";
    if (a && a.red && !prev.red) return "red";
    if (!a && prev) return "clear";
    return null;
  }
  window.KPO_ALERT = { state: alertState, event: alertEvent, store: ALERT };   // для перевірок у браузері

  function hm(iso) { return fmt(iso, { hour: "2-digit", minute: "2-digit" }); }
  function alertName(a) { return a.red ? "Ракетна загроза" : "Повітряна тривога"; }

  function renderAlert(d) {
    if (d) {
      ALERT.fileAt = new Date(d.generated_at).getTime();
      // Без інтернету сторінка відкривається зі збереженої копії: давня тривога в ній уже нічого не означає
      ALERT.file = Date.now() - ALERT.fileAt < 3600000 ? d.forecast.alert_now || null : null;
    }
    var s = alertState(Date.now()), a = s.a, ev = alertEvent(ALERT.shown, a), box = $("alert-now");
    box.hidden = !a;
    if (a) {
      box.className = "alert-now" + (a.red ? " red" : "");
      box.innerHTML = "<b>Зараз у Києві " + (a.red ? "ракетна загроза" : "повітряна тривога") + "</b> · з " + esc(hm(a.since)) +
        ". Ідіть в укриття. Дані КМДА, " + (s.live ? "перевіряємо кожні 15 секунд" : "можуть запізнюватися до 10 хвилин") +
        ". Сайт не замінює сирену й застосунок «Повітряна тривога».";
    }
    $("bell-state").textContent = a ? (a.red ? "Зараз ракетна загроза, з " : "Зараз тривога, з ") + hm(a.since)
      : s.live ? "Тривоги в Києві немає · перевірено о " + hm(new Date(ALERT.liveAt).toISOString()) : "Дані можуть запізнюватися до 10 хвилин";
    // data.json міг застаріти: картку показуємо, коли посередник уже відповів (або не зміг)
    if (!ALERT.wait) { if (ev) announce(ev, a || ALERT.shown); ALERT.shown = a; }
    drawBell();
    document.title = (a ? (a.red ? "Ракетна загроза" : "Тривога") + " у Києві · " : "") + TITLE;
  }

  var TITLE = document.title, toastTimer = null;
  var GLYPH = {
    warn: '<path d="M12 3.5 2.8 19.5h18.4L12 3.5Z"/><path d="M12 10v4M12 16.9h.01"/>',
    red: '<path d="M12 3.5 2.8 19.5h18.4L12 3.5Z"/><path d="M12 10v4M12 16.9h.01"/>',
    clear: '<path d="M19.5 6.5 9.5 17l-5-5"/>',
    better: '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4"/>',
    worse: '<path d="M20 14.2A8.2 8.2 0 0 1 9.8 4a8.2 8.2 0 1 0 10.2 10.2Z"/>',
    same: '<path d="M5 9.5h14M5 14.5h14"/>'
  };
  function kind(e) { return e.type === "clear" ? "clear" : e.red ? "red" : "warn"; }
  function icon(k) {
    return '<span class="nt-i nt-' + k + '"><svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">' + GLYPH[k] + "</svg></span>";
  }
  function evTitle(e) { return e.type === "clear" ? "Відбій тривоги" : alertName(e); }
  function evText(e) { return e.type === "clear" ? "Можна виходити з укриття." : "Київ. Ідіть в укриття."; }

  // Картка збоку: тривога лишається, доки її не закриють або не буде відбою; відбій зникає сам
  function announce(ev, a) {
    var clear = ev === "clear", now = new Date().toISOString();
    var e = { type: ev, at: clear ? now : ev === "red" ? now : a.since, red: !clear && a.red };
    var key = "kpo-alert-closed", closed = null;
    try { closed = sessionStorage.getItem(key); } catch (x) {}
    if (ev === "start" && closed === a.since + a.red) return;    // цю саму вже закрили (оновили сторінку)
    remember([e], true);
    showToast(kind(e), evTitle(e), Date.now() - new Date(e.at) < 90000 ? "зараз" : "з " + hm(e.at), evText(e), clear, function () {
      if (!clear) try { sessionStorage.setItem(key, a.since + a.red); } catch (y) {}
    });
    if (document.hidden && bgOn()) {
      try {
        notify(evTitle(e) + " · Київ", evText(e), !clear);
      } catch (x) {}
    }
  }
  function showToast(k, title, time, text, auto, onClose) {
    var t = $("toast");
    clearTimeout(toastTimer);
    $("toast-icon").innerHTML = icon(k);
    $("toast-title").textContent = title;
    $("toast-time").textContent = time;
    $("toast-text").textContent = text;
    var b = $("bell"); b.classList.remove("ringing"); void b.getBoundingClientRect(); b.classList.add("ringing");
    $("toast-close").onclick = function (x) { x.stopPropagation(); if (onClose) onClose(); hideToast(); };
    t.onclick = function () { hideToast(); openBell(true); };
    if (!$("bell-panel").hidden) return;   // відкрито список — подія вже в ньому
    t.hidden = false;
    void t.offsetWidth;                    // щоб виїзд спрацював і для другої картки поспіль
    t.classList.add("in");
    if (auto) toastTimer = setTimeout(hideToast, 15000);
  }
  function hideToast() {
    var t = $("toast"); t.classList.remove("in");
    setTimeout(function () { if (!t.classList.contains("in")) t.hidden = true; }, 520);
  }

  // Дзвіночок: лише сьогоднішні події (доба — за Києвом), опівночі список починається заново. Зберігаються лише в цьому браузері; точні часи дає посередник (events)
  var BELL = { items: recall("kpo-notifs", []), seen: recall("kpo-notifs-seen", 0), got: {} };
  if (!Array.isArray(BELL.items)) BELL.items = [];
  if (!BELL.seen) { BELL.seen = Date.now(); store("kpo-notifs-seen", BELL.seen); }   // перший візит: історія вже «прочитана»
  function recall(k, def) { try { var v = JSON.parse(localStorage.getItem(k)); return v == null ? def : v; } catch (e) { return def; } }
  function store(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  function ms(iso) { return new Date(iso).getTime(); }
  function remember(list, isNew) {
    list.forEach(function (e) {
      if (["start", "red", "clear"].indexOf(e.type) < 0 || !ms(e.at)) return;
      // та сама подія: сайт помітив її на кілька секунд пізніше за допис КМДА — лишаємо точний час
      var same = BELL.items.filter(function (x) { return x.type === e.type && Math.abs(ms(x.at) - ms(e.at)) < 4 * 60000; })[0];
      if (same) { if (ms(e.at) < ms(same.at)) same.at = e.at; if (isNew && !same.got) same.got = Date.now(); return; }
      BELL.items.push({ type: e.type, at: e.at, red: !!e.red, got: isNew ? Date.now() : 0 });
    });
    BELL.items = BELL.items.sort(function (x, y) { return ms(y.at) - ms(x.at); }).slice(0, 20);
    drawBell();
  }
  function dayKyiv(iso) { return fmt(iso, { year: "numeric", month: "2-digit", day: "2-digit" }); }
  // Учорашнє прибираємо, крім тривоги, що почалася до півночі й досі триває
  function dropOld() {
    var today = dayKyiv(new Date().toISOString()), since = ALERT.shown ? ms(ALERT.shown.since) : Infinity;
    BELL.items = BELL.items.filter(function (x) { return dayKyiv(x.at) === today || ms(x.at) >= since - 1000; });
    store("kpo-notifs", BELL.items);
  }

  // «Що далі»: стане краще чи гірше. Числа рахує src/forecast/trend.py, а текст складаємо тут,
  // бо лише браузер знає обрану групу (вона нікуди не надсилається).
  var NEXT = { items: [], known: null };
  function hours(m) { return q(Math.round(m / 30) / 2) + " год"; }
  function trendOf(diff, eps) { return diff <= -eps ? "better" : diff >= eps ? "worse" : "same"; }
  function outlookNotes(d, group, now) {
    var T = d.trend || {}, out = [], today = dayKyiv(now.toISOString()), x = T.schedule;
    function isToday(date) { return dayKyiv(date + "T12:00:00Z") === today; }
    if (x) {
      var mine = group && x.groups[group], names = Object.keys(x.groups), td = isToday(x.date), k;
      var avg = function (i) { return names.reduce(function (a, n) { return a + x.groups[n][i]; }, 0) / names.length; };
      var was = mine ? mine[0] : avg(0), will = mine ? mine[1] : avg(1);
      k = trendOf(will - was, 30);
      out.push({ id: "schedule" + x.date + x.at, kind: k, at: x.at, href: "#schedule",
        title: (td ? "Сьогодні" : "Завтра") + (k === "better" ? " світла більше" : k === "worse" ? " світла менше" : td ? " — як учора" : " — як сьогодні"),
        text: (mine ? "Група " + group : "У середньому по групах Києва") + ": без світла " + hours(will) +
          (k === "same" ? ", майже без змін." : (td ? ", учора було " : ", сьогодні — ") + hours(was) + ".") });
    }
    if (T.plan) {
      var p = T.plan, kp = trendOf((p.now[1] - p.before[1]) || (p.now[0] - p.before[0]), 0.1);
      out.push({ id: "plan" + p.date + p.at, kind: kp, at: p.at, href: "#tomorrow",
        title: kp === "better" ? "Завтра обмежень менше" : kp === "worse" ? "Завтра обмежень більше" : "Завтра обмеження такі самі",
        text: "План Укренерго: " + (p.now[1] ? "до " + q(p.now[1]) + (p.now[1] === 1 ? " черги" : " черг") : "без відключень") + ", сьогодні — " + (p.before[1] ? "до " + q(p.before[1]) : "без відключень") + ". Години по групах ще не вийшли." });
    }
    if (T.risk) {
      var r = T.risk, up = r.p > r.p_before;
      out.push({ id: "risk" + r.date + r.level, kind: up ? "worse" : "better", at: r.at, href: "#forecast",
        title: up ? "Ризик екстрених зріс" : "Ризик екстрених знизився",
        text: "Завтра " + Math.round(r.p * 100) + "%, на сьогодні було " + Math.round(r.p_before * 100) + "%. Прогноз моделі." });
    }
    // Тиждень — раз на день, о 08:00 за Києвом, і лише якщо на перевірці модель краща за середню частоту
    var w = d.week && d.week.week, hh = +new Intl.DateTimeFormat("en-GB", { timeZone: TZ, hour: "2-digit", hourCycle: "h23" }).format(now);
    if (w && w.skill > 0 && w.base && hh >= 8) {
      var kw = w.p <= w.base * .8 ? "better" : w.p >= w.base * 1.25 ? "worse" : "same";
      var at8 = new Date(now); at8.setUTCMinutes(0, 0, 0); at8 = new Date(at8.getTime() - (hh - 8) * 3600000);
      out.push({ id: "week" + today, kind: kw, at: at8.toISOString(), href: "#week",
        title: kw === "better" ? "Спокійніший тиждень" : kw === "worse" ? "Ризикованіший тиждень" : "Звичайний тиждень",
        text: "Ризик екстрених за 7 днів — " + Math.round(w.p * 100) + "%, зазвичай " + Math.round(w.base * 100) + "%. Орієнтир, а не графік." });
    }
    return out.filter(function (n) { return dayKyiv(n.at) === today; }).sort(function (a, b) { return ms(b.at) - ms(a.at); });
  }
  window.KPO_NEXT = outlookNotes;          // для перевірок у браузері
  function renderNext(d) {
    NEXT.items = outlookNotes(d, myGroup(), new Date());
    var fresh = NEXT.known && NEXT.items.filter(function (n) { return NEXT.known.indexOf(n.id) < 0; });
    NEXT.known = (NEXT.known || []).concat(NEXT.items.map(function (n) { return n.id; }));
    // Картка — лише для нового, що вийшло, поки сайт відкрито, і ніколи поверх тривоги
    if (fresh && fresh.length) {
      var n = fresh[0];
      fresh.forEach(function (f) { f.got = Date.now(); BELL.got[f.id] = f.got; });
      if (!ALERT.shown) {
        showToast(n.kind, n.title, "зараз", n.text, true);
        if (document.hidden && bgOn()) try { notify(n.title, n.text, false, "kpo-next"); } catch (e) {}
      }
    }
    NEXT.items.forEach(function (n) { n.got = BELL.got[n.id] || 0; });
    drawBell();
  }
  function unread(x) { return Math.max(ms(x.at), x.got || 0) > BELL.seen; }
  function drawBell() {
    dropOld();
    var n = BELL.items.concat(NEXT.items).filter(unread).length, open = !$("bell-panel").hidden, today = dayKyiv(new Date().toISOString());
    $("bell-n").hidden = !n || open;
    $("bell-n").textContent = n > 9 ? "9+" : n;
    $("bell").setAttribute("aria-label", "Сповіщення" + (n ? ", нових: " + n : ""));
    $("bell-next-box").hidden = !NEXT.items.length;
    $("bell-next").innerHTML = NEXT.items.map(function (x) {
      return '<li class="' + (unread(x) ? "new" : "") + '"><a href="' + x.href + '">' + icon(x.kind) + '<div class="nt-b"><p class="nt-h"><b>' + esc(x.title) + "</b><time>" + esc(hm(x.at)) + "</time></p><p>" + esc(x.text) + "</p></div></a></li>";
    }).join("");
    $("bell-list").innerHTML = BELL.items.map(function (e) {
      var when = (dayKyiv(e.at) === today ? "" : "вчора, ") + hm(e.at);
      return '<li class="' + (unread(e) ? "new" : "") + '">' + icon(kind(e)) + '<div class="nt-b"><p class="nt-h"><b>' + evTitle(e) + "</b><time>" + esc(when) + "</time></p><p>" +
        (e.type === "clear" ? "Київ. За даними КМДА." : e.type === "red" ? "Загроза зросла під час тривоги." : "Київ. За даними КМДА.") + "</p></div></li>";
    }).join("") || '<li class="empty">Сьогодні тривог ще не було</li>';
  }
  function openBell(on) {
    $("bell-panel").hidden = !on;
    $("bell").setAttribute("aria-expanded", on ? "true" : "false");
    if (on) hideToast();
    drawBell();                                             // нові ще позначені крапкою
    if (on) { BELL.seen = Date.now(); store("kpo-notifs-seen", BELL.seen); }
  }
  function initBell() {
    $("bell-wrap").hidden = false;
    $("bell").onclick = function () { openBell($("bell-panel").hidden); };
    $("bell-next").onclick = function (e) { if (e.target.closest("a")) openBell(false); };
    document.addEventListener("click", function (e) { if (!$("bell-panel").hidden && !e.target.closest("#bell-wrap, #toast")) openBell(false); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !$("bell-panel").hidden) { openBell(false); $("bell").focus(); } });
    $("bell-bg").onchange = function () {
      if (bgOn()) { store("kpo-alert-bg", 0); return drawBg(); }
      Promise.resolve(Notification.requestPermission()).then(function (p) {
        if (p !== "granted") return drawBg("Браузер не дав дозволу. Увімкніть сповіщення для цього сайту біля адресного рядка.");
        store("kpo-alert-bg", 1);
        drawBg("Надсилаємо пробне сповіщення…");
        // одразу видно, чи пропускає сповіщення комп'ютер, а не лише браузер
        var n = notify("Сповіщення ввімкнено", "Так виглядатиме тривога, поки сайт відкритий в іншій вкладці.", false);
        n.onshow = function () { drawBg("Надіслали пробне. Не бачите? Дозвольте браузеру сповіщення в налаштуваннях комп'ютера."); };
        n.onerror = function () { store("kpo-alert-bg", 0); drawBg("Комп'ютер не показав сповіщення. Дозвольте їх браузеру в налаштуваннях системи."); };
      });
    };
    drawBg(); drawBell();
  }

  // Сповіщення браузера, коли сайт відкрито у фоновій вкладці. Лише комп'ютер: на телефоні браузер
  // присипляє вкладку, і обіцяти сповіщення було б нечесно — там надійний застосунок.
  var BG_OK = "Notification" in window && !/Android|iPhone|iPad|Mobile/i.test(navigator.userAgent);
  function bgOn() { return BG_OK && Notification.permission === "granted" && recall("kpo-alert-bg", 0) === 1; }
  function notify(title, body, stay, tag) {   // різні tag: новий графік не затирає тривогу
    var n = new Notification(title, { body: body, tag: tag || "kpo-alert", renotify: true, icon: "icon-192.png", requireInteraction: stay });
    n.onclick = function () { window.focus(); n.close(); };
    return n;
  }
  // Де сповіщення неможливі або заборонені, перемикача немає; note — пояснення після натиску
  function drawBg(note) {
    $("bell-bg-row").hidden = !BG_OK || (Notification.permission === "denied" && !note);
    $("bell-bg").checked = bgOn();
    $("bell-bg").disabled = BG_OK && Notification.permission === "denied";
    $("bell-bg-note").textContent = note || "Тривоги й новий графік, поки сайт відкритий в іншій вкладці";
  }
  function initLiveAlert(api) {
    if (!api || ALERT.timer) return;
    var url = api.replace(/\/+$/, "") + "/alert", busy = false;
    function poll(force) {
      var now = Date.now();
      if (busy || (document.hidden && !bgOn())) return;
      if (!force && now - ALERT.lastPoll < (document.hidden ? POLL_BG_MS : POLL_MS) - 1000) return;
      busy = true; ALERT.lastPoll = now;
      var stop = window.AbortController ? new AbortController() : null, cut = setTimeout(function () { if (stop) stop.abort(); }, 10000);
      fetch(url, { cache: "no-store", signal: stop ? stop.signal : undefined }).then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
        if (!j || (j.state !== "active" && j.state !== "clear")) return;   // «не знаємо» чи помилка — стан не міняємо
        ALERT.live = j; ALERT.liveAt = Date.now();
        if (Array.isArray(j.events)) remember(j.events, false);
      }).catch(function () {}).then(function () { clearTimeout(cut); busy = false; ALERT.wait = false; renderAlert(null); });
    }
    poll(true);
    ALERT.timer = setInterval(poll, POLL_MS);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) poll(true); });
  }

  function renderSchedule(s, f, bot) {
    var sel = $("group"), saved = localStorage.getItem("kpo-group");
    // Без графіків не лишаємо порожніх сітки й карток: ховаємо все, що від графіка залежить
    $("schedule").classList.toggle("no-sched", !s.groups.length);
    if (!s.groups.length) {
      $("schedule-warn").hidden = false;
      $("schedule-warn").textContent = "YASNO зараз не віддає графіків — покажемо, щойно відповість (перевіряємо кожні 10 хвилин). Чергу за адресою знайти вже можна.";
      return;
    }
    sel.innerHTML = s.groups.map(function (g) { return '<option value="' + esc(g.name) + '">' + esc(g.name) + "</option>"; }).join("");
    sel.value = s.groups.some(function (g) { return g.name === saved; }) ? saved : s.groups[0].name;
    var L = LEVEL[f.level];

    function draw() {
      var g = s.groups.filter(function (x) { return x.name === sel.value; })[0];
      if (!g) { g = s.groups[0]; sel.value = g.name; }   // збережена черга зникла з даних YASNO
      if (window.KPO_ON_GROUP) window.KPO_ON_GROUP(g.name);
      // «Завтра» — за датою в Києві: після опівночі YASNO ще кілька годин віддає вже сьогоднішній день як tomorrow
      var todayKyiv = fmt(new Date().toISOString(), { year: "numeric", month: "2-digit", day: "2-digit" }).split(".").reverse().join("-");
      var isTomorrow = g.date ? g.date > todayKyiv : g.day === "tomorrow";
      var dayText = g.date ? fmt(g.date + "T12:00:00Z", { weekday: "long", day: "numeric", month: "long" }) : "";
      $("schedule-title").textContent = isTomorrow ? "Ваш графік на завтра" : "Ваш графік";
      $("schedule-sub").textContent = dayText + " · група " + g.name + " · дані YASNO";
      var warn = $("schedule-warn");
      warn.hidden = isTomorrow;
      if (!isTomorrow) warn.textContent = "YASNO ще не опублікувало графік на завтра — зазвичай це стається ввечері. Поки показуємо сьогоднішній.";

      var cells = [], spans = [], total = 0;
      for (var i = 0; i < 48; i++) {
        var m = i * 30, off = g.off.some(function (o) { return m >= o[0] && m < o[1]; });
        cells.push('<span class="' + (off ? "off" : "") + '" data-tip="' + hhmm(m) + "–" + hhmm(m + 30) + (off ? ": за графіком світла немає" : ": за графіком світло є") + '"></span>');
      }
      g.off.forEach(function (o) { spans.push(hhmm(o[0]) + "–" + hhmm(o[1]).replace("24:00", "00:00")); total += o[1] - o[0]; });
      $("hours").innerHTML = cells.join("");
      var h = Math.floor(total / 60), mm = total % 60;
      $("off-text").textContent = spans.length ? "Без світла " + spans.join(", ") + " · разом " + h + " год" + (mm ? " " + mm + " хв" : "") : "За графіком відключень немає";
      // Статус не «графік діє» (екстрені відключення, «чекаємо на графік»): порожні слоти — це НЕ
      // «світло весь день». Ховаємо сітку й вікна, кажемо прямо, що графіка немає.
      var applies = !g.status || g.status === "ScheduleApplies";
      $("schedule").classList.toggle("no-plan", !applies);
      if (!applies) {
        warn.hidden = false;
        warn.textContent = g.status === "EmergencyShutdowns"
          ? "У Києві екстрені відключення: графік YASNO для групи " + g.name + " зараз не діє. Світло можуть вимкнути будь-коли — тримайте павербанк зарядженим."
          : "YASNO ще не опублікувало графік для групи " + g.name + ". Покажемо, щойно з'явиться: перевіряємо кожні 10 хвилин.";
        $("off-text").textContent = "Чинного графіка немає";
      }
      $("hours").setAttribute("aria-label", $("off-text").textContent);
      renderWindows(g, isTomorrow, f);
      renderCal(g);
      if (bot) {   // кнопка відкриває бота й одразу підписує на вибрану чергу (/start g1_1)
        $("tg-top").hidden = false;
        $("tg-top-name").textContent = "@" + bot;
        var own = myGroup() === g.name;       // на чужу чергу не підписуємо
        $("tg-top-go").textContent = own ? "Черга " + g.name + " →" : "Підписатися →";
        // Посилання t.me відкриває ЗАСТОСУНОК Telegram (через tg://). Якщо його немає — як у Safari
        // на Mac без Telegram Desktop — браузер пише «недійсна адреса». Тому на комп'ютері головна
        // кнопка веде у веб-версію Telegram (працює в будь-якому браузері), а на телефоні — у застосунок.
        // Друге посилання під кнопкою — протилежний варіант.
        var start = "g" + g.name.replace(".", "_");
        var app = "https://t.me/" + encodeURIComponent(bot) + (own ? "?start=" + start : "");
        var web = "https://web.telegram.org/a/#?tgaddr=" + encodeURIComponent("tg://resolve?domain=" + bot + (own ? "&start=" + start : ""));
        var phone = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent) || (navigator.maxTouchPoints > 1 && /Mac/.test(navigator.platform));
        $("tg-top").href = phone ? app : web;
        $("tg-web-a").href = phone ? web : app;
        $("tg-web-a").textContent = phone ? "Відкрийте бота у веб-версії" : "відкрийте в застосунку Telegram";
        $("tg-web-lead").textContent = phone ? "Немає застосунку Telegram? " : "Відкриється веб-версія Telegram у браузері. Встановлений Telegram Desktop? ";
        $("tg-web-tail").textContent = phone ? " — у браузері, без встановлення." : ".";
        $("tg-web-top").hidden = false;
        if ($("addr").hidden) $("group-help").innerHTML = "Не знаєте свою чергу? Надішліть адресу <a href=\"#tg-top\">боту в Telegram</a> — він знайде її за даними YASNO.";
      }
    }
    sel.onchange = function () { chooseGroup(sel.value); };               // властивість, а не addEventListener: при автооновленні не дублюється
    window.KPO_REDRAW_SCHEDULE = draw; // щохвилини: «зараз», минулі вікна
    draw();
  }

  // Вікна зі світлом: доповнення графіка до доби (те саме — src/processing/windows.py для бота)
  function lightWindows(off) {
    var spans = off.map(function (o) { return [Math.max(o[0], 0), Math.min(o[1], 1440)]; }).sort(function (a, b) { return a[0] - b[0]; });
    var out = [], t = 0;
    spans.forEach(function (o) { if (o[0] - t >= 30) out.push([t, o[0]]); t = Math.max(t, o[1]); });
    if (1440 - t >= 30) out.push([t, 1440]);
    return out;
  }
  function dur(m) { var h = Math.floor(m / 60), r = m % 60; return h ? h + " год" + (r ? " " + r + " хв" : "") : r + " хв"; }
  function lwAdvice(m) { return m >= 180 ? "Прання, готування, зарядити павербанк" : m >= 90 ? "Приготувати їжу, зарядити телефон і ноутбук" : "Зарядити телефон"; }
  function renderWindows(g, isTomorrow, f) {
    var w = lightWindows(g.off), box = $("windows");
    if (!g.off.length) { box.innerHTML = '<p class="lw-plan"><b>Світло весь день</b> — за графіком відключень немає.</p>'; return; }
    if (!w.length) { box.innerHTML = '<p class="lw-plan"><b>Вікон зі світлом майже немає.</b> Зарядіть усе заздалегідь і тримайте павербанк під рукою.</p>'; return; }
    // «Зараз» має сенс лише для сьогоднішнього графіка
    var now = null;
    if (!isTomorrow) { var p = fmt(new Date().toISOString(), { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).split(":"); now = +p[0] * 60 + +p[1]; }
    // Радимо лише вікна, що ще попереду (для поточного — скільки лишилося)
    var ahead = w.filter(function (x) { return now === null || x[1] > now; });
    if (!ahead.length) { box.innerHTML = '<p class="lw-plan"><b>Сьогодні вікон зі світлом за графіком більше немає.</b> Графік на завтра з\'явиться ввечері.</p>'; return; }
    var left = function (x) { return x[1] - Math.max(x[0], now === null ? 0 : now); };
    var best = ahead.reduce(function (a, b) { return left(b) > left(a) ? b : a; });
    var span = function (x) { return hhmm(x[0]) + "–" + hhmm(x[1]); };
    // Перед найдовшим відключенням — порада зарядитися
    var longestOff = g.off.reduce(function (a, b) { return b[1] - b[0] > a[1] - a[0] ? b : a; });
    var tip = longestOff[1] - longestOff[0] >= 180 && longestOff[0] > 0 && (now === null || longestOff[0] > now)
      ? " Зарядіть павербанк до " + hhmm(longestOff[0]) + ": далі " + dur(longestOff[1] - longestOff[0]) + " без світла." : "";
    var risky = f.level !== "low" ? ' <span class="lw-warn">Ризик понад графік — ' + LEVEL[f.level].lower + ": вікна можуть скоротитися, заряджайтеся раніше.</span>" : "";
    box.innerHTML =
      '<p class="lw-plan"><b>' + (now !== null && best[0] <= now ? "Світло зараз — до " + hhmm(best[1]) : (now !== null ? "Найдовше світло далі: " : "Найдовше світло ") + span(best)) + "</b> (" +
        (now !== null && best[0] <= now ? "ще " : "") + dur(left(best)) + ")" + (left(best) >= 180 ? " — найкращий час для прання й готування." : left(best) >= 90 ? " — встигніть приготувати їжу й зарядитися." : " — встигніть зарядити телефон.") + tip + risky + "</p>" +
      '<ol class="lw-list">' + w.map(function (x) {
        var len = x[1] - x[0], past = now !== null && x[1] <= now, live = now !== null && x[0] <= now && now < x[1];
        return '<li class="lw-i' + (x === best && !past ? " best" : "") + (past ? " past" : "") + '">' +
          '<span class="lw-t">' + span(x) + "</span>" +
          '<span class="lw-d">' + dur(len) + (live ? " · зараз" : past ? " · минуло" : "") + "</span>" +
          '<span class="lw-a">' + (x === best ? "Найдовше · " : "") + lwAdvice(len) + "</span></li>";
      }).join("") + "</ol>";
  }

  // Календар днів: стовпчик = тиждень, рядок = день тижня (Пн…Нд).
  // Заливка — прогноз (рівень), чорна крапка — того дня справді були екстрені,
  // товста рамка — подію пропустили (прогноз був «низький»).
  // Календар перевірки: клітинка — день, стовпчик — тиждень. Інтерактивний:
  // наведення / дотик / стрілки показують картку дня; фільтри підсвічують
  // відключення, промахи й даремні тривоги. Вибір переживає автооновлення.
  var CAL = { filter: "all", date: null };
  var VERDICT = {
    hit:   { t: "Влучили", c: "#4A5A00", bg: "#F2F8DC", d: "Модель попередила напередодні, і світло справді вимикали понад графік." },
    miss:  { t: "Промах", c: "#16181D", bg: "#ECEAE4", d: "Світло вимикали понад графік, а прогноз напередодні був низький." },
    fa:    { t: "Даремна тривога", c: "#8A4B00", bg: "#FFF1DC", d: "Модель попереджала, а світло вимикали лише за графіком." },
    calm:  { t: "Спокійний день", c: "#4A5A00", bg: "#F2F8DC", d: "Прогноз був низький, і понад графік не вимикали — усе збіглося." },
    none:  { t: "Результату ще немає", c: "#6B6E76", bg: "#ECEAE4", d: "Ще не відомо, чи вимикали світло понад графік." }
  };
  function verdict(x) {
    if (x.actual === null || x.actual === undefined) return "none";
    var warn = x.level && x.level !== "low";
    return x.actual ? (warn ? "hit" : "miss") : (warn ? "fa" : "calm");
  }
  var CAL_FILTERS = [["all", "Усі дні"], ["event", "Відключення"], ["miss", "Промахи"], ["fa", "Даремні тривоги"]];
  function calMatch(x, f) { var v = verdict(x); return f === "all" || (f === "event" ? x.actual === true : v === f); }

  function calendar(items, who) {
    if (!items.length) return "";
    items.forEach(function (x) { x.v = verdict(x); });
    var first = new Date(items[0].date + "T12:00:00Z"), shift = (first.getUTCDay() + 6) % 7;  // Пн = 0
    var byDate = {}; items.forEach(function (x) { byDate[x.date] = x; });
    var start = new Date(first.getTime() - shift * 864e5), last = new Date(items[items.length - 1].date + "T12:00:00Z");
    var html = ['<span class="cal-m"></span>'], WD = ["Пн", "", "Ср", "", "Пт", "", "Нд"], n = 0, prevM = null;
    WD.forEach(function (w) { html.push('<span class="cal-wd" aria-hidden="true">' + w + "</span>"); });
    for (var w = new Date(start); w <= last; w = new Date(w.getTime() + 7 * 864e5)) {
      var mid = new Date(w.getTime() + 3 * 864e5), m = mid.getUTCMonth();
      html.push('<span class="cal-m" aria-hidden="true">' + (m !== prevM ? esc(fmt(mid.toISOString(), { month: "short" })) : "") + "</span>");
      prevM = m;
      for (var k = 0; k < 7; k++) {
        var iso = new Date(w.getTime() + k * 864e5).toISOString().slice(0, 10), x = byDate[iso];
        html.push(!x ? '<span class="cal-c none"></span>' :
          '<button type="button" class="cal-c v-' + x.v + (x.live ? " live" : "") + '" data-date="' + iso + '" tabindex="-1" style="--i:' + n + ';background:' + (x.level ? LEVEL[x.level].bar : "var(--track)") +
          '" aria-label="' + esc(x.label) + '">' + (x.actual ? '<i class="cal-dot"></i>' : "") + "</button>");
      }
      n++;
    }
    var counts = {}; CAL_FILTERS.forEach(function (f) { counts[f[0]] = items.filter(function (x) { return calMatch(x, f[0]); }).length; });
    var chips = '<div class="cal-f" role="group" aria-label="Показати на календарі">' + CAL_FILTERS.map(function (f) {
      return '<button type="button" class="chip" data-f="' + f[0] + '" aria-pressed="false"' + (counts[f[0]] ? "" : " disabled") + ">" + f[1] + ' <b>' + counts[f[0]] + "</b></button>";
    }).join("") + "</div>";
    return chips + '<div class="cal-wrap"><div class="cal" role="group" aria-label="Календар перевірки: стрілки — переходити між днями" style="--weeks:' + n + '">' + html.join("") +
      '</div><aside class="cal-card" aria-live="polite"></aside></div>';
  }

  function mountCalendar(root, items, who) {
    root.innerHTML = calendar(items, who);
    if (!items.length) return;
    var byDate = {}; items.forEach(function (x) { byDate[x.date] = x; });
    var cells = [].slice.call(root.querySelectorAll("button.cal-c")), card = root.querySelector(".cal-card");
    var order = cells.map(function (c) { return c.dataset.date; }).sort();
    function blank() {   // нічого не обрано: картка лише підказує, що робити
      cells.forEach(function (c) { c.classList.remove("sel"); c.tabIndex = c.dataset.date === CAL.date ? 0 : -1; });
      card.style.removeProperty("--vb");
      card.innerHTML = '<p class="cc-d">' + (matchMedia("(hover: hover)").matches ? "Наведіть на день" : "Торкніться дня") + ", щоб побачити прогноз і те, що сталося насправді.</p>";
    }
    function show(date, focus, pin) {
      var x = byDate[date]; if (!x) return;
      CAL.date = date;
      if (pin) CAL.pin = date;
      cells.forEach(function (c) { var on = c.dataset.date === date; c.classList.toggle("sel", on); c.tabIndex = on ? 0 : -1; if (on && focus) c.focus(); });
      var V = VERDICT[x.v], pc = x.p === null || x.p === undefined ? null : Math.round(x.p * 100);
      card.style.setProperty("--vb", V.bg);
      card.innerHTML =
        '<p class="cc-date">' + esc(fmt(date + "T12:00:00Z", { weekday: "long", day: "numeric", month: "long" })) + (x.pending === "today" ? " · сьогодні" : x.pending === "tomorrow" ? " · завтра" : "") + "</p>" +
        '<p class="cc-verdict" style="color:' + V.c + '"><i class="cc-ic v-' + x.v + '"></i>' + V.t + "</p>" +
        '<p class="cc-d">' + (x.pending === "today" ? "День ще триває — перевіримо прогноз завтра, коли стане відомо, чи вимикали світло понад графік." :
                              x.pending === "tomorrow" ? "Цей день ще не настав. Прогноз оновлюється до опівночі, а перевіримо його, щойно день мине." : V.d) + (x.start && x.actual ? " Це перший день серії — їх найважче передбачити." : "") + "</p>" +
        '<div class="cc-row"><span>' + (x.pending === "tomorrow" ? "Прогноз зараз" : "Прогноз напередодні") + '</span><b style="color:' + (x.level ? LEVEL[x.level].text : "inherit") + '">' +
          (x.level ? LEVEL[x.level].label : "—") + (pc !== null ? " · " + pc + "%" : "") + "</b></div>" +
        (pc !== null ? '<div class="cc-scale" aria-hidden="true"><i style="left:' + Math.min(100, Math.max(0, pc)) + '%"></i></div>' : "") +
        '<div class="cc-row"><span>Що було насправді</span><b>' + (x.actual === true ? "Відключення понад графік" : x.actual === false ? "Лише за графіком" : x.pending === "tomorrow" ? "День ще не настав" : "Ще невідомо") + "</b></div>" +
        '<div class="cc-row"><span>Звідки прогноз</span><b>' + (x.pending === "tomorrow" ? "Живий — оновлюється до опівночі" : x.live ? "Живий — збережений напередодні" : "Перевірка на історії") + "</b></div>" +
        (x.verified === false && x.actual !== null && x.actual !== undefined ? '<p class="cc-note">Мітка попередня — з дописів ДТЕК або Укренерго, чекає ручної перевірки.</p>' : "");
    }
    function filter(f) {
      CAL.filter = f;
      root.querySelectorAll(".cal-f .chip").forEach(function (b) { var on = b.dataset.f === f; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
      root.querySelector(".cal").classList.toggle("filtering", f !== "all");
      var hit = [];
      cells.forEach(function (c) { var ok = calMatch(byDate[c.dataset.date], f); c.classList.toggle("dim", !ok); if (ok) hit.push(c.dataset.date); });
      if (f !== "all" && hit.length && hit.indexOf(CAL.date) < 0) show(hit[hit.length - 1], false, true);
    }
    root.querySelector(".cal-f").addEventListener("click", function (e) {
      var b = e.target.closest(".chip"); if (b && !b.disabled) filter(b.dataset.f);
    });
    var grid = root.querySelector(".cal");
    grid.addEventListener("click", function (e) { var c = e.target.closest("button.cal-c"); if (c) show(c.dataset.date, false, true); });
    grid.addEventListener("mouseleave", function () { if (CAL.pin && byDate[CAL.pin]) show(CAL.pin); else blank(); });
    grid.addEventListener("mouseover", function (e) {
      var c = e.target.closest("button.cal-c"); if (c && matchMedia("(hover: hover)").matches) show(c.dataset.date);
    });
    grid.addEventListener("keydown", function (e) {
      var step = { ArrowUp: -1, ArrowDown: 1, ArrowLeft: -7, ArrowRight: 7 }[e.key];
      if (e.key === "Home" || e.key === "End") step = 0;
      if (step === undefined) return;
      e.preventDefault();
      if (step === 0) return show(e.key === "Home" ? order[0] : order[order.length - 1], true, true);
      var t = new Date(new Date(CAL.date + "T12:00:00Z").getTime() + step * 864e5).toISOString().slice(0, 10);
      if (!byDate[t]) {   // пропуски в даних: найближчий наявний день у тому ж напрямку
        var i = order.indexOf(CAL.date) + (step > 0 ? 1 : -1); t = order[Math.max(0, Math.min(order.length - 1, i))];
      }
      show(t, true, true);
    });
    if (!byDate[CAL.date]) CAL.date = order[order.length - 1];
    if (CAL.pin && byDate[CAL.pin]) show(CAL.pin); else blank();
    filter(CAL.filter);
  }
  var CAL_LEGEND = '<span class="cal-lg"><span class="cal-c" style="background:' + "#E4F59A" + '"></span>низький</span>' +
    '<span class="cal-lg"><span class="cal-c" style="background:#FFB547"></span>середній</span>' +
    '<span class="cal-lg"><span class="cal-c" style="background:#FF5A36"></span>високий</span>' +
    '<span class="cal-lg"><span class="cal-c" style="background:var(--track)"><i class="cal-dot"></i></span>світло вимикали понад графік</span>' +
    '<span class="cal-lg"><span class="cal-c miss" style="background:#E4F59A"><i class="cal-dot"></i></span>пропустили: прогноз був низький</span>' +
    '<span class="cal-lg"><span class="cal-c live" style="background:#E4F59A"></span>живий прогноз, збережений напередодні</span>';

  // Поки живих перевірених днів менше за місяць, календар — це історія, а живі дні лягають поверх.
  // Опитування: ті, хто не довіряє графіку, просять «відсоток правильних відповідей».
  // Тому під ризиком — ті самі цифри, що й у картках «Точності» (ACC заповнюють renderTrack/renderBacktest).
  var ACC = null;
  // Два питання замість одного відсотка (src/forecast/regime.py, A/B-тест 24.12.2026):
  // модель добре бачить, чи ТРИВАТИМУТЬ відключення, і майже не бачить ПОЧАТКУ нової хвилі.
  // Тому показуємо обидва, підсвічуємо те, що актуальне зараз, і кожному — його точність.
  function rgTimes(r) {
    if (r === null || r === undefined) return "";
    if (r >= 1.5) return "у " + q(r) + " раза вище, ніж у звичайний тихий день";
    if (r <= 0.67) return "нижче, ніж у звичайний тихий день";
    return "приблизно як у звичайний тихий день";
  }
  function renderRegime(rg, f) {
    var box = $("regime");
    if (!rg || !rg.cont || !rg.new || !rg.cont.events || !rg.new.events) { box.hidden = true; return false; }
    var pct = Math.round(f.probability * 100), c = rg.cont, n = rg.new, now = rg.now;
    var pc = function (x) { return Math.round(x * 100) + "%"; };
    $("question").textContent = now === "cont" ? "Чи триватимуть екстрені відключення завтра?" : "Чи почнуться завтра нові екстрені відключення?";
    var tile = function (on, title, body) {
      return '<div class="rg-t' + (on ? " is-on" : "") + '"><p class="rg-h">' + (on ? '<span class="rg-now">Зараз</span>' : "") + title + "</p>" + body + "</div>";
    };
    var contBody = now === "cont"
      ? '<p class="rg-v"><b>≈' + pct + "%</b>, що триватимуть і завтра</p>" +
        '<p class="rg-a">Це модель оцінює добре: на історії вона попередила про ' + c.caught + " з " + c.events + " таких днів" +
        (c.false_alarms ? ", даремно — " + c.false_alarms + " " + plural(c.false_alarms, "раз", "рази", "разів") : "") + ". Зазвичай після дня з екстреними вони тривали в " + pc(c.base) + " випадків.</p>"
      : '<p class="rg-a">Сьогодні екстрених не було. Коли вони вже йдуть, модель добре оцінює, чи триватимуть: ' + c.caught + " з " + c.events + " днів на історії.</p>";
    var newBody = now === "new"
      ? '<p class="rg-v"><b>≈' + pct + "%</b> — " + esc(rgTimes(rg.ratio)) + " (зазвичай " + pc(n.base) + ")</p>" +
        '<p class="rg-a">Нові хвилі передбачити важко: їх запускають раптові удари. На історії модель попередила лише про ' + n.caught + " з " + n.events +
        ". Тому дивіться на порівняння зі звичайним днем, а не лише на відсоток.</p>"
      : '<p class="rg-a">Зараз відключення вже йдуть, тож питання — чи триватимуть. Початок нових хвиль модель бачить погано: ' + n.caught + " з " + n.events + " на історії.</p>";
    box.innerHTML = tile(now === "cont", "Чи триватимуть відключення", contBody) + tile(now === "new", "Чи почнеться нова хвиля", newBody) +
      '<p class="rg-f">Історія ' + esc(fmt(rg.period[0] + "T12:00:00Z", { month: "long", year: "numeric" })) + " – " + esc(fmt(rg.period[1] + "T12:00:00Z", { month: "long", year: "numeric" })) +
      ', прогноз щодня «наосліп», лише з того, що було відомо напередодні. <a href="#accuracy">Як ми рахуємо</a></p>';
    box.hidden = false;
    return true;
  }
  function renderAccLine() {
    var el = $("acc-line");
    if (!$("regime").hidden) { el.hidden = true; return; }   // точність уже в блоці двох питань
    if (!ACC || !ACC.ev) { el.hidden = true; return; }
    el.innerHTML = "<b>Як ми вгадували.</b> Із " + ACC.ev + " " + plural(ACC.ev, "дня", "днів", "днів") + ", коли світло вимикали понад графік, про " +
      ACC.hit + " попередили напередодні; даремних тривог — " + ACC.fa + ". За " + ACC.n + " " + plural(ACC.n, "день", "дні", "днів") +
      (ACC.live ? "" : ", разом з перевіркою на історії") + '. <a href="#accuracy">Як ми рахуємо</a>';
    el.hidden = false;
  }
  function renderTrack(t) {
    ACC = null;
    $("t-boxes").hidden = false;
    $("track-empty").hidden = true;
    var map = { low: LEVEL.low.bar, medium: LEVEL.medium.bar, high: LEVEL.high.bar };
    mountCalendar($("days"), t.days.concat(t.upcoming || []).map(function (d) {
      return { date: d.date, level: d.level, actual: d.actual === true ? true : d.actual === false ? false : null, p: d.probability,
        live: !!d.level, pending: d.pending || null,
        label: fmt(d.date + "T12:00:00Z", { day: "numeric", month: "long" }) + ": " + (d.level ? "прогноз " + LEVEL[d.level].lower : "прогнозу не було") + (d.actual === true ? ", були екстрені відключення" : d.actual === false ? ", лише за графіком" : "") };
    }), "прогноз");
    $("learn-title").textContent = t.collected_days >= t.days_needed
      ? "Вчиться на " + t.collected_days + " " + plural(t.collected_days, "дні", "днях", "днях") + " з відомим результатом"
      : "Ще вчиться: " + t.collected_days + " " + plural(t.collected_days, "день", "дні", "днів") + " з відомим результатом із " + t.days_needed;
    if (!t.checked) {
      $("track-empty").hidden = false;
      $("track-empty").textContent = "Перевірених днів ще немає. Проєкт почав збирати дані 15 грудня 2026 року: перший прогноз перевіримо, щойно мине доба, на яку його зробили. Тут нічого не приховано — ця сторінка заповнюватиметься щодня.";
      $("t-caught-sub").textContent = "Покажемо, коли будуть дні з екстреними відключеннями.";
      $("nerd").textContent = "Метрика — recall: частка днів з екстреними відключеннями, про які попередили напередодні (рівень «середній» або «високий»). Порівнюємо з інерцією «завтра як сьогодні». Порахуємо, щойно з'являться перевірені дні. Прогнози зберігаються до появи фактичних даних, тож підігнати результат заднім числом неможливо.";
      return;
    }
    ACC = { ev: t.events, hit: t.caught, fa: t.false_alarms, n: t.checked, live: true };
    $("t-caught").textContent = t.events ? t.caught + " з " + t.events : "—";
    $("t-caught-sub").textContent = t.events ? "Із " + t.events + " " + plural(t.events, "дня", "днів", "днів") + ", коли світло вимикали понад графік, про " + t.caught + " ми попередили напередодні." : "Днів з екстреними відключеннями поки не було.";
    $("t-false").textContent = t.false_alarms + " " + plural(t.false_alarms, "день", "дні", "днів");
    if (t.events) {
      var diff = t.caught - t.inertia_caught;
      $("t-base").textContent = diff > 0 ? "Так, на " + diff : diff < 0 ? "Поки гірше" : "Поки так само";
      $("t-base-sub").textContent = "Правило «завтра буде як сьогодні» вгадало " + t.inertia_caught + " з " + t.events + ".";
    }
    $("nerd").textContent = "Перевірено днів: " + t.checked + ". Подій (екстрені відключення): " + t.events + ". Recall прогнозу: " + (t.events ? Math.round(100 * t.caught / t.events) + "%" : "—") + ", recall інерції: " + (t.events ? Math.round(100 * t.inertia_caught / t.events) + "%" : "—") + ". На такій кількості подій похибка дуже велика. Прогнози зберігаються до появи фактичних даних, тож підігнати результат заднім числом неможливо.";
  }

  // Поки живих перевірених днів немає, показуємо бектест на історії (зведення Міненерго).
  function renderBacktest(b, live) {
    var f = b.formula, i = b.inertia;
    var from = fmt(b.period[0] + "T12:00:00Z", { day: "numeric", month: "long" });
    var to = fmt(b.period[1] + "T12:00:00Z", { day: "numeric", month: "long", year: "numeric" });
    // Основний підхід на сайті — навчена модель; на днях, де її ще не було, — формула
    var mc = b.model_compare || {}, useModel = !!(mc.n && mc.model);
    var key = useModel ? "model" : "formula", who = useModel ? "модель" : "формула";
    var lvl = function (p) { return p < 0.25 ? "low" : p < 0.6 ? "medium" : "high"; };
    var pool = useModel ? b.days.filter(function (d) { return d.model !== null && d.model !== undefined; }) : b.days;
    if (useModel) { f = mc.model; i = mc.inertia; from = fmt(mc.period[0] + "T12:00:00Z", { day: "numeric", month: "long" }); to = fmt(mc.period[1] + "T12:00:00Z", { day: "numeric", month: "long", year: "numeric" }); }
    $("track-empty").hidden = false;
    $("track-empty").textContent = (live && live.checked
      ? "Дні з кільцем — живі прогнози (з 15 грудня перевірено " + live.checked + " " + plural(live.checked, "день", "дні", "днів") + "). Решта — перевірка на історії"
      : "Живих перевірених днів ще немає. Календар — перевірка на історії") + ": як " + (useModel ? "модель" : "формула") + " спрацювала б, знаючи лише те, що було відомо напередодні ввечері.";
    var dm = function (iso) { return fmt(iso + "T12:00:00Z", { day: "numeric", month: "long" }); };
    var items = pool.slice(-90).map(function (d) {
      var p = d[key], lv = lvl(p);
      return { date: d.date, level: lv, actual: !!d.actual, p: p, start: !!d.start, verified: d.verified,
        label: dm(d.date) + ": " + who + " — " + LEVEL[lv].lower + " (" + Math.round(p * 100) + "%), " + (d.actual ? "були екстрені відключення" : "лише графіки") + (d.start ? ", перший день епізоду" : "") };
    });
    // Живі прогнози, збережені напередодні, замінюють історичну перевірку того ж дня
    var byDate = {}; items.forEach(function (x) { byDate[x.date] = x; });
    var liveDays = (live && live.days || []).filter(function (d) { return d.level; }).concat(live && live.upcoming || []);
    liveDays.forEach(function (d) {
      var x = byDate[d.date];
      if (!x) { x = byDate[d.date] = { date: d.date, start: false, verified: true }; items.push(x); }
      x.level = d.level; x.live = true; x.pending = d.pending || null;
      x.p = d.probability === null || d.probability === undefined ? null : d.probability;
      x.actual = d.actual === true ? true : d.actual === false ? false : (d.actual === null ? null : x.actual);
      x.label = dm(d.date) + ": живий прогноз — " + LEVEL[d.level].lower + (x.p !== null ? " (" + Math.round(x.p * 100) + "%)" : "") +
        (x.actual === true ? ", були екстрені відключення" : x.actual === false ? ", лише графіки" : x.pending === "tomorrow" ? ", день ще не настав" : ", результату ще немає");
    });
    items.sort(function (a, b) { return a.date < b.date ? -1 : 1; });
    var nLive = liveDays.length;
    $("days-title").textContent = nLive ? "Останні " + items.length + " " + plural(items.length, "день", "дні", "днів") + ": історія і живі прогнози"
                                        : "Перевірка на історії: останні " + items.length + " " + plural(items.length, "день", "дні", "днів");
    mountCalendar($("days"), items, who);
    // Картки під календарем рахуємо з тих самих днів, що й календар, — щоб цифри збігалися
    var known = items.filter(function (x) { return x.actual === true || x.actual === false; });
    var warn = function (x) { return x.level && x.level !== "low"; };
    var prevOf = function (x) { return byDate[new Date(Date.parse(x.date + "T12:00:00Z") - 864e5).toISOString().slice(0, 10)]; };
    var ev = known.filter(function (x) { return x.actual; }), hit = ev.filter(warn);
    var fa = known.filter(function (x) { return !x.actual && warn(x); });
    var firsts = ev.filter(function (x) { var q = prevOf(x); return x.start || (q && q.actual === false); });
    var firstHit = firsts.filter(warn).length;
    // «Завтра як сьогодні» на тих самих днях: попереджає, якщо вчора були екстрені
    var inKnown = known.filter(function (x) { var q = prevOf(x); return q && (q.actual === true || q.actual === false); });
    var inW = function (x) { return prevOf(x).actual === true; };
    var iCaught = inKnown.filter(function (x) { return x.actual && inW(x); }).length, iEv = inKnown.filter(function (x) { return x.actual; }).length;
    var iFa = inKnown.filter(function (x) { return !x.actual && inW(x); }).length;
    var withP = inKnown.filter(function (x) { return x.p !== null && x.p !== undefined; });
    var bM = withP.reduce(function (s, x) { return s + Math.pow(x.p - (x.actual ? 1 : 0), 2); }, 0) / (withP.length || 1);
    var bI = withP.reduce(function (s, x) { return s + (inW(x) === !!x.actual ? 0 : 1); }, 0) / (withP.length || 1);
    var N = items.length, Nw = N + " " + plural(N, "день", "дні", "днів");
    $("days-sum").textContent = "За ці " + Nw + ": світло вимикали понад графік " + ev.length + " " + plural(ev.length, "день", "дні", "днів") +
      ", " + who + " попередила напередодні про " + hit.length + "; даремних тривог — " + fa.length + ".";
    $("days-legend").innerHTML = '<span class="muted small">Колір — прогноз напередодні ввечері, крапка — що сталося насправді. Торкніться дня, щоб побачити подробиці.</span><span class="cal-legend">' + CAL_LEGEND + '</span>';
    ACC = { ev: ev.length, hit: hit.length, fa: fa.length, n: N, live: nLive >= N };
    $("t-caught").textContent = hit.length + " з " + ev.length;
    $("t-caught-sub").textContent = "Днів з відключеннями понад графік за " + Nw + "." +
      (firsts.length ? " Перші дні серій: передбачено " + firstHit + " з " + firsts.length + " — удари стаються раптово." : "");
    $("t-false").textContent = fa.length + " " + plural(fa.length, "день", "дні", "днів");
    $("t-false-sub").textContent = "Попереджали, а вимикали лише за графіком — здебільшого це перший спокійний день після серії.";
    // різниця менша за 10% — у межах випадковості на кількох серіях
    var better = bM < bI * 0.9, worse = bM > bI * 1.1;
    $("t-base").textContent = better ? "Так" : worse ? "Поки ні" : "Майже так само";
    $("t-base-sub").textContent = "Правило «завтра як сьогодні» на цих днях: " + iCaught + " з " + iEv + ", даремних — " + iFa + ". Помилка ймовірності (Brier): модель " + bM.toFixed(3).replace(".", ",") + ", правило " + bI.toFixed(3).replace(".", ",") + " — менше краще.";
    if (mc && mc.n) {
      var row = function (name, m, note) {
        return "<tr><th scope=\"row\">" + name + (note ? '<span class="muted small"> ' + note + "</span>" : "") + "</th><td>" + m.caught + " з " + m.events + "</td><td>" + m.false_alarms + "</td><td>" + m.starts_caught + " з " + m.starts + "</td><td>" + String(m.brier).replace(".", ",") + "</td></tr>";
      };
      $("compare").hidden = false;
      var prevCmp = $("compare").querySelector("details.cmp");   // автооновлення не згортає й не розгортає таблицю саме
      $("compare").innerHTML = '<details class="cmp"' + (prevCmp && prevCmp.open ? " open" : "") + '><summary><h3 class="sub">Хто передбачає краще: ' + mc.n + " " + plural(mc.n, "день", "дні", "днів") + " (" + fmt(mc.period[0] + "T12:00:00Z", { day: "numeric", month: "long", year: "numeric" }) + " – " + fmt(mc.period[1] + "T12:00:00Z", { day: "numeric", month: "long", year: "numeric" }) + ")</h3></summary>" +
        '<p class="tbl-hint">Таблицю можна гортати вбік →</p><div class="tbl"><table><thead><tr><th></th><th>Попередили вчасно</th><th>Даремні тривоги</th><th>Перші дні епізодів</th><th>Помилка ймовірності (Brier)</th></tr></thead><tbody>' +
        row("«Завтра як сьогодні»", mc.inertia) + row("Формула", mc.formula, "(для порівняння)") + row("Навчена модель", mc.model, "(зараз на сайті)") +
        "</tbody></table></div>" +
        '<p class="muted small">Головне: перший день епізоду — найцінніший і найважчий. Інерція його не бачить ніколи; формула ловить частину, але ціною багатьох даремних тривог; навчена модель точніша за інерцію в імовірностях (менша помилка Brier) завдяки історії відключень і морозу, але перших днів епізодів майже не передбачає. Тож гіпотезу «зовнішні сигнали попереджають про початок епізоду заздалегідь» на цих даних не підтверджено. Мітки днів — зі зведень Міненерго та дописів ДТЕК і Укренерго; частина чекає ручної перевірки.</p></details>';
    }
    var eps = b.days.filter(function (d) { return d.start && (!useModel || d.date >= mc.period[0]); }).length;
    $("nerd").textContent = "Бектест walk-forward, " + b.n + " " + plural(b.n, "день", "дні", "днів") + " (" + b.period[0] + " – " + b.period[1] + "): на кожен день модель вчиться лише на тому, що було відомо до вечора напередодні. " +
      (useModel ? "Навчена модель за " + mc.n + " " + plural(mc.n, "день", "дні", "днів") + ": recall " + Math.round(f.recall * 100) + "%, precision " + Math.round((f.precision || 0) * 100) + "%, Brier " + f.brier + ". " : "") +
      "Інерція: recall " + Math.round(i.recall * 100) + "%, precision " + Math.round((i.precision || 0) * 100) + "%, Brier " + i.brier + " (менше — краще). «Попередили» = імовірність від 25%. " +
      f.events + " " + plural(f.events, "екстрений день", "екстрені дні", "екстрених днів") + " — це лише " + eps + " " + plural(eps, "серія", "серії", "серій") + ", тож похибка цих оцінок велика. Зміни графіка YASNO в історії недоступні, погода — з архіву прогнозів Open-Meteo, а не фактична.";
  }

  function renderWeather(w) {
    if (w.t_min == null) return;
    $("wx-night").textContent = temp(w.t_min);
    $("wx-day").textContent = temp(w.t_max);
    // мороз — головне, що в погоді впливає на мережу (модель теж зважає на нічний мінімум)
    var t = Math.round(w.t_min);
    var note = t <= -10 ? "Сильний мороз — мережа під більшим навантаженням" :
      t <= -3 ? "Мороз — навантаження на мережу вище звичайного" :
      t <= 3 ? "Близько нуля, без сильного морозу" : "Без морозу";
    $("wx-note").textContent = note;
  }

  // Активний пункт меню під час прокрутки: останній розділ, чий верх уже піднявся до лінії.
  // Лінія — 40% екрана, але не нижче початку першого розділу: інакше на високих моніторах
  // угорі сторінки підсвічувалося «Завтра» замість «Зараз».
  var HOW = { accuracy: 1, how: 1 };
  // Окремі вигляди тієї ж сторінки: «Як це працює» (#accuracy, #how) і «Павербанк» (#power), «Про сайт» (#about) — щоб не перевантажувати головну
  var VIEW = { accuracy: "how", how: "how", power: "power", about: "about" };
  function toTop() { scrollTo({ top: 0, behavior: "instant" }); }
  function viewNow() { var m = document.documentElement.className.match(/\bview-(how|power|about)\b/); return m ? m[1] : ""; }
  // «Як це працює» — окремий вигляд тієї ж сторінки: посилання #accuracy і #how перемикають його.
  // Браузер прокручує до якоря ще до перемикання (ціль тоді схована), тож докручуємо самі.
  function views() {
    var root = document.documentElement, burger = $("burger"), menu = $("menu"), scrim = $("menu-scrim");
    function apply(scroll) {
      var id = location.hash.slice(1), v = VIEW[id] || "";
      var was = viewNow();
      ["how", "power", "about"].forEach(function (k) { root.classList.toggle("view-" + k, v === k); });
      if (scroll && (was !== v || (v && id !== "how"))) {
        // перший розділ вигляду — зверху сторінки, разом із шапкою й «До прогнозу»; інші — до самого розділу.
        // Повтор у наступному кадрі: браузер може ще раз «доскролити» до якоря після зміни вигляду.
        var to = id && $(id), first = !to || id === "forecast" || (v && id !== "how");
        var go = function () { if (first) toTop(); else to.scrollIntoView({ behavior: "instant" }); };
        go(); requestAnimationFrame(go);
      }
    }
    function open(on, kb) {
      menu.hidden = scrim.hidden = !on;
      burger.setAttribute("aria-expanded", on ? "true" : "false");
      // фокус у меню — лише для клавіатури (натиск пальцем не має лишати рамку на пункті)
      if (on && kb) { var f = menu.querySelector(".on") || menu.querySelector("a"); if (f) f.focus({ preventScroll: true }); }
    }
    if (burger && menu) {
      burger.addEventListener("click", function (e) { open(menu.hidden, e.detail === 0); });
      scrim.addEventListener("click", function () { open(false); });
      menu.addEventListener("click", function (e) { if (e.target.closest("a")) open(false); });
      addEventListener("keydown", function (e) { if (e.key === "Escape" && !menu.hidden) { open(false); burger.focus(); } });
    }
    addEventListener("hashchange", function () { apply(true); });
    apply(false);
    // Вкладки перемикаємо самі, без переходу браузера до якоря: інакше він прокручує сторінку водночас із нами,
    // і вона відкривається то зверху, то трохи нижче, ховаючи «До прогнозу» під шапку.
    document.addEventListener("click", function (e) {
      var a = e.target.closest && e.target.closest('a[href^="#"]');
      if (!a || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      var id = a.getAttribute("href").slice(1), tab = a.closest(".topnav, .menu, .back-main, .brand"), other = (VIEW[id] || "") !== viewNow();
      if (!$(id) || (!tab && !other)) return;             // звичайне посилання всередині тієї ж вкладки — як було
      e.preventDefault();
      if (location.hash !== "#" + id) history.pushState(null, "", "#" + id);
      window.dispatchEvent(new Event("hashchange"));      // перемикає вигляд, підсвітку й калькулятор
      if (id === "forecast") toTop();
    });
    var top = document.querySelector(".top");
    function stuck() { top.classList.toggle("stuck", scrollY > 8); }
    // відступ під шапку при переході до розділу = справжня висота шапки (на телефоні вона двоярусна)
    function pad() { document.documentElement.style.scrollPaddingTop = (top.offsetHeight + 12) + "px"; }
    if (top) { addEventListener("scroll", stuck, { passive: true }); stuck(); pad(); addEventListener("resize", pad); }
  }

  function spy() {
    var ids = ["now", "forecast", "schedule", "power", "week", "tomorrow", "charge", "accuracy", "how", "about"], cur = null, wait = false;
    function mark() {
      wait = false;
      var secs = ids.map($).filter(function (el) { return el && el.offsetParent; });
      if (!secs.length) return;
      var top = function (el) { return el.getBoundingClientRect().top; };
      var line = Math.min(innerHeight * 0.4, top(secs[0]) + scrollY + 20), id = secs[0].id;
      secs.forEach(function (el) { if (top(el) <= line) id = el.id; });
      // згорнуті розділи внизу не дотягуються до лінії: у самому кінці сторінки віримо натиснутому посиланню
      var pair = { week: 1, tomorrow: 1 }, hash = location.hash.slice(1);
      if (pair[id] && pair[hash] && Math.abs(top($("week")) - top($("tomorrow"))) < 4) id = hash;
      var want = hash, end = innerHeight + scrollY >= document.documentElement.scrollHeight - 4;
      if (end && secs.some(function (el) { return el.id === want && top(el) < innerHeight; })) id = want;
      if (id === cur) return;
      cur = id;
      // шапка: «Прогноз» / «Де зарядитися» / «Як це працює»; меню на телефоні — точний розділ
      var group = HOW[id] ? "accuracy" : id === "power" || id === "about" ? id : "forecast";   // «Де зарядитися» — частина «Прогнозу», окремої вкладки немає
      document.querySelectorAll(".topnav a").forEach(function (a) { a.classList.toggle("on", a.getAttribute("href") === "#" + group); });
      document.querySelectorAll(".menu .mi").forEach(function (a) { a.classList.toggle("on", a.getAttribute("href") === "#" + group); });   // розділи головної — це пункт «Прогноз»
    }
    function ask() { if (!wait) { wait = true; requestAnimationFrame(mark); } }
    addEventListener("scroll", ask, { passive: true });
    addEventListener("resize", ask);
    addEventListener("hashchange", ask);
    mark();
  }

  // Онбординг у стилі Stories: 3 слайди з анімованими ілюстраціями, смужки прогресу, свайп або тап.
  // Лише при першому візиті, одразу після заставки. Закрити — хрестик, Esc або тап поза карткою. Показати ще раз: ?tour
  function tour() {
    var KEY = "kpo-tour", force = /[?&]tour\b/.test(location.search), root = document.documentElement;
    try { if (!force && localStorage.getItem(KEY)) return; } catch (e) { if (!force) return; }
    var still = matchMedia("(prefers-reduced-motion: reduce)").matches, SEC = 6;
    var hours = "", pattern = "001111000111100001111000";   // 1 — світло є, 0 — за графіком немає
    for (var h = 0; h < 24; h++) hours += '<rect class="st-h' + (pattern[h] === "1" ? " on" : "") + '" style="--d:' + (h * 30) + 'ms" x="' + (13 + h * 11.5) + '" y="58" width="9" height="46" rx="3"/>';
    var pins = [[78, 58], [120, 92], [168, 52], [206, 104], [232, 64], [96, 118], [150, 128], [252, 112], [58, 96]], dots = "";
    pins.forEach(function (p, k) { dots += '<circle class="st-pin" style="--d:' + (150 + k * 90) + 'ms" cx="' + p[0] + '" cy="' + p[1] + '" r="7"/>'; });
    var slides = [
      { t: "Ризик на завтра", d: "Щовечора оцінюємо, чи вимикатимуть світло понад графік, — і пояснюємо, чому саме так.",
        art: '<svg viewBox="0 0 300 170" aria-hidden="true"><circle cx="150" cy="80" r="56" fill="none" stroke="rgba(255,255,255,.1)" stroke-width="14"/>' +
          '<circle class="st-arc" cx="150" cy="80" r="56" fill="none" stroke="#D4F34A" stroke-width="14" stroke-linecap="round" pathLength="100" transform="rotate(-90 150 80)"/>' +
          '<text class="st-num" x="150" y="90" text-anchor="middle">58%</text><text class="st-cap" x="150" y="160" text-anchor="middle">середній ризик</text></svg>' },
      { t: "Ваш графік", d: "Оберіть свою групу — покажемо години зі світлом і без, а бот нагадає за 30 хвилин.",
        art: '<svg viewBox="0 0 300 170" aria-hidden="true">' + hours + '<rect class="st-now" x="128" y="48" width="3" height="66" rx="1.5"/>' +
          '<text class="st-cap" x="13" y="132">00:00</text><text class="st-cap" x="150" y="132" text-anchor="middle">12:00</text><text class="st-cap" x="287" y="132" text-anchor="end">24:00</text>' +
          '<rect x="13" y="148" width="10" height="10" rx="3" fill="#D4F34A"/><text class="st-cap" x="29" y="157">світло є</text><rect x="104" y="148" width="10" height="10" rx="3" fill="rgba(255,255,255,.16)"/><text class="st-cap" x="120" y="157">за графіком немає</text></svg>' },
      { t: "Де зарядитися", d: "Пункти незламності, кафе й коворкінги поруч — на мапі, з кнопкою «Поруч зі мною».",
        art: '<svg viewBox="0 0 300 170" aria-hidden="true"><rect x="22" y="14" width="256" height="142" rx="22" fill="#23262D"/>' +
          '<path d="M22 70C90 60 120 110 278 96M120 14C130 70 110 110 140 156M200 14C190 60 230 100 214 156" fill="none" stroke="rgba(255,255,255,.07)" stroke-width="6"/>' +
          dots + '<circle class="st-ping" cx="150" cy="84" r="9"/><circle cx="150" cy="84" r="7" fill="#fff" stroke="#16181D" stroke-width="3"/></svg>' }
    ];
    var i = 0, scrim, card, x0 = null;
    function close() {
      try { localStorage.setItem(KEY, "1"); } catch (e) {}
      removeEventListener("keydown", key);
      card.classList.add("st-out"); scrim.classList.add("st-out");
      setTimeout(function () { card.remove(); scrim.remove(); }, still ? 0 : 260);
    }
    function key(e) { if (e.key === "Escape") close(); else if (e.key === "ArrowRight") go(i + 1); else if (e.key === "ArrowLeft") go(i - 1); }
    function go(n) {
      if (n < 0) n = 0;
      if (n >= slides.length) return close();
      i = n; var s = slides[i], last = i === slides.length - 1;
      card.querySelectorAll(".st-bars span").forEach(function (b, k) { b.className = k < i ? "done" : k === i ? "now" : ""; });
      var bar = card.querySelector(".st-bars .now i"); if (bar) { bar.style.animation = "none"; void bar.offsetWidth; bar.style.animation = ""; }
      var body = card.querySelector(".st-body");
      body.classList.remove("st-in"); void body.offsetWidth; body.classList.add("st-in");
      card.querySelector(".st-art").innerHTML = s.art;
      card.querySelector(".st-k").textContent = (i + 1) + " з " + slides.length;
      card.querySelector(".st-t").textContent = s.t;
      card.querySelector(".st-d").textContent = s.d;
      card.querySelector(".st-next").textContent = last ? "Почати" : "Далі";
    }
    function start() {
      if (viewNow()) return;   // покажемо наступного разу на головній
      scrim = document.createElement("div"); scrim.className = "st-scrim";
      card = document.createElement("div"); card.className = "st";
      card.setAttribute("role", "dialog"); card.setAttribute("aria-modal", "true"); card.setAttribute("aria-labelledby", "st-t");
      card.style.setProperty("--sec", SEC + "s");
      card.innerHTML = '<div class="st-bars">' + slides.map(function () { return "<span><i></i></span>"; }).join("") + "</div>" +
        '<button type="button" class="st-x" aria-label="Пропустити"><svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button>' +
        '<div class="st-body"><div class="st-art"></div><p class="st-k"></p><h2 class="st-t" id="st-t"></h2><p class="st-d"></p></div>' +
        '<button type="button" class="st-next">Далі</button>';
      document.body.append(scrim, card);
      scrim.addEventListener("click", close);
      card.querySelector(".st-x").addEventListener("click", close);
      card.querySelector(".st-next").addEventListener("click", function () { go(i + 1); });
      // тап по лівій третині ілюстрації — назад, по решті — вперед (як у Stories)
      card.querySelector(".st-art").addEventListener("click", function (e) { var r = this.getBoundingClientRect(); go(e.clientX - r.left < r.width / 3 ? i - 1 : i + 1); });
      card.addEventListener("animationend", function (e) { if (e.animationName === "st-fill" && !still) go(i + 1); });
      card.addEventListener("touchstart", function (e) { x0 = e.touches[0].clientX; }, { passive: true });
      card.addEventListener("touchend", function (e) { if (x0 === null) return; var dx = e.changedTouches[0].clientX - x0; x0 = null; if (Math.abs(dx) > 50) go(dx < 0 ? i + 1 : i - 1); });
      addEventListener("keydown", key);
      go(0);
      card.querySelector(".st-next").focus({ preventScroll: true });
    }
    // чекаємо, поки зникне заставка з логотипом, і ще мить — щоб не накладатися на неї
    (function wait(t) {
      if (!root.classList.contains("intro-on")) setTimeout(start, 400);
      else if (t < 50) setTimeout(function () { wait(t + 1); }, 200);
    })(0);
  }

  function load() {
    // На GitHub Pages беремо свіжий data.json; з диска fetch заборонений, тож
    // спершу пробуємо його, а якщо не вийшло — копію з data.js.
    return fetch("data.json", { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .catch(function (e) {
        // з диска (file://) fetch заборонений — тоді підвантажуємо копію data.js
        return new Promise(function (ok, fail) {
          var sc = document.createElement("script");
          sc.src = "data.js";
          sc.onload = function () { window.KPO_DATA ? ok(window.KPO_DATA) : fail(e); };
          sc.onerror = function () { fail(e); };
          document.head.appendChild(sc);
        });
      });
  }

  // Автооновлення: кожні 2 хв перевіряємо, чи зібралися нові дані, і тихо оновлюємо
  // головні блоки (без перезавантаження сторінки й без заставки).
  // ---------- Пошук черги за адресою ----------
  // YASNO відповідає браузеру лише з yasno.ua, тож питаємо через нашого посередника
  // (worker/address-proxy.js). Логіка та сама, що в боті (src/bot/address.py):
  // вулиця → будинок → черга; незрозуміле — пропонуємо варіанти.
  var ADDR = {
    KIND: { "вул": "вул", "вулиця": "вул", "просп": "просп", "проспект": "просп", "пр-т": "просп", "бульв": "бул", "бульвар": "бул",
      "бул": "бул", "б-р": "бул", "пров": "пров", "провулок": "пров", "пл": "пл", "площа": "пл", "майдан": "пл", "наб": "наб",
      "набережна": "наб", "узвіз": "узвіз", "шосе": "шосе", "тупик": "тупик", "проїзд": "проїзд", "пр-д": "проїзд", "сел": "сел", "селище": "сел" },
    HOUSE: /[\s,]+(?:буд(?:инок)?\.?\s*)?(\d+[\p{L}\p{N}_\/\-]*(?:[,\s]?корп\.?\s*\d+)?)\s*$/iu,
    words: function (s) {
      var toks = (s.toLocaleLowerCase("uk").replace(/[’`]/g, "'").match(/[\p{L}\p{N}_'-]+/gu) || []), kind = null, rest = [];
      toks.forEach(function (t) { var k = ADDR.KIND[t.replace(/\.$/, "")]; if (k && kind === null && !rest.length) kind = k; else rest.push(t); });
      return { kind: kind, set: rest.filter(function (w) { return w.length > 1; }).sort() };
    },
    same: function (a, b) {
      var x = ADDR.words(a), y = ADDR.words(b);
      return x.set.join(" ") === y.set.join(" ") && (!x.kind || !y.kind || x.kind === y.kind);
    },
    sameHouse: function (a, b) { var n = function (s) { return s.toLocaleLowerCase("uk").replace(/[\s.]|корп/g, ""); }; return n(a) === n(b); },
    parse: function (text) {
      var t = text.replace(/[’`]/g, "'").split(/\s+/).join(" ").trim(), m = ADDR.HOUSE.exec(t);
      if (!m) return null;
      var street = t.slice(0, m.index).replace(/^[\s,]+|[\s,]+$/g, "");
      return ADDR.words(street).set.length ? { street: street, house: m[1].replace(/\s/g, "") } : null;
    },
    pick: function (items, wanted, eq, isStreet) {
      var exact = items.filter(function (x) { return eq(x.value, wanted); });
      if (exact.length === 1) return { one: exact[0] };
      // будинок — лише дослівно: YASNO шукає підрядок, і на «1а» може повернути «11А»
      if (items.length === 1 && isStreet && !ADDR.words(wanted).kind) return { one: items[0] };
      return { choices: (exact.length ? exact : items).slice(0, 6), fuzzy: !exact.length };
    }
  };
  function initAddress(api) {
    var form = $("addr");
    if (!api || !form) return;
    form.hidden = false;
    $("group-help").innerHTML = "Не знаєте свою чергу? Знайдіть її за адресою вгорі цього блоку. Ми запам'ятаємо вибір у цьому браузері.";
    if (form.dataset.ready) return;
    form.dataset.ready = "1";
    var base = api.replace(/\/+$/, "");
    function get(path, q) {
      return fetch(base + "/" + path + "?" + new URLSearchParams(q)).then(function (r) {
        if (!r.ok) throw new Error("http " + r.status);
        return r.json();
      });
    }
    function streets(street) {   // як у боті: уся назва, а без точного збігу — ще найдовше слово
      var w = ADDR.words(street), name = w.set.slice().sort(function (a, b) { return street.toLocaleLowerCase("uk").indexOf(a) - street.toLocaleLowerCase("uk").indexOf(b); }).join(" ");
      return (name.length >= 3 ? get("streets", { query: name }) : Promise.resolve([])).then(function (found) {
        found = found || [];
        var longest = w.set.reduce(function (a, b) { return b.length > a.length ? b : a; }, "");
        if ((w.kind === null || !found.some(function (x) { return ADDR.same(x.value, street); })) && longest.length >= 3 && longest !== name) {
          return get("streets", { query: longest }).then(function (more) {
            var seen = {}; found.forEach(function (x) { seen[x.id] = 1; });
            return found.concat((more || []).filter(function (x) { return !seen[x.id]; }));
          });
        }
        return found;
      });
    }
    function out(html, kind) { $("addr-out").className = "addr-out" + (kind ? " " + kind : ""); $("addr-out").innerHTML = html; }
    function choices(list) {
      $("addr-choices").innerHTML = list.map(function (c) { return '<button type="button" class="chip">' + esc(c) + "</button>"; }).join("");
      $("addr-choices").querySelectorAll("button").forEach(function (b) {
        b.onclick = function () { $("addr-q").value = b.textContent; form.requestSubmit ? form.requestSubmit() : form.onsubmit(); };
      });
    }
    function finish(st, h) {   // вулиця й будинок відомі → черга
      return get("group", { streetId: st.id, houseId: h.id }).then(function (g) {
        if (!g || !g.group) return out("YASNO не повертає черги для цієї адреси.", "warn");
        var name = g.group + "." + g.subgroup, sel = $("group"), has = [].some.call(sel.options, function (o) { return o.value === name; });
        var addr = esc(st.value + ", " + h.value);
        if (!has) return out("За адресою " + addr + " — <b>черга " + esc(name) + "</b>. Графіка для неї зараз немає в даних YASNO.", "ok");
        sel.value = name;
        sel.onchange();
        out("За адресою " + addr + " — <b>черга " + esc(name) + "</b>. Графік вище вже для неї, і «Зараз» теж.", "ok");
      });
    }

    // ---------- Підказки під час набору ----------
    // Вулиця (від 3 літер) → список вулиць; вулицю обрано й далі номер → будинки на ній;
    // обрали будинок → одразу черга. Запит — лише після паузи в наборі (250 мс), однакові
    // запити беремо з пам'яті, а відповіді, що запізнилися, відкидаємо.
    var input = $("addr-q"), box = $("addr-sug");
    var sug = { items: [], kind: null, active: -1, street: null, seq: 0, timer: 0, cache: {} };
    function cached(path, q) {
      var k = path + "?" + new URLSearchParams(q);
      if (!sug.cache[k]) sug.cache[k] = get(path, q).catch(function (e) { delete sug.cache[k]; throw e; });
      return sug.cache[k];
    }
    function closeSug() {
      box.hidden = true; box.innerHTML = ""; sug.items = []; sug.active = -1;
      input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant");
    }
    function hl(text, q) {   // збіг з набраним — жирним
      var words = ADDR.words(q).set.filter(function (w) { return w.length >= 1; }), low = text.toLocaleLowerCase("uk"), best = null;
      words.forEach(function (w) { var i = low.indexOf(w); if (i >= 0 && (!best || w.length > best[1])) best = [i, w.length]; });
      if (!best) return esc(text);
      return esc(text.slice(0, best[0])) + "<b>" + esc(text.slice(best[0], best[0] + best[1])) + "</b>" + esc(text.slice(best[0] + best[1]));
    }
    function showSug(items, q, kind) {
      sug.items = items.slice(0, 8); sug.kind = kind; sug.active = -1;
      if (!sug.items.length) return closeSug();
      box.innerHTML = sug.items.map(function (x, i) {
        return '<li role="option" id="addr-o' + i + '" data-i="' + i + '" aria-selected="false">' +
          (kind === "house" ? '<span class="sg-street">' + esc(sug.street.value) + ", </span>" + hl(x.value, q) : hl(x.value, q)) + "</li>";
      }).join("");
      box.hidden = false; input.setAttribute("aria-expanded", "true");
    }
    function moveSug(step) {
      if (!sug.items.length) return;
      var a = sug.active + step, n = sug.items.length;   // -1 — нічого не виділено (лишається набраний текст)
      sug.active = a < -1 ? n - 1 : a >= n ? -1 : a;
      [].forEach.call(box.children, function (li, i) { var on = i === sug.active; li.classList.toggle("on", on); li.setAttribute("aria-selected", on); if (on) li.scrollIntoView({ block: "nearest" }); });
      if (sug.active >= 0) input.setAttribute("aria-activedescendant", "addr-o" + sug.active); else input.removeAttribute("aria-activedescendant");
    }
    function houseQuery(v) { return sug.street && v.indexOf(sug.street.value) === 0 ? v.slice(sug.street.value.length).replace(/^[\s,]+/, "").trim() : null; }
    function suggest() {
      var v = input.value.replace(/\s+/g, " ").trim(), my = ++sug.seq, hq = houseQuery(v);
      var late = function () { return my !== sug.seq; };
      if (hq !== null) {   // вулицю вже обрано — підказуємо будинки
        if (!hq) return closeSug();
        return cached("houses", { streetId: sug.street.id, query: hq.slice(0, 20) }).then(function (hs) {
          if (!late()) showSug(hs || [], hq, "house");
        }, function () { if (!late()) closeSug(); });
      }
      sug.street = null;
      var p = ADDR.parse(v), street = p ? p.street : v;
      if (ADDR.words(street).set.join("").length < 3) return closeSug();
      streets(street).then(function (list) {
        if (late()) return;
        // «Хрещатик 1»: вулиця однозначна — одразу будинки на ній
        var st = p ? ADDR.pick(list, p.street, ADDR.same, true) : {};
        if (st.one) {
          sug.street = st.one;
          return cached("houses", { streetId: st.one.id, query: p.house }).then(function (hs) { if (!late()) showSug(hs || [], p.house, "house"); });
        }
        showSug(list, street, "street");
      }).catch(function () { if (!late()) closeSug(); });
    }
    function choose(i) {
      var x = sug.items[i]; if (!x) return;
      if (sug.kind === "street") {
        var p = ADDR.parse(input.value);
        sug.street = x;
        input.value = x.value + ", " + (p ? p.house : "");
        input.focus();
        closeSug();
        if (p) suggest();   // номер уже був набраний — одразу будинки
        return;
      }
      var st = sug.street;
      input.value = st.value + ", " + x.value;
      closeSug(); choices([]);
      $("addr-go").disabled = true;
      out("Шукаємо…");
      finish(st, x).catch(function () {
        out("Пошук зараз не відповідає. Спробуйте пізніше або оберіть чергу зі списку.", "warn");
      }).then(function () { $("addr-go").disabled = false; });
    }
    input.addEventListener("input", function () {
      clearTimeout(sug.timer);
      sug.timer = setTimeout(suggest, 250);
    });
    input.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        if (box.hidden) return;
        e.preventDefault(); moveSug(e.key === "ArrowDown" ? 1 : -1);
      } else if (e.key === "Enter" && !box.hidden && sug.active >= 0) {
        e.preventDefault(); choose(sug.active);
      } else if (e.key === "Escape" && !box.hidden) {
        e.preventDefault(); closeSug();
      }
    });
    input.addEventListener("blur", function () { setTimeout(closeSug, 120); });
    box.addEventListener("pointerdown", function (e) { e.preventDefault(); });   // не втрачати фокус поля до кліку
    box.addEventListener("click", function (e) { var li = e.target.closest("li"); if (li) choose(+li.dataset.i); });

    form.onsubmit = function (e) {
      if (e) e.preventDefault();
      clearTimeout(sug.timer); sug.seq++; closeSug();
      var text = $("addr-q").value, p = ADDR.parse(text);
      choices([]);
      if (!p) { out("Напишіть вулицю й номер будинку, наприклад: <b>Хрещатик 1</b>.", "warn"); return; }
      $("addr-go").disabled = true;
      out("Шукаємо…");
      streets(p.street).then(function (list) {
        var st = ADDR.pick(list, p.street, ADDR.same, true);
        if (!st.one) {
          if (!st.choices.length) return out("Не знайшли такої вулиці в Києві. Її могли перейменувати — спробуйте нову назву.", "warn");
          out(st.fuzzy ? "Точно такої вулиці немає. Можливо, ви мали на увазі:" : "Уточніть вулицю:");
          return choices(st.choices.map(function (c) { return c.value + ", " + p.house; }));
        }
        return get("houses", { streetId: st.one.id, query: p.house }).then(function (hs) {
          var h = ADDR.pick(hs || [], p.house, ADDR.sameHouse, false);
          if (!h.one) {
            if (!h.choices.length) return out("Не знайшли будинку " + esc(p.house) + " на вулиці " + esc(st.one.value) + ". Перевірте номер.", "warn");
            out(h.fuzzy ? "Будинку " + esc(p.house) + " на " + esc(st.one.value) + " немає. Можливо, ви мали на увазі:" : "Уточніть будинок:");
            return choices(h.choices.map(function (c) { return st.one.value + ", " + c.value; }));
          }
          return finish(st.one, h.one);
        });
      }).catch(function () {
        out("Пошук зараз не відповідає. Спробуйте пізніше або оберіть чергу зі списку.", "warn");
      }).then(function () { $("addr-go").disabled = false; });
    };
  }

  var lastGen = null;
  // Автооновлення: нові дані з'являються кожні ~10 хв — перевіряємо кожні 2 хв і щойно
  // людина повертається на вкладку. Перемальовуємо ВСІ блоки, а не лише верх сторінки.
  var DATA = null;
  function renderAll(d) {
    DATA = d;
    renderHeader(d);
    if ($("bell-wrap").hidden) initBell();
    if (d.address_api && !ALERT.timer) ALERT.wait = true;
    renderAlert(d);
    renderNext(d);
    renderForecast(d.forecast);
    renderTips(d);
    renderRegime(d.regime, d.forecast);
    renderWeek(d.week);
    renderSched(d.sched);
    window.KPO_ON_GROUP = function (name) { renderNext(d); renderNow(); window.dispatchEvent(new Event("kpo:update")); };
    renderNow();
    renderTomorrow(d);
    renderSchedule(d.schedule, d.forecast, d.bot);
    initAddress(d.address_api);
    initLiveAlert(d.address_api);
    renderTrack(d.track);
    if (d.track.checked < LIVE_MIN && d.backtest && d.backtest.n) renderBacktest(d.backtest, d.track);
    renderAccLine();
    renderWeather(d.weather);
    stamps();
    window.dispatchEvent(new Event("kpo:update"));   // калькулятор павербанка перераховує порівняння з графіком
  }
  // Для калькулятора павербанка (calc.js): графік обраної групи зараз і чи можна йому вірити. Лише читання.
  window.KPO_PB_CTX = function () {
    var d = DATA; if (!d) return null;
    var name = myGroup(), g = name && d.schedule.groups.filter(function (x) { return x.name === name; })[0];
    return { group: name, s: g ? nowState(g.days, new Date()) : null, level: (d.forecast || {}).level,
      unreliable: tipsState(d) === "special", hasGroups: d.schedule.groups.length > 0 };
  };
  // «Оновлено N хв тому» біля кожного блоку — щоб було видно, що дані живі
  function ago(iso) {
    var m = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
    return m < 1 ? "щойно" : m < 60 ? m + " хв тому" : "о " + fmt(iso, { hour: "2-digit", minute: "2-digit" });
  }
  function stamps(fresh) {
    if (!DATA) return;
    var d = DATA, src = {
      data: [d.updated_at, "Оновлено"],
      forecast: [d.generated_at, "Перераховано"],
      schedule: [d.schedule.fetched_at || d.updated_at, "Графік YASNO перевірено"],
      track: [d.generated_at, "Перераховано"]
    };
    document.querySelectorAll("[data-upd]").forEach(function (el) {
      var k = src[el.dataset.upd]; if (!k || !k[0]) return;
      var age = (Date.now() - new Date(k[0]).getTime()) / 60000;
      el.classList.toggle("stale", age > 40);
      el.innerHTML = '<i aria-hidden="true"></i>' + k[1] + " " + ago(k[0]) + (age > 40 ? " · дані затримуються" : " · наступне о " + fmt(d.next_update_at, { hour: "2-digit", minute: "2-digit" }));
      if (fresh) { el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash"); }
    });
  }
  var SITE_VER = (function () { var sc = document.querySelector('script[src*="app.js?v="]'); return sc ? sc.src.split("v=")[1] : null; })();
  function refresh() {
    fetch("data.json", { cache: "no-store" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      if (!d) return;
      // Вийшла нова версія сайту (дизайн, логіка) — довго відкрита вкладка інакше лишалася б на старій
      // Pages кешує сторінку до 10 хв: на одну нову версію перезавантажуємося лише раз, без циклу
      if (d.site_version && SITE_VER && d.site_version !== SITE_VER) {
        var tried; try { tried = sessionStorage.getItem("kpo-reload"); } catch (e) {}
        if (tried !== d.site_version) {
          try { sessionStorage.setItem("kpo-reload", d.site_version); } catch (e) {}
          location.reload(); return;
        }
      }
      if (d.generated_at === lastGen) return;
      lastGen = d.generated_at;
      renderAll(d);
      stamps(true);
    }).catch(function () {});
  }

  // ---------- Розділи, що розгортаються ----------
  // Посилання на розділ (меню, сповіщення, адреса з #) одразу його відкриває.
  function openFold(id) {
    var el = id && $(id); if (!el) return;
    if (el.tagName === "DETAILS") el.open = true;
    var up = el.closest("details"); if (up) up.open = true;       // ціль усередині згорнутого розділу
  }
  document.addEventListener("click", function (e) {
    var a = e.target.closest('a[href^="#"]'); if (a) openFold(a.getAttribute("href").slice(1));
  }, true);
  // ---------- Підказки ----------
  // Одна на всю сторінку: показує data-tip елемента, на який навели, якого торкнулися або до якого
  // дійшли клавішею Tab. Лежить поруч із ним у розмітці, тож посилання всередині теж доступне з клавіатури.
  (function () {
    var tip = document.createElement("div"), cur = null, pinned = false, timer = null;
    tip.className = "tip"; tip.id = "tip"; tip.setAttribute("role", "tooltip");
    function place() {
      if (!cur) return;
      if (!cur.isConnected || !tip.isConnected) return hide();     // блок перемалювали після оновлення даних
      var r = cur.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight, W = document.documentElement.clientWidth;
      tip.style.visibility = r.bottom < 0 || r.top > innerHeight ? "hidden" : "";   // за краєм екрана: чекаємо, доки сторінка догортає
      var below = r.top - h - 10 < 8, x = Math.max(8, Math.min(W - w - 8, r.left + r.width / 2 - w / 2));
      tip.style.left = x + "px"; tip.style.top = (below ? r.bottom + 10 : r.top - h - 10) + "px";
      tip.classList.toggle("below", below);
      tip.style.setProperty("--ax", Math.max(14, Math.min(w - 14, r.left + r.width / 2 - x)) + "px");
    }
    function show(el, pin) {
      clearTimeout(timer);
      if (cur === el) { pinned = pinned || pin; return; }
      hide();
      cur = el; pinned = pin;
      tip.innerHTML = "<p>" + esc(el.dataset.tip) + "</p>" + (el.dataset.tipHref ? '<a href="' + esc(el.dataset.tipHref) + '" rel="noopener" target="_blank">Джерело</a>' : "");
      if (el.tagName === "BUTTON") el.after(tip); else el.appendChild(tip);
      el.setAttribute("aria-describedby", "tip");
      place();
    }
    function hide() {
      clearTimeout(timer);
      if (cur) cur.removeAttribute("aria-describedby");
      tip.remove(); cur = null; pinned = false;
    }
    function owner(t) { return t.closest ? (tip.contains(t) ? cur : t.closest("[data-tip]")) : null; }
    document.addEventListener("pointerover", function (e) {
      if (e.pointerType !== "mouse" || pinned) return;
      var el = owner(e.target);
      if (el) show(el, false); else if (cur) { clearTimeout(timer); timer = setTimeout(hide, 140); }   // встигнути перейти на саму підказку
    });
    document.addEventListener("click", function (e) {
      if (tip.contains(e.target)) return;
      var el = owner(e.target);
      if (!el || (el === cur && pinned)) hide(); else show(el, true);
    });
    document.addEventListener("focusin", function (e) {
      var el = owner(e.target);
      if (el && e.target.matches(":focus-visible")) show(el, false); else if (!el && cur && !pinned) hide();
    });
    document.addEventListener("focusout", function (e) { if (cur && (!e.relatedTarget || owner(e.relatedTarget) !== cur) && !pinned) hide(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") hide(); });
    addEventListener("scroll", place, { passive: true, capture: true });
    addEventListener("resize", place);
  })();

  // Картина «Про сайт» змінюється разом із небом: висота сонця над Києвом (градуси), без сервера й геолокації
  function sunAltitude(ms) {
    var R = Math.PI / 180, n = ms / 864e5 - 10957.5;                       // дні від полудня 1 січня 2000 (UTC)
    var g = (357.528 + 0.9856003 * n) * R, L = 280.46 + 0.9856474 * n;
    var lam = (L + 1.915 * Math.sin(g) + 0.02 * Math.sin(2 * g)) * R, eps = 23.439 * R;
    var ra = Math.atan2(Math.cos(eps) * Math.sin(lam), Math.cos(lam)), dec = Math.asin(Math.sin(eps) * Math.sin(lam));
    var ha = (280.46062 + 360.98564737 * n + 30.52) * R - ra, lat = 50.45 * R;
    return Math.asin(Math.sin(lat) * Math.sin(dec) + Math.cos(lat) * Math.cos(dec) * Math.cos(ha)) / R;
  }
  (function () {
    var card = $("about"), title = $("kn-t");
    if (!card || !title) return;
    var SCENE = {
      day: "Північний міст у Києві вдень: білий пілон і ванти на тлі блакитного неба, машини на мосту, на пагорбах — дерева й телевежа",
      twilight: "Північний міст у Києві в сутінках: рожеве небо, низьке сонце, підсвічений пілон, ліхтарі й перше світло у вікнах",
      night: title.textContent
    };
    function paint() {
      var h = sunAltitude(Date.now()), t = h > 4 ? "day" : h > -6 ? "twilight" : "night";
      if (card.dataset.time === t) return;
      card.dataset.time = t;
      title.textContent = SCENE[t];
    }
    paint();
    setInterval(paint, 60000);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) paint(); });
  })();

  // Ця картина анімується лише, коли її видно
  (function () {
    var kn = document.querySelector(".kn");
    if (!kn || !("IntersectionObserver" in window)) return;
    kn.classList.add("kn-paused");
    new IntersectionObserver(function (e) { kn.classList.toggle("kn-paused", !e[0].isIntersecting); }).observe(kn);
  })();

  load().then(function (d) {
    lastGen = d.generated_at;
    setInterval(refresh, 120000);
    setInterval(renderNow, 10000);         // відлік: щоб хвилина мінялася вчасно
    // телефони «присипляють» таймери у фонових вкладках — оновлюємо, щойно вкладка знову видима
    document.addEventListener("visibilitychange", function () { if (!document.hidden) refresh(); });
    setInterval(function () { stamps(); if (window.KPO_REDRAW_SCHEDULE) window.KPO_REDRAW_SCHEDULE(); }, 60000);
    renderAll(d);
    views();
    if (location.hash) {
      var h = location.hash.slice(1); openFold(h);
      var to = $(h);
      if (VIEW[h] && h !== "how") toTop(); else if (to) to.scrollIntoView();   // перший розділ свого вигляду — зверху, з «До прогнозу»
      // браузер може ще раз «доскролити» до якоря, коли довантажаться шрифти й калькулятор, — повертаємо вгору, поки людина не гортала сама
      if (VIEW[h] && h !== "how") {
        var touched = false, mark = function () { touched = true; };
        addEventListener("wheel", mark, { once: true, passive: true }); addEventListener("touchstart", mark, { once: true, passive: true });
        var top0 = function () { if (!touched && location.hash === "#" + h) toTop(); };
        setTimeout(top0, 0); setTimeout(top0, 400);
        if (document.readyState !== "complete") addEventListener("load", top0, { once: true });
      }
    }
    spy();
    tour();
    window.dispatchEvent(new Event("kpo:ready"));  // заставка може йти
  }).catch(function (err) {
    window.dispatchEvent(new Event("kpo:ready"));
    console.error(err);
    $("updated").textContent = "Не вдалося завантажити дані";
    $("level").textContent = "Немає даних";
    $("hint").textContent = "Дані ще не зібрані. Запустіть «python -m src.build_site», а потім відкрийте _site/index.html.";
  });
})();
