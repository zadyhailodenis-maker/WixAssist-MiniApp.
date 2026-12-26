# WixAssist Mini App

Фронтенд Telegram Mini App для Wix Assistant. В репозитории лежат статический интерфейс и отдельный API.

## Структура

- `index.html` — адаптивный интерфейс: Главная, Магазин, Premium, Профиль, Уведомления и Настройки.
- `backend/miniapp_api.py` — API на aiohttp + SQLite.
- `vercel.json` — конфигурация публикации фронтенда.

## Публикация фронтенда

1. Импортируй этот репозиторий в Vercel.
2. Framework Preset: **Other**, Root Directory: `./`, Build Command и Output Directory оставь пустыми.
3. Нажми Deploy. Vercel опубликует `index.html`.

## Запуск API

API нельзя запускать как обычный статический сайт на GitHub Pages/Vercel: он должен работать отдельным Python-процессом на сервере бота или другом хостинге с постоянным доступом к SQLite.

Установи aiohttp и задай переменные окружения:

```bash
pip install aiohttp
export BOT_TOKEN="ТОКЕН_ТВОЕГО_БОТА"
export DB_PATH="/путь/к/bot.db"
export MINIAPP_ORIGIN="https://ТВОЙ-ПРОЕКТ.vercel.app"
export PORT="8080"
python backend/miniapp_api.py
```

Проверь `https://АДРЕС_API/health` — ответ должен быть `{"ok": true, "app": "WixAssist"}`.

После запуска API впиши его HTTPS-адрес в `API_BASE` в начале скрипта в `index.html`, затем сделай новый Deploy в Vercel.

## Подключение в Telegram

В @BotFather открой настройки Wix Assistant → Bot Settings → Menu Button → Configure menu button и укажи адрес Vercel. Можно также создать Mini App через `/newapp`.

## Важно

- Не помещай BOT_TOKEN в `index.html`, GitHub или Vercel frontend variables.
- API проверяет подпись Telegram `initData`; один лишь `initDataUnsafe` не используется для авторизации.
- Сейчас API использует отдельные таблицы `ma_users`, `ma_purchases`, `ma_notifications` в SQLite. Это безопасный стартовый слой: он не меняет таблицы существующего бота. Перед подключением общего баланса и существующих покупок потребуется отдельно сопоставить схему `bot.db`.
- Цены магазина и Premium указаны во внутренних монетах ◈ и являются стартовыми значениями — их можно изменить в `backend/miniapp_api.py`.
