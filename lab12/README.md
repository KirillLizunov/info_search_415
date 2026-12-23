# ЛР12. Прыжки по сжатым спискам

Реализация: `src/ir/skips.cpp` (`build_skips`, `open_skips`, `intersect_skips`).
Точки перезапуска сохраняют предыдущий doc-ID и смещение для пропуска декодирования VB.
Формат и ограничения: [описание формата](../src/ir/FORMAT.md).

`make-skips --step N` строит таблицу с фиксированным шагом, 0 означает корень из DF.
`search --skip-index FILE` подключает таблицу; `--no-skips` включает контрольный обход,
`--profile` добавляет время и счётчики. Обычная выдача без профилирования воспроизводима.

Измерения с отдельными обучающим и тестовым пулами: `tools/benchmark_advanced.py`.
Результат: `results/advanced/skip_benchmark.json`. Сохранённый замер выводится командой `.venv/bin/python tools/figure.py 18`.
На обучающей выборке выбран шаг 32. Рабочая таблица `data/advanced/skips.ir` построена с `stride=0`, то есть шаг зависит от корня из DF. Параметры записаны в `results/advanced/skips.json`.

Проверки на C++: `tests_lr7_13/extensions.cpp`. Запуск из корня: `build/tests_lr7_13/extensions_cpp`.
