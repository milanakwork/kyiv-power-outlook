/* Калькулятор павербанка: на скільки вистачить заряду і чи дотягне до наступного вікна зі світлом.
 *
 * Формули — чисті функції (їх перевіряють tests/calc.test.mjs), форма — нижче, лише в браузері.
 * Усі числа (3.7 В, ККД, ватти пристроїв) — у site/devices.json, і всі вони ПРИБЛИЗНІ.
 * Прогнозу не торкаємося: з app.js беремо готовий графік групи й рівень ризику (window.KPO_PB_CTX).
 */
(function (root, factory) {
  var C = factory();
  if (typeof module === "object" && module.exports) module.exports = C;   // node — для тестів
  else { root.KPO_CALC = C; if (typeof document !== "undefined") C.init(); }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // ---------- формули ----------
  function num(x) { x = +x; return isFinite(x) ? x : 0; }
  function clamp(x, lo, hi) { return Math.min(hi, Math.max(lo, num(x))); }

  /** mAh → Wh. На павербанку mAh пишуть при номінальній напрузі елементів (3.7 В), не при 5 В USB. */
  function mahToWh(mah, voltage) { return Math.max(0, num(mah)) * num(voltage) / 1000; }

  /** Скільки енергії реально дійде до пристроїв, Wh: ємність × заряд × ККД (ККД — припущення, див. devices.json). */
  function usableWh(o) {
    var wh = o.unit === "Wh" ? Math.max(0, num(o.capacity)) : mahToWh(o.capacity, o.voltage);
    return wh * clamp(o.charge, 0, 100) / 100 * clamp(o.efficiency, 0, 1);
  }

  /** «Живити»: години = енергія / сумарна потужність. Немає навантаження — null (не ділимо на нуль). */
  function runHours(wh, watts) { return num(watts) > 0 ? Math.max(0, num(wh)) / num(watts) : null; }

  /**
   * «Зарядити»: скільки разів = енергія / (ємність батареї × на скільки % заряджаємо).
   * Людина часто заряджає не до повного, а, скажімо, на 50%, щоб зберегти запас павербанка, — тоді разів більше.
   */
  function charges(wh, batteryWh, pct) {
    var part = batteryWh * (pct == null ? 100 : clamp(pct, 0, 100)) / 100;
    return num(part) > 0 ? Math.max(0, num(wh)) / num(part) : null;
  }

  /** Оцінка діапазоном ±spread, а не однією «точною» цифрою. */
  function range(x, spread) { if (x === null) return null; var s = clamp(spread, 0, 0.99); return [x * (1 - s), x * (1 + s)]; }

  /**
   * Повний розрахунок. Живлення і заряджання рахуємо ОКРЕМО, кожне від усього запасу:
   * години для «живити» — окремо, кількість зарядів — окремо (без змішаних формул).
   */
  function plan(cfg, src, list) {
    var wh = usableWh({ unit: src.unit, capacity: src.capacity, charge: src.charge, voltage: cfg.voltage, efficiency: cfg.efficiency });
    var on = (list || []).filter(function (d) { return d.on && num(d.qty) > 0; });
    var power = on.filter(function (d) { return d.mode === "power" && num(d.power_w) > 0; });
    var watts = power.reduce(function (a, d) { return a + num(d.power_w) * num(d.qty); }, 0);
    var charge = on.filter(function (d) { return d.mode === "charge" && num(d.battery_wh) > 0; }).map(function (d) {
      var pct = d.pct == null ? 100 : clamp(d.pct, 1, 100);
      return { name: d.name, qty: num(d.qty), pct: pct, battery: num(d.battery_wh),
        times: range(charges(wh, num(d.battery_wh) * num(d.qty), pct), cfg.spread), exact: charges(wh, num(d.battery_wh) * num(d.qty), pct) };
    });
    var raw = src.unit === "Wh" ? Math.max(0, num(src.capacity)) : mahToWh(src.capacity, cfg.voltage);
    return { wh: wh, raw: raw, watts: watts, powerNames: power.map(function (d) { return d.name; }),
      exactHours: runHours(wh, watts), hours: range(runHours(wh, watts), cfg.spread), charges: charge, empty: !on.length };
  }

  /**
   * Порівняння з графіком групи (s — результат nowState з app.js, хвилини від півночі за Києвом).
   * Зараз без світла — треба дотягнути до s.until; світло є — до кінця наступного відключення.
   */
  function vsSchedule(hours, s) {
    if (!s) return { kind: "nogroup" };
    if (!hours) return { kind: "nopower" };
    var from, to;
    if (s.off) { if (s.until === null) return { kind: "unknown" }; from = s.now; to = s.until; }
    else { if (s.until === null) return { kind: "noout", known: s.known }; from = s.until; to = s.then === null ? s.end : s.then; }
    var need = (to - from) / 60, mid = (hours[0] + hours[1]) / 2;
    var out = { need: need, start: s.off ? null : from, until: to, open: !s.off ? false : true, openEnd: !s.off && s.then === null };
    if (hours[0] >= need) out.kind = "ok";
    else if (hours[1] < need) { out.kind = "short"; out.short = Math.max(need - mid, need - hours[1]); }
    else out.kind = "edge";
    return out;
  }

  // ---------- текст ----------
  function q(x) { return String(x).replace(".", ","); }
  function hhmm(m) { m = ((Math.round(m) % 1440) + 1440) % 1440; return String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0"); }
  function at(m) { return (m >= 1440 ? "завтра о " : "о ") + hhmm(m); }
  function till(m) { return (m >= 1440 ? "завтра до " : "до ") + hhmm(m); }
  /** Години «по-людськи»: до години — хвилини (крок 5), далі — крок 0,5 год. */
  function dur(h) {
    if (h < 1 && Math.round(h * 12) < 12) return Math.max(5, Math.round(h * 12) * 5) + " хв";
    if (h < 1) h = 1;   // 58 хв — це вже «1 год», а не «60 хв»
    var r = Math.round(h * 2) / 2;
    return q(r >= 10 ? Math.round(r) : r) + " год";
  }
  function durRange(r) {
    var a = dur(r[0]), b = dur(r[1]);
    if (a === b) return "≈" + a;
    var ua = a.split(" ")[1], ub = b.split(" ")[1];
    return ua === ub ? a.split(" ")[0] + "–" + b : a + " – " + b;
  }
  function times(r) {
    var f = function (x) { return x >= 10 ? String(Math.round(x)) : q(Math.round(x * 10) / 10); };
    var a = f(r[0]), b = f(r[1]);
    return a === b ? "≈" + a : a + "–" + b;
  }

  var C = { mahToWh: mahToWh, usableWh: usableWh, runHours: runHours, charges: charges, range: range,
    plan: plan, vsSchedule: vsSchedule, dur: dur, durRange: durRange, times: times, hhmm: hhmm };

  // ---------- форма (лише браузер) ----------
  C.init = function () {
    var KEY = "kpo-pb", cfg, st, box, card;
    function $(id) { return document.getElementById(id); }
    function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
    function save() { try { localStorage.setItem(KEY, JSON.stringify(st)); } catch (e) {} }
    function fresh() {
      var D = cfg.defaults || {};
      return { source: D.source || "powerbank", unit: D.source === "station" ? "Wh" : "mAh",
        capacity: D.source === "station" ? D.station_wh || 300 : D.powerbank_mah || 20000, charge: D.charge == null ? 100 : D.charge,
        devices: cfg.devices.map(function (d) { return { id: d.id, name: d.name, mode: d.mode, power_w: d.power_w, battery_wh: d.battery_wh, on: !!d.on, qty: 1 }; }) };
    }
    function load() {
      var s; try { s = JSON.parse(localStorage.getItem(KEY)); } catch (e) {}
      var base = fresh();
      if (!s || !Array.isArray(s.devices)) return base;
      // нові пресети з devices.json додаємо до збереженого вибору, своїх пристроїв не губимо
      var have = {}; s.devices.forEach(function (d) { have[d.id] = 1; });
      base.devices.forEach(function (d) { if (!have[d.id]) s.devices.push(d); });
      return s;
    }

    function devRow(d, i) {
      var both = d.power_w > 0 && d.battery_wh > 0 || d.custom, pw = d.mode === "power";
      return '<li class="pb-dev' + (d.on ? " on" : "") + '" data-i="' + i + '">' +
        '<label class="pb-chk"><input type="checkbox" data-k="on"' + (d.on ? " checked" : "") + '><span>' + esc(d.name) + "</span></label>" +
        (d.custom ? '<button type="button" class="pb-del" data-k="del" aria-label="Прибрати ' + esc(d.name) + '">×</button>' : "") +
        '<div class="pb-dev-c">' +
        (both ? '<div class="pb-seg sm" role="group" aria-label="Режим"><button type="button" data-k="mode" data-v="power" aria-pressed="' + pw + '">живити</button><button type="button" data-k="mode" data-v="charge" aria-pressed="' + !pw + '">зарядити</button></div>'
          : '<span class="pb-mode">' + (pw ? "живити" : "зарядити") + "</span>") +
        '<label class="pb-val"><input type="number" inputmode="decimal" min="0" step="any" data-k="' + (pw ? "power_w" : "battery_wh") + '" value="' + esc((pw ? d.power_w : d.battery_wh) || "") + '" aria-label="' + (pw ? "Потужність, Вт" : "Батарея, Вт·год") + '"><span>' + (pw ? "Вт" : "Вт·год") + "</span></label>" +
        (pw ? "" : '<label class="pb-pct"><span>на</span><select data-k="pct" aria-label="На скільки відсотків заряджати">' +
          (cfg.charge_options || [25, 50, 80, 100]).map(function (o) { return '<option value="' + o + '"' + (+(d.pct == null ? 100 : d.pct) === o ? " selected" : "") + ">" + o + "%</option>"; }).join("") +
          "</select></label>") +
        '<div class="pb-qty" role="group" aria-label="Кількість"><button type="button" data-k="minus" aria-label="Менше">−</button><span>' + d.qty + '</span><button type="button" data-k="plus" aria-label="Більше">+</button></div>' +
        "</div></li>";
    }

    function draw() {
      var station = st.source === "station";
      box.innerHTML =
        '<div class="pb-f"><p class="pb-l">Джерело</p><div class="pb-seg" role="group" aria-label="Джерело">' +
          '<button type="button" data-k="source" data-v="powerbank" aria-pressed="' + !station + '">Павербанк</button>' +
          '<button type="button" data-k="source" data-v="station" aria-pressed="' + station + '">Зарядна станція</button></div></div>' +
        '<div class="pb-f pb-cap"><label class="pb-l" for="pb-cap">Ємність</label><div class="pb-capr">' +
          '<input id="pb-cap" type="number" inputmode="numeric" min="0" step="any" data-k="capacity" value="' + esc(st.capacity) + '">' +
          '<div class="pb-seg sm" role="group" aria-label="Одиниці"><button type="button" data-k="unit" data-v="mAh" aria-pressed="' + (st.unit === "mAh") + '">mAh</button><button type="button" data-k="unit" data-v="Wh" aria-pressed="' + (st.unit === "Wh") + '">Wh</button></div></div></div>' +
        '<div class="pb-f"><label class="pb-l" for="pb-ch">Заряд зараз <b id="pb-chv">' + st.charge + '%</b></label>' +
          '<input id="pb-ch" type="range" min="0" max="100" step="5" data-k="charge" value="' + st.charge + '"></div>' +
        '<div class="pb-f"><p class="pb-l">Пристрої</p><ul class="pb-devs">' + st.devices.map(devRow).join("") + "</ul>" +
          '<details class="pb-add"><summary>+ свій пристрій</summary><div class="pb-addf">' +
          '<input id="pb-an" type="text" maxlength="30" placeholder="Назва, напр. Обігрівач" aria-label="Назва пристрою">' +
          '<label class="pb-val"><input id="pb-aw" type="number" inputmode="decimal" min="0" step="any" placeholder="20" aria-label="Потужність, Вт"><span>Вт</span></label>' +
          '<button type="button" class="pb-addb" data-k="add">Додати</button></div></details></div>' +
        '<div class="pb-res" id="pb-res" aria-live="polite"></div>';
      result();
    }

    function result() {
      var ctx = window.KPO_PB_CTX ? window.KPO_PB_CTX() : null;
      var p = plan(cfg, st, st.devices), out = '<p class="pb-tag">оцінка</p>';
      if (p.empty) out += '<p class="pb-big">Обери хоча б один пристрій</p>';
      else if (p.wh <= 0) out += '<p class="pb-big">Заряду немає</p><p class="pb-s">Постав ' + (st.source === "station" ? "станцію" : "павербанк") + " заряджатися, щойно дадуть світло.</p>";
      else {
        if (p.hours) {
          out += '<p class="pb-big">' + durRange(p.hours) + '</p><p class="pb-s">живлення: ' + esc(p.powerNames.join(", ")) + " · " + q(Math.round(p.watts * 10) / 10) + " Вт разом</p>";
          var v = vsSchedule(p.hours, ctx && ctx.s);
          if (v.kind === "ok") out += '<p class="pb-v pb-ok">Вистачить ' + (v.open ? till(v.until) + " ✅" : "на відключення " + (v.openEnd ? "з " + hhmm(v.start) : hhmm(v.start) + "–" + hhmm(v.until)) + " ✅") + "</p>";
          else if (v.kind === "short") out += '<p class="pb-v pb-warn">Не вистачить приблизно на ' + dur(v.short) + " ⚠️</p><p class=\"pb-s\">" + (v.open ? "Світло дадуть " + at(v.until) : "Наступне відключення " + at(v.start) + ", " + dur(v.need) + " без світла") + ".</p>";
          else if (v.kind === "edge") out += '<p class="pb-v pb-warn">Впритул — може не вистачити ⚠️</p><p class="pb-s">' + (v.open ? "Світло дадуть " + at(v.until) : "Наступне відключення " + at(v.start) + ", " + dur(v.need) + " без світла") + ". Вимкни зайве.</p>";
          else if (v.kind === "unknown") out += '<p class="pb-s">Коли дадуть світло — поки невідомо: графіка на завтра ще немає.</p>';
          else if (v.kind === "noout") out += '<p class="pb-s">' + (v.known ? "До кінця завтра відключень за графіком немає." : "Сьогодні за графіком більше не вимикатимуть.") + "</p>";
          else if (v.kind === "nogroup") out += '<p class="pb-s">' + (ctx && ctx.group && ctx.hasGroups ? "Чинного графіка для твоєї групи зараз немає — порівняти не вийде." : ctx && ctx.hasGroups ? 'Щоб порівняти з графіком, <a href="#schedule">обери свою групу</a>.' : "Графіків груп зараз немає — порівняти не вийде.") + "</p>";
          if (ctx && (ctx.level === "high" || ctx.unreliable) && (v.kind !== "nogroup" || ctx.group)) out += '<p class="pb-risk">Графік може не справдитися, розраховуй із запасом.</p>';
        } else out += '<p class="pb-s">Для порівняння з графіком додай пристрій у режимі «живити».</p>';
        if (p.charges.length) out += '<p class="pb-sub">Заряджання — окремо, від усього запасу:</p><ul class="pb-ch">' + p.charges.map(function (c) {
          return "<li>" + esc(c.name) + (c.qty > 1 ? " ×" + c.qty : "") + (c.pct < 100 ? " (на " + c.pct + "%)" : "") + ": <b>" + times(c.times) + "</b> " + (c.qty > 1 ? "разів усі разом" : "разів") + "</li>";
        }).join("") + "</ul>";
        out += explain(p);
      }
      var r = $("pb-res"); if (r) r.innerHTML = out;
    }

    // «Як ми рахуємо»: та сама формула, але з числами, які людина ввела
    function explain(p) {
      var f1 = function (x) { return q(Math.round(x * 10) / 10); }, sp = Math.round(cfg.spread * 100);
      var src = st.unit === "Wh" ? f1(p.raw) + " Вт·год"
        : String(Math.round(st.capacity)).replace(/\B(?=(\d{3})+(?!\d))/g, " ") + " mAh × " + q(cfg.voltage) + " В ÷ 1000 = " + f1(p.raw) + " Вт·год";
      var li = ["<li><b>Запас:</b> " + src + ".</li>",
        "<li><b>Корисна енергія:</b> " + f1(p.raw) + " × " + st.charge + "% заряду × " + Math.round(cfg.efficiency * 100) + "% ККД = ≈" + f1(p.wh) + " Вт·год. ККД — втрати на перетворенні й нагріві; це припущення.</li>"];
      if (p.exactHours !== null) li.push("<li><b>Живлення:</b> " + f1(p.wh) + " ÷ " + f1(p.watts) + " Вт = " + f1(p.exactHours) + " год.</li>");
      p.charges.forEach(function (c) {
        li.push("<li><b>" + esc(c.name) + ":</b> " + f1(p.wh) + " ÷ (" + f1(c.battery) + " Вт·год" + (c.qty > 1 ? " × " + c.qty : "") + (c.pct < 100 ? " × " + c.pct + "%" : "") + ") = " + f1(c.exact) + " заряджань.</li>");
      });
      li.push("<li><b>Діапазон ±" + sp + "%:</b> батарея старіє, на холоді віддає менше, реальні вати відрізняються від пресетів.</li>");
      return '<details class="pb-how"><summary>Як ми рахуємо</summary><ol>' + li.join("") + "</ol>" +
        '<p>Живлення й заряджання рахуємо окремо: кожен рядок — якщо весь запас піде лише на це. Числа приблизні — їх можна змінити в полях калькулятора.</p></details>';
    }

    function onInput(e) {
      var t = e.target, k = t.dataset.k; if (!k) return;
      var li = t.closest(".pb-dev"), d = li && st.devices[+li.dataset.i];
      if (k === "capacity") st.capacity = Math.max(0, num(t.value));
      else if (k === "charge") { st.charge = clamp(t.value, 0, 100); $("pb-chv").textContent = st.charge + "%"; }
      else if (d && (k === "power_w" || k === "battery_wh")) d[k] = Math.max(0, num(t.value));
      else if (d && k === "on") { d.on = t.checked; li.classList.toggle("on", d.on); }
      else if (d && k === "pct") d.pct = clamp(t.value, 1, 100);
      else return;
      save(); result();
    }
    function onClick(e) {
      var b = e.target.closest("button[data-k]"); if (!b || !box.contains(b)) return;
      var k = b.dataset.k, li = b.closest(".pb-dev"), d = li && st.devices[+li.dataset.i];
      if (k === "source") { if (st.source === b.dataset.v) return; st.source = b.dataset.v; var D = cfg.defaults || {};
        st.unit = st.source === "station" ? "Wh" : "mAh"; st.capacity = st.source === "station" ? D.station_wh || 300 : D.powerbank_mah || 20000; }
      else if (k === "unit") { if (st.unit === b.dataset.v) return;
        st.capacity = Math.round(b.dataset.v === "Wh" ? mahToWh(st.capacity, cfg.voltage) : st.capacity * 1000 / cfg.voltage); st.unit = b.dataset.v; }
      else if (d && k === "mode") d.mode = b.dataset.v;
      else if (d && k === "plus") d.qty = Math.min(20, d.qty + 1);
      else if (d && k === "minus") d.qty = Math.max(1, d.qty - 1);
      else if (d && k === "del") st.devices.splice(+li.dataset.i, 1);
      else if (k === "add") {
        var n = $("pb-an").value.trim(), w = num($("pb-aw").value);
        if (!n || w <= 0) { (n ? $("pb-aw") : $("pb-an")).focus(); return; }
        st.devices.push({ id: "c" + Date.now(), name: n, mode: "power", power_w: w, on: true, qty: 1, custom: true });
      } else return;
      save(); draw();
      if (k === "add") { var a = box.querySelector(".pb-add"); if (a) a.open = false; }
    }

    function start() {
      card = $("pb"); box = $("pb-body");
      if (!card || !box) return;
      try { cfg = JSON.parse($("devices-data").textContent); } catch (e) { cfg = null; }
      if (!cfg || !Array.isArray(cfg.devices)) { box.innerHTML = '<p class="pb-s">Калькулятор тимчасово недоступний.</p>'; return; }
      cfg.spread = cfg.spread == null ? 0.15 : cfg.spread;
      st = load();
      box.addEventListener("input", onInput);
      box.addEventListener("change", onInput);
      box.addEventListener("click", onClick);
      card.addEventListener("toggle", function () { if (card.open && !box.firstChild) draw(); });
      // посилання «Порахувати павербанк» з картки порад відкриває калькулятор
      // своя вкладка «Павербанк» (#power): калькулятор одразу розгорнутий
      function openFromHash() { if (location.hash === "#power") { card.open = true; if (!box.firstChild) draw(); } }
      addEventListener("hashchange", openFromHash); openFromHash();
      // новий графік / інша група / минула хвилина — оновлюємо порівняння
      addEventListener("kpo:update", function () { if (box.firstChild) result(); });
      setInterval(function () { if (card.open && box.firstChild) result(); }, 60000);
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
  };

  return C;
});
