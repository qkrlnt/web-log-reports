# Web Log Reports

Учебный web-сервис генерации отчетов на основе журналов web-сервера.
Курсовой проект по дисциплине «Конструирование программного обеспечения».

## Что есть сейчас

Прототип собирает журнал доступа Nginx через Fluent Bit. FastAPI разбирает записи
CLF/Combined и сохраняет их в SQLite. Веб-страница показывает сводку и выгружает PDF
за выбранный период через Jinja2 и WeasyPrint.

Планируются аналитика pandas и разные виды отчётов.
Связи компонентов описаны в [архитектуре](docs/architecture.md).

## Структура

```text
web-log-project/
  compose.yaml                   # web, back, fluent-bit и тома
  docker/                        # Dockerfile и конфигурация Nginx и Fluent Bit
  web/                           # страница демонстрации
  .github/workflows/ci.yml       # проверка, тесты, метрики, сборка
  .githooks/commit-msg           # локальная проверка сообщения
  .github/pull_request_template.md
  src/web_log_reports/
    main.py                     # HTTP API
    parser.py                   # разбор и валидация
    storage.py                  # SQLite и отбор по времени
    analytics.py                # базовые показатели
    reports.py                  # формирование PDF
    templates/report.html       # шаблон сводки
  tests/unit/                   # модульные тесты
  tests/integration/            # API + парсер + аналитика
  tests/fixtures/               # тестовый журнал для проверки API
  e2e/                          # Docker Compose и браузерные сценарии
  scripts/check_commits.py
  scripts/collect_metrics.py
  docs/architecture.md
  docs/metrics/README.md         # контрольные точки
  pyproject.toml
  CHANGELOG.md
```

## Демонстрация через Docker Compose

Запусти Docker Desktop. Из корня проекта собери и запусти контейнеры.

```powershell
docker compose up -d --build --wait
docker compose ps
```

Чтобы сделать по одному запросу с кодом `200` и `404`, выполни в PowerShell:

```powershell
curl.exe -sS -o NUL -w "%{http_code}\n" http://127.0.0.1:8080/
curl.exe -sS -o NUL -w "%{http_code}\n" http://127.0.0.1:8080/demo-missing
```

Открой <http://127.0.0.1:8080/>. Страница подставит первый и последний моменты
из базы в UTC+04:00. Если записи ещё не поступили, сводка появится после доставки.
Чтобы включить более поздние запросы, обнови страницу или измени конец периода.

- `web` отдаёт страницу, пишет access.log и передаёт `/api/` в `back`.
- `fluent-bit` читает access.log из тома `nginx_logs`, отправляет пачки по HTTP и
  хранит позицию чтения в `fluent_state`.
- `back` валидирует записи, сохраняет их в `/data/logs.sqlite3` и выдаёт статистику
  и PDF. Swagger UI доступен по адресу <http://127.0.0.1:8080/api/docs>.

`docker compose restart back` перезапускает сервис. Записи в томе `app_data`
сохраняются. `docker compose down` останавливает контейнеры и сохраняет тома.

## Локальный запуск API в PowerShell

Для вывода PDF нужны Python 3.12 и библиотеки Pango. На Windows установи
[MSYS2](https://www.msys2.org/) и выполни `pacman -S mingw-w64-ucrt-x86_64-pango`
в консоли **MSYS2 UCRT64**. Если MSYS2 установлен в `C:\msys64`, из корня проекта выполни:

```powershell
$env:WEASYPRINT_DLL_DIRECTORIES = 'C:\msys64\ucrt64\bin'
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e '.[dev]'
python -m uvicorn web_log_reports.main:app
```

Если `.venv` уже создана на Python 3.12, пропусти её создание.
Swagger UI доступен по адресу http://127.0.0.1:8000/docs.

Для Ubuntu или WSL библиотеки и приложение можно установить так:

```bash
sudo apt-get update
sudo apt-get install -y python3-venv libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core
python3 -m venv ~/.venvs/web-log-lab6
source ~/.venvs/web-log-lab6/bin/activate
python -m pip install -e '.[dev]'
python -m uvicorn web_log_reports.main:app
```

В обоих случаях команда `python -m weasyprint --info` проверяет доступность
PDF-библиотек.

В другом окне PowerShell:

```powershell
$logPath = (Resolve-Path -LiteralPath 'tests/fixtures/lab6_access.log').Path
$body = @{ lines = [System.IO.File]::ReadAllLines($logPath) } | ConvertTo-Json
Invoke-RestMethod -Uri http://127.0.0.1:8000/logs -Method Post -ContentType 'application/json' -Body $body
Invoke-RestMethod -Uri http://127.0.0.1:8000/stats
Invoke-WebRequest -Uri http://127.0.0.1:8000/report.pdf -UseBasicParsing -OutFile 'access-report.pdf'
```

На свежем запуске приложения этот журнал даёт 5 запросов, 2 ошибки,
40 % запросов с ошибками и 2600 байт ответов. В PDF выводится та же сводка.
`GET /health` возвращает состояние сервиса. Ошибочная строка отклоняет весь
пакет с кодом 400; ошибка структуры запроса возвращает 422.
При запуске Uvicorn напрямую SQLite работает в памяти. Чтобы сохранять записи
между запусками, задай `WEB_LOG_DB_PATH` с путём к файлу базы в существующем каталоге.
Тестовый журнал можно загрузить при старте через `WEB_LOG_SOURCE_FILE`.

## Проверки и метрики

```powershell
python -m ruff check src tests scripts e2e
python -m ruff format --check src tests scripts e2e
New-Item -ItemType Directory -Force reports
python -m pytest --cov=web_log_reports --cov-branch --cov-report=term-missing --cov-report=xml:reports/coverage.xml --cov-report=html:reports/htmlcov --cov-fail-under=80 --junitxml=reports/junit.xml --html=reports/tests.html --self-contained-html
python scripts/collect_metrics.py
python -m build --no-isolation
```

Исправление форматирования: `python -m ruff format src tests scripts`.
Проверка импорта/стиля: `python -m ruff check --fix src tests scripts`, затем
просмотреть diff. Не применять исправления без проверки изменений.

В `reports/metrics.json` собираются: число замечаний линтера, средняя и
максимальная цикломатическая сложность, покрытие строк и ветвей, число
успешных и неуспешных тестов, ошибки и пропуски тестов, время их выполнения.
Здесь «замечание линтера» не означает подтвержденный дефект программы.
Порог pytest-cov 80% относится к совокупному покрытию строк и ветвей.
Отдельные проценты строк и ветвей берутся из Coverage XML.

`reports/tests.html` содержит список тестов, статусы, время и подробности ошибок.
Его можно открыть в браузере локально или скачать из артефакта `quality-reports-…`.
Отдельный отчёт `reports/htmlcov/index.html` показывает покрытие кода.
В изолированных тестах HTTP-обработчиков моки заменяют хранилище, расчёт
статистики и генератор PDF там, где проверяется вызов этих компонентов.

### Сквозные проверки

Запусти Docker Desktop и выполни команды из корня проекта в активном окружении Python.

```powershell
python -m pip install -e '.[dev,e2e]'
python -m playwright install chromium
python -m pytest e2e --junitxml=reports/e2e/junit.xml --html=reports/e2e/tests.html --self-contained-html --tracing=retain-on-failure --screenshot=only-on-failure --output=reports/e2e/browser
```

Установленный Chrome можно выбрать через `--browser-channel chrome` вместо скачивания Chromium.
Сквозные тесты запускают свой Compose-проект со свободным портом и отдельными томами.
Тестовые контейнеры, тома и образы удаляются при завершении прогона.

Один тест отправляет запросы с кодами 200 и 404 в Nginx и проверяет доставку
в SQLite через Fluent Bit, сохранение записей после перезапуска и приём новой записи.
Два браузерных теста проверяют выбранный диапазон, содержимое PDF, неверный период
и пустую выборку. Для браузера используется датированный тестовый журнал,
чтобы итоговые цифры можно было сверить с ожидаемыми значениями.

Результаты сохраняются в `reports/e2e/tests.html` и `reports/e2e/junit.xml`,
журналы Compose — в `reports/e2e/`.
При сбое браузера там же сохраняются снимок и трасса Playwright. В GitHub Actions
эти файлы публикует задача `end-to-end` в артефакте `e2e-reports-…`.

## Управление кодом

- `main` — проверенное состояние проекта; изменения через Pull Request.
- `feature/<задача>`, `fix/<ошибка>`, `docs/<документация>` — короткие ветки.
- Сообщение: `тип(область): описание`, например `feat(parser): parse access logs`.
- Допустимые типы: feat, fix, docs, style, refactor, perf, test, build, ci,
  chore, revert. Область необязательна. Заголовок — до 100 символов.
- Локальный hook: `git config core.hooksPath .githooks` после `git init`.
  В Linux/macOS дополнительно `chmod +x .githooks/commit-msg`.
- Merge-коммиты GitHub исключены из проверки. Squash для учебного процесса
  отключен, чтобы сохранить проверенные сообщения отдельных коммитов.
- CI повторяет проверку коммитов независимо от наличия hook у разработчика.
- Релиз — аннотированный тег `v0.1.0` и запись GitHub Release после зеленого CI.
