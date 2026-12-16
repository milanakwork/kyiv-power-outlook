# Пошук черги за адресою на сайті

YASNO відповідає на браузерні запити лише з yasno.ua, тому сайт на GitHub Pages питає
через невеликого посередника — Cloudflare Worker (`worker/address-proxy.js`, безкоштовно).
Поки посередника немає, поле пошуку на сайті сховане, а підказка веде до бота.

Посередник:
- пропускає лише три запити до YASNO (вулиці, будинки, черга) і лише для Києва;
- відповідає тільки сайту `milanakwork.github.io` (і `localhost` для перевірки);
- не зберігає й не логує адрес.

## Розгортання (≈5 хвилин, один раз)

1. Зайдіть на <https://dash.cloudflare.com> і створіть безкоштовний акаунт (або увійдіть).
2. Ліворуч **Workers & Pages** → **Create** → **Create Worker** (шаблон «Hello World»).
   Назвіть, наприклад, `kpo-address` → **Deploy**.
3. **Edit code** → видаліть усе в `worker.js` і вставте вміст файла
   [`worker/address-proxy.js`](../worker/address-proxy.js) → **Deploy**.
4. Скопіюйте адресу воркера, вигляду `https://kpo-address.<ваш-піддомен>.workers.dev`.
5. GitHub → репозиторій → **Settings** → **Secrets and variables** → **Actions** →
   вкладка **Variables** → **New repository variable**:
   - Name: `ADDRESS_API`
   - Value: адреса з кроку 4.

Наступне оновлення сайту (до 10 хвилин) покаже поле «Знайти чергу за адресою».

Перевірка: відкрийте сайт, введіть `Хрещатик 1` — має бути «черга 19.1».

## Локальна перевірка

```bash
node worker/dev-server.mjs          # посередник на http://localhost:8787
ADDRESS_API=http://localhost:8787 python -m src.build_site --out _site
```
