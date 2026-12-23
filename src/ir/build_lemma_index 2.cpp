// Здесь я собираю поисковый набор по леммам целиком на C++.
// Главная функция build_lemma_index задаёт цепочку и имена файлов.
// Алгоритмы вызываю напрямую: extensions.cpp → engine.cpp → skips.cpp.
// Python, subprocess и запуск других exe для этих этапов не использую.
#include "arguments.h"
#include "engine.h"
#include "extensions.h"
#include "skips.h"
#include <cerrno>
#include <chrono>
#ifndef _WIN32
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace {
constexpr size_t PATH_SIZE = 4096;
// Соединяю каталог с именем файла, не меняя смысл входного пути.
void join(char *result, const char *directory, const char *name) {
    int n = std::snprintf(result, PATH_SIZE, "%s/%s", directory, name);
    if (n < 0 || size_t(n) >= PATH_SIZE)
        ir::fail("Path too long");
}
bool exists(const char *path) { // Проверяю наличие пути; это защита от записи поверх старого набора.
#ifdef _WIN32
    ir::WidePath wide(path);
    return GetFileAttributesW(wide.data.data) != INVALID_FILE_ATTRIBUTES;
#else
    struct stat info{};
    return stat(path, &info) == 0;
#endif
}
void directory(const char *path) { // Создаю родительский каталог с поддержкой кириллицы в Windows.
#ifdef _WIN32
    ir::WidePath wide(path);
    if (!CreateDirectoryW(wide.data.data, nullptr)) {
        if (GetLastError() != ERROR_ALREADY_EXISTS ||
            !(GetFileAttributesW(wide.data.data) & FILE_ATTRIBUTE_DIRECTORY))
            ir::fail("Cannot create directory: %s", path);
    }
#else
    if (mkdir(path, 0777) && errno != EEXIST)
        ir::fail("Cannot create directory: %s", path);
    struct stat info{};
    if (stat(path, &info) || !S_ISDIR(info.st_mode))
        ir::fail("Not a directory: %s", path);
#endif
}
// Создаю родителей, но итоговый каталог обязан быть новым: работающий
// набор не перезаписываю и не оставляю смесь старых и новых частей.
void fresh_directory(const char *path) {
    if (!*path || exists(path))
        ir::fail("Output directory must not exist: %s", path);
    ir::Vec<char> buffer;
    for (const char *p = path; *p; ++p)
        buffer.push(*p == '\\' ? '/' : *p);
    buffer.push(0);
    for (size_t i = 1; i + 1 < buffer.size; ++i) {
        if (buffer[i] != '/' || buffer[i - 1] == ':' || buffer[i - 1] == '/')
            continue;
        buffer[i] = 0;
        directory(buffer.data);
        buffer[i] = '/';
    }
#ifdef _WIN32
    ir::WidePath final_path(path);
    if (!CreateDirectoryW(final_path.data.data, nullptr))
        ir::fail("Output directory must be new: %s", path);
#else
    if (mkdir(path, 0777))
        ir::fail("Output directory must be new: %s", path);
#endif
}
// Вот имена файлов, о которых спрашивали при показе: индекс создаётся
// именно здесь как output-dir/index.ir; raw.ir — несжатый промежуточный файл.
struct Paths {
    char lemmas[PATH_SIZE], raw[PATH_SIZE], index[PATH_SIZE], positions[PATH_SIZE];
    char skips[PATH_SIZE], offsets[PATH_SIZE], marker[PATH_SIZE], partial[PATH_SIZE];
    explicit Paths(const char *folder) {
        join(lemmas, folder, "lemmas.tsv"); // Документы с леммами: их ещё предстоит получить из tokens.tsv.
        join(raw, folder, "raw.ir"); // Несжатый обратный индекс по документным леммам.
        join(index, folder, "index.ir"); // Итоговый сжатый индекс; folder приходит из --output-dir.
        join(positions, folder, "positions.ir"); // Позиции исходных словоформ для строгих цитат.
        join(skips, folder, "skips-32.ir"); // Точки перезапуска VB для ускорения AND.
        join(offsets, folder, "texts.offsets"); // Смещение каждой статьи внутри исходного texts.tsv.
        join(marker, folder, "index.search.json"); // Пути к готовым частям набора, которые прочитает веб.
        join(partial, folder, "index.search.json.building"); // Временный JSON: до проверки набора не объявляю его готовым.
    }
};
void readable(const char *path) { // Проверяю доступность входа до создания выходного каталога.
    ir::File file;
    file.open(path, "rb");
}

// ЭТУ ФУНКЦИЮ ПОКАЗЫВАЮ ДЛЯ ОБЪЯСНЕНИЯ ВСЕЙ СВЯЗКИ.
// На входе tokens.tsv уже содержит токены, а dictionary — пары форма/лемма.
// Подготовка словарных данных и HTML-оболочка не входят в этот конвейер.
void build_lemma_index(const char *tokens, const char *texts, const char *dictionary,
                       const char *folder, size_t memory_mb) {
    readable(tokens); // Исходные токены статей уже созданы C++ токенизатором.
    readable(texts); // Исходные тексты экспортированы из PostgreSQL; понадобятся сниппетам.
    readable(dictionary); // Это словарь форма/лемма OpenCorpora, не документный lemmas.tsv.
    fresh_directory(folder);
    Paths files(folder);
    char error[768] = {};
    if (!ir_normalizer_init("lab03/abbrevs.txt", nullptr, error, sizeof(error)))
        ir::fail("%s", error);

    // ШАГ 1. C++ заменяет токены леммами и записывает документный lemmas.tsv.
    // Внутри lemmatize_stream вызываются load_lemmas и lemma из extensions.cpp.
    std::puts("1/6 C++: tokens.tsv -> lemmas.tsv");
    std::fflush(stdout);
    ir::lemmatize_stream(tokens, files.lemmas, dictionary); // По словарю преобразую токены документов в леммы.

    // ШАГ 2. Индекс строю ИМЕННО ПО ЛЕММАМ: manifest = files.lemmas.
    // build в engine.cpp собирает (termID, docID, TF), сортирует и сливает списки.
    std::puts("2/6 C++: lemmas.tsv -> raw.ir");
    std::fflush(stdout);
    ir::BuildOptions options{};
    options.manifest = files.lemmas; // ВОТ ВХОД BUILD: документы с леммами, поэтому индекс будет лемматизированным.
    options.index = files.raw; // Указываю, куда build должен записать несжатый индекс.
    options.inline_terms = true; // Термины находятся прямо во втором поле TSV, а не в отдельных файлах.
    options.memory_mb = memory_mb; // Ограничиваю буфер записей перед сбросом отсортированных серий.
    ir::build(options, stdout); // Вызываю настоящий сборщик постингов из engine.cpp.

    // ШАГ 3. Те же постинги сжимаю разностями docID и Variable Byte.
    // Здесь задаётся итоговое имя index.ir, а не в Python.
    std::puts("3/6 C++: raw.ir -> index.ir (Variable Byte)");
    std::fflush(stdout);
    ir::compress(files.raw, files.index, stdout); // Сохраняю те же данные в сжатом index.ir.

    // ШАГ 4. Цитаты требуют исходных словоформ и позиций, а не лемм.
    std::puts("4/6 C++: original tokens -> positions.ir");
    std::fflush(stdout);
    ir::build_coordinates(tokens, files.index, files.positions); // Читаю исходные токены: в цитате нельзя заменять словоформы леммами.

    // ШАГ 5. Для сниппетов связываю документы индекса со строками исходных текстов.
    std::puts("5/6 C++: original texts -> texts.offsets");
    std::fflush(stdout);
    ir::build_offsets(texts, files.index, files.offsets); // Связываю docID с местом чтения его исходного текста.

    // ШАГ 6. Строю точки перезапуска VB. Шаг 32 беру из прежних измерений;
    // этот запуск не измеряет ускорение заново и не выбирает шаг автоматически.
    std::puts("6/6 C++: index.ir -> skips-32.ir");
    std::fflush(stdout);
    ir::build_skips(files.index, files.skips, 32); // Использую ранее выбранный шаг; скорость здесь заново не измеряю.

    // Полностью проверяю индекс и совместимость связанных файлов до публикации.
    ir::Index checked;
    checked.load(files.index);
    checked.verify(); // Декодирую постинги и сверяю целостность перед публикацией набора.
    ir::open_coordinates(checked, files.positions);
    ir::open_texts(checked, texts, files.offsets);
    ir::open_skips(checked, files.skips);

    // Веб читает этот JSON и передаёт C++ пути к согласованным данным.
    // Маркер готовности появляется только после успешного окончания всех этапов.
    ir::File config;
    config.open(files.partial, "wb");
    std::fputs("{\n  \"lemmas\": ", config.fp);
    ir::json_string(config.fp, dictionary); // Поле lemmas для веба указывает именно на ЯЗЫКОВОЙ СЛОВАРЬ.
    std::fputs(",\n  \"positions\": ", config.fp);
    ir::json_string(config.fp, files.positions);
    std::fputs(",\n  \"texts\": ", config.fp);
    ir::json_string(config.fp, texts);
    std::fputs(",\n  \"text-offsets\": ", config.fp);
    ir::json_string(config.fp, files.offsets);
    std::fputs(",\n  \"skip-index\": ", config.fp);
    ir::json_string(config.fp, files.skips);
    std::fputs("\n}\n", config.fp);
    config.close();
    ir::replace_file(files.partial, files.marker); // Только теперь публикую маркер согласованного готового набора.
    std::printf("READY: %s; documents=%zu; verified=true\n", files.index, checked.docs.size);
}
void write(const char *path, const char *text) { // В демонстрации записываю маленькие реальные входные файлы.
    ir::File out;
    out.open(path, "wb");
    size_t n = std::strlen(text);
    if (std::fwrite(text, 1, n, out.fp) != n)
        ir::fail("Cannot write demo input");
    out.close();
}
// Я показываю реальную полную сборку на трёх документах, чтобы не ждать
// пересчёта миллиона статей. Ни один алгоритм в демонстрации не подменяется.
void demo() {
    auto stamp = std::chrono::high_resolution_clock::now().time_since_epoch().count();
    char folder[PATH_SIZE];
    std::snprintf(folder, sizeof folder, "build/lemma-index-demo/%lld",
                  static_cast<long long>(stamp));
    fresh_directory(folder);
    char tokens[PATH_SIZE], texts[PATH_SIZE], dictionary[PATH_SIZE], output[PATH_SIZE];
    join(tokens, folder, "tokens.tsv");
    join(texts, folder, "texts.tsv");
    join(dictionary, folder, "dictionary.tsv");
    join(output, folder, "output");
    write(dictionary, "компьютерами\tкомпьютер\n");
    const char *documents =
        "1\tкомпьютер исследует искусственный интеллект\tПервый документ\thttps://example.org/1\n"
        "2\tкомпьютерами изучают искусственный интеллект\tВторой документ\thttps://example.org/2\n"
        "3\tкомпьютер и интеллект\tТретий документ\thttps://example.org/3\n";
    write(tokens, documents);
    write(texts, documents);
    build_lemma_index(tokens, texts, dictionary, output, 1);
    Paths files(output);
    ir::Index index;
    index.load(files.index);
    uint32_t id;
    if (!index.vocabulary.find("компьютер", id))
        ir::fail("Demo: missing lemma");
    ir::Vec<ir::Posting> postings;
    index.read_postings(id, postings);
    if (postings.size != 3 || index.vocabulary.find("компьютерами", id))
        ir::fail("Demo: index not built from lemmas");
    // Координаты уже подключены при проверке конвейера; проверяю точные фразы.
    ir::Vec<uint32_t> phrase;
    ir::exact_phrase(index, "искусственный интеллект", phrase);
    if (phrase.size != 2)
        ir::fail("Demo: wrong phrase result");
    ir::Vec<uint32_t> absent;
    ir::exact_phrase(index, "искусственный неизвестнословоxyz интеллект", absent);
    if (absent.size)
        ir::fail("Demo: partial phrase accepted");
    std::puts("PASS: lemma computer has 3 postings; original wordform absent from term dictionary");
    std::puts("PASS: exact phrase has 2 documents; unknown phrase component gives 0");
    ir::SearchOptions options{};
    ir::search(index, "компьютерами", options, stdout);
    std::printf("DEMO_OUTPUT: %s\n", output);
}
size_t number(const char *s) { // Проверяю числовой лимит памяти из командной строки.
    if (!*s)
        ir::fail("Empty memory limit");
    size_t n = 0;
    for (; *s; ++s) {
        if (*s < '0' || *s > '9' || n > 4096)
            ir::fail("Invalid memory limit");
        n = n * 10 + size_t(*s - '0');
    }
    if (!n || n > 4096)
        ir::fail("memory-mb must be 1..4096");
    return n;
}
void usage() { // Печатаю варианты запуска; без параметров большой пересчёт не начинаю.
    std::puts("C++ lemma index builder\n"
              "  lemma_index_builder --demo\n"
              "  lemma_index_builder --tokens FILE --texts FILE --dictionary FILE --output-dir "
              "NEW_DIR [--memory-mb 64]\n"
              "Output directory must be new. This command does not run Python, benchmarks or "
              "report generation.");
}
} // namespace
int main(int argc, char **argv) { // Разбираю --demo либо пути к готовым входам и запускаю C++ конвейер.
    try {
#ifdef _WIN32
        SetConsoleOutputCP(CP_UTF8);
        ir::Utf8Arguments unicode;
        argc = int(unicode.values.size);
        argv = unicode.values.data;
#endif
        if (argc == 2 && !std::strcmp(argv[1], "--demo")) {
            demo();
            return 0;
        }
        if (argc == 1 || (argc == 2 && !std::strcmp(argv[1], "--help"))) {
            usage();
            return argc == 1 ? 1 : 0;
        }
        const char *tokens = nullptr, *texts = nullptr, *dictionary = nullptr, *folder = nullptr;
        size_t memory = 64;
        for (int i = 1; i < argc; ++i) {
            if (i + 1 >= argc)
                ir::fail("Missing option value: %s", argv[i]);
            const char *key = argv[i++], *value = argv[i];
            if (!std::strcmp(key, "--tokens"))
                tokens = value;
            else if (!std::strcmp(key, "--texts"))
                texts = value;
            else if (!std::strcmp(key, "--dictionary"))
                dictionary = value;
            else if (!std::strcmp(key, "--output-dir"))
                folder = value;
            else if (!std::strcmp(key, "--memory-mb"))
                memory = number(value);
            else
                ir::fail("Unknown option: %s", key);
        }
        if (!tokens || !texts || !dictionary || !folder)
            ir::fail("Required: --tokens --texts --dictionary --output-dir");
        build_lemma_index(tokens, texts, dictionary, folder, memory);
        return 0;
    } catch (const ir::Error &e) {
        std::fprintf(stderr, "ERROR: %s\n", e.message);
        return 1;
    }
}