"""Вывод фактических результатов проекта для иллюстраций отчёта."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def corpus():
    data = read("data/corpus/snapshot.json")
    print("СНИМОК КОРПУСА", data["exported_at_utc"][:10])
    print(f"Документов       {data['documents']:,}".replace(",", " "))
    print(f"Текст UTF-8      {data['text_bytes']/1e9:.3f} ГБ")
    print(f"Источников       {len(data['sources'])}\n")
    for source, count in data["sources"].items():
        print(f"{source:<23}{count:>8,}".replace(",", " "))


def words(stemming):
    sample = "Ночью отряд занял мост. Утром отряды покинули мост."
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        inputs = work / "texts"
        inputs.mkdir()
        (inputs / "1.txt").write_text(sample, encoding="utf-8")
        tokens = work / "tokens" / "1.tokens"
        stats = subprocess.check_output(
            [ROOT / "build/labs_3_5/tokenization", inputs, tokens.parent, ROOT / "lab03/abbrevs.txt"],
            text=True, encoding="utf-8")
        items = tokens.read_text(encoding="utf-8").splitlines()
        if not stemming:
            print("ИСХОДНЫЙ ТЕКСТ", sample, sep="\n")
            print(stats)
            print("ТОКЕНЫ", *items, sep="\n")
            return
        stems = work / "1.stems"
        subprocess.run([ROOT / "build/labs_3_5/stemming", tokens, stems], check=True)
        print(f"{'СЛОВОФОРМА':<18}ОСНОВА")
        for token, stem in zip(items, stems.read_text(encoding="utf-8").splitlines(), strict=True):
            print(f"{token:<18}{stem}")


def compression():
    data = read("results/advanced/compression.json")
    check = read("results/advanced/acceptance.json")
    raw = (ROOT / "data/advanced/raw.ir").stat().st_size
    packed = (ROOT / "data/advanced/index.ir").stat().st_size
    if (raw, packed) != (data["raw_bytes"], data["compressed_bytes"]):
        raise SystemExit("Размеры индексов изменились после измерения.")
    print("СЖАТИЕ ИНДЕКСА ЛЕММ")
    print(f"До сжатия         {raw/1e6:8.3f} МБ")
    print(f"После сжатия      {packed/1e6:8.3f} МБ")
    print(f"Экономия места    {100*(1-packed/raw):8.2f} %")
    print(f"Уменьшение        {raw/packed:8.2f} раза")
    print("Проверено полных выдач:", check["full_result_lists"])
    print("Сохранение выдачи:", "PASS" if check["lossless"] and data["verified"] else "FAIL")


def skips():
    data = read("results/advanced/skip_benchmark.json")
    with (ROOT / "data/advanced/index.ir").open("rb") as index:
        if hashlib.sha256(index.read(96)).hexdigest() != data["index_header_sha256"]:
            raise SystemExit("Индекс изменился после измерения.")
    print("ПРЫЖКИ ПО ИНДЕКСУ")
    print("Шаг, выбранный на обучении:", data["chosen_step"])
    print(f"Ускорение на обучении: {data['train_speedup']:.3f} раза")
    print(f"Ускорение на проверке: {data['test_speedup']:.3f} раза\n")
    print(f"{'Шаг':<13}{'Обучение, мс':>15}{'Проверка, мс':>16}")
    for v in data["variants"]:
        step = str(v["step"] or "корень из DF")
        print(f"{step:<13}{v['train_seconds']*1000:15.3f}{v['test_seconds']*1000:16.3f}")


def tests():
    groups = read("tests/results/summary.json")
    print("РЕЗУЛЬТАТЫ АВТОТЕСТОВ")
    print(f"{'Группа':<24}{'Код':>5}{'Время, с':>12}")
    for row in groups:
        print(f"{row['group']:<24}{row['exit_code']:>5}{row['seconds']:12.3f}")
    print("\nУспешных групп:", sum(r["exit_code"] == 0 for r in groups), "из", len(groups))


if __name__ == "__main__":
    commands = {3: corpus, 10: lambda: words(False), 11: lambda: words(True),
                17: compression, 18: skips, 21: tests}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("figure", type=int, choices=commands)
    commands[parser.parse_args().figure]()
