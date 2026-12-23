// Моя задача — напрямую проверить C++ лемматизацию, цитаты, прыжки и сниппеты.
// Здесь нет запуска Python: я связываю тесты с теми же .cpp, что использует поисковик.
// Каждый сценарий запускаю отдельным C++ процессом: словарь и файлы ядра имеют
// состояние на время процесса, поэтому тесты не должны влиять друг на друга.
// STL использую только для тестовых данных и чтения JSON, не вместо алгоритмов ядра.
#include "../src/ir/extensions.h"
#include "../src/ir/engine.h"
#include "../src/ir/skips.h"
#include <algorithm>
#include <cctype>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <map>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>
#include <sys/wait.h>
#include <unistd.h>
namespace fs = std::filesystem;
namespace {
void require(bool ok, const std::string &message) { // Это мой assert: неверное условие прерывает сценарий с объяснением.
    if (!ok)
        throw std::runtime_error(message);
}
// Я разбираю фактический JSON-ответ, а не ищу подстроку с ожидаемым ID.
// Этот маленький читатель нужен только тестам и не участвует в поиске.
struct Json {
    char type = 'n';
    std::string text;
    double number = 0;
    bool boolean = false;
    std::vector<Json> array;
    std::map<std::string, Json> object;
    const Json &at(const std::string &key) const { return object.at(key); }
    bool operator==(const Json &b) const {
        return type == b.type && text == b.text && number == b.number && boolean == b.boolean &&
               array == b.array && object == b.object;
    }
};
struct Reader {
    const std::string &s;
    size_t p = 0;
    void space() {
        while (p < s.size() && std::isspace(static_cast<unsigned char>(s[p])))
            ++p;
    }
    char get() {
        require(p < s.size(), "Truncated JSON");
        return s[p++];
    }
    void take(char c) {
        space();
        require(get() == c, "Unexpected JSON token");
    }
    std::string string() {
        take('"');
        std::string out;
        while (true) {
            char c = get();
            if (c == '"')
                return out;
            if (c != '\\') {
                out += c;
                continue;
            }
            c = get();
            if (c == 'n')
                out += '\n';
            else if (c == 'r')
                out += '\r';
            else if (c == 't')
                out += '\t';
            else if (c == 'b')
                out += '\b';
            else if (c == 'f')
                out += '\f';
            else if (c == 'u') {
                unsigned code = 0;
                for (int i = 0; i < 4; ++i) {
                    char h = get();
                    unsigned v = h >= '0' && h <= '9'   ? unsigned(h - '0')
                                 : h >= 'a' && h <= 'f' ? unsigned(h - 'a' + 10)
                                 : h >= 'A' && h <= 'F' ? unsigned(h - 'A' + 10)
                                                        : 99;
                    require(v < 16, "Invalid JSON escape");
                    code = code * 16 + v;
                }
                require(code < 0xd800 || code > 0xdfff, "Surrogate outside test fixtures");
                if (code < 128)
                    out += char(code);
                else if (code < 2048) {
                    out += char(0xc0 | (code >> 6));
                    out += char(0x80 | (code & 63));
                } else {
                    out += char(0xe0 | (code >> 12));
                    out += char(0x80 | ((code >> 6) & 63));
                    out += char(0x80 | (code & 63));
                }
            } else {
                require(c == '"' || c == '\\' || c == '/', "Invalid escape");
                out += c;
            }
        }
    }
    Json value() {
        space();
        require(p < s.size(), "Missing JSON value");
        Json j;
        if (s[p] == '"') {
            j.type = 's';
            j.text = string();
        } else if (s[p] == '{') {
            j.type = 'o';
            ++p;
            space();
            if (s[p] != '}')
                do {
                    std::string key = string();
                    take(':');
                    j.object.emplace(key, value());
                    space();
                    if (s[p] != ',')
                        break;
                    ++p;
                } while (true);
            take('}');
        } else if (s[p] == '[') {
            j.type = 'a';
            ++p;
            space();
            if (s[p] != ']')
                do {
                    j.array.push_back(value());
                    space();
                    if (s[p] != ',')
                        break;
                    ++p;
                } while (true);
            take(']');
        } else if (s.compare(p, 4, "true") == 0) {
            p += 4;
            j.type = 'b';
            j.boolean = true;
        } else if (s.compare(p, 5, "false") == 0) {
            p += 5;
            j.type = 'b';
        } else if (s.compare(p, 4, "null") == 0)
            p += 4;
        else {
            size_t used = 0;
            j.type = 'd';
            j.number = std::stod(s.substr(p), &used);
            p += used;
        }
        return j;
    }
};
std::string read_all(FILE *f) {
    std::fflush(f);
    ir::seek(f, 0);
    std::string s;
    char block[4096];
    size_t n;
    while ((n = std::fread(block, 1, sizeof block, f)))
        s.append(block, n);
    return s;
}
Json parse(const std::string &s) {
    Reader reader{s};
    Json j = reader.value();
    reader.space();
    require(reader.p == s.size(), "Trailing JSON data");
    return j;
}
void write(const fs::path &p, const std::string &s) {
    std::ofstream f(p, std::ios::binary);
    require(bool(f), "Cannot create test fixture");
    f << s;
    require(bool(f), "Cannot write fixture");
}
void extension(std::vector<std::string> args) {
    args.insert(args.begin(), "extensions_cpp");
    std::vector<char *> pointers;
    for (auto &s : args)
        pointers.push_back(s.data());
    require(ir::extension_command(int(pointers.size()), pointers.data()) == 0,
            "Extension command failed");
}
// Я строю настоящий индекс на маленьких данных; ответы алгоритма не подменяю.
void build(const fs::path &source, const fs::path &index, bool compressed = false) {
    ir::BuildOptions o{};
    auto a = source.u8string(), b = index.u8string();
    o.manifest = a.c_str();
    o.index = b.c_str();
    o.inline_terms = true;
    o.compressed = compressed;
    ir::File sink;
    sink.fp = std::tmpfile();
    require(sink.fp, "tmpfile failed");
    ir::build(o, sink.fp);
}
Json search(ir::Index &index, const std::string &q, bool ranked = false, bool skips = true) {
    ir::SearchOptions o{};
    o.limit = 1000;
    o.profile = true;
    o.ranked = ranked;
    ir::use_skips = skips;
    ir::File output;
    output.fp = std::tmpfile();
    require(output.fp, "tmpfile failed");
    ir::search(index, q.c_str(), o, output.fp);
    return parse(read_all(output.fp));
}
std::vector<std::string> ids(const Json &j) {
    std::vector<std::string> result;
    for (const auto &row : j.at("results").array)
        result.push_back(row.at("id").text);
    return result;
}
void expect_ids(ir::Index &index, const std::string &q, std::vector<std::string> expected) {
    require(ids(search(index, q)) == expected, "Unexpected IDs for " + q);
}
void rejected(const std::function<void()> &call, const std::string &reason = "") {
    try {
        call();
    } catch (const ir::Error &e) {
        require(reason.empty() || std::string(e.message).find(reason) != std::string::npos,
                "Wrong rejection reason");
        return;
    }
    throw std::runtime_error("Expected invalid input to be rejected");
}
// Девять документов специально различаются порядком, повторами, словоформами
// и пропусками. Так я могу назвать правильный ответ до выполнения поиска.
void fixture(const fs::path &work, ir::Index &index) {
    write(work / "dictionary.tsv",
          "клетки\tклетка\nклетку\tклетка\nкота\tкот\nёлки\tелка\nелки\tелка\n");
    const std::vector<std::string> docs = {"кот кот дом",      "кот дом", "дом кот",
                                           "кот большой дом",  "кот",     "клетки иммунитет",
                                           "клетка иммунитет", "",        "007 кота"};
    std::string text;
    for (size_t i = 0; i < docs.size(); ++i)
        text += std::to_string(i + 1) + "\t" + docs[i] + "\tDoc " + std::to_string(i + 1) +
                "\thttps://example.org/" + std::to_string(i + 1) + "\n";
    write(work / "tokens.tsv", text);
    extension({"lemmatize", "--input", (work / "tokens.tsv").u8string(), "--output",
               (work / "lemmas.tsv").u8string(), "--dictionary",
               (work / "dictionary.tsv").u8string()});
    build(work / "lemmas.tsv", work / "index.ir");
    extension({"coordinates", "--input", (work / "tokens.tsv").u8string(), "--index",
               (work / "index.ir").u8string(), "--output", (work / "positions.ir").u8string()});
    write(work / "texts.tsv", text);
    extension({"text-offsets", "--input", (work / "texts.tsv").u8string(), "--index",
               (work / "index.ir").u8string(), "--output", (work / "texts.offsets").u8string()});
    index.load((work / "index.ir").u8string().c_str());
    ir::open_coordinates(index, (work / "positions.ir").u8string().c_str());
    ir::open_texts(index, (work / "texts.tsv").u8string().c_str(),
                   (work / "texts.offsets").u8string().c_str());
}
// Я проверяю не только равенство выдач: счётчик jumps должен быть положительным,
// а сравнений — меньше. Каждый шаг проверяется отдельным процессом.
void skip_test(const fs::path &w, size_t step, bool corrupt = false) {
    std::string text;
    for (int i = 0; i < 1000; ++i)
        text += std::to_string(i) + "\tcommon" + (i == 900 || i == 950 || i == 999 ? " rare" : "") +
                "\tDoc\t\n";
    write(w / "long.tsv", text);
    build(w / "long.tsv", w / "long.ir", true);
    ir::build_skips((w / "long.ir").u8string().c_str(), (w / "skips.ir").u8string().c_str(), step);
    if (corrupt) {
        std::fstream f(w / "skips.ir", std::ios::in | std::ios::out | std::ios::binary);
        f.seekg(-16, std::ios::end);
        char c;
        f.get(c);
        f.seekp(-16, std::ios::end);
        f.put(char(c ^ 1));
        f.close();
    }
    ir::Index index;
    index.load((w / "long.ir").u8string().c_str());
    if (corrupt) {
        rejected([&] { ir::open_skips(index, (w / "skips.ir").u8string().c_str()); }, "checksum");
        return;
    }
    ir::open_skips(index, (w / "skips.ir").u8string().c_str());
    auto result = search(index, "common && rare"),
         baseline = search(index, "common && rare", false, false);
    require(ids(result) == std::vector<std::string>({"900", "950", "999"}), "Wrong skip IDs");
    require(result.at("results") == baseline.at("results"), "Skips changed results");
    require(result.at("jumps").number > 0, "No actual jump was made");
    require(result.at("comparisons").number < baseline.at("comparisons").number,
            "Comparisons did not decrease");
}
// Эталон цитаты считаю обычным последовательным сравнением слов, независимо
// от сдвига координат в движке. Генератор с фиксированным seed повторяем.
void oracle_test(const fs::path &w) {
    std::mt19937 rng(1012);
    const std::vector<std::string> vocab = {"alpha", "beta", "and", "gamma"};
    std::vector<std::vector<std::string>> docs(200);
    std::string text;
    for (size_t i = 0; i < docs.size(); ++i) {
        size_t n = 1 + rng() % 17;
        text += std::to_string(i) + "\t";
        for (size_t j = 0; j < n; ++j) {
            docs[i].push_back(vocab[rng() % vocab.size()]);
            if (j)
                text += ' ';
            text += docs[i].back();
        }
        text += "\tDoc\t\n";
    }
    write(w / "oracle.tsv", text);
    build(w / "oracle.tsv", w / "oracle.ir");
    extension({"coordinates", "--input", (w / "oracle.tsv").u8string(), "--index",
               (w / "oracle.ir").u8string(), "--output", (w / "oracle.positions").u8string()});
    ir::Index index;
    index.load((w / "oracle.ir").u8string().c_str());
    ir::open_coordinates(index, (w / "oracle.positions").u8string().c_str());
    for (const auto &phrase : std::vector<std::vector<std::string>>{{"alpha", "beta"},
                                                                    {"alpha", "and", "beta"},
                                                                    {"alpha", "alpha"},
                                                                    {"gamma", "beta", "alpha"},
                                                                    {"alpha", "missing"}}) {
        std::vector<std::string> expected;
        for (size_t d = 0; d < docs.size(); ++d) {
            bool found = false;
            for (size_t j = 0; j + phrase.size() <= docs[d].size(); ++j)
                if (std::equal(phrase.begin(), phrase.end(), docs[d].begin() + j))
                    found = true;
            if (found)
                expected.push_back(std::to_string(d));
        }
        std::sort(expected.begin(), expected.end());
        std::string q = "\"";
        for (size_t i = 0; i < phrase.size(); ++i) {
            if (i)
                q += ' ';
            q += phrase[i];
        }
        q += '"';
        expect_ids(index, q, expected);
    }
}
std::string snippet(const Json &row) {
    std::string text;
    for (const auto &part : row.at("snippet_parts").array)
        text += part.at("text").text;
    return text;
}
// Я проверяю длинный UTF-8 контекст по символам, а не по числу байтов.
void long_snippet(const fs::path &w) {
    std::string text = "1\t";
    for (int i = 0; i < 100; ++i)
        text += "контекст ";
    text += "needle";
    for (int i = 0; i < 100; ++i)
        text += " продолжение";
    text += "\tDoc\t\n";
    write(w / "long.tsv", text);
    build(w / "long.tsv", w / "long.ir");
    extension({"text-offsets", "--input", (w / "long.tsv").u8string(), "--index",
               (w / "long.ir").u8string(), "--output", (w / "offsets").u8string()});
    ir::Index index;
    index.load((w / "long.ir").u8string().c_str());
    ir::open_texts(index, (w / "long.tsv").u8string().c_str(), (w / "offsets").u8string().c_str());
    auto answer = search(index, "needle");
    const auto &row = answer.at("results").array.at(0);
    auto s = snippet(row);
    size_t chars = 0;
    for (unsigned char c : s)
        if ((c & 0xc0) != 0x80)
            ++chars;
    require(chars <= 280, "Snippet exceeds 280 Unicode characters");
    bool marked = false;
    for (const auto &part : row.at("snippet_parts").array)
        if (part.at("match").boolean && part.at("text").text == "needle")
            marked = true;
    require(marked && row.at("snippet_prefix").boolean && row.at("snippet_suffix").boolean,
            "Lost match or truncation flags");
}
const char *names[] = {"lemma_dictionary_form",       "identifiers_and_unknown",
                       "phrase_exact_no_partial",     "phrase_order",
                       "phrase_repeated_positions",   "phrase_surface_forms",
                       "phrase_unknown_word",         "phrase_boolean_composition",
                       "phrase_ranked_filter",        "phrase_invalid_input",
                       "snippet_original_wordform",   "skip_fallback_results",
                       "coordinate_document_binding", "skip_restart_step32",
                       "phrase_independent_oracle",   "skip_checksum_rejection",
                       "snippet_unicode_length",      "skip_restart_step16",
                       "skip_restart_step64",         "lemma_normalization_not_stemming"};
void run_case(int n, const fs::path &w) { // Здесь находятся сами сценарии; вспомогательные функции выше лишь готовят данные и запускают ядро.
    char error[768] = {};
    require(ir_normalizer_init("lab03/abbrevs.txt", nullptr, error, sizeof error), error);
    if (n == 14 || n == 18 || n == 19) { // Длинные списки: реальные прыжки при шагах 32, 16 и 64 соответственно.
        skip_test(w, n == 14 ? 32 : n == 18 ? 16 : 64);
        return;
    }
    if (n == 15) { // Сверяю цитаты с независимым последовательным эталоном.
        oracle_test(w);
        return;
    }
    if (n == 16) { // Повреждаю таблицу и ожидаю отказ по контрольной сумме.
        skip_test(w, 32, true);
        return;
    }
    if (n == 17) { // Проверяю ограничение длины сниппета на длинном UTF-8 тексте.
        long_snippet(w);
        return;
    }
    ir::Index index;
    fixture(w, index);
    switch (n) {
    // Словарь должен давать нормальное слово, а не просто укороченную основу.
    case 1: // Проверяю словарные леммы и заранее известные документы, а не только обрезанную основу.
        expect_ids(index, "клетку", {"6", "7"});
        expect_ids(index, "кота", {"1", "2", "3", "4", "5", "9"});
        require(std::string(ir::lemma("клетку")) == "клетка", "Not a dictionary form");
        break;
    // Числа не теряю, неизвестные слова не превращаю в известные.
    case 2: // Проверяю число документов, токен 007 и пустой ответ на неизвестный термин.
        require(index.docs.size == 9, "Lost documents");
        expect_ids(index, "007", {"9"});
        expect_ids(index, "несуществующийтермин", {});
        break;
    case 3: // Точная фраза кот дом: подходят только документы 1 и 2, без пропусков.
        expect_ids(index, "\"кот дом\"", {"1", "2"});
        break;
    case 4: // Обратный порядок слов должен дать другой документ.
        expect_ids(index, "\"дом кот\"", {"3"});
        break;
    case 5: // Повторяющееся слово требует отдельных соседних позиций.
        expect_ids(index, "\"кот кот дом\"", {"1"});
        expect_ids(index, "\"кот кот кот\"", {});
        break;
    // Внутри кавычек не заменяю словоформы: это другая семантика, чем у обычного запроса.
    case 6: // В кавычках различаю клетки и клетка: лемматизация не подменяет цитату.
        expect_ids(index, "\"клетки иммунитет\"", {"6"});
        expect_ids(index, "\"клетка иммунитет\"", {"7"});
        break;
    case 7: // Неизвестное слово внутри фразы не разрешаю игнорировать.
        expect_ids(index, "\"кот неизвестно дом\"", {});
        break;
    case 8: // Проверяю сочетание цитаты с OR и NOT.
        expect_ids(index, "\"кот дом\" || 007", {"1", "2", "9"});
        expect_ids(index, "кот && !\"кот дом\"", {"3", "4", "5", "9"});
        break;
    case 9: { // TF-IDF меняет оценки, но не ослабляет строгий фильтр цитаты.
        auto a = search(index, "\"кот дом\"", true);
        auto found = ids(a);
        std::sort(found.begin(), found.end());
        require(found == std::vector<std::string>({"1", "2"}), "Ranked phrase filter changed");
        for (const auto &row : a.at("results").array)
            require(row.at("score").number > 0, "Missing score");
        break;
    }
    case 10: // Незакрытая и пустая цитаты должны завершиться ошибкой запроса.
        rejected([&] { search(index, "\"кот дом"); });
        rejected([&] { search(index, "\"\""); });
        break;
    // По лемме ищу, но в сниппете возвращаю написание из исходной статьи.
    case 11: { // В сниппете ожидаю исходное клетки, хотя запрос задан как клетку.
        auto a = search(index, "клетку");
        const auto &row = a.at("results").array.at(0);
        require(snippet(row) == "клетки иммунитет", "Original text changed");
        std::vector<std::string> marked;
        for (const auto &p : row.at("snippet_parts").array)
            if (p.at("match").boolean)
                marked.push_back(p.at("text").text);
        require(marked == std::vector<std::string>({"клетки"}), "Wrong highlight");
        break;
    }
    case 12: // Сравниваю обычный обход и режим с разрешёнными прыжками на малом корпусе.
        for (const auto &q : {"кот && дом", "кот || дом", "кот && !дом", "\"кот дом\" || 007"})
            require(search(index, q).at("results") == search(index, q, false, false).at("results"),
                    "Fallback changed result");
        break;
    // Пробую чужой индекс с другим ID и ожидаю явный отказ.
    case 13: { // Координаты от другого набора ID должны быть отклонены.
        write(w / "other.tsv", "999\tкот\tOther\t\n");
        build(w / "other.tsv", w / "other.ir");
        ir::Index other;
        other.load((w / "other.ir").u8string().c_str());
        rejected([&] { ir::open_coordinates(other, (w / "positions.ir").u8string().c_str()); });
        break;
    }
    case 20: { // Проверяю, что общий нормализатор применил словарь, сохранив 007 и неизвестное слово.
        std::vector<std::string> words;
        auto emit = [](const char *s, void *p) {
            static_cast<std::vector<std::string> *>(p)->emplace_back(s);
        };
        require(ir_normalize("КЛЕТКУ клетки 007", emit, &words, error, sizeof error), error);
        require(words == std::vector<std::string>({"клетка", "клетка", "007"}),
                "Normalizer did not use dictionary");
        require(std::string(ir::lemma("неизвестнословоxyz")) == "неизвестнословоxyz",
                "Unknown lemma changed");
        break;
    }
    default:
        throw std::runtime_error("Unknown case");
    }
}
// Этот режим я показываю отдельно: здесь читается настоящий большой словарь,
// а не маленькая фикстура. Все преобразования выполняет ir::lemma из C++ ядра.
void lemma_demo() { // Отдельный показ настоящего словаря: полученная лемма обязана совпасть с ожидаемой.
    ir::load_lemmas("data/morphology/lemmas.tsv");
    const std::vector<std::pair<std::string, std::string>> pairs = {
        {"компьютер", "компьютер"},
        {"компьютерами", "компьютер"},
        {"процессорами", "процессор"},
        {"клетки", "клетка"},
        {"клетками", "клетка"},
        {"ёлки", "елка"},
        {"007", "007"},
        {"ВИЧ-1", "ВИЧ-1"},
        {"DNA", "DNA"},
        {"неизвестнословоxyz", "неизвестнословоxyz"}};
    for (const auto &p : pairs) {
        std::string actual = ir::lemma(p.first.c_str());
        require(actual == p.second, "Unexpected real lemma: " + p.first);
        std::cout << p.first << " -> " << actual << "\n";
    }
    std::cout << "PASS: real OpenCorpora dictionary; cases=" << pairs.size() << "\n";
}
// Дочерние процессы запускаю напрямую средствами ОС, без shell и без Python.
int child(const fs::path &self, int n, const fs::path &work) {
    pid_t pid = fork();
    require(pid >= 0, "fork failed");
    if (!pid) {
        std::string number = std::to_string(n);
        execl(self.c_str(), self.c_str(), "--case", number.c_str(), work.c_str(), nullptr);
        _exit(127);
    }
    int status = 0;
    require(waitpid(pid, &status, 0) == pid, "waitpid failed");
    return WIFEXITED(status) ? WEXITSTATUS(status) : 128;
}
} // namespace
int main(int argc, char **argv) { // Выбираю режим словаря либо запускаю все 20 изолированных C++ сценариев.
    try {
        if (argc == 2 && std::string(argv[1]) == "--lemma-demo") {
            lemma_demo();
            return 0;
        }
        if (argc == 4 && std::string(argv[1]) == "--case") {
            fs::path work = fs::u8path(argv[3]);
            fs::create_directories(work);
            // Статистику построения сохраняю в журнал сценария, а не засоряю итог PASS.
            ir::File log;
            log.open((work / "trace.log").u8string().c_str(), "wb");
            require(dup2(fileno(log.fp), fileno(stdout)) >= 0, "Cannot redirect trace");
            run_case(std::stoi(argv[2]), work);
            return 0;
        }
        require(argc == 1, "Usage: extensions_cpp [--lemma-demo]");
        fs::path self;
        self = fs::absolute(fs::u8path(argv[0]));
        auto stamp = std::chrono::high_resolution_clock::now().time_since_epoch().count();
        fs::path work =
            fs::current_path() / "build" / "extensions_cpp_runs" / std::to_string(stamp);
        int failed = 0;
        for (int n = 1; n <= 20; ++n) {
            int status = child(self, n, work / std::to_string(n));
            std::cout << (status == 0 ? "PASS " : "FAIL ") << names[n - 1] << std::endl;
            if (status != 0)
                ++failed;
        }
        // Удаляю только свой уникальный каталог внутри build после выхода детей.
        if (!failed) {
            std::error_code error;
            fs::remove_all(work, error);
        } else
            std::cerr << "Failure traces: " << work.u8string() << "\n";
        std::cout << "RESULT cases=20 failures=" << failed << "\n";
        return failed ? 1 : 0;
    } catch (const ir::Error &e) {
        std::cerr << "FAIL: " << e.message << "\n";
    } catch (const std::exception &e) {
        std::cerr << "FAIL: " << e.what() << "\n";
    }
    return 1;
}