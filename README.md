# RVX Bot Core v1

Минимальный Telegram-бот с командами `/start` и `/help`. Требуется Python 3.10+.

## Запуск

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

read -rs -p 'Токен отдельного тестового бота: ' TELEGRAM_BOT_TOKEN
printf '\n'
export TELEGRAM_BOT_TOKEN
python -m rvx_bot
unset TELEGRAM_BOT_TOKEN
```

Создай отдельного бота в BotFather и используй его токен. В личном чате с ним
отправь `/start`, затем `/help`. Нажми `Ctrl+C` для штатной остановки.
На POSIX процессы также можно завершать через `SIGTERM`.

Единственная обязательная переменная окружения — `TELEGRAM_BOT_TOKEN`.
Приложение пишет в stderr события запуска, остановки и типы ошибок.
SDK-логи, тексты запросов и значения токенов в этот вывод не попадают.

Локальная проверка без сети:

```bash
python -m unittest discover -s tests -v
```

В Railway сервис `worker` запускает `python start.py` из ветки
`rebuild/core-v1`. Чтобы выложить следующую версию, сначала выполни проверки
и затем отправь коммит в эту ветку.

Здесь отсутствуют FastAPI, база данных, AI-провайдеры, аналитика, новости,
торговые инструменты, планировщики и конфигурация старого деплоя.
Исходная версия доступна по коммиту
`db7d5541f6f7e221c0e1d9d47bbf20c765329710` в исходной рабочей копии.
