# Автоматичний збір кожні 10 хвилин

**Зараз працює без зовнішніх сервісів.** Кожен запуск `collect.yml` наприкінці
сам ставить наступний (job `next`): чекає, доки від його старту мине 10 хв, і
робить `workflow_dispatch` через вбудований `GITHUB_TOKEN`. Нічого
налаштовувати не треба — ні акаунтів, ні токенів.

- **Захист від подвійних ланцюжків:** якщо інший запуск уже в черзі чи йде
  (наприклад, від розкладу cron), новий не ставиться.
- **Запасний механізм:** розклад cron лишається; якщо ланцюжок обірветься
  (наприклад, GitHub не прийняв запуск), cron його підхопить, щойно GitHub
  почне його виконувати.
- **Перезапустити ланцюжок вручну:** Actions → collect → **Run workflow**.
- **Вимкнути все:** Actions → collect → **⋯** → **Disable workflow**.

---

## Запасний варіант: зовнішній планувальник (cron-job.org)

Знадобиться, лише якщо ланцюжок перестане працювати.

**Навіщо.** У `.github/workflows/collect.yml` стоїть розклад (`cron`), але GitHub
запускає його ненадійно: у нових репозиторіях розклад може не вмикатися годинами,
а в пікові хвилини запуски губляться. Ручний запуск (`workflow_dispatch`) працює
завжди. Тож зовнішній планувальник кожні 10 хвилин робить те саме, що кнопка
**Run workflow** на GitHub.

**Скільки часу:** ~10 хвилин. **Скільки коштує:** безкоштовно.

> ⚠️ Токен — як пароль. Вставляйте його **лише** в налаштування cron-job.org.
> Не надсилайте його в чат, не комітьте в репозиторій, не пишіть у код.

---

## Крок 1. Токен GitHub, який уміє лише запускати збір

1. Відкрийте <https://github.com/settings/personal-access-tokens/new>
   (GitHub → аватар → **Settings** → **Developer settings** →
   **Personal access tokens** → **Fine-grained tokens** → **Generate new token**).
2. Заповніть:
   - **Token name:** `kyiv-power-outlook scheduler`
   - **Expiration:** 1 рік (або менше — тоді не забудьте оновити, див. крок 4)
   - **Repository access:** **Only select repositories** → `milanakwork/kyiv-power-outlook`
   - **Permissions → Repository permissions → Actions:** **Read and write**
   - Більше нічого не вмикайте (Metadata: Read-only GitHub додасть сам).
3. **Generate token** → скопіюйте токен (`github_pat_…`). GitHub покаже його
   лише один раз.

Чому так вузько: цей токен може лише запускати й переглядати workflow в одному
репозиторії. Навіть якщо він десь витече, ним не можна змінити код чи дані.

## Крок 2. Акаунт на cron-job.org

1. <https://console.cron-job.org/signup> → зареєструйтеся (email + пароль).
2. Підтвердіть email.

## Крок 3. Створити завдання

**Dashboard → Cronjobs → Create cronjob**

Вкладка **Common**:

| Поле | Значення |
|---|---|
| Title | `Kyiv Power Outlook — збір` |
| URL | `https://api.github.com/repos/milanakwork/kyiv-power-outlook/actions/workflows/collect.yml/dispatches` |
| Enable job | увімкнено |
| Execution schedule | **Every 10 minutes** |

Вкладка **Advanced**:

| Поле | Значення |
|---|---|
| Request method | **POST** |
| Request body | `{"ref":"main"}` |
| Timeout | 30 секунд |
| Treat redirects with HTTP 3xx status code as success | вимкнено |

**Headers** (кнопка **Add header**, по одному):

| Key | Value |
|---|---|
| `Authorization` | `Bearer github_pat_…` ← ваш токен з кроку 1 |
| `Accept` | `application/vnd.github+json` |
| `X-GitHub-Api-Version` | `2022-11-28` |
| `Content-Type` | `application/json` |
| `User-Agent` | `kyiv-power-outlook-scheduler` |

Вкладка **Notifications** (зручно): увімкніть **Notify me when the job fails** —
лист прийде, якщо токен прострочиться чи збір перестане запускатися.

**Create** → у списку завдань натисніть **Test run** (▶).

## Крок 4. Перевірка

- У cron-job.org результат тестового запуску: **204 No Content** — це успіх
  (GitHub нічого не повертає, лише приймає запуск).
- На <https://github.com/milanakwork/kyiv-power-outlook/actions/workflows/collect.yml>
  за кілька секунд з'явиться новий запуск від `workflow_dispatch`.
- Через ~3 хвилини на сайті у шапці зміниться «Оновлено о …».

| Що бачите | Що це означає | Що робити |
|---|---|---|
| 204 | усе працює | — |
| 401 Bad credentials | токен введено з помилкою або він прострочився | новий токен (крок 1), замінити в заголовку `Authorization` |
| 403 Resource not accessible | у токена немає права Actions: Read and write | змінити права токена |
| 404 Not Found | хибна адреса або токен не має доступу до цього репозиторію | звірити URL і Repository access |
| 422 | хибне тіло запиту | має бути рівно `{"ref":"main"}` |

**Коли токен закінчується**, GitHub надішле лист за тиждень до того. Створіть
новий (крок 1) і замініть значення `Authorization` у завданні.

## Як це працює разом з розкладом GitHub

Розклад у `collect.yml` лишається: якщо GitHub таки почне запускати сам, нічого
не зламається. У workflow стоїть `concurrency: group: collect`, тож два запуски
одночасно не йдуть — другий чекає, поки закінчиться перший.

**Ліміти:** публічний репозиторій — хвилини GitHub Actions безкоштовні й
необмежені. Один запуск триває ~2–3 хв, тобто ~144 запуски на добу.

## Як вимкнути

cron-job.org → завдання → **Disable** (або видалити). Токен можна відкликати на
<https://github.com/settings/personal-access-tokens>.
