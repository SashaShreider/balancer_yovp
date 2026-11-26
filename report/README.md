# Отчёт и материалы к нему

В этой папке собрано всё, что относится к отчёту: исходный текст, данные
опытов, генератор графиков и таблиц, проверки и готовая HTML-версия.

## Структура

```text
report/
  report.md          исходный текст отчёта
  template.html      оформление титульной страницы и HTML
  build.py           генерация figures/*.svg и dist/report.html
  collect.py         запуск стека и сбор report/data/*.json, *.jsonl
  checks.py          автоматические проверки формулы и выбора
  diagrams.py        SVG-схемы архитектуры и алгоритма
  data/              результаты сценариев и срезы logs/balancer.jsonl
  figures/           графики, схемы и скриншот интерфейса
  dist/report.html   готовый отчёт (открыть в браузере)
  dist/report.pdf    PDF-версия для сдачи
  dist/report.docx   Word-версия для сдачи
  dist/report_word.pdf PDF, собранный из Word
  dist/figures/      копии рисунков для готового HTML
  requirements.txt   зависимости только для сборки отчёта
```

## Сборка

Из корня репозитория:

```powershell
python report/checks.py       # проверки, таблица в консоли
python report/collect.py      # заново собрать данные (нужны свободные порты)
python report/build.py        # графики + dist/report.html
```

`collect.py` запускает три тестовых сервера и балансировщик, прогоняет
сценарии через `/ui/scenario/{id}`, сохраняет результаты и срезы журнала.
Порты `8080` и `9001–9003` должны быть свободны. Сценарии сами перезапускают
тестовые серверы, поэтому повторный запуск начинает с чистого состояния.

Если данные уже лежат в `data/`, для пересборки достаточно `build.py`.
Открыть отчёт: `report/dist/report.html`; готовая PDF-версия —
`report/dist/report.pdf`. Word-версия лежит в `report/dist/report.docx`,
PDF из неё — `report/dist/report_word.pdf`. Word собирался через MCP
`office-word`; вспомогательные скрипты — `word_plan.py` и
`postprocess_word.py`.

После изменения текста HTML-PDF можно пересобрать печатью браузера:
Ctrl+P → «Сохранить как PDF», либо headless-командой:

```powershell
& "C:\Program Files\Google\Chrome\Application\chrome.exe" `
  --headless=new --disable-gpu --no-pdf-header-footer `
  --print-to-pdf="report/dist/report.pdf" `
  "file:///D:/Users/sasha/Desktop/balancer_yovp/report/dist/report.html"
```

Путь к Chrome и файлу при необходимости замените.

## Зависимости

Для сборки отчёта нужны `matplotlib` и `markdown`. Они не входят в
`requirements.txt` самого балансировщика:

```powershell
python -m pip install -r report/requirements.txt
```

## Скриншоты интерфейса

Графики отчёта строятся из тех же JSONL-событий, что и график в UI. Если
нужен именно скриншот страницы, откройте `http://127.0.0.1:8080/`, запустите
нужный сценарий и вставьте снимок в раздел 3.5 или 7 отчёта. Сгенерированные
рисунки можно оставить как есть — они воспроизводятся из `data/`.
