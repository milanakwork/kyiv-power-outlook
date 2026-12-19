// Тести /alert посередника: node --test worker/
import { test } from "node:test";
import assert from "node:assert/strict";
import { parsePosts, currentAlert, alertEvents } from "./address-proxy.js";

const post = (id, at, text) =>
  `<div class="tgme_widget_message" data-post="KyivCityOfficial/${id}"><div class="tgme_widget_message_text js-message_text" dir="auto">${text}</div>` +
  `<a class="tgme_widget_message_date"><time datetime="${at}" class="time">00:00</time></a></div>`;
const START_RED = "🔴 УВАГА! У Києві оголошена ракетна загроза!<br/><br/>Просимо всіх терміново прослідувати в укриття";
const START_DRONE = "🟡 УВАГА! У Києві оголошена дронова небезпека!";
const END = "❕Відбій повітряної тривоги!<br/>Просимо уважно слідкувати";
const NEWS = "Сьогодні в Києві працюють пункти незламності";
const NOW = new Date("2026-12-16T21:00:00Z");

test("розбір сторінки: час, текст, порядок", () => {
  const p = parsePosts(post(2, "2026-12-16T20:49:32+00:00", START_RED) + post(1, "2026-12-16T14:17:46+00:00", END));
  assert.equal(p.length, 2);
  assert.equal(p[0].posted_at, "2026-12-16T14:17:46Z");
  assert.match(p[1].text, /ракетна загроза!\n\nПросимо/);
});

test("ракетна загроза після відбою — активна, червона", () => {
  const p = parsePosts(post(1, "2026-12-16T08:00:00+00:00", NEWS) + post(2, "2026-12-16T14:17:46+00:00", END) + post(3, "2026-12-16T20:49:32+00:00", START_RED));
  assert.deepEqual(currentAlert(p, NOW), { state: "active", since: "2026-12-16T20:49:32Z", red: true });
});

test("відбій закриває тривогу", () => {
  const p = parsePosts(post(1, "2026-12-16T20:10:00+00:00", START_DRONE) + post(2, "2026-12-16T20:40:00+00:00", END));
  assert.equal(currentAlert(p, NOW).state, "clear");
});

test("нова загроза під час тривоги — та сама тривога, але вже червона", () => {
  const p = parsePosts(post(1, "2026-12-16T20:10:00+00:00", START_DRONE) + post(2, "2026-12-16T20:30:00+00:00", START_RED));
  assert.deepEqual(currentAlert(p, NOW), { state: "active", since: "2026-12-16T20:10:00Z", red: true });
});

test("на сторінці лише новини за останні години — не знаємо", () => {
  const p = parsePosts(post(1, "2026-12-16T19:00:00+00:00", NEWS) + post(2, "2026-12-16T20:00:00+00:00", NEWS));
  assert.equal(currentAlert(p, NOW).state, "unknown");
});

test("лише новини, але сторінка сягає понад 12 год — тривоги немає", () => {
  const p = parsePosts(post(1, "2026-12-15T07:00:00+00:00", NEWS) + post(2, "2026-12-16T20:00:00+00:00", NEWS));
  assert.equal(currentAlert(p, NOW).state, "clear");
});

test("оголошення старше 12 год не вважаємо поточною тривогою", () => {
  const p = parsePosts(post(1, "2026-12-16T07:00:00+00:00", START_RED) + post(2, "2026-12-16T20:00:00+00:00", NEWS));
  assert.equal(currentAlert(p, NOW).state, "clear");
});

test("події для дзвіночка: найновіші першими, повтор тієї ж загрози не дублюється", () => {
  const p = parsePosts(post(1, "2026-12-16T18:00:00+00:00", START_DRONE) + post(2, "2026-12-16T18:10:00+00:00", START_DRONE) +
    post(3, "2026-12-16T18:20:00+00:00", START_RED) + post(4, "2026-12-16T19:00:00+00:00", END) + post(5, "2026-12-16T19:30:00+00:00", NEWS) +
    post(6, "2026-12-16T20:49:32+00:00", START_RED));
  assert.deepEqual(alertEvents(p, NOW).map((e) => [e.type, e.at.slice(11, 16), e.red]),
    [["start", "20:49", true], ["clear", "19:00", false], ["red", "18:20", true], ["start", "18:00", false]]);
});
