# Least Time Balancer

HTTP-балансировщик Least Time для трёх локальных серверов.

## Запуск

Из корня проекта. Если `.venv` ещё нет (например, после `git clone`):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

В дальнейшем достаточно активировать окружение:

```powershell
.\.venv\Scripts\Activate.ps1
```

Если команды Python не запускаются, сначала выполните эту команду — она активирует `.venv`.

В отдельных терминалах:

```powershell
python -m testbackend --id A --port 9001 --delay 50ms
python -m testbackend --id B --port 9002 --delay 100ms
python -m testbackend --id C --port 9003 --delay 150ms
python -m balancer --config configs/balancer.yaml
```

Веб-панель: <http://127.0.0.1:8080/> — таблица серверов, графики оценок задержек и активных соединений, сценарии и журнал.

## Генератор запросов

```powershell
python -m loadgen --requests 30 --concurrency 1 --slow-every 0
python -m loadgen --requests 800 --concurrency 20 --slow-every 5 --slow-delay 600ms
```

## Тесты

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest tests -q
```
