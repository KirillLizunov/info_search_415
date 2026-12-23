# ЛР10. Строгий цитатный поиск

Реализация: `src/ir/extensions.cpp` (`build_coordinates`, `exact_phrase`),
разбор кавычек и композиция AND/OR/NOT — `src/ir/engine.cpp` (`Parser`, `evaluate`).
Формат и ограничения: [описание формата](../src/ir/FORMAT.md).

После `project.ps1 upgrade` запустить `project.ps1 web` и ввести `"искусственный интеллект"`.
Совпадение требует всех соседних поверхностных токенов в одном документе и в заданном порядке.
Частичное совпадение, пропуск, обратный порядок и подмена словоформ не допускаются.
Регистр нормализуется, пунктуация является разделителем.

Измерения: `results/advanced/coordinates.json`, время — `results/advanced/pipeline.json`.
Независимый последовательный эталон: `tests_lr7_13/test_extensions.py`.

Проверки на C++: `tests_lr7_13/extensions.cpp`. Запуск из корня: `build/tests_lr7_13/extensions_cpp.exe`. Настоящий словарь: `build/tests_lr7_13/extensions_cpp.exe --lemma-demo`.
