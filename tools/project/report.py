"""Сборка общего отчёта на основе проверенного снимка исторического корпуса."""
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


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def number(value):
    return f"{value:,}".replace(",", "~")


def check_measurements(body):
    # Скриншоты и ручные замеры относятся к одному экспорту.
    stats = load("results/project_stats.json")
    snapshot = ROOT / "data/corpus/snapshot.json"
    if snapshot.exists():
        data = load(snapshot)
        if (data["sha256"] != stats["snapshot_sha256"] or
                data["exported_at_utc"][:10] != stats["date"] or
                any(data[key] != stats[key] for key in ("sources", "documents", "text_bytes"))):
            raise ValueError("Экспорт изменился. Обновите результаты и иллюстрации для этого снимка.")

    sources = stats["sources"]
    if set(sources) != {"Русская Википедия", "Военное обозрение"} or sum(sources.values()) != stats["documents"]:
        raise ValueError("Состав источников не совпадает с историческим корпусом.")
    for label, count in (("Русская Википедия", sources["Русская Википедия"]),
                         ("«Военное обозрение»", sources["Военное обозрение"]),
                         ("Количество документов", stats["documents"])):
        if f"{label} & {number(count)} " not in body:
            raise ValueError("Обновите таблицу корпуса в исходнике отчёта. Изменилось поле " + label)

    raw = load("results/advanced/index.json")
    packed = load("results/advanced/verify.json")
    compression = load("results/advanced/compression.json")
    checks = load("results/advanced/acceptance.json")
    if (not compression["verified"] or not checks["lossless"] or
            not all(index["verified"] and index["documents"] == stats["documents"]
                    and index["tokens"] == stats["tokens"] for index in (raw, packed)) or
            (raw["bytes"], packed["bytes"]) != (compression["raw_bytes"], compression["compressed_bytes"])):
        raise ValueError("Показатели индексов и данные проверки сжатия расходятся.")
    sizes = f'Полный индекс & {raw["bytes"]/1e6:.3f} & {packed["bytes"]/1e6:.3f}'.replace(".", ",")
    if sizes not in body:
        raise ValueError("Размеры индексов изменились. Обновите раздел о сжатии и рисунок 17.")

    for name in re.findall(r"\\screenshot(?:\[[^]]+\])?\{([^}]+)\}", body):
        image = ROOT / "images/screenshots" / (name + ".png")
        if not image.is_file():
            raise FileNotFoundError(image)


def suite_counts():
    counts = {
        "linguistics_unit": len(load("tests_lr3_4/results/unit_results.json")["cases"]),
        "linguistics_cli": len(load("tests_lr3_4/results/test_results.json")["cases"]),
        "linguistics_contracts": len(load("tests_lr3_4/results/contracts.json")["cases"]),
        "zipf_cli": load("tests_lr7_13/results/zipf_test_results.json")["cases"],
        "search_cli": load("tests_lr7_13/results/test_results.json")["cases"],
    }
    for name, pattern in (("extensions_cpp", r"RESULT cases=(\d+)"), ("search_unit", r"RESULT cases=(\d+)"), ("web", r"Ran (\d+) tests"), ("stream", r"Ran (\d+) tests"), ("collection", r"Ran (\d+) tests"), ("extensions", r"Ran (\d+) tests")):
        match = re.search(pattern, (ROOT / "tests/results" / (name + ".txt")).read_text(encoding="utf-8"))
        if not match:
            raise ValueError("Не найдено число тестов: " + name)
        counts[name] = int(match[1])
    return counts


def generate():
    body = SOURCE.read_text(encoding="utf-8")
    check_measurements(body)
    groups = load("tests/results/summary.json")
    counts = suite_counts()
    if len(groups) != len(counts) or {item["group"] for item in groups} != counts.keys():
        raise ValueError("Набор групп не совпадает с протоколами тестов.")
    rows = []
    for item in groups:
        group = item["group"]
        if item["exit_code"] != 0:
            raise ValueError("Не пройдена группа тестов " + group)
        name = group.replace("_", r"\_")
        seconds = f'{item["seconds"]:.3f}'.replace(".", ",")
        rows.append(f"{name} & {counts[group]} & 0 & {seconds} " + r"\\\hline")
    before, rest = body.split("% BEGIN TEST RESULTS\n")
    _, after = rest.split("% END TEST RESULTS")
    return before + "% BEGIN TEST RESULTS\n" + "\n".join(rows) + "\n% END TEST RESULTS" + after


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
            (source.parent / "images").symlink_to(ROOT / "images", target_is_directory=True)
            compile_pdf(source)
            os.replace(source.with_suffix(".pdf"), ROOT / "report.pdf")
        os.replace(source, ROOT / "report.tex")
    print("Собран report.tex" if args.skip_pdf else "Собраны report.tex и report.pdf")


if __name__ == "__main__":
    main()
