// Юніт-тести формул калькулятора павербанка (site/calc.js). Запуск: node --test tests/calc.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const C = createRequire(import.meta.url)("../site/calc.js");
const near = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) < eps, `${a} ≈ ${b}`);
const CFG = { voltage: 3.7, efficiency: 0.85, spread: 0.15 };

test("mAh → Wh при 3.7 В", () => {
  near(C.mahToWh(10000, 3.7), 37);
  near(C.mahToWh(20000, 3.7), 74);
  near(C.mahToWh(0, 3.7), 0);
  near(C.mahToWh(-500, 3.7), 0);                       // від'ємне — як нуль
});

test("корисна енергія = Wh × заряд × ККД", () => {
  near(C.usableWh({ unit: "mAh", capacity: 20000, charge: 100, voltage: 3.7, efficiency: 0.85 }), 62.9);
  near(C.usableWh({ unit: "Wh", capacity: 300, charge: 50, voltage: 3.7, efficiency: 0.85 }), 127.5);
  near(C.usableWh({ unit: "Wh", capacity: 300, charge: 150, efficiency: 1 }), 300);   // заряд обрізаємо до 100%
});

test("0% заряду — нуль енергії, нуль годин і зарядів", () => {
  const p = C.plan(CFG, { unit: "mAh", capacity: 20000, charge: 0 },
    [{ name: "Роутер", mode: "power", power_w: 10, on: true, qty: 1 }, { name: "Телефон", mode: "charge", battery_wh: 15, on: true, qty: 1 }]);
  assert.equal(p.wh, 0);
  assert.deepEqual(p.hours, [0, 0]);
  assert.deepEqual(p.charges[0].times, [0, 0]);
});

test("«живити»: години = енергія / сумарні вати (з кількістю)", () => {
  near(C.runHours(62.9, 10), 6.29);
  assert.equal(C.runHours(62.9, 0), null);              // немає навантаження — не ділимо на нуль
  const p = C.plan(CFG, { unit: "Wh", capacity: 100, charge: 100 },
    [{ name: "Роутер", mode: "power", power_w: 10, on: true, qty: 1 }, { name: "Лампа", mode: "power", power_w: 5, on: true, qty: 2 }]);
  near(p.watts, 20);
  near(p.hours[0], 85 / 20 * 0.85);
  near(p.hours[1], 85 / 20 * 1.15);
});

test("«зарядити»: скільки разів = енергія / батарея пристрою", () => {
  near(C.charges(62.9, 15), 62.9 / 15);
  assert.equal(C.charges(62.9, 0), null);
  const p = C.plan(CFG, { unit: "Wh", capacity: 100, charge: 100 }, [{ name: "Телефон", mode: "charge", battery_wh: 15, on: true, qty: 2 }]);
  near(p.charges[0].times[0], 85 / 30 * 0.85);         // два телефони — ділимо на 30 Wh
  assert.equal(p.hours, null);                          // нічого не живимо — годин немає
});

test("живлення і заряджання — окремо, кожне від усього запасу", () => {
  const p = C.plan(CFG, { unit: "Wh", capacity: 100, charge: 100 },
    [{ name: "Роутер", mode: "power", power_w: 10, on: true, qty: 1 }, { name: "Телефон", mode: "charge", battery_wh: 15, on: true, qty: 1 }]);
  near(p.hours[0], 8.5 * 0.85);
  near(p.charges[0].times[0], 85 / 15 * 0.85);
});

test("нуль пристроїв", () => {
  const p = C.plan(CFG, { unit: "mAh", capacity: 20000, charge: 100 }, []);
  assert.equal(p.empty, true);
  assert.equal(p.hours, null);
  assert.deepEqual(p.charges, []);
  const off = C.plan(CFG, { unit: "mAh", capacity: 20000, charge: 100 }, [{ name: "Роутер", mode: "power", power_w: 10, on: false, qty: 1 }]);
  assert.equal(off.empty, true);                        // зняті галочки — теж «нуль пристроїв»
});

test("великі числа не ламають розрахунок", () => {
  const p = C.plan(CFG, { unit: "Wh", capacity: 1e9, charge: 100 }, [{ name: "Лампа", mode: "power", power_w: 5, on: true, qty: 1 }]);
  assert.ok(Number.isFinite(p.hours[1]) && p.hours[0] > 1e8);
  near(C.mahToWh(1e12, 3.7), 3.7e9, 1);
  assert.ok(C.durRange(p.hours).endsWith("год"));
});

test("діапазон ±15% і текст годин", () => {
  assert.deepEqual(C.range(10, 0.15).map((x) => +x.toFixed(6)), [8.5, 11.5]);
  assert.equal(C.range(null, 0.15), null);
  assert.equal(C.dur(0.4), "25 хв");
  assert.equal(C.dur(1.3), "1,5 год");
  assert.equal(C.durRange([4.2, 5.8]), "4–6 год");
  assert.equal(C.durRange([0.5, 1.2]), "30 хв – 1 год");
  assert.equal(C.durRange([0.99, 1.4]), "1–1,5 год");      // не «60 хв – 1,5 год»
});

test("порівняння з графіком", () => {
  // зараз без світла (14:00), дадуть о 16:00 — треба 2 год
  const off = { off: true, now: 840, until: 960, then: 1200, end: 2880, known: true };
  assert.equal(C.vsSchedule([2.5, 3.4], off).kind, "ok");
  const short = C.vsSchedule([0.4, 0.6], off);
  assert.equal(short.kind, "short"); near(short.short, 1.5);   // не вистачить приблизно на 1,5 год
  assert.equal(C.vsSchedule([1.7, 2.3], off).kind, "edge");
  // світло є, відключення 18:00–22:00 — треба 4 год
  const on = { off: false, now: 600, until: 1080, then: 1320, end: 2880, known: true };
  const v = C.vsSchedule([4.25, 5.75], on);
  assert.equal(v.kind, "ok"); near(v.need, 4);
  assert.equal(C.vsSchedule([3, 4], null).kind, "nogroup");
  assert.equal(C.vsSchedule(null, off).kind, "nopower");
  assert.equal(C.vsSchedule([3, 4], { ...off, until: null }).kind, "unknown");
});

test("неповне заряджання: на 50% — удвічі більше разів", () => {
  near(C.charges(60, 15, 50), 8);                       // 60 Вт·год ÷ (15 × 50%)
  near(C.charges(60, 15, 100), 4);
  near(C.charges(60, 15), 4);                           // без відсотка — до повного
  assert.equal(C.charges(60, 15, 0), null);              // «на 0%» — не ділимо на нуль
  const p = C.plan(CFG, { unit: "Wh", capacity: 100, charge: 100 }, [{ name: "Телефон", mode: "charge", battery_wh: 15, pct: 50, on: true, qty: 1 }]);
  assert.equal(p.charges[0].pct, 50);
  near(p.charges[0].exact, 85 / 7.5);
  near(p.raw, 100);                                     // запас до ККД — для пояснення «Як ми рахуємо»
});
