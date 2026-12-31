# Доработки `mt5_adapter`

Пункты перечислены в порядке разбора и реализованы на стороне адаптера. Структурированная обработка исходов в trader продолжается по плану безубытка; проверки на реальном MT5 отмечаются отдельно.

## 1. Частичное исполнение ордера

Выполнено пунктом 9 [плана](features/1-breakeven-after-tp1/implementation-plan.md). `DONE` даёт `filled`, `DONE_PARTIAL` для IOC — `partial`; оба возвращают `200`, `ok=true`. Неоднозначные результаты, включая неожиданный `DONE_PARTIAL` для FOK, дают `502 execution_unknown` без повторной отправки. [Классификация](../python/mt5_adapter/client/mt5/converter.py) · [Коды MT5](https://www.mql5.com/en/docs/constants/errorswarnings/enum_trade_return_codes)

Адаптер передаёт `mode` и `outcome` для всех исходов открытия, `code`/`error` для отказов и неизвестных результатов и доступную диагностику. [Полная классификация и проверки](features/1-breakeven-after-tp1/task-description.md#исход-открытия-post-v1orders). Перевод Go-клиента, автостопа и уведомлений на структурированные исходы остаётся в пунктах 24–26 плана.

## 2. Параллельные вызовы MT5 из `/health` и открытия ордера

Выполнено. `Terminal.account()` и отправка ордера используют общую `RLock`. Тест с параллельными HTTP-запросами проверяет ожидание `/health` до завершения `order_send` и повторное получение той же блокировки при проверке счёта внутри отправки ордера. [Чтение счёта](../python/mt5_adapter/client/mt5/terminal.py) · [Тест HTTP-обработчика](../python/mt5_adapter/tests/test_handler.py) · [Выполненные задачи](todo.md#выполнено)

## 3. Валидация полей ордера

Выполнено. Парсер проверяет, что `symbol` — непустая строка, `volume` — конечное положительное число, а заданные `sl` и `tp` — конечные числа. Строка из пробелов и логические значения вместо чисел отклоняются. Отсутствующие `sl`/`tp` и `null` по-прежнему означают `0`, числовые строки поддерживаются. Тесты проверяют HTTP `400` с JSON-ошибкой и отсутствие вызова `Terminal` для невалидных данных, включая переполнение чисел. [Парсер ордеров](../python/mt5_adapter/api/converter/order.py) · [Тесты парсера](../python/mt5_adapter/tests/test_order.py) · [Тесты HTTP-обработчика](../python/mt5_adapter/tests/test_handler.py)

## 4. Обработка некорректного `Content-Length`

Выполнено вместе с единым контрактом ошибок открытия в пункте 9 плана. Некорректный либо отрицательный `Content-Length` даёт `400 invalid_request`, `outcome=rejected`, `ok=false` до обращения к торговому сервису. [HTTP-обработчик](../python/mt5_adapter/api/v1/handler.py) · [Тесты](../python/mt5_adapter/tests/test_handler.py)

## 5. Выбор режима исполнения заявки

Выполнено пунктом 8 [плана безубытка](features/1-breakeven-after-tp1/implementation-plan.md). Адаптер читает режим исполнения символа и выбирает только IOC либо FOK, без RETURN. [Выбор режима исполнения](../python/mt5_adapter/client/mt5/terminal.py) · [Правила MT5](https://www.mql5.com/en/docs/constants/tradingconstants/orderproperties)

Для Request/Instant Execution выбирается IOC независимо от маски; для Market/Exchange Execution — IOC, затем FOK по соответствующим флагам. Если разрешённого IOC/FOK нет либо режим исполнения неизвестен, возвращается `422 unsupported_filling_mode` с `outcome=rejected`, `ok=false` и причиной без вызова `order_send`. Отсутствие данных символа и исключения при чтении его настроек дают отдельный `503 mt5_unavailable`. Политика действует независимо от флага безубытка и наличия `magic`. [Тесты выбора](../python/mt5_adapter/tests/test_terminal.py) и [HTTP](../python/mt5_adapter/tests/test_handler.py) проверяют режимы, маски, старые/новые запросы, ошибки чтения и отсутствие повторной отправки. Проверка с реальным Windows/MT5 не выполнялась. [Согласованный выбор режима и проверки](features/1-breakeven-after-tp1/task-description.md#выбор-режима-исполнения-рыночной-заявки).
