// Моя задача в этом файле — Независимые примеры и эталонные пары для русского стеммера.
// Я читаю части файла так: expect_stem проверяет результат и границу буфера; далее семейства правил; official_reference сверяет 49 785 пар; run_stemmer_tests регистрирует случаи.
// Команды запуска и структура проекта: README.md.

// Прямые вызовы собственного extract_stem, без STL.
#include "unit_check.h"
#include "../../lab04/funcs/stemmer.h"

namespace {
// Копируем вход, вызываем реальную функцию и проверяем и ответ, и сторожевой байт за исходной строкой.
void expect_stem(UnitContext& t, const char* word, const char* expected) {
    char buffer[512];
    const size_t bytes = std::strlen(word);
    t.expect(bytes + 2 <= sizeof(buffer), "Размер тестового буфера");
    if (bytes + 2 > sizeof(buffer)) return;
    std::memcpy(buffer, word, bytes + 1);
    buffer[bytes + 1] = '!';
    extract_stem(buffer);
    t.expect_text(buffer, expected, word);
    t.expect(buffer[bytes + 1] == '!', "Не записываем за концом входного буфера");
}
// Обычные формы из текста о войсках. Сравниваем каждую с ожидаемой основой.
void noun_forms(UnitContext& t) {
    expect_stem(t, "отряд", "отряд"); expect_stem(t, "отряды", "отряд");
    expect_stem(t, "лодка", "лодк"); expect_stem(t, "лодки", "лодк");
    expect_stem(t, "дивизия", "дивиз"); expect_stem(t, "дивизии", "дивиз");
}
// Для существительного и глагола с общим корнем получаются разные основы.
void reading_family(UnitContext& t) {
    // Snowball: классы окончаний проверяются по порядку в RV; затем удаляется и.
    expect_stem(t, "наблюдение", "наблюден"); expect_stem(t, "наблюдения", "наблюден");
    expect_stem(t, "наблюдению", "наблюден"); expect_stem(t, "наблюдением", "наблюден");
    // Алгоритм не обещает объединять словообразование и чередование основ.
    expect_stem(t, "наблюдать", "наблюда"); expect_stem(t, "наблюдает", "наблюда");
}
// Проверка одинаковой основы для падежных форм длинного существительного.
void programming_family(UnitContext& t) {
    expect_stem(t, "патрулирование", "патрулирован");
    expect_stem(t, "патрулирования", "патрулирован");
    expect_stem(t, "патрулированием", "патрулирован");
}
// Граничные входы: пустая строка и nullptr должны обрабатываться без аварии.
void empty(UnitContext& t) { expect_stem(t, "", ""); extract_stem(nullptr); t.expect(true, "nullptr допускается"); }
// Короткие слова показывают защиту области RV: совпавшие буквы ещё не означают допустимое окончание.
void short_words(UnitContext& t) {
    expect_stem(t, "у", "у"); expect_stem(t, "мы", "мы"); expect_stem(t, "лес", "лес");
    expect_stem(t, "ся", "ся"); expect_stem(t, "сь", "сь"); expect_stem(t, "км", "км");
}
// Разные окончания прилагательных должны давать одинаковую основу внутри семейства.
void adjective_forms(UnitContext& t) {
    expect_stem(t, "исторический", "историческ"); expect_stem(t, "исторические", "историческ");
    expect_stem(t, "смелыми", "смел"); expect_stem(t, "смелый", "смел");
}
// Сочетание возвратности и условных окончаний проверяет порядок классов правил.
void conditional_and_reflexive(UnitContext& t) {
    expect_stem(t, "летавшая", "лета"); expect_stem(t, "передав", "переда");
    expect_stem(t, "укрывался", "укрыва"); expect_stem(t, "укрывать", "укрыва");
}
// Суффикс ость удаляется только в R2: безопасность и крепость специально дают разные случаи.
void derivational_region(UnitContext& t) {
    // Ость удаляется только целиком внутри R2; в крепости это условие не выполнено.
    expect_stem(t, "безопасность", "безопасн");
    expect_stem(t, "крепость", "крепост"); expect_stem(t, "крепости", "крепост");
}
// Последняя стадия Snowball: превосходная степень и удвоенное н после предыдущих сокращений.
void tidy_up(UnitContext& t) {
    expect_stem(t, "ценный", "цен"); expect_stem(t, "смелейший", "смел");
    expect_stem(t, "точнейший", "точн");
}
// Регистр и ё/е нормализуются до удаления окончаний.
void normalization(UnitContext& t) {
    expect_stem(t, "НАБЛЮДЕНИЕ", "наблюден"); expect_stem(t, "БЕРЁЗА", "берез"); expect_stem(t, "берёзы", "берез");
}
// Числа, латиница и составные идентификаторы должны пережить стемминг без потери содержимого.
void non_russian(UnitContext& t) {
    expect_stem(t, "0255", "0255"); expect_stem(t, "20160", "20160"); expect_stem(t, "GPS", "GPS");
    expect_stem(t, "ТУ-2", "ТУ-2"); expect_stem(t, "V-образный", "V-образный"); expect_stem(t, "полк42", "полк42");
}
// Фиксируем ограничения алгоритма: он не разбирает чередования и не добавляет словарные исключения.
void limits(UnitContext& t) {
    expect_stem(t, "лодок", "лодок"); expect_stem(t, "пила", "пил");
    // Не существует словарных исключений для произвольно выбранных глаголов.
    expect_stem(t, "плыть", "плыт"); expect_stem(t, "ждать", "ждат"); expect_stem(t, "брать", "брат");
}
// Проверяем число Unicode-символов отдельно от длины UTF-8 в байтах.
void count_chars(UnitContext& t) {
    t.expect_size(count_unicode_characters(""), 0, "Пустая строка");
    t.expect_size(count_unicode_characters("юг"), 2, "Две русских буквы");
    t.expect_size(count_unicode_characters("GPS"), 3, "ASCII");
}
// Независимый эталон: пары из официального набора Snowball, а не ответы, полученные тем же кодом.
void official_reference(UnitContext& t) {
    FILE* vocabulary = std::fopen("tests_lr3_4/reference/snowball_voc.txt", "rb");
    FILE* expected = std::fopen("tests_lr3_4/reference/snowball_expected.txt", "rb");
    t.expect(vocabulary && expected, "Официальные контрольные файлы Snowball доступны");
    if (!vocabulary || !expected) { if (vocabulary) std::fclose(vocabulary); if (expected) std::fclose(expected); return; }
    char word[1024], stem[1024], original[1024];
    size_t count = 0;
    while (std::fgets(word, sizeof(word), vocabulary)) {
        if (!std::fgets(stem, sizeof(stem), expected)) { t.expect(false, "Эталон короче входа"); break; }
        word[std::strcspn(word, "\r\n")] = 0;
        stem[std::strcspn(stem, "\r\n")] = 0;
        std::strcpy(original, word);
        extract_stem(word);
        t.expect_text(word, stem, original);
        ++count;
    }
    t.expect_size(count, 49785, "Все 49 785 независимых эталонных пар проверены");
    t.expect(!std::fgets(stem, sizeof(stem), expected), "Эталон не длиннее входа");
    t.expect(!std::ferror(vocabulary) && !std::ferror(expected), "Нет ошибок чтения эталона");
    std::fclose(vocabulary); std::fclose(expected);
}
}
// Регистрация случаев с ID/пояснением; флаг demo оставляет самые наглядные случаи для короткого показа.
void run_stemmer_tests(UnitRunner& r) {
    r.run("U_S05", "Основа существительных отряд, лодка и дивизия", noun_forms, true);
    r.run("U_S03", "Наблюдение и наблюдать. Разные основы", reading_family, true);
    r.run("U_S04", "Падежные формы слова патрулирование", programming_family);
    r.run("U_S01", "Пустая строка и nullptr", empty);
    r.run("U_S02", "Область RV защищает короткие слова и отдельное ся", short_words, true);
    r.run("U_S06", "Длинное окончание прилагательного", adjective_forms);
    r.run("U_S07", "Условные окончания и возвратность", conditional_and_reflexive);
    r.run("U_S08", "Ограничение деривационного суффикса областью R2", derivational_region);
    r.run("U_S09", "Превосходная степень и двойная н", tidy_up);
    r.run("U_S10", "Регистр и нормализация ё", normalization);
    r.run("U_S11", "Сохранение чисел и обозначений техники", non_russian);
    r.run("U_S12", "Чередование основы, омонимия и отсутствие словарных исключений", limits, true);
    r.run("U_S13", "Подсчёт символов UTF-8", count_chars);
    r.run("U_S14", "Весь официальный контрольный словарь Snowball", official_reference);
}
