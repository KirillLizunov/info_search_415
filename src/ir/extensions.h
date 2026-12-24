// Моя задача в этом файле — объявить интерфейс новых поисковых возможностей.
// Я читаю части файла так: load_lemmas/lemma — морфология; open_coordinates/exact_phrase — цитаты; open_texts/snippet_json — контекст.
// Связанные команды и структура проекта: README.md.

// ЛР4 (леммы), ЛР10 (координаты), ЛР12 (прыжки), ЛР14 (сниппеты).
// Собственные контейнеры; принятый формат index.ir остаётся совместимым.
#pragma once
#include "engine.h"
namespace ir {
// Эти этапы вызываю напрямую из самостоятельного C++ конвейера.
void lemmatize_stream(const char *input, const char *output, const char *dictionary); // Из токенов и языкового словаря получаю документный TSV лемм.
void build_coordinates(const char *input, const char *base, const char *output); // Из исходных токенов и индекса получаю позиции слов для цитат.
void build_offsets(const char *input, const char *base, const char *output); // Из исходных текстов и индекса получаю смещения статей.
void load_lemmas(const char *path); // Загружаю языковой словарь в свою хеш-таблицу.
const char *lemma(const char *token); // неизвестное слово сохраняется
bool has_lemmas(); // Проверяю, включён ли словарный режим нормализации.
int extension_command(int argc, char **argv); // -1: обычная команда движка
void open_coordinates(Index &index, const char *path); // Подключаю координаты и проверяю их связь с документами.
void open_texts(Index &index, const char *texts, const char *offsets); // Подключаю корпус и таблицу смещений для сниппетов.
bool has_coordinates();
void proximity(Index &index, const Vec<uint32_t> &terms, const Vec<uint32_t> &coverage,
               Vec<double> &bonus);
struct PhraseMatch { uint32_t start, length; };
struct SnippetToken { size_t start, end, term; };
void snippet_tokens(Index &index, const char *text, const Vec<uint32_t> &query, Vec<SnippetToken> &out);
void exact_phrase(Index &index, const char *phrase, Vec<uint32_t> &out, Vec<PhraseMatch> *positions = nullptr); // Возвращаю документы с полной последовательностью соседних токенов.
void snippet_json(Index &index, uint32_t doc, const Vec<uint32_t> &query, PhraseMatch phrase, FILE *out); // Возвращаю исходный фрагмент и признаки совпадений, а не готовый HTML.
extern bool use_skips;
extern uint64_t query_comparisons, query_jumps;
} // namespace ir
