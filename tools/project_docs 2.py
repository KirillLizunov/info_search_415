# Моя задача в этом файле — сформировать README с инструкциями и текущими числами.
# Я читаю части файла так: write_readme получает статистику и записывает главную инструкцию; постоянные правки вношу сюда.
# Связанные команды и структура проекта: README.md.

"""Главная инструкция проекта; числа подставляются из выполненного прогона.

write_readme вызывается генератором отчёта. Постоянные правки README вносить сюда.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def write_readme(stats, counts):
    """Собрать краткое описание, команды запуска и карту лабораторных работ."""
    def n(value):
        return f"{value:,}".replace(",", " ")

    text = f'''# MAI-IR — информационный поиск

Учебный поисковик по русскоязычным статьям о науке и технологиях.
Поисковое ядро написано на **C++17**, сбор корпуса и веб-интерфейс — на **Python**.
Индекс, структуры данных, булев поиск, ранжирование и кодек реализованы в проекте.

**Документов: {n(stats['documents'])} · источников: {len(stats['sources'])} · {stats['text_bytes']/1e9:.2f} ГБ чистого текста.**

[Отчёт PDF](report.pdf) · [Исходник отчёта](report.tex) · [Формат индекса](src/ir/FORMAT.md)

Репозиторий: [Fasko1/MAI-IR](https://github.com/Fasko1/MAI-IR). Ссылка и QR-код также находятся в конце отчёта.

## Что реализовано

| ЛР | Возможность | Основной код |
|---|---|---|
| 1–2 | Корпус, поисковый робот, PostgreSQL | [lab02/crawler.py](lab02/crawler.py), [tools/collect_parallel.py](tools/collect_parallel.py) |
| 3 | Токенизация русского и латинского текста | [lab03/funcs/tokenizer.cpp](lab03/funcs/tokenizer.cpp) |
| 4 | Стемминг Snowball и словарная лемматизация OpenCorpora | [lab04/funcs/stemmer.cpp](lab04/funcs/stemmer.cpp), [src/ir/extensions.cpp](src/ir/extensions.cpp) |
| 5 | Закон Ципфа: частоты и графики | [lab05/zipf_count.cpp](lab05/zipf_count.cpp) |
| 7–8 | Бинарный индекс и булев поиск | [src/ir/engine.cpp](src/ir/engine.cpp), [lab08/web.py](lab08/web.py) |
| 10 | Строгий цитатный поиск по координатам слов | [src/ir/extensions.cpp](src/ir/extensions.cpp) |
| 11 | Сжатие разностей docID кодом Variable Byte | [src/ir/engine.cpp](src/ir/engine.cpp) |
| 12 | Прыжки по сжатым спискам документов | [src/ir/skips.cpp](src/ir/skips.cpp) |
| 13 | Ранжирование TF-IDF | [src/ir/engine.cpp](src/ir/engine.cpp) |
| 14 | Сниппеты с подсветкой исходного текста | [src/ir/extensions.cpp](src/ir/extensions.cpp), [lab08/web.py](lab08/web.py) |
| 17 | Проверки функций, CLI и HTTP | [tests](tests), [tests_lr3_4](tests_lr3_4), [tests_lr7_13](tests_lr7_13) |

## Запуск

Нужны Python 3.10+, компилятор g++ с C++17 и PowerShell. В Windows сборщик также ищет g++ в `C:/msys64/ucrt64/bin` и `C:/msys64/mingw64/bin`; другой путь можно задать переменной `CXX`.

Из корня проекта:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
powershell -NoProfile -ExecutionPolicy Bypass -File .\project.ps1 tests
```

Тесты собирают программы и создают свои маленькие корпуса. **Полный корпус и PostgreSQL для них не нужны.**

Если готовые данные уже находятся в `data/`, запустить веб:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\project.ps1 web
```

Открыть <http://127.0.0.1:8080>. Первый запрос загружает индекс и словарь; затем используется тот же процесс. Остановка — `Ctrl+C`.

Примеры: `компьютер && процессор`, `компьютер || телефон`, `компьютер && !игра`, `"искусственный интеллект"`.
Без TF-IDF пробел означает И; с TF-IDF простой запрос находит хотя бы одно слово. Явные операторы сохраняют своё условие.


### Новые лабораторные: проверки на C++

После сборки из корня проекта можно запустить напрямую, без Python:

```powershell
.\build\tests_lr7_13\extensions_cpp.exe
.\build\tests_lr7_13\extensions_cpp.exe --lemma-demo
```

Первая команда выполняет **20 C++ сценариев** лемматизации, цитат, прыжков и сниппетов. Вторая показывает **10 преобразований на настоящем словаре OpenCorpora** (для неё нужен словарь из архива данных). Код обеих демонстраций: [tests_lr7_13/extensions.cpp](tests_lr7_13/extensions.cpp), функции `run_case` и `lemma_demo`.

Python-проверки `test_extensions.py` сохранены как дополнительный независимый контроль CLI и HTML. Сам C++ набор напрямую вызывает алгоритмы ядра и не запускает Python; проверка HTML остаётся в тестах веб-интерфейса.


### Построение индекса лемм целиком на C++

`src/ir/build_lemma_index.cpp` — самостоятельный конвейер с прямыми вызовами C++ алгоритмов. В функции `build_lemma_index` видно, как `tokens.tsv` превращается в `lemmas.tsv`, затем в `raw.ir` и сжатый `index.ir`. Там же строятся координаты, смещения текстов и прыжки. `Paths` задаёт имена выходных файлов. Python и другие exe этот конвейер не запускает.

Быстрый показ на трёх документах, без большого корпуса:

```powershell
.\build\lemma_index_builder.exe --demo
```

После обычной сборки проекта полноценный запуск по готовым токенам, текстам и словарю:

```powershell
.\build\lemma_index_builder.exe --tokens data/corpus/tokens.tsv --texts data/corpus/texts.tsv --dictionary data/morphology/lemmas.tsv --output-dir data/advanced_cpp
```

Выходной каталог должен быть новым. Текущий рабочий набор `data/advanced/` сохраняется. В новом каталоге будут `index.ir` и `index.search.json`; маркер готовности появляется после проверок. Шаг прыжков 32 фиксирован по прежним измерениям. Возобновление этапов, новые замеры и генерация отчёта в эту C++ команду не включены; прежний `upgrade.py` сохранён как отдельный вспомогательный сценарий.

Для веба с новым набором: `python lab08/web.py --index data/advanced_cpp/index.ir`. По умолчанию веб продолжает использовать текущий набор `data/advanced/index.ir`.

## Данные и воспроизведение

Корпус, индексы и словарь большого размера хранятся локально и **не входят в Git-репозиторий**. Клон содержит код, тестовые данные, измерения, графики и отчёт. Без внешних данных веб-поиск по полной коллекции недоступен.

**[Скачать готовые данные поиска — Google Drive](https://drive.google.com/file/d/1Xg9sMqlp6MzT5biH3Tc2YnUlAg-PefYs/view?usp=sharing)** — архив `MAI-IR-search-data.zip`, около **4,19 ГБ**; после распаковки — около **10 ГБ**.

1. Скачайте код проекта и архив данных.
2. Распакуйте архив в корень проекта: папка `data` должна находиться рядом с `project.ps1` и `README.md`, без дополнительной вложенной папки.
3. Выполните команды из раздела «Запуск»: они установят зависимости, соберут программы и проверят их. Затем выполните `project.ps1 web` и откройте <http://127.0.0.1:8080>.

Для готового поиска PostgreSQL и повторное скачивание статей не нужны. В архив включены тексты для сниппетов, словарь, индексы и инструкция `READ-ME-FIRST.txt`. Файлы относятся к одному снимку на **992 743 документа** — используйте их вместе. Для полного пересчёта лабораторных работ нужны дополнительные исходные данные, в том числе `tokens.tsv`.

SHA-256 архива:

```text
0717fa4fc59c2de52ac74de06edece6b73caa9ea5e90b13197c8daba9c902372
```

Для готового расширенного поиска нужны:

```text
data/corpus/texts.tsv
data/morphology/lemmas.tsv
data/advanced/index.ir
data/advanced/positions.ir
data/advanced/skips-32.ir
data/advanced/texts.offsets
data/advanced/index.search.json
```

Если готовый архив не используется, для подготовки словаря OpenCorpora один раз выполнить:

```powershell
.\\.venv\\Scripts\\python.exe -m pip install -r tools/requirements-morphology.txt
.\\.venv\\Scripts\\python.exe tools/prepare_lemmas.py --packaged
```

Затем `project.ps1 upgrade` строит индекс лемм, координаты, прыжки и данные сниппетов по готовым `data/corpus/tokens.tsv` и `texts.tsv`. После прерывания готовые этапы используются повторно. Для принудительного пересчёта — `python -m tools.project.upgrade --force`.

Для сбора документов указать свой пароль БД в локальном `.env` строкой `POSTGRES_PASSWORD=ваш_пароль` и настроить [config.yaml](config.yaml). При установке из репозитория `.env` нужно создать самостоятельно. Сбор: `project.ps1 collect -Background`; остановка с сохранением очереди: `project.ps1 collect -Stop`.

Повторная проверка трёх сохранённых статей без обхода: `python lab02/crawler.py config.yaml --update-only --limit 3 --update-interval 0`. Интервал меняется только на этот запуск; YAML не перезаписывается. Режим выполняет реальные HTTP-запросы и обновляет записи БД по результатам проверки.

| Команда `project.ps1` | Назначение |
|---|---|
| `status` | Сохранённые измерения и готовность данных |
| `web` | Локальный поисковый интерфейс |
| `tests` | Сборка и все автономные проверки |
| `rebuild` | Базовая обработка готового снимка и индекс со стеммингом |
| `upgrade` | Леммы, координаты, прыжки и данные сниппетов |
| `export` | Новый экспорт PostgreSQL и базовая обработка |
| `report` | Единый отчёт по сохранённым результатам; для PDF нужен XeLaTeX |
| `collect -Summary` | Состояние сбора корпуса |

## Где что лежит

- `src/ir/` — общее ядро C++ и [описание бинарного формата](src/ir/FORMAT.md).
- `labXX/` — программы, настройки и результаты соответствующих лабораторных работ.
- `tools/` — сбор корпуса, сборка программ, измерения и генерация отчёта.
- `tests*/` — тесты, эталоны и журналы проверок.
- `results/` — сохранённые измерения полного прогона, включая `advanced/` для новых работ.
- `report.tex`, `report.pdf` — единый отчёт.

## Отчёт

Команда `project.ps1 report` собирает отчёт по сохранённым измерениям. Основной генератор — `tools/project/report.py`; шаблон ЛР1–2 — `tools/project/templates/labs01_02.tex`; таблицы корпуса — `tools/report_sections.py`; лемматизация, цитаты, прыжки и сниппеты — `tools/advanced_report.py`. Постоянные текстовые правки вносить в эти файлы: `report.tex` создаётся заново. Сам README формируется из `tools/project_docs.py`.

Скриншоты и графики включены в PDF. Файлы снимков находятся в `images/screenshots/`; параметры обрезки для отчёта — в `layout.json`. После обновления снимков повторить `project.ps1 report`.

При публикации через Git используются правила `.gitignore`: исходники, тесты, документация и измерения входят в репозиторий; корпус и локальные настройки хранятся отдельно.

Имена лабораторных папок сохранены по нумерации курса. Локальные `data/`, `build/`, `.venv/`, `.local/` и личные памятки `docs/` исключены через `.gitignore`. Справочные материалы и старые журналы хранятся в локальном архиве `.local/`.
'''
    (ROOT / 'README.md').write_text(text, encoding='utf-8')
