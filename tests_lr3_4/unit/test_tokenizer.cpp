// Моя задача в этом файле — Прямые проверки правил токенизатора на граничных входах.
// Я читаю части файла так: Вспомогательное сравнение списков → сценарии букв/чисел/дефисов/аббревиатур → регистрация случаев в run_tokenizer_tests.
// Команды запуска и структура проекта: README.md.

#include "unit_check.h"
#include "../../lab03/funcs/tokenizer.h"
#include <initializer_list>
#include <fstream>
#include <iterator>

namespace {
// Один вызов рабочего токенизатора: сравниваем число токенов, их содержимое и исходный порядок.
void expect_tokens(UnitContext& t, const char* input, std::initializer_list<const char*> expected,
                   const std::vector<std::string>& whitelist = {}) {
    const auto actual = split_into_tokens(input, whitelist);
    t.expect_size(actual.size(), expected.size(), "Количество токенов");
    size_t i = 0;
    for (const char* word : expected) {
        if (i < actual.size()) t.expect_text(actual[i].c_str(), word, "Токен по порядку");
        ++i;
    }
}
// Два предложения. Проверяем каждое слово, регистр и порядок.
void lowercase(UnitContext& t) {
    expect_tokens(t, "Ночью отряд занял мост. Утром отряды покинули мост.",
                  {"ночью", "отряд", "занял", "мост", "утром", "отряды", "покинули", "мост"});
    expect_tokens(t, "Связист, проверь GPS!", {"связист", "проверь", "gps"});
    t.expect_text(to_lowercase("АБВГДЕЖЗИЙКЛМНОП РСТУФХЦЧШЩЪЫЬЭЮЯ Ё ABC").c_str(),
                  "абвгдежзийклмноп рстуфхцчшщъыьэюя ё abc", "Регистр русского и ASCII алфавитов");
}
// Повтор слова и союз важны для частот и точных цитат.
void repetitions(UnitContext& t) {
    expect_tokens(t, "Слева лес и справа лес.", {"слева", "лес", "и", "справа", "лес"});
}
// Пустота и одни разделители не должны порождать пустые токены.
void empty(UnitContext& t) { expect_tokens(t, "", {}); expect_tokens(t, " ,.!\t\n--", {}); }
// Токенизатор сохраняет ё; переход к е относится к стеммеру. Длина здесь в символах, не байтах.
void yo(UnitContext& t) {
    expect_tokens(t, "Война́ за незави́симость Сомалиле́нда", {"война", "за", "независимость", "сомалиленда"});
    expect_tokens(t, "сѐверо-за́пад, ёлка́!", {"северо-запад", "ёлка"});
    expect_tokens(t, "ЁМКОСТЬ мёд", {"ёмкость", "мёд"});
    t.expect_size(utf8_length("ёмкость"), 7, "Символы UTF-8");
    t.expect(valid_cyrillic(0xD0, 0x81) && valid_cyrillic(0xD1, 0x91), "Обе буквы Ё/ё допустимы");
    t.expect(!valid_cyrillic(0xD1, 0x94), "Украинская є не входит в русский алфавит");
}
// Пробелы, перевод строки, emoji и неразрывный пробел завершают слово; последний токен сохраняется без LF.
void separators(UnitContext& t) {
    expect_tokens(t, "дозор\tзаметил\nдым\r\n", {"дозор", "заметил", "дым"});
    expect_tokens(t, "дым", {"дым"});
    expect_tokens(t, "дозор🙂заметил\xC2\xA0дым", {"дозор", "заметил", "дым"});
}
// Внутренние дефисы соединяют компоненты, тире и двойной дефис служат разделителями.
void hyphens(UnitContext& t) {
    expect_tokens(t, "юго-запад кто-то Ростов-на-Дону --дозор--",
                  {"юго-запад", "кто-то", "ростов-на-дону", "дозор"});
    expect_tokens(t, "тыл--фронт север—юг запад–восток", {"тыл", "фронт", "север", "юг", "запад", "восток"});
    expect_tokens(t, "МИГ‐29 МИГ‑29", {"миг-29", "миг-29"});
}
// Цифровая запись остаётся строкой: ведущие нули и длина идентификатора не теряются.
void identifiers(UnitContext& t) {
    expect_tokens(t, "Приказ 0255 0 00 255 20160 987654321098765432109876543210",
                  {"приказ", "0255", "0", "00", "255", "20160", "987654321098765432109876543210"});
    t.expect(is_plain_number("0255") && is_plain_number("20160"), "Идентификаторы не преобразуются в int");
    t.expect(!is_plain_number("") && !is_plain_number("-1") && !is_plain_number("7a"), "Проверка класса ASCII цифр");
    const auto result = split_into_tokens("0255 255");
    t.expect(result.size() == 2 && result[0] != result[1], "0255 и 255 различаются для поиска");
}
void decimal_policy(UnitContext& t) {
    expect_tokens(t, "6.25 -18 15.2.034-85", {"6", "25", "18", "15", "2", "034-85"});
}
void scientific_terms(UnitContext& t) {
    expect_tokens(t, "антиправительственными центральноевропейскому вперёёёд группа",
                  {"антиправительственными", "центральноевропейскому", "вперёёёд", "группа"});
    expect_tokens(t, "GPS B52 F-16 ТУ-2 V-образный", {"gps", "b52", "f-16", "ту-2", "v-образный"});
    t.expect(qualifies_as_russian("антиправительственными"), "Нет фильтра длины научных слов");
}
void canonical(UnitContext& t) {
    expect_tokens(t, "nato миг-29 gps signal", {"NATO", "МИГ-29", "GPS", "signal"},
                  {"NATO", "МИГ-29", "GPS"});
    expect_tokens(t, "NATO МИГ-29 GPS", {"nato", "миг-29", "gps"});
}
void malformed(UnitContext& t) {
    const std::string input = std::string("дозор") + char(0xD0) + " заметил " + char(0xFF) + "дым";
    const auto result = split_into_tokens(input);
    t.expect(result == std::vector<std::string>({"дозор", "заметил", "дым"}), "Невалидные байты разделяют, не склеивают соседние слова");
}
void properties(UnitContext& t) {
    const std::vector<std::string> whitelist = {"GPS", "МИГ-29"};
    const char* inputs[] = {"Дозор", "--дозор--", "кто-то", "1945", "0255", "GPS", "вперёёёд", "1812–1814", "b52", "МИГ‑29"};
    for (const char* input : inputs) {
        const auto first = split_into_tokens(input, whitelist);
        t.expect(first == split_into_tokens(std::string(input) + "\n", whitelist), "Конец текста равносилен разделителю");
        for (const auto& token : first) {
            const auto again = split_into_tokens(token, whitelist);
            t.expect(again.size() == 1 && again[0] == token, "Повторная токенизация не меняет результат");
        }
    }
}
void corpus_regressions(UnitContext& t) {
    struct Sample { const char* path; const char* excerpt; const char* token; };
    const Sample samples[] = {
        {"data/lab03_texts/504.txt", "приказ № 0255", "0255"},
        {"data/lab03_texts/693.txt", "Т-034-85", "т-034-85"},
        {"data/lab03_texts/386.txt", "Всего 20160 человек", "20160"},
        {"data/lab03_texts/189.txt", "антиправительственными группами", "антиправительственными"}
    };
    for (const auto& sample : samples) {
        std::ifstream f(sample.path, std::ios::binary);
        // В архиве с исходниками полного корпуса нет: для автономных тестов
        // сохранены короткие выдержки с зафиксированным происхождением.
        if (!f) {
            const char* name = sample.path;
            for (const char* p = sample.path; *p; ++p) if (*p == '/' || *p == '\\') name = p + 1;
            f.clear();
            f.open(std::string("tests_lr3_4/reference/corpus/") + name + ".excerpt", std::ios::binary);
        }
        t.expect(bool(f), "Источник корпусной регрессии существует");
        if (!f) continue;
        const std::string document(std::istreambuf_iterator<char>(f), {});
        t.expect(document.find(sample.excerpt) != std::string::npos, "Пример действительно встречается в собственном корпусе");
        const auto tokens = split_into_tokens(sample.excerpt);
        bool found = false;
        for (const auto& token : tokens) if (token == sample.token) found = true;
        t.expect(found, "Значимый токен из корпуса сохранён");
    }
}
}
void run_tokenizer_tests(UnitRunner& r) {
    r.run("U_T02", "Два предложения о мосте, регистр и пунктуация", lowercase, true);
    r.run("U_T05", "Слева лес и справа лес. Порядок и повторы", repetitions, true);
    r.run("U_T01", "Пустой ввод", empty);
    r.run("U_T03", "Русский алфавит и ё", yo);
    r.run("U_T04", "Разделители, UTF-8 и конец текста", separators);
    r.run("U_T06", "Внутренний дефис и типографское тире", hyphens);
    r.run("U_T07", "Номер приказа 0255 и числовые идентификаторы", identifiers, true);
    r.run("U_T08", "Документированное разбиение десятичной записи", decimal_policy);
    r.run("U_T09", "Длинные слова и обозначения техники", scientific_terms, true);
    r.run("U_T10", "Каноническое написание по словарю", canonical, true);
    r.run("U_T11", "Повреждённые UTF-8 байты", malformed);
    r.run("U_T12", "Свойства повторной токенизации и конца текста", properties);
    r.run("U_T13", "Регрессии с подтверждением по своему корпусу", corpus_regressions, true);
}
