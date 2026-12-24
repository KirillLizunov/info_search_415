# Измерения для отчёта К. Р. Лизунова

## Сборка отчёта

Из корня распакованного архива выполните `tectonic report_infosearch_Lizunov_415.tex`. Также можно запустить XeLaTeX дважды. При первом запуске Tectonic может загрузить пакеты и шрифты. Исходники разделов лежат в `report_assets/src`, оформление задано в `report_assets/style.tex`. В сборку входят восемь графиков PDF. Копия графика Ципфа в PNG предназначена для просмотра.

Команда `python3 -m tools.project.report` проверяет приложенные протоколы и собирает дополнительные файлы `report.tex` и `report.pdf`. В дополнительном TeX все разделы объединены. Для него также нужен каталог рисунков. Опция `--skip-pdf` пропускает компиляцию. Для сборки отчёта корпус и сервер БД не требуются.

## Проверка результатов без корпуса

Каталог `report_assets/evidence` содержит данные за 24 декабря 2026 года. Метаданные экспорта приведены в `snapshot.json`. В `project_stats.json` поле date относится ко дню запуска. В отдельной папке tests находятся журналы запуска и сводка времени по группам. Журнал collection.txt получен повторным запуском группы с параметром -v для вывода имён всех тестов.

Графики можно получить из готовых замеров, установив numpy и matplotlib и запустив `python3 report_assets/measure/figures.py`. В `zipf.json` приведены константы, коэффициенты и значения на отдельных рангах. В `curve_*.csv` сохранены точки для отрисовки. Расчёт коэффициентов использует полные частотные списки.

## Повторение на исходном корпусе

Команды выполняются из корня проекта в отдельной рабочей копии. Нужны компилятор C++17, Python 3.10+ и Bash. Использованы macOS arm64, Python 3.13 и Apple Clang. Снимок передаётся отдельно. Поместите `texts.tsv` и его `snapshot.json` в `data/corpus`. Сверьте SHA-256 с `report_assets/evidence/snapshot.json`. Файл содержит четыре колонки UTF-8, разделённые табуляцией, в порядке id, текст, заголовок, URL. Для тестов на малых корпусах этот файл не нужен.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./project.sh tests
.venv/bin/python -m pip install -r tools/requirements-morphology.txt
.venv/bin/python tools/prepare_lemmas.py --packaged
./project.sh rebuild
./project.sh upgrade --no-build
.venv/bin/python tools/check_advanced.py
```

Команда rebuild повторяет сборку кода и тесты. Тесты веб-сервера используют localhost. Чтобы сделать повторный замер всех стадий upgrade при наличии созданных файлов, в рабочей копии используйте `./project.sh upgrade --no-build --force`. Расчёт полных индексов требует свободного места для временных серий и результатов. Рабочие индексы и исходный корпус в архив отчёта не включены.

В ходе подготовки отчёта файлы индексации создавались в отдельной копии. После построения расширенного индекса словарь на диске перестал читаться. Он восстановлен из пакета той же версии. SHA-256 совпала с исходной. Этапы benchmark_advanced.py и evaluate_lemmas.py завершены отдельными вызовами. Поэтому последнее состояние в `advanced/pipeline.json` относится к началу измерения прыжков. Итоги находятся в `skip_benchmark.json`, `advanced/lemma_quality.json` и `advanced/acceptance.json`. Профилирование запросов и отдельный опыт с координатами выполнялись на ранее построенных индексах того же снимка. Повторный подсчёт по файлу лемм использует заново построенный индекс.

## Дополнительные измерения

```sh
mkdir -p measure
.venv/bin/python report_assets/measure/corpus.py
bash report_assets/measure/token_time.sh
.venv/bin/python report_assets/measure/zipf.py
build/ir_engine build --inline --manifest data/corpus/tokens.tsv --index build/surface.ir > measure/surface.json
build/ir_engine stats --index build/surface.ir > measure/surface_stats.json
.venv/bin/python report_assets/measure/queries.py
.venv/bin/python report_assets/measure/check_boolean.py
.venv/bin/python report_assets/measure/phrase_check.py
bash report_assets/measure/positions.sh
bash report_assets/measure/coverage.sh
cp lab03/results/benchmark_summary.csv lab11/results/benchmark.json results/advanced/skip_benchmark.json measure/
.venv/bin/python report_assets/measure/figures.py measure
```

Последняя команда перезаписывает рисунки по новым данным. Замеры времени зависят от загрузки машины и состояния файлового кэша. При новых измерениях числовые таблицы в TeX нужно обновить вместе с графиками. Для измерения покрытия на macOS необходимы llvm-cov и llvm-profdata из комплекта Xcode.

В `queries.py` режим --limit 0 исключает вывод карточек в замерах времени поиска. Для проверки заголовков, ранжирования и сниппетов выполняются отдельные запросы. Проход по файлу позиций проверяет каждое декодированное значение без изменения рабочего индекса. В `position_bench.json` группа 0 охватывает все термы, группы 1, 2 и 3 соответствуют частотам до 5, от 6 до 100 и свыше 100. В каждой паре времён первым стоит исходный блок, вторым сжатый.

Для проверки текущего состояния PostgreSQL используется команда `psql -X --csv -d mai_ir_history -f report_assets/measure/postgres.sql`. Она только читает данные. Состояние очереди и объёмы после продолжения обхода могут измениться. В таблицах ЛР1 и ЛР2 примеры Яндекса, прерывания обхода и повторной загрузки трёх статей взяты из исходного отчёта студента.
