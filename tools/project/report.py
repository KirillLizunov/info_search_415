"""Проверка протоколов и сборка единого отчёта из разделов LaTeX."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "report_infosearch_Lizunov_415.tex"
ASSETS = ROOT / "report_assets"
EVIDENCE = ASSETS / "evidence"


def load(path):
    return json.loads((EVIDENCE / path).read_text(encoding="utf-8"))


def number(value):
    return f"{value:,}".replace(",", "~")


def suite_counts():
    """Подсчёт успешных случаев по сохранённым журналам общего запуска."""
    counts = {}
    for entry in load("tests/summary.json"):
        group = entry["group"]
        log = (EVIDENCE / "tests" / (group + ".txt")).read_text(encoding="utf-8")
        if entry["exit_code"] or group in counts:
            raise ValueError(f"Ошибка запуска или повтор группы {group}")
        match = re.search(r"Ran (\d+) tests|(?:RESULT |CLI: )cases=(\d+)|итог: PASS=(\d+)", log, re.I)
        count = (int(next(n for n in match.groups() if n)) if match
                 else len(re.findall(r"^\[PASS\]", log, re.M)))
        if not count or re.search(r"fail(?:ures)?=[1-9]|^FAILED\b", log, re.M | re.I):
            raise ValueError(f"Проверьте журнал группы {group}")
        counts[group] = count
    return counts


def check_measurements(body):
    snapshot = load("snapshot.json")
    stats = load("project_stats.json")
    corpus = load("corpus.json")
    if not (snapshot["sha256"] == stats["snapshot_sha256"] == corpus["sha256"]
            and snapshot["documents"] == corpus["total"]["n"] == stats["documents"]
            and sum(snapshot["sources"].values()) == snapshot["documents"]
            and snapshot["text_bytes"] == sum(corpus["lengths"].values())):
        raise ValueError("Разные снимки корпуса в приложенных результатах.")
    for prefix, before, after in (("", "index_raw", "index_packed"),
                                  ("advanced/", "index", "verify")):
        compression = load(prefix + "compression.json")
        raw, packed = [load(prefix + name + ".json") for name in (before, after)]
        if not (compression["verified"] and all(
                i["verified"] and i["documents"] == snapshot["documents"]
                and i["tokens"] == stats["tokens"] for i in (raw, packed))
                and raw["bytes"] == compression["raw_bytes"]
                and packed["bytes"] == compression["compressed_bytes"]):
            raise ValueError("Расхождение характеристик индексов.")
        for index in (raw, packed):
            if number(index["bytes"]) not in body:
                raise ValueError("Не найден размер индекса в таблицах.")
    if not (load("benchmark.json")["lossless_equal"] and
            load("advanced/acceptance.json")["lossless"] and
            load("advanced/acceptance.json")["passed"] and
            load("position_bench.json")["positions_checked"] == stats["tokens"]):
        raise ValueError("Проверьте результаты сравнения индексов.")
    for key, result in load("zipf.json").items():
        if result["n"] != stats["tokens"] or result["v"] != stats["unique_" + key]:
            raise ValueError(f"Ошибка в частотах ЛР5 для {key}")
    counts = suite_counts()
    if len(counts) != 11 or rf"\textbf{{{sum(counts.values())}}}" not in body:
        raise ValueError("Число тестов не совпало со сводной таблицей.")
    for name in re.findall(r"\\chart(?:\[[^]]+\])?\{([^}]+)\}", body):
        figure = ASSETS / "figures" / (name + ".pdf")
        if not figure.is_file():
            raise FileNotFoundError(figure)


def generate():
    # Отдельный report.tex редактируется одним файлом, все графики остаются в figures.
    def include(match):
        return (ROOT / (match[1] + ".tex")).read_text(encoding="utf-8")
    body = re.sub(r"^\\input\{(report_assets/[^}]+)\}$", include,
                  SOURCE.read_text(encoding="utf-8"), flags=re.M)
    check_measurements(body)
    return body


def compile_pdf(source):
    xelatex = shutil.which("xelatex")
    tectonic = shutil.which("tectonic")
    if xelatex:
        for _ in range(3):
            subprocess.run([xelatex, "-interaction=nonstopmode", "-halt-on-error",
                            "-output-directory=" + str(source.parent), str(source)], cwd=ROOT, check=True)
    elif tectonic:
        subprocess.run([tectonic, "--outdir", str(source.parent), str(source)], cwd=ROOT, check=True)
    else:
        raise SystemExit("Для сборки PDF нужен XeLaTeX или Tectonic. Для получения TeX укажите --skip-pdf.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-pdf", action="store_true")
    args = parser.parse_args()
    body = generate()
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        source = Path(folder) / "report.tex"
        source.write_text(body, encoding="utf-8")
        if not args.skip_pdf:
            # Tectonic ищет относительные пути от каталога входного файла.
            shutil.copytree(ASSETS / "figures", source.parent / "report_assets" / "figures")
            compile_pdf(source)
            os.replace(source.with_suffix(".pdf"), ROOT / "report.pdf")
        os.replace(source, ROOT / "report.tex")
    print("Собран report.tex" if args.skip_pdf else "Собраны report.tex и report.pdf")


if __name__ == "__main__":
    main()
