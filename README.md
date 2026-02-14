# Korts Bot

Асинхронный Telegram-бот для мониторинга свободных окон аренды кортов на `https://tsaritsyno.tennis-wegym.ru`.

## Что делает бот

- Каждые `CHECK_INTERVAL_MINUTES` минут проверяет новые свободные окна.
- Использует провайдеры в порядке: `API -> HTML -> Playwright`.
- Отправляет уведомления только по выбранным дням недели пользователя.
- В уведомлении показывает текущие окна по дате/корту и помечает новые слоты `🆕`.

## Команды

- `/start` - подписаться (по умолчанию включены все дни).
- `/stop` - отписаться.
- `/status` - статус подписки, выбранные дни, последняя проверка.
- `/days` - интерактивная настройка дней недели (Mon..Sun + Save/Reset/Cancel).
- `/dates` - фильтр по конкретным датам (`/dates 2026-02-20,2026-02-22`).
- `/slots` - показать текущие свободные окна по датам и кортам.

После `/start` бот закрепляет постоянную клавиатуру в поле ввода:
- `📅 Свободные окна`
- `📊 Статус`
- `🗓️ Дни`
- `📆 Даты`
- `⛔ Стоп`
- `▶️ Старт`

Приоритет фильтров:
- Если заданы `dates`, уведомления идут только по этим датам.
- Если `dates` пустой, используется фильтр `days`.
- Очистка дат: `/dates clear`

## Структура проекта

- `app/bot.py` - Telegram handlers.
- `app/scheduler.py` - периодическая проверка и рассылка.
- `app/providers/base.py` - общие типы и парсер.
- `app/providers/api.py` - Fit1C/Reservi API provider.
- `app/providers/html.py` - парсинг HTML-страницы.
- `app/providers/playwright.py` - fallback через браузер.
- `app/storage.py` - SQLite DAL (`aiosqlite`).
- `app/diff.py` - вычисление новых слотов.
- `app/formatting.py` - форматирование уведомлений.
- `config.py` - env/config + константы объекта.
- `main.py` - entrypoint.

## Быстрый старт

1. Установите `uv` (если не установлен):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

2. Установите зависимости проекта:

```bash
uv sync
```

3. (Опционально) для fallback-провайдера установите браузер:

```bash
uv run playwright install chromium
```

4. Создайте `.env` на основе примера:

```bash
cp .env.example .env
```

5. Заполните `BOT_TOKEN` и при необходимости остальные параметры.

6. Запуск:

```bash
uv run python main.py
```

## Docker

Базовый запуск в контейнере:

```bash
docker compose up -d --build
```

Логи:

```bash
docker compose logs -f bot
```

Остановка:

```bash
docker compose down
```

Что важно:
- Используется `restart: unless-stopped`, бот поднимется после перезагрузки хоста.
- База SQLite сохраняется в `./data` через volume `./data:/app/data`.
- Переменные берутся из локального файла `.env`.

Playwright fallback в Docker:
- По умолчанию браузер не устанавливается, чтобы образ был легче.
- Если нужен fallback внутри контейнера, раскомментируйте строку в `Dockerfile`:
  `RUN uv run playwright install --with-deps chromium`
- Затем пересоберите:
  `docker compose up -d --build`

## ENV

- `BOT_TOKEN` - токен Telegram-бота (обязательно).
- `CHECK_INTERVAL_MINUTES` - интервал проверки (по умолчанию `15`).
- `LOOKAHEAD_WEEKS` - сколько недель вперед запрашивать из API (по умолчанию `12`).
- `TARGET_URL` - целевая страница (по умолчанию `https://tsaritsyno.tennis-wegym.ru`).
- `BLOCK_ID` - id блока виджета (по умолчанию `rec507961456`).
- `DB_PATH` - путь к SQLite (`./data/db.sqlite3`).
- `USE_PLAYWRIGHT_FALLBACK` - включить fallback (`true/false`).
