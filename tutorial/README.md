# Tutorial: собираем балансировщик с нуля

Это учебная директория. Полная минимальная реализация — пакет `balancer/`
в корне проекта. Старая большая реализация осталась в истории веток
`tutorial`/`main`. Здесь — шаги, по которым новый балансировщик собирался.

## Как заниматься

1. Читаем теорию шага.
2. Пишем свою версию кода в своей копии директории.
3. Запускаем и сравниваем результат с эталоном в `tutorial/`.
4. Отвечаем на 1–2 вопроса своими словами.
5. Только после этого переходим к следующему шагу.

Не копируйте эталон целиком — набирайте код руками и старайтесь предсказать,
что произойдёт до запуска.

## Запуск

Из корня проекта:

```powershell
.\.venv\Scripts\python.exe tutorial\steps\step01_async.py
```

Если venv активирован, достаточно:

```powershell
python tutorial\steps\step01_async.py
```

## План

| Шаг | Тема | Что получаем |
|---|---|---|
| 1 | `async`/`await`, `asyncio.gather` | три «сервера» работают параллельно |
| 2 | HTTP-сервер на `aiohttp` | `/work` и `/health`, задержка ответа |
| 3 | HTTP-клиент | замер времени, последовательно vs параллельно |
| 4 | Три сервера | A/B/C на разных портах |
| 5 | Минимальный proxy | балансировщик передаёт запрос одному серверу |
| 6 | Round Robin | выбор A → B → C, `seq`, интерфейс стратегии |
| 7 | Least Time без сети | оценка, α, минимальная оценка, каждое 10-е |
| 8 | Проба `/work` | начальная оценка и допуск сервера |
| 9 | Health и восстановление | fall/rise, ожидание active=0, новая проба |
| 10 | Ошибки и тайм-ауты | 502/503/504/500/499, закрытие соединений |
| 11 | Конфиг, журнал, остановка | YAML, JSONL, graceful stop |
| 12 | Нагрузка и α | 600 запросов, α=0,2/0,8, мини-отчёт |

## Шаг 1. Async-основы

Смотрите `steps/step01_async.py`.

Ожидаемый результат:

- последовательный запуск — около `1.8 с` (0,3 + 0,6 + 0,9);
- параллельный — около `0.9 с` (максимальная задержка).

Упражнение: замените `fake_server` на `blocking_server` в `run_concurrent` и
посмотрите, что станет с общим временем. `time.sleep` блокирует весь event loop,
поэтому параллельность исчезнет.

## Шаг 2. HTTP-сервер

Смотрите `steps/step02_server.py`.

Запуск в первом терминале:

```powershell
.\.venv\Scripts\python.exe tutorial\steps\step02_server.py
```

Проверка во втором терминале:

```powershell
curl.exe -i "http://127.0.0.1:9101/health"
curl.exe -i "http://127.0.0.1:9101/work?request_id=1"
curl.exe -i "http://127.0.0.1:9101/work?request_id=2&delay=500ms"
curl.exe -i "http://127.0.0.1:9101/work?request_id=3&status=500"
```

Ожидаемо: `/health` отвечает сразу, `/work` ждёт задержку, `status=500`
возвращает код 500 с JSON. Два одновременных `delay=1000ms` должны выполниться
примерно за 1 секунду, а не за 2.

## Шаг 3. HTTP-клиент

Сервер шага 2 оставьте запущенным. Во втором терминале:

```powershell
.\.venv\Scripts\python.exe tutorial\steps\step03_client.py
```

Клиент делает три запроса по `300ms`:

- последовательно — около `0.9 с`;
- параллельно через `asyncio.gather` — около `0.3 с`.

В логе сервера видно, что в последовательном режиме запросы стартуют по одному,
а в параллельном — все три `start` идут до первых `done`.

## Шаг 4. Три сервера

Терминал 1:

```powershell
.\.venv\Scripts\python.exe tutorial\steps\step04_servers.py
```

Терминал 2:

```powershell
.\.venv\Scripts\python.exe tutorial\steps\step04_client.py
```

Серверы: A=50 мс, B=100 мс, C=150 мс. Клиент измеряет все три одновременно и
выбирает минимальное время. Ожидаемо `fastest: A`, потому что у A наименьшая
базовая задержка. Числа будут немного больше 50/100/150 из-за накладных
расходов HTTP.

## Шаг 5. Минимальный proxy

Терминал 1 — серверы шага 4:

```powershell
.\.venv\Scripts\python.exe tutorial\steps\step04_servers.py
```

Терминал 2 — proxy:

```powershell
.\.venv\Scripts\python.exe tutorial\steps\step05_proxy.py
```

Терминал 3 — проверка:

```powershell
curl.exe -i "http://127.0.0.1:8080/work?request_id=1"
curl.exe -i "http://127.0.0.1:8080/work?request_id=2&delay=500ms"
curl.exe -i "http://127.0.0.1:8080/work?request_id=3&status=500"
curl.exe -i "http://127.0.0.1:8080/work?request_id=4&delay=3s"
```

Ожидаемо: proxy всегда идёт на A, передаёт `status` и `delay`, ответ 500
проходит клиенту, `delay=3s` даёт 504 через 2 секунды. Пока это не
балансировщик, а только передатчик на один сервер.

## Шаг 6. Round Robin

Терминал 1 — серверы шага 4, терминал 2 — балансировщик:

```powershell
.\.venv\Scripts\python.exe tutorial\steps\step04_servers.py
.\.venv\Scripts\python.exe tutorial\steps\step06_rr.py
```

Терминал 3 — шесть запросов:

```powershell
1..6 | ForEach-Object { curl.exe -s "http://127.0.0.1:8080/work?request_id=$_" }
```

Ожидаемо: `backend_id` идут в порядке A, B, C, A, B, C. В логе
балансировщика видно `seq=1 -> A`, `seq=2 -> B` и так далее. Round Robin
не учитывает скорость серверов: если A медленный, каждый третий запрос всё
равно уйдёт на A. Поэтому дальше — Least Time.

## Шаг 7. Least Time без сети

Демонстрация:

```powershell
.\.venv\Scripts\python.exe tutorial\steps\step07_least_time.py
```

Ожидаемо:

```text
seq 1  -> A
seq 10 -> A
seq 20 -> B
100 + 300, alpha=0.2 -> 140.0
```

Тесты:

```powershell
.\.venv\Scripts\python.exe -m pytest tutorial\tests -q
```

Ожидаемо: `6 passed`. Проверяются минимальная оценка, равенство оценок,
формула α=0,2 и α=0,8, каждое 10-е назначение и пропуск недоступного сервера.

## Шаг 8. Проба `/work`

Терминал 1 — серверы шага 4, терминал 2 — балансировщик:

```powershell
.\.venv\Scripts\python.exe tutorial\steps\step04_servers.py
.\.venv\Scripts\python.exe tutorial\steps\step08_probe.py
```

Терминал 3 — 30 запросов:

```powershell
.\.venv\Scripts\python.exe tutorial\steps\step08_client.py
```

При старте балансировщик делает пробы:

```text
probe A: OK, 66 ms
probe B: OK, 112 ms
probe C: OK, 158 ms
```

Затем 30 клиентских запросов дают примерно:

```text
counts: {'A': 28, 'B': 1, 'C': 1}
seq 20: B
seq 30: C
```

A получает почти всё, потому что его оценка минимальна. На 10-м назначении
циклический обход снова выбирает A, на 20-м — B, на 30-м — C.

## Шаг 9. Health-check и восстановление

Терминал 1 — серверы шага 4, терминал 2 — балансировщик:

```powershell
.\.venv\Scripts\python.exe tutorial\steps\step04_servers.py
.\.venv\Scripts\python.exe tutorial\steps\step09_health.py
```

Смотрим состояние:

```powershell
curl.exe -s http://127.0.0.1:8080/_stats
curl.exe -s "http://127.0.0.1:8080/work?request_id=1"
```

Ломаем A:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:9101/_control `
  -ContentType application/json -Body '{"healthy":false}'
Start-Sleep -Seconds 2.5
curl.exe -s http://127.0.0.1:8080/_stats
```

Через две неудачные проверки A станет `available: false`, и запросы пойдут на B.
Возвращаем A:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:9101/_control `
  -ContentType application/json -Body '{"healthy":true}'
Start-Sleep -Seconds 3
curl.exe -s http://127.0.0.1:8080/_stats
```

После двух успешных `/health` и успешной пробы A снова станет `available: true`.
Если у A были активные запросы, проба ждёт, пока `active` станет 0. Оценка после
пробы сбрасывается на новое измерение.

## Шаг 10. Ошибки и тайм-ауты

Самопроверка (запускает свои серверы и балансировщик):

```powershell
.\.venv\Scripts\python.exe tutorial\steps\step10_check.py
```

Ожидаемо:

```text
500: (500, '{"request_id": "1", "backend_id": "A", ...}')
504: (504, 'timeout')
503: (503, 'no backends')
502: (502, 'bad gateway')
client closed, active: [0, 0, 0]
```

Ручной запуск: `step04_servers.py` + `step10_errors.py`, затем:

```powershell
curl.exe -i "http://127.0.0.1:8080/work?request_id=1&status=500"
curl.exe -i "http://127.0.0.1:8080/work?request_id=2&delay=3s"
curl.exe -s http://127.0.0.1:8080/_stats
```

`500` от сервера передаётся клиенту. `504` — тайм-аут 2 с. `503` — все серверы
исключены. `502` — ошибка соединения. При отключении клиента слот освобождается;
в зависимости от момента aiohttp либо отменяет обработчик (лог `499`), либо
успевает завершить запрос (лог `200`), но `active` в обоих случаях возвращается
к 0.

## Шаг 11. Конфиг, журнал и остановка

Самопроверка (сама поднимает серверы и балансировщик):

```powershell
.\.venv\Scripts\python.exe tutorial\steps\step11_check.py
```

Ручной запуск:

```powershell
.\.venv\Scripts\python.exe tutorial\steps\step04_servers.py
.\.venv\Scripts\python.exe tutorial\steps\step11_balancer.py --config configs\step11.yaml
curl.exe -s "http://127.0.0.1:8080/work?request_id=1"
Get-Content logs\step11.jsonl -Tail 5
```

Остановка: `Ctrl+C` или

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8080/_control/shutdown
```

В журнале будут `balancer_started`, `request`, `shutting_down`,
`balancer_stopped`. При остановке балансировщик перестаёт принимать новое,
ждёт активные запросы до `shutdown_timeout` (5 с), затем закрывает соединения.

## Тесты туториала

Тесты шага 7 — часть обучения, не нового балансировщика. Для них нужны
`pytest` и `pytest-asyncio`:

```powershell
python -m pip install pytest pytest-asyncio
python -m pytest tutorial\tests -q
```

## Git

Учебные шаги коммитятся в ветку `tutorial`:

```text
tutorial: step 01 async basics
tutorial: step 02 http server
...
```
