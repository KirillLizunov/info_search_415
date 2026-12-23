# Информационный поиск по историческим статьям

Локальный поиск по 138 209 документам о военной истории из русской Википедии (42 419) и «Военного обозрения» (95 790). Источники робота, рабочая база PostgreSQL, запросы для замеров и поисковые индексы привязаны к этому корпусу.

Отчёт и готовый индекс основаны на [снимке корпуса от 15 декабря 2026 года](data/corpus/snapshot.json). После пополнения PostgreSQL новые статьи попадут в поиск при следующем экспорте и пересборке индексов.

## Запуск с готовым индексом на macOS

Из корня проекта:

```sh
./project.sh status
./project.sh search --ranked --limit 3 'Бородинское сражение'
./project.sh search --limit 3 '"Куликовская битва"'
./project.sh web
```

Веб-интерфейс слушает http://127.0.0.1:8080. Для булева поиска доступны AND, OR, NOT и скобки. Для точной фразы нужны двойные кавычки. Консоль также принимает по одному запросу на строку стандартного ввода и выводит JSON. Для локального поиска нужны собранный движок `build/ir_engine`, окружение `.venv` и готовые данные в `data/`. Сервер PostgreSQL нужен для сбора, статистики базы и экспорта.

## Структура проекта и лабораторные работы

| Работы | Реализация | Где проверить |
|---|---|---|
| 1–2 | Сохранение статей в PostgreSQL, разбор HTML, очередь и обновление страниц | `lab01/`, `lab02/`, `config.yaml`, [Состав снимка](data/corpus/snapshot.json) |
| 3–5 | Токенизация UTF-8, русский стеммер Snowball, лемматизация OpenCorpora, закон Ципфа | `results/preprocessing_counts.json`, `lab05/results/`, `results/advanced/` |
| 6 (частично) | Сравнение булевой выдачи и TF-IDF на размеченных документах | [Разметка](lab04/review_10000/review_10000.csv), [метрики](lab13/results/quality.csv) |
| 7–8 | Обратный индекс, булев поиск из терминала и браузера | `src/ir/`, `lab08/` |
| 10–12 | Точные цитаты, координаты, сжатие Variable Byte и прыжки по спискам документов | `lab11/results/`, `results/advanced/` |
| 13–14 | Ранжирование TF-IDF и сниппеты с подсветкой исходных слов | `lab13/results/`, `lab08/web.py` |
| 17–18 | Модульные тесты, проверки настоящего CLI и HTTP-сервера | `tests/results/summary.json` |

ЛР9, 15 и 16 в проекте отсутствуют. Для ЛР6 оценены 30 пар «запрос — статья» с ИИ-разметкой. В [эксперименте](lab13/evaluate.py) использован индекс основ слов. Веб-поиск использует индекс лемм.

## Проверки

```sh
./project.sh tests
.venv/bin/python tools/check_advanced.py
```

Первая команда собирает бинарники C++17 и запускает группы тестов на изолированных примерах. Вторая проверяет выдачу и HTTP-интерфейс на полном историческом индексе.

## Воспроизведение на другой машине

Потребуются Python 3.10+, компилятор C++17 и для операций с рабочей БД — сервер PostgreSQL. Установка в отдельное окружение:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./project.sh build
```

## PostgreSQL и пересборка индексов

Для переноса базы PostgreSQL на другую машину можно использовать `pg_dump` и `pg_restore`. Локальное соединение использует Unix-сокет и текущего пользователя. Параметры подключения переопределяются через `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`.

Пересчёт по рабочей PostgreSQL:

```sh
./project.sh export
./project.sh rebuild
# Следующие две команды нужны при отсутствии data/morphology/lemmas.tsv
.venv/bin/python -m pip install -r tools/requirements-morphology.txt
.venv/bin/python tools/prepare_lemmas.py --packaged
./project.sh upgrade --no-build
```

Экспорт из PostgreSQL выгружает четырёхколоночный UTF-8 TSV в порядке исходных ID. При построении индекса сохраняются заголовок и ссылка на публикацию. Статистика базы выводится командой `./project.sh stats`. Команда `./project.sh collect` продолжает обход по очереди `public.frontier`. Статьи хранятся в `public.documents`. Если таблица очереди пуста, при первом запуске робот переносит адреса из `crawler_state.pkl`, когда этот файл доступен. Для переноса без сетевого обхода выполни `./project.sh collect --init-queue`.

## Задержки краулера

Команда `./project.sh collect` запускает [краулер ЛР2](lab02/crawler.py). В [config.yaml](config.yaml) параметр `logic.domain_delays` задаёт интервал для каждого домена в секундах. Для сайтов без отдельной настройки действует `logic.delay_seconds`. При включённом `respect_robots_txt` робот проверяет доступ к URL и выбирает наибольший интервал из локальной настройки, `Crawl-delay` и интервала по `Request-rate`. Дробный `Crawl-delay` округляется вверх до целой секунды. При первом обращении к сайту робот выводит выбранную задержку в терминал.

## Просмотр таблиц в терминале macOS

```sh
psql -d mai_ir_history -c '\dt public.*'
psql -d mai_ir_history -c '\d public.documents'
psql -d mai_ir_history -c '\d public.frontier'
psql -d mai_ir_history -c "SELECT status, count(*) FROM public.frontier GROUP BY status;"
```
