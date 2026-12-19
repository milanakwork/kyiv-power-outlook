/**
 * Посередник адресного пошуку YASNO для сайту Kyiv Power Outlook (Cloudflare Worker).
 *
 * Навіщо: YASNO дозволяє браузерні запити лише з yasno.ua, тож сайт на GitHub Pages
 * не може спитати чергу напряму. Посередник передає рівно три види запитів і нічого більше:
 *
 *   GET /streets?query=Хрещатик            → вулиці Києва
 *   GET /houses?streetId=123&query=1        → будинки на вулиці
 *   GET /group?streetId=123&houseId=456     → {group, subgroup}
 *
 * Ще один запит — для банера «зараз тривога» без 10-хвилинної затримки збору:
 *
 *   GET /alert                              → {state: active|clear|unknown, since, red, events, last_post_at, checked_at}
 *
 * Читає публічний веб-перегляд офіційного каналу КМДА (t.me/s/KyivCityOfficial) — те саме
 * джерело й ті самі правила, що src/processing/live_alerts.py. Відповідь кешується на 10 с,
 * тож скільки б людей не відкрили сайт, з одного вузла Cloudflare до Telegram іде щонайбільше ~6 запитів на хвилину.
 *
 * Приватність: адреси ніде не зберігаються й не логуються; відповіді YASNO кешуються
 * на годину лише як відповіді (без того, хто питав). Відповідає тільки нашому сайту.
 * Розгортання — docs/address_search.md.
 */
const YASNO = "https://app.yasno.ua/api/blackout-service/public/shutdowns/addresses/v2";
const KYIV = { regionId: "25", dsoId: "902" };          // Київ, ДТЕК Київські електромережі
const ALLOWED = [/^https:\/\/milanakwork\.github\.io$/, /^http:\/\/localhost(:\d+)?$/, /^http:\/\/127\.0\.0\.1(:\d+)?$/];
const ROUTES = {
  streets: { query: /^.{3,80}$/su },
  houses: { streetId: /^\d{1,9}$/, query: /^.{1,20}$/su },
  group: { streetId: /^\d{1,9}$/, houseId: /^\d{1,9}$/ },
};

// ---- тривога зараз (КМДА) — правила як у src/processing/live_alerts.py ----
const KMDA = "https://t.me/s/KyivCityOfficial";
const START_RE = /У\s+Києві\s+оголошен|Повітряна\s+тривога\s+в\s+(?:м\.\s*)?Києві/i;
const END_RE = /Відбій\s+(?:повітряної\s+)?тривоги/i;
const RED_RE = /ракетн|балістичн|🔴/i;
const LOOKBACK_MS = 12 * 3600 * 1000;   // як у live_alerts.current

function postText(fragment) {
  return fragment.replace(/<br\s*\/?>/g, "\n").replace(/<[^>]+>/g, "")
    .replace(/&nbsp;/g, " ").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
}

/** Сторінка t.me/s/… → [{posted_at, text}] у порядку часу. Чиста функція — для тестів. */
export function parsePosts(page) {
  const out = [];
  const parts = page.split('data-post="').slice(1);
  for (const body of parts) {
    const t = body.match(/<div class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)<\/div>/);
    const d = body.match(/<time datetime="([^"]+)"/);
    if (t && d) out.push({ posted_at: new Date(d[1]).toISOString().replace(/\.000Z$/, "Z"), text: postText(t[1]) });
  }
  return out.sort((a, b) => a.posted_at.localeCompare(b.posted_at));
}

/** Дописи → {state: "active"|"clear"|"unknown", since, red}. Нова загроза під час тривоги — та сама тривога.
 *  Сторінка показує лише ~20 останніх дописів: якщо серед них немає ні оголошення, ні відбою,
 *  а сторінка не сягає 12 годин назад, — не знаємо (сайт тоді візьме data.json). */
export function currentAlert(posts, now = new Date()) {
  let cur = null, seen = false;
  for (const p of posts) {
    const t = new Date(p.posted_at);
    if (t > now || now - t > LOOKBACK_MS) continue;
    if (END_RE.test(p.text)) { cur = null; seen = true; }
    else if (START_RE.test(p.text)) {
      const red = RED_RE.test(p.text);
      cur = cur ? { since: cur.since, red: cur.red || red } : { since: p.posted_at, red };
      seen = true;
    }
  }
  if (cur) return { state: "active", since: cur.since, red: cur.red };
  const covers = posts.length && now - new Date(posts[0].posted_at) >= LOOKBACK_MS;
  return { state: seen || covers ? "clear" : "unknown", since: null, red: false };
}

// Одна відповідь на всіх, хто питає протягом 10 с (у межах одного екземпляра воркера)
const ALERT_TTL_S = 10;
let memo = { at: 0, body: null };

/** Події за останні 12 год для дзвіночка на сайті, найновіші першими: start | red (загроза зросла) | clear. */
export function alertEvents(posts, now = new Date()) {
  const out = [];
  let cur = null;
  for (const p of posts) {
    const t = new Date(p.posted_at);
    if (t > now || now - t > LOOKBACK_MS) continue;
    if (END_RE.test(p.text)) { out.push({ type: "clear", at: p.posted_at, red: false }); cur = null; }
    else if (START_RE.test(p.text)) {
      const red = RED_RE.test(p.text);
      if (!cur) { out.push({ type: "start", at: p.posted_at, red }); cur = { red }; }
      else if (red && !cur.red) { out.push({ type: "red", at: p.posted_at, red }); cur.red = true; }
    }
  }
  return out.reverse().slice(0, 12);
}

async function alertNow(origin) {
  if (memo.body && Date.now() - memo.at < ALERT_TTL_S * 1000) return reply(200, memo.body, origin);
  try {
    const r = await fetch(KMDA, {
      headers: { "User-Agent": "kyiv-power-outlook (open-source portfolio project)" },
      cf: { cacheTtl: ALERT_TTL_S, cacheEverything: true },
    });
    if (!r.ok) return reply(502, { error: "upstream", status: r.status }, origin);
    const posts = parsePosts(await r.text());
    if (!posts.length) return reply(502, { error: "parse" }, origin);   // змінилася розмітка — сайт візьме data.json
    const a = currentAlert(posts);
    memo = { at: Date.now(), body: { state: a.state, since: a.since, red: a.red, events: alertEvents(posts),
      last_post_at: posts[posts.length - 1].posted_at, checked_at: new Date().toISOString() } };
    return reply(200, memo.body, origin);
  } catch (e) {
    return reply(502, { error: "upstream" }, origin);
  }
}

function cors(origin) {
  const ok = ALLOWED.some((re) => re.test(origin || ""));
  return ok ? { "Access-Control-Allow-Origin": origin, "Vary": "Origin" } : {};
}

function reply(status, body, origin) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", ...cors(origin) },
  });
}

export default {
  async fetch(request) {
    const origin = request.headers.get("Origin");
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: { ...cors(origin), "Access-Control-Allow-Methods": "GET" } });
    if (request.method !== "GET") return reply(405, { error: "method" }, origin);
    if (!cors(origin)["Access-Control-Allow-Origin"]) return reply(403, { error: "origin" }, origin);

    const url = new URL(request.url);
    const route = url.pathname.replace(/^\/+|\/+$/g, "");
    if (route === "alert") return alertNow(origin);
    const rules = ROUTES[route];
    if (!rules) return reply(404, { error: "route" }, origin);
    const q = new URLSearchParams(KYIV);
    for (const [name, re] of Object.entries(rules)) {
      const v = (url.searchParams.get(name) || "").trim();
      if (!re.test(v)) return reply(400, { error: "param", name }, origin);
      q.set(name, v);
    }
    try {
      const r = await fetch(`${YASNO}/${route}?${q}`, {
        headers: { "User-Agent": "kyiv-power-outlook (open-source portfolio project)" },
        cf: { cacheTtl: 3600, cacheEverything: true },
      });
      if (!r.ok) return reply(502, { error: "upstream", status: r.status }, origin);
      return reply(200, await r.json(), origin);
    } catch (e) {
      return reply(502, { error: "upstream" }, origin);
    }
  },
};
