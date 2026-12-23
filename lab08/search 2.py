"""Поиск из терминала по индексу, который использует веб-интерфейс."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.project.build import EXE


def default_index():
    advanced = ROOT / "data/advanced/index.ir"
    if advanced.with_suffix(".search.json").is_file():
        return advanced
    return ROOT / "data/lab11_index/index.ir"


def search_command(executable, index):
    index = Path(index).resolve()
    command = [str(executable), "search", "--index", str(index)]
    settings = index.with_suffix(".search.json")
    if settings.is_file():
        config = json.loads(settings.read_text(encoding="utf-8"))
        for key in ("lemmas", "positions", "texts", "text-offsets", "skip-index"):
            if key in config:
                command.extend(["--" + key, str(ROOT / config[key])])
    return command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", nargs="?", help="Запрос в кавычках. Без аргумента — по запросу на строку stdin.")
    parser.add_argument("--ranked", action="store_true", help="Упорядочить по TF-IDF")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--index", type=Path, default=default_index())
    args = parser.parse_args()
    if args.limit < 0 or args.offset < 0:
        parser.error("--limit и --offset должны быть неотрицательными")
    command = search_command(ROOT / ("build/ir_engine" + EXE), args.index)
    command += ["--limit", str(args.limit), "--offset", str(args.offset)]
    if args.ranked:
        command.append("--ranked")
    if args.query is not None:
        command += ["--query", args.query]
    return subprocess.run(command, cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
