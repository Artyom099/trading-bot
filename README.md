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

Конфиг берётся из того же `deploy/compose/trader/.env`, что и при нативном запуске. В compose подменяются `MT5_ADAPTER_URL` (на `http://host.docker.internal:8080`), `KILLSWITCH_STATE_FILE` (на `/data/killswitch.json`) и `TRADER_SQLITE_PATH` (на `/data/trader-operations.sqlite3`). Файлы состояния и SQLite trader размещаются в постоянном томе `trader_data`, подключённом к `/data`.

| Команда             | Что делает                                           |
| ------------------- | ---------------------------------------------------- |
| `task docker:up`    | собрать и поднять trader                             |
| `task docker:logs`  | логи                                                 |
| `task docker:down`  | остановить (том со стоп-краном и SQLite сохраняется) |
| `task docker:build` | только собрать образ                                 |

Адаптер на Windows: `task run:mt5-adapter`, в его `.env` — `MT5_ADAPTER_HOST=0.0.0.0`, порт 8080 разрешить в файрволе.

## Конфигурация переноса SL после TP1

| Переменная | По умолчанию при нативном запуске | Назначение |
| ---------- | -------------------------------- | ---------- |
| `TRADE_BREAKEVEN_AFTER_TP1` | `false` | Настройка переноса SL после закрытия TP1 по TP; читается trader |
| `TRADER_SQLITE_PATH` | `data/trader-operations.sqlite3` | Отдельный журнал операций trader |
| `MT5_ADAPTER_SQLITE_PATH` | `data/mt5-adapter-operations.sqlite3` | Отдельный журнал операций адаптера |

Относительный путь trader разрешается от каталога загружаемого `.env` (`deploy/compose/trader/` при запуске через Task); путь адаптера — от каталога `python/mt5_adapter/`, где лежит его `.env`. Абсолютный путь используется напрямую. В Docker путь БД trader задаётся в compose; адаптер хранит свою БД на Windows рядом с MT5. Для путей SQLite нужны имена файлов: `:memory:` и URI `file:` не поддерживаются. БД и служебные файлы SQLite исключены из Git и контекста сборки trader.

SQLite адаптера подключена при запуске: новая БД получает UUID v4 `storage_id`, обычный перезапуск сохраняет ID и журнал. При замене или восстановлении БД требуется [явная смена ID при остановленном адаптере](python/mt5_adapter/README.md#замена-или-восстановление-sqlite-адаптера). Флаг безубытка читается, опрос и перенос SL ещё не подключены. Загрузка настроек не создаёт каталоги или БД. SQLite trader и явная первичная инициализация его журнала реализуются следующими пунктами [плана](docs/features/1-breakeven-after-tp1/implementation-plan.md).

## Commands

| Команда                 | Что делает                                                           |
| ----------------------- | -------------------------------------------------------------------- |
| `task test:go`          | Запускает тесты Go-модулей. `task test:unit` — алиас                 |
| `task lint:do`          | Проверяет Go-модули через golangci-lint                              |
| `task format`           | Форматирует Go-код                                                   |
| `task test:mt5-adapter` | Запускает тесты Python-адаптера                                      |
| `task lint:mt5-adapter` | Проверяет Python-адаптер через Ruff. Версия указана в `Taskfile.yml` |

GitHub Actions запускает проверки Go и Python параллельно для pull request в `main`. В каждом workflow линтинг и тесты выполняются отдельными джобами.
