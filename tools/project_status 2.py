"""Проверить файлы рабочего набора и состояние последних прогонов."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.project.build import EXE


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def main():
    for name in ("build/ir_engine" + EXE, "data/corpus/texts.tsv",
                 "data/lab11_index/index.ir", "data/advanced/index.search.json"):
        print("Есть" if (ROOT / name).is_file() else "Отсутствует", name)
    if (ROOT / "data/corpus/snapshot.json").exists():
        snapshot = read("data/corpus/snapshot.json")
        print("Документов в снимке", snapshot["documents"], snapshot["sources"])
    for name in ("results/pipeline.json", "results/advanced/pipeline.json"):
        if (ROOT / name).exists():
            print(name, read(name).get("current"))
    if (ROOT / "tests/results/summary.json").exists():
        runs = read("tests/results/summary.json")
        print("Групп автотестов пройдено", sum(r["exit_code"] == 0 for r in runs), "/", len(runs))


if __name__ == "__main__":
    main()
