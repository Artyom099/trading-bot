# Основные юзкейсы безубытка: Mermaid-диаграммы

Основание: [ТЗ](task-description.md) и [каталог подробных сценариев](use-cases.md). 
Здесь выделены 10 основных юзкейсов; 82 пункта каталога раскрывают их варианты, ошибки и сочетания. 
Диаграммы описывают будущую реализацию.

В безубыток переносится **SL позиций TP2/TP3 после полного закрытия TP1 по TP**. 
Тейк-профит при подготовке изменения SL сохраняется из снимка позиции.

## Сервисы и размещение

```mermaid
flowchart LR
    Telegram["Telegram-бот"]
    Broker["Торговый сервер брокера"]

    Trader <-->|"Bot API: получение обновлений и ответы"| Telegram

    subgraph TraderHost["Хост trader: нативный запуск или Docker"]
        Trader["trader: Go-сервис"]
        TDB[("SQLite trader<br/>журнал запросов PATCH")]
        StopState[("killswitch.json<br/>состояние стоп-крана")]
        Trader --- TDB
        Trader --- StopState
    end

    subgraph WindowsHost["Windows-машина с MT5"]
        Adapter["mt5_adapter: Python HTTP-сервис"]
        ADB[("SQLite адаптера<br/>операции и результаты")]
        Terminal["Терминал MT5: terminal64.exe"]
        Adapter --- ADB
        Adapter <-->|"MetaTrader5 Python API<br/>Windows Named Pipe"| Terminal
    end

    Trader <-->|"HTTP: health, позиции, история, PATCH, статусы"| Adapter
    Terminal <-->|"заявки, исполнения, состояние счёта"| Broker
```

В диаграммах последовательности показаны все основные участники: Telegram-бот, trader, его SQLite, адаптер, его SQLite, терминал и брокер. Взаимодействие через Bot API показано у одного участника «Telegram-бот». SQLite — локальные хранилища, а не отдельные серверы БД. Участник без стрелок в конкретном юзкейсе сохраняется на схеме для общей картины взаимодействий. Оператор-человек показан отдельно только в юзкейсе 10, где рассматривается ручное вмешательство. Уведомления trader публикуются в рабочем чате.

Чтение через Python API обращается к локальному терминалу. Стрелка терминал → брокер показана для торгового действия; отдельный сетевой запрос брокеру на каждое чтение не предполагается. Файл состояния стоп-крана используется существующим механизмом `/stop`.

Все обращения HTTP-обработчиков к MT5 выполняются под общей блокировкой адаптера. При торговом действии она удерживается от проверок до получения результата `order_send`, а для PATCH с `NO_CHANGES` — также до завершения повторного чтения. Результаты PATCH определяются по [согласованной классификации](task-description.md#классификация-результата-изменения-sl). Чтение реестра операций из SQLite эту блокировку не требует.

Поля HTTP-ответов используют согласованные [типы JSON](task-description.md#типы-полей-json) и [строковые перечисления](task-description.md#строковые-перечисления). GET статуса найденной операции возвращает HTTP `200` и для успеха, и для отказа, и для неизвестного исхода; состояние определяется полем `status`.

## Навигация

| № | Основной юзкейс | Подробные сценарии |
|---|---|---|
| 1 | [Запустить сопровождение](#1-запустить-сопровождение) | UC-001 — UC-006 |
| 2 | [Открыть позиции по сигналу](#2-открыть-позиции-по-сигналу) | UC-007 — UC-015 |
| 3 | [Подтвердить закрытие TP1](#3-подтвердить-закрытие-tp1) | UC-016 — UC-029 |
| 4 | [Перенести SL оставшихся позиций](#4-перенести-sl-оставшихся-позиций) | UC-030 — UC-035, UC-038 |
| 5 | [Обработать отказы и исчерпание попыток](#5-обработать-отказы-и-исчерпание-попыток) | UC-036 — UC-045 |
| 6 | [Уточнить результат после таймаута](#6-уточнить-результат-после-таймаута) | UC-047 — UC-051 |
| 7 | [Восстановить работу после перезапуска](#7-восстановить-работу-после-перезапуска) | UC-058 — UC-068 |
| 8 | [Восстановить доставку без повторного исполнения](#8-восстановить-доставку-без-повторного-исполнения) | UC-052 — UC-057 |
| 9 | [Исключить закрытую позицию из сопровождения](#9-исключить-закрытую-позицию-из-сопровождения) | UC-029, UC-037, UC-044 — UC-046 |
| 10 | [Остановить открытия или вмешаться вручную](#10-остановить-открытия-или-вмешаться-вручную) | UC-069 — UC-076 |

Общие условия: проверенный hedging-счёт, новый `magic`, совпадающие счёт и хранилище. Исключения показаны отдельными ветками. Одна попытка переноса — цикл с новыми `operation_id`, до трёх на сигнал; повторная доставка прежнего ID новую попытку не расходует.

## 1. Запустить сопровождение

Цель: начать опрос только при включённой функции и готовом адаптере. Успешный HTTP-статус сам по себе готовность не подтверждает.

```mermaid
sequenceDiagram
    autonumber
    participant Telegram as Telegram-бот
    participant Trader as trader
    participant TDB as SQLite trader
    participant Adapter as mt5_adapter
    participant ADB as SQLite адаптера
    participant Terminal as Терминал MT5
    participant Broker as Брокер

    Note over Trader: Запуск сервиса с настройкой безубытка
    alt Флаг выключен
        Note over Trader: Опрос и PATCH для безубытка не запускаются
    else Флаг включён
        Trader->>TDB: Открыть существующий журнал операций
        TDB-->>Trader: Журнал или ошибка открытия
        alt Журнал отсутствует или повреждён
            Note over Trader: Не создавать пустой журнал и не запускать перенос
        else Журнал доступен
            Trader->>Adapter: GET /health
            Adapter->>ADB: Прочитать storage_id
            ADB-->>Adapter: Идентификатор хранилища
            Adapter->>Terminal: account_info под блокировкой MT5
            Terminal-->>Adapter: Счёт, тип и margin_mode
            Adapter-->>Trader: live, account, allowed_account_mode, storage_id
            alt HTTP 200, status=ok, live=true, корректный storage_id и разрешённый hedging-счёт
                Trader->>Trader: Зафиксировать счёт и начать опрос
                Note over Trader: Сначала восстановить операции затронутых позиций
            else Подтверждён netting или exchange
                Note over Trader: Отключить безубыток до перезапуска и записать причину
            else Временная неготовность или неполный ответ
                Note over Trader: Не переносить SL, повторить health через 3 секунды
            end
        end
    end
```

После запуска обнаруженная смена `server/login` останавливает перенос до перезапуска, даже если исходный счёт вернули. Циклы выполняются последовательно с паузой 3 секунды после завершения предыдущего.

## 2. Открыть позиции по сигналу

Цель: связать цели сигнала через `magic` и правильно учесть результат открытия. SQLite-журналы PATCH не превращают открытие позиции в автоматически повторяемую операцию.

```mermaid
sequenceDiagram
    autonumber
    participant Telegram as Telegram-бот
    participant Trader as trader
    participant TDB as SQLite trader
    participant Adapter as mt5_adapter
    participant ADB as SQLite адаптера
    participant Terminal as Терминал MT5
    participant Broker as Брокер

    Note over Telegram: В рабочем чате появился торговый сигнал
    Trader->>Telegram: Получить обновления Bot API
    Telegram-->>Trader: Сообщение с message_id и текстом либо подписью
    Trader->>Trader: Построить цели и magic = message_id * 10 + номер цели
    loop Цели сигнала, пока открытия разрешены
        Trader->>Adapter: POST /v1/orders с magic и параметрами цели
        Adapter->>Terminal: Проверить счёт и символ, выбрать IOC либо FOK
        Terminal-->>Adapter: Данные проверки и режимы исполнения
        alt Локальная проверка не пройдена
            Adapter-->>Trader: 4xx или 5xx, rejected, ok=false
        else Открытие допустимо
            Adapter->>Terminal: order_send рыночного открытия
            Terminal->>Broker: Торговая заявка IOC либо FOK
            Broker-->>Terminal: Результат исполнения или отказ
            Terminal-->>Adapter: retcode и доступные данные исполнения
            Adapter-->>Trader: filled / partial / rejected / unknown
        end
        Trader->>Trader: Один раз обновить счётчик ошибок открытия
        opt Сработал автостоп
            Trader->>Telegram: Причина остановки. Новые открытия приостановлены, включённый перенос SL продолжается
            Telegram-->>Trader: Уведомление опубликовано в рабочем чате
        end
        opt Подтверждённый rejected у TP1 и функция включена
            Trader->>Telegram: Сообщить о невозможности безубытка по сигналу
            Telegram-->>Trader: Уведомление опубликовано в рабочем чате
        end
        Note over Trader: При unknown не повторять открытие и не объявлять отказ
    end
```

`filled`, `partial`, `dry_run` сбрасывают счётчик ошибок; `rejected` и `unknown` увеличивают его. При потере ответа клиент сам устанавливает `unknown`. Для такого исхода причина автостопа сообщает о неизвестном результате, не об отсутствии позиции. Автостоп не выключает безубыток. Корректный dry-run возвращает успех без вызова торгового сервера; позиции для переноса этим не создаются. При IOC неисполненный остаток отменяется, RETURN не используется.

## 3. Подтвердить закрытие TP1

Цель: разрешить перенос только после полного закрытия фактически открытого объёма TP1 по TP. Достижение цены или одна закрывающая запись этого не доказывают.

```mermaid
sequenceDiagram
    autonumber
    participant Telegram as Telegram-бот
    participant Trader as trader
    participant TDB as SQLite trader
    participant Adapter as mt5_adapter
    participant ADB as SQLite адаптера
    participant Terminal as Терминал MT5
    participant Broker as Брокер

    Broker-->>Terminal: Исполнения открытия и закрытия TP1
    Trader->>Adapter: GET /v1/positions
    Adapter->>Terminal: Прочитать счёт и открытые позиции под блокировкой
    Terminal-->>Adapter: Снимок счёта и позиций
    Adapter-->>Trader: account и positions
    alt Счёт изменился
        Note over Trader: Остановить перенос до перезапуска
    else Счёт совпадает
        opt TP1 отсутствует и остались открытые TP2 или TP3
            Trader->>Adapter: GET /v1/deals с from и to
            Adapter->>Terminal: history_deals_get за рассчитанный период
            Terminal-->>Adapter: Исполнения открытия
            Adapter-->>Trader: account и история с magic и position_id
            opt TP1 определена однозначно и счёт истории совпадает
                Trader->>Adapter: GET /v1/deals с position_id TP1
                Adapter->>Terminal: История позиции и открывающих ордеров
                Terminal-->>Adapter: deals, активные и исторические ордера
                Adapter-->>Trader: account, deals, opening_complete
            end
        end
        Trader->>Trader: Убрать дубликаты и рассчитать фактический остаток объёма
        alt В любом ответе истории обнаружен другой счёт
            Note over Trader: Остановить перенос до перезапуска, историю не использовать
        else Данные того же счёта, открытие завершено, TP1 полностью закрыта и последняя группа закрытий по TP
            Trader->>Trader: Выбрать открытые незащищённые TP2 и TP3
        else TP1 открыта, остаток есть, причина не TP или данные не подтверждены
            Note over Trader: Не отправлять PATCH и не расходовать попытку
        end
    end
```

Ранее закрытая вручную часть допускается, если остаток позже закрыт по TP. При разных причинах в одной последней миллисекунде переноса нет. Пустая, неполная или неоднозначная история перечитывается; номер сделки не используется для выдумывания порядка исполнений. Если открытых целей не осталось, PATCH и предупреждения об отсутствии целей не нужны.

## 4. Перенести SL оставшихся позиций

Цель: установить SL каждой нуждающейся позиции ровно в её собственный `price_open`. На схеме все проверки пройдены, результаты подтверждены.

```mermaid
sequenceDiagram
    autonumber
    participant Telegram as Telegram-бот
    participant Trader as trader
    participant TDB as SQLite trader
    participant Adapter as mt5_adapter
    participant ADB as SQLite адаптера
    participant Terminal as Терминал MT5
    participant Broker as Брокер

    Note over Trader: TP1 закрыта по TP, есть открытые незащищённые цели
    loop Каждая подходящая TP2 или TP3 в этом цикле
        Trader->>TDB: Сохранить новый operation_id и все параметры PATCH
        TDB-->>Trader: Транзакция зафиксирована
        Trader->>Adapter: PATCH /v1/positions/{ticket}/sl
        Adapter->>ADB: Проверить storage_id и ID, сохранить pending
        ADB-->>Adapter: Запись зафиксирована
        Note over Adapter: Получить общую блокировку MT5
        Adapter->>Terminal: Прочитать счёт и позицию
        Terminal-->>Adapter: position_id, SL и TP
        Adapter->>Adapter: Проверить счёт, идентификатор позиции и expected_sl
        Adapter->>ADB: Сохранить mt5_call_started=true
        ADB-->>Adapter: Транзакция зафиксирована
        Adapter->>Terminal: order_send SLTP со SL = price_open и прочитанным TP
        Terminal->>Broker: Изменить параметры позиции
        Broker-->>Terminal: Успех
        Terminal-->>Adapter: DONE, подтверждённый успех
        Note over Adapter: Освободить блокировку MT5
        Adapter->>ADB: Сохранить succeeded и результат 204
        ADB-->>Adapter: Транзакция зафиксирована
        Adapter-->>Trader: 204 No Content
        Trader->>TDB: Сохранить полученный результат
        Trader->>Trader: Записать успех в лог
    end
    Note over Trader: Один цикл с новыми ID расходует одну попытку сигнала
    Note over Trader,Telegram: Уведомления об успешном переносе нет
```

Для BUY пропускается ненулевой SL на цене входа или выше; для SELL — на цене входа или ниже. `SL=0` означает отсутствие стопа. Если нуждается только одна цель, обрабатывается только она. Цена сигнала `Entry` не заменяет `price_open` конкретной позиции.

## 5. Обработать отказы и исчерпание попыток

Цель: повторить только неудачные переносы в пределах лимита и сообщить об оставшихся проблемах. На схеме рассматриваются подтверждённые результаты; таймауты и неизвестность раскрыты в юзкейсе 6.

```mermaid
sequenceDiagram
    autonumber
    participant Telegram as Telegram-бот
    participant Trader as trader
    participant TDB as SQLite trader
    participant Adapter as mt5_adapter
    participant ADB as SQLite адаптера
    participant Terminal as Терминал MT5
    participant Broker as Брокер

    loop Следующий допустимый цикл, максимум три попытки на сигнал
        Trader->>Adapter: GET /v1/positions для актуального состояния
        Adapter->>Terminal: Прочитать счёт и позиции
        Terminal-->>Adapter: Актуальный снимок
        Adapter-->>Trader: Позиции для повторной оценки
        Trader->>Trader: Исключить подтверждённо закрытые и защищённые цели
        opt Осталась нуждающаяся позиция и новая попытка разрешена
            Trader->>TDB: Сохранить новую операцию со свежим expected_sl
            TDB-->>Trader: Запись зафиксирована
            Trader->>Adapter: PATCH с новым operation_id
            Adapter->>ADB: Проверить хранилище и зарегистрировать pending
            Adapter->>Terminal: Проверить счёт, тикет, position_id и SL
            Terminal-->>Adapter: Результат проверки
            alt Защитная проверка не пройдена
                Adapter->>ADB: Сохранить подтверждённый отказ до вызова MT5
                Adapter-->>Trader: Ошибка счёта, позиции или sl_changed
            else Проверки пройдены
                Adapter->>ADB: Зафиксировать mt5_call_started=true
                Adapter->>Terminal: order_send изменения SL
                Terminal->>Broker: Изменить SL позиции
                Broker-->>Terminal: Успех либо подтверждённый отказ
                Terminal-->>Adapter: Торговый результат
                Adapter->>ADB: Сохранить succeeded либо failed
                Adapter-->>Trader: 204 либо 502 mt5_rejected
            end
            Trader->>TDB: Сохранить результат операции
        end
        Note over Trader: Успешная TP2 не повторяется, отказ TP3 допускает следующий цикл
    end
    Trader->>Trader: Проверить актуальные цели и существенные результаты
    alt Три попытки исчерпаны и остались подтверждённые неудачи
        Trader->>Telegram: Одно уведомление с message_id и проблемными позициями
        Telegram-->>Trader: Уведомление опубликовано в рабочем чате
    else Целей для уведомления нет
        Note over Trader: Сообщение не отправлять
    end
```

`sl_changed` требует перечитывания; новый тикет ищется по прежнему `position_id`. Неизвестный существенный исход откладывает итоговое уведомление. Ошибки переноса не увеличивают счётчик ошибок открытия, позиция принудительно не закрывается. Новых попыток в этой сессии после лимита нет.

## 6. Уточнить результат после таймаута

Цель: отличить продолжающуюся операцию, успех, отказ и неизвестный исход. Прежний SL из нового чтения не доказывает, что старый PATCH завершился отказом.

```mermaid
sequenceDiagram
    autonumber
    participant Telegram as Telegram-бот
    participant Trader as trader
    participant TDB as SQLite trader
    participant Adapter as mt5_adapter
    participant ADB as SQLite адаптера
    participant Terminal as Терминал MT5
    participant Broker as Брокер

    Trader->>TDB: Зафиксировать ID и параметры операции
    Trader->>Adapter: PATCH изменения SL
    Adapter->>ADB: Зафиксировать pending
    par Выполнение в адаптере
        Adapter->>Terminal: Проверить позицию под блокировкой MT5
        Terminal-->>Adapter: Проверки пройдены
        Adapter->>ADB: Зафиксировать mt5_call_started=true
        Adapter->>Terminal: order_send
        Terminal->>Broker: Запрос изменения SL
        Note over Terminal,Broker: Исполнение ещё может продолжаться
    and Ожидание клиента
        Note over Trader: Истёк HTTP-таймаут
        Trader->>Adapter: GET /v1/operations/{id}
        Adapter->>ADB: Прочитать статус без вызова MT5
        ADB-->>Adapter: pending и storage_id
        Adapter-->>Trader: 200, status=pending
        Note over Trader: Не назначать новый ID и не объявлять отказ
    end
    alt Поздний результат DONE либо явный отказ
        Broker-->>Terminal: Результат исполнения
        Terminal-->>Adapter: Подтверждённый успех либо отказ
        Adapter->>ADB: Сохранить succeeded либо failed
    else Получен NO_CHANGES
        Broker-->>Terminal: Изменений нет
        Terminal-->>Adapter: retcode=10025
        Adapter->>Terminal: Повторно прочитать счёт, позицию, SL и TP под той же блокировкой
        Terminal-->>Adapter: Снимок либо неполные данные или ошибка
        Adapter->>ADB: Сохранить succeeded, failed либо unknown по правилу NO_CHANGES
    else Результат вызова не установлен
        Terminal-->>Adapter: Неоднозначный результат или ошибка API
        Adapter->>ADB: Сохранить unknown
    end
    Note over Trader,Adapter: Ответ исходного PATCH уже может быть недоставим
    Trader->>Adapter: GET /v1/operations/{id}
    Adapter->>ADB: Прочитать сохранённый результат
    ADB-->>Adapter: Статус и данные операции
    Adapter-->>Trader: Результат из того же storage_id
    Trader->>TDB: Сохранить полученный статус и доступный результат
    alt succeeded или failed
        Trader->>Adapter: GET /v1/positions
        Adapter->>Terminal: Прочитать фактическое состояние
        Terminal-->>Adapter: Позиции
        Adapter-->>Trader: Актуальный SL
        Trader->>Trader: Пропустить защищённую цель либо решить о допустимом повторе
    else pending
        Note over Trader: Ожидать результата, нового PATCH нет
    else unknown
        Note over Trader: Новые PATCH запрещены, ручной команды разблокировки нет
    end
```

Это правило действует и на третьей попытке. Пока существенный исход не разрешён, итог не отправляется только на основании старого SL. Сохранённый `unknown` блокирует новые PATCH и после перезапуска или повторного включения функции, без ручной разблокировки в первой версии. Подтверждённо закрытые и уже защищённые позиции исключаются из итогового уведомления независимо от статуса PATCH; неизвестный результат операции при этом не превращается в успех или отказ. Защищённый SL не снимает запрет на будущий PATCH, если позже защита исчезнет. Проверка закрытия показана в юзкейсе 9.

## 7. Восстановить работу после перезапуска

Цель: восстановить операции до новых переносов, сохранив различие между «MT5 точно не вызывался» и «вызов мог состояться». Готовность из юзкейса 1 должна быть проверена.

```mermaid
sequenceDiagram
    autonumber
    participant Telegram as Telegram-бот
    participant Trader as trader
    participant TDB as SQLite trader
    participant Adapter as mt5_adapter
    participant ADB as SQLite адаптера
    participant Terminal as Терминал MT5
    participant Broker as Брокер

    opt Адаптер также перезапускался
        Note over Adapter: Запуск с существующей SQLite
        Adapter->>ADB: Прочитать storage_id и операции
        ADB-->>Adapter: Сохранённые статусы и mt5_call_started
        alt pending и mt5_call_started=false
            Adapter->>ADB: Зафиксировать failed, 503 operation_interrupted
        else pending и mt5_call_started=true
            Adapter->>ADB: Зафиксировать unknown
        else Есть завершённый результат либо прежний unknown
            Note over Adapter,ADB: Сохранить фактически известный статус
        end
    end
    Note over Trader: Запуск после перезапуска с включённым безубытком
    Trader->>TDB: Прочитать незавершённые запросы и их storage_id
    TDB-->>Trader: Исходные ID, счёт, позиция и параметры
    Trader->>Adapter: GET /v1/operations/{id}
    Adapter->>ADB: Прочитать запись и текущий storage_id
    ADB-->>Adapter: Статус либо отсутствие записи
    Adapter-->>Trader: Результат проверки
    alt Хранилище совпадает и результат подтверждён
        Trader->>TDB: Сохранить подтверждённый результат операции
        Trader->>Adapter: GET /v1/positions
        Adapter->>Terminal: Прочитать счёт и позиции
        Terminal-->>Adapter: Актуальное состояние
        Adapter-->>Trader: Позиции
        Trader->>Trader: Продолжить по актуальным данным и лимиту попыток
    else operation_not_found и тот же storage_id
        Note over Trader,Adapter: Восстановить доставку прежнего ID по юзкейсу 8
    else Тот же storage_id и статус pending либо unknown
        Note over Trader: Не создавать новый PATCH для этой позиции
    else Другая или неподтверждённая БД
        Note over Trader: Заблокировать восстановление до ручной проверки
    end
    Note over Terminal,Broker: Неизвестная операция не отправляется брокеру повторно
```

После перезапуска trader доступны ещё три попытки только при соблюдении восстановления. Сохранённый `unknown` этот новый лимит использовать для затронутой позиции не разрешает; ручная разблокировка не добавляется. Обычный перезапуск не меняет `storage_id`; новая или восстановленная из копии БД получает новый ID. Отсутствующий журнал trader не заменяется пустым автоматически. Записи не удаляются по возрасту или закрытию позиции.

## 8. Восстановить доставку без повторного исполнения

Цель: доставить сохранённый запрос, который мог не дойти, и объединить запоздавшую первоначальную доставку с повторной. Нужен именно `operation_not_found` из того же хранилища, а позиция ещё должна требовать сопровождения.

```mermaid
sequenceDiagram
    autonumber
    participant Telegram as Telegram-бот
    participant Trader as trader
    participant TDB as SQLite trader
    participant Adapter as mt5_adapter
    participant ADB as SQLite адаптера
    participant Terminal as Терминал MT5
    participant Broker as Брокер

    Trader->>TDB: Прочитать исходный запрос и storage_id
    TDB-->>Trader: Неизменные ID и параметры
    Trader->>Adapter: GET /v1/operations/{id}
    Adapter->>ADB: Найти ID и прочитать storage_id
    ADB-->>Adapter: Записи нет, идентификатор E
    Adapter-->>Trader: 404 operation_not_found, storage_id=E
    Trader->>Adapter: Доставить тот же PATCH с прежним ID и storage_id=E
    Adapter->>ADB: Проверить идентичность хранилища
    alt БД уже сменилась
        Adapter-->>Trader: 409 storage_changed без регистрации и вызова MT5
        Note over Trader: Не перепривязывать запрос к новой БД
    else БД та же
        Adapter->>ADB: Атомарно зарегистрировать ID либо прочитать существующую запись
        ADB-->>Adapter: Новый ID либо прежняя операция
        alt Запрос получил право первого выполнения
            Adapter->>Terminal: Проверить счёт, позицию и expected_sl
            Terminal-->>Adapter: Проверки пройдены
            Adapter->>ADB: Зафиксировать mt5_call_started=true
            Adapter->>Terminal: order_send изменения SL
            Terminal->>Broker: Одна торговая операция
            Broker-->>Terminal: Результат
            Terminal-->>Adapter: Подтверждённый результат
            Adapter->>ADB: Сохранить результат до HTTP-ответа
            Adapter-->>Trader: Сохранённый результат выполнения
        else ID уже есть и параметры совпадают
            Adapter-->>Trader: Прежний результат либо 409 operation_pending / operation_unknown
        else ID есть с другими параметрами
            Adapter-->>Trader: 409 operation_conflict
        end
    end
    Note over Trader,Broker: Поздняя первая доставка обрабатывается по тому же ID, второго исполнения нет
```

Проверки перед `order_send` остаются обязательными и для восстановленной доставки. Доставка прежнего ID не расходует новую попытку. Результат из другой БД, неверный `storage_id`, ошибка чтения или обычный `404` другого маршрута этого пути не разрешают. Существующий `unknown` не исполняется заново.

## 9. Исключить закрытую позицию из сопровождения

Цель: не повторять перенос для закрытой позиции и не блокировать итог по оставшимся целям её неизвестной операцией. На схеме TP2 закрывается, TP3 уже исчерпала попытки с подтверждёнными отказами.

```mermaid
sequenceDiagram
    autonumber
    participant Telegram as Telegram-бот
    participant Trader as trader
    participant TDB as SQLite trader
    participant Adapter as mt5_adapter
    participant ADB as SQLite адаптера
    participant Terminal as Терминал MT5
    participant Broker as Брокер

    Broker-->>Terminal: Обновление TP2, закрытие либо смена тикета
    Trader->>Adapter: GET /v1/positions
    Adapter->>Terminal: Прочитать позиции и счёт
    Terminal-->>Adapter: Прежнего тикета TP2 нет
    Adapter-->>Trader: Текущий список позиций
    Trader->>Trader: Искать TP2 по position_id и счёту
    alt Та же позиция найдена с новым тикетом
        Note over Trader: Не считать закрытой, использовать свежий тикет и SL
    else Позиция не найдена
        Trader->>Adapter: GET /v1/deals с position_id TP2
        Adapter->>Terminal: Прочитать всю историю и завершение открытия
        Terminal-->>Adapter: Исполнения и сведения ордеров
        Adapter-->>Trader: deals и opening_complete
        alt Полное закрытие подтверждено
            Trader->>Trader: Исключить TP2 из сопровождения и уведомления
            Trader->>TDB: Сохранить запись с фактически известным статусом операции
            Note over Trader,ADB: pending или unknown не объявляются успехом либо отказом
            Trader->>Trader: Проверить оставшуюся TP3 и её подтверждённые результаты
            Trader->>Telegram: Одно итоговое уведомление только о TP3
            Telegram-->>Trader: Уведомление о TP3 опубликовано в рабочем чате
        else История неполна или противоречива
            Note over Trader: Продолжить проверку, не объявлять закрытие и итог преждевременно
        end
    end
```

Если все цели закрыты или уже защищены, итог не отправляется. Причина закрытия TP2/TP3 не обязана быть TP. Счётчик попыток при смене тикета не сбрасывается. Сохранённый статус закрытой позиции остаётся важен для контролируемого ручного вмешательства, даже если уведомление по другим целям уже разрешено.

## 10. Остановить открытия или вмешаться вручную

Цель: различать остановку новых сделок, отключение безубытка и безопасное ручное изменение SL/TP либо счёта. Команда `/stop` должна быть принята уполномоченным оператором; альтернативой для остановки открытий служит остановка процесса trader.

```mermaid
sequenceDiagram
    autonumber
    actor Operator as Оператор-человек
    participant Telegram as Telegram-бот
    participant Trader as trader
    participant TDB as SQLite trader
    participant Adapter as mt5_adapter
    participant ADB as SQLite адаптера
    participant Terminal as Терминал MT5
    participant Broker as Брокер

    Operator->>Telegram: /stop
    Trader->>Telegram: Получить команду Bot API
    Telegram-->>Trader: Команда остановки открытий
    Trader->>Trader: Приостановить новые открытия
    Trader->>Telegram: Подтвердить остановку открытий
    Telegram-->>Operator: Новые открытия приостановлены, включённый перенос SL продолжает работать
    Note over Trader,Broker: Уже открытые позиции могут продолжать получать перенос SL
    Operator->>Trader: Установить флаг безубытка false и перезапустить
    Note over Trader: Не создавать новые запросы автоматического сопровождения
    Operator->>TDB: Определить ранее отправленные operation_id и storage_id
    TDB-->>Operator: Журнал, включая операции закрытых позиций
    loop Проверить все ранее отправленные PATCH
        Operator->>Adapter: GET /v1/operations/{id}
        Adapter->>ADB: Прочитать запись и storage_id
        ADB-->>Adapter: Фактически известный статус
        Adapter-->>Operator: Статус и идентичность хранилища
    end
    opt Требуется переключить счёт
        Operator->>Terminal: Проверить завершение уже отправленных открытий
        Terminal-->>Operator: Исходы заявок открытия
    end
    alt Завершение всех PATCH не подтверждено либо не установлен исход открытия перед сменой счёта
        Note over Operator: pending, unknown, отсутствие записи, ошибка статуса или хранилища требуют ожидания либо разбора
    else Все необходимые операции подтверждённо завершены
        Operator->>Terminal: Вручную изменить SL/TP либо переключить счёт
        Terminal->>Broker: Действие оператора
        Broker-->>Terminal: Результат
        Operator->>Trader: При необходимости включить безубыток и перезапустить
        Note over Trader: Снова пройти готовность, восстановление и оценку актуальных SL
    end
```

При выключенном флаге статусы проверяет оператор, автоматический опрос для безубытка не возобновляется. Перезапуск не отменяет доставленные PATCH. Отсутствие записи операции не доказывает её завершение и не разрешает ручную правку без разбора. Если вмешаться между проверкой `expected_sl` и исполнением MT5, сохранность конкурентной ручной правки не гарантируется. Аналогичное ограничение относится к TP и переключению счёта.

## Как читать сочетания сценариев

| Подробный сценарий | Основные диаграммы |
|---|---|
| UC-077: частичный успех и таймаут третьей попытки | 4 → 5 → 6 |
| UC-078: частичная IOC у TP1 и защищённая SELL-цель | 2 → 3 → 4 |
| UC-079: перезапуск, повторная доставка и потеря ответа | 7 → 8 → 6 |
| UC-080: unknown открытия, автостоп и сопровождение старых позиций | 2 (автостоп), затем 3 → 4 для уже открытых позиций; выключение функции из 10 не применяется |
| UC-081: перезапуск с unknown закрытой цели | 7 → проверка закрытия из 9 → 5 для оставшейся цели с новым лимитом; уведомление только после его исчерпания |
| UC-082: исключение из уведомления не разрешает ручную правку | 9 → 10 |

Число допустимых попыток после перезапуска определяется ТЗ: ещё три после согласования сохранённых операций. Оно не даёт разрешения обойти `pending`, `unknown` или смену хранилища. Все диаграммы рассматриваются вместе с условиями [каталога сценариев](use-cases.md).
