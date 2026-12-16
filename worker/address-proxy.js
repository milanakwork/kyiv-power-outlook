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
