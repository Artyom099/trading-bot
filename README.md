# trading-bot

## Services
```mermaid
flowchart LR
    Telegram[Telegram chat] -->|Telegram Bot API HTTPS| Trader[Trader Service]
    Trader -->|HTTP| Adapter[Python MT5 Adapter]
    Adapter -->|MT5 Python API / IPC| MT5[MT5 Terminal]
    MT5 --> Broker[Broker]
```

## Quick start
1. Скопировать `deploy/compose/trader/.env.example` в `.env` и заполнить (для адаптера аналогично: `python/mt5_adapter/.env.example`). Если trader будет в Docker, в `.env` адаптера нужен `MT5_ADAPTER_HOST=0.0.0.0`
2. Установить [зависимости адаптера](python/mt5_adapter/README.md#запуск) и выполнить `task run:mt5-adapter` на Windows с открытым MT5.
3. Go-сервис слушает один Telegram-чат и открывает сделки. Запустить одним из способов:
   - в Docker: `task docker:up` (см. [Docker](#docker))
   - нативно: `task run:trader`

Сигнал можно отправить обычным текстом или в подписи к фотографии, видео и другому медиа. Команды `/stop`, `/start`, `/status` принимаются только из обычного текста сообщения. Текст, нанесённый на само изображение, не распознаётся.

## Docker

В контейнере работает только `trader` (`deploy/compose/docker-compose.yml`). MT5-адаптер в Docker не кладём: пакет `MetaTrader5` работает только на Windows и говорит с `terminal64.exe`, поэтому адаптер запускается нативно на Windows рядом с терминалом. Нужны Docker и [Task](https://taskfile.dev); команды одинаковы на Mac и Windows.

Конфиг берётся из того же `deploy/compose/trader/.env`, что и при нативном запуске. В compose подменяются `MT5_ADAPTER_URL` (на `http://host.docker.internal:8080`) и `KILLSWITCH_STATE_FILE` (файл в томе `trader_data`).

| Команда             | Что делает                                           |
| ------------------- | ---------------------------------------------------- |
| `task docker:up`    | собрать и поднять trader                             |
| `task docker:logs`  | логи                                                 |
| `task docker:down`  | остановить (состояние стоп-крана в томе сохраняется) |
| `task docker:build` | только собрать образ                                 |

Адаптер на Windows: `task run:mt5-adapter`, в его `.env` — `MT5_ADAPTER_HOST=0.0.0.0`, порт 8080 разрешить в файрволе.

## Commands

| Команда                 | Что делает                                                           |
| ----------------------- | -------------------------------------------------------------------- |
| `task test:go`          | Запускает тесты Go-модулей. `task test:unit` — алиас                 |
| `task lint:do`          | Проверяет Go-модули через golangci-lint                              |
| `task format`           | Форматирует Go-код                                                   |
| `task test:mt5-adapter` | Запускает тесты Python-адаптера                                      |
| `task lint:mt5-adapter` | Проверяет Python-адаптер через Ruff. Версия указана в `Taskfile.yml` |

GitHub Actions запускает проверки Go и Python параллельно для pull request в `main`. В каждом workflow линтинг и тесты выполняются отдельными джобами.
