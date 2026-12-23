# Моя задача в этом файле — показать настоящие словарные формы на понятных примерах.
# Я читаю части файла так: Создаю небольшой вход, запускаю C++ lemmatize с большим словарём, сравниваю формы и печатаю PASS.
# Связанные команды и структура проекта: README.md.

"""Короткая демонстрация настоящего словаря OpenCorpora через C++ CLI."""
import argparse
import json
from pathlib import Path
import subprocess
from tools.project.build import ROOT


# На маленьком временном TSV показать реальные леммы C++ без загрузки полного индекса.
# Запускаю реальную лемматизацию с OpenCorpora, проверяю каждую пару по ожидаемой форме и печатаю PASS только после сравнения.
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--engine',type=Path,default=ROOT/'build/ir_engine')
    args=p.parse_args()
    folder=ROOT/'build/lemma_demo'
    folder.mkdir(exist_ok=True)
    source=folder/'tokens.tsv'
    output=folder/'lemmas.tsv'
    words=['отряд', 'отрядами', 'полками', 'лодки', 'лодками', 'знамёна', '0255', 'Т-34', 'GPS', 'неизвестнословоxyz']
    expected=['отряд', 'отряд', 'полк', 'лодка', 'лодка', 'знамя', '0255', 'Т-34', 'GPS', 'неизвестнословоxyz']
    source.write_text('1\t'+' '.join(words)+'\tКонтрольный пример\t\n',encoding='utf-8')
    result=subprocess.run([str(args.engine),'lemmatize','--input',str(source),'--output',str(output),
                          '--dictionary',str(ROOT/'data/morphology/lemmas.tsv')],cwd=ROOT,capture_output=True,encoding='utf-8',check=True)
    actual=output.read_text(encoding='utf-8').split('\t')[1].split()
    if actual!=expected:
        raise RuntimeError('Словарный пример не совпал: '+repr(actual))
    pairs=[{'token':word,'lemma':lemma} for word,lemma in zip(words,actual)]
    report={'source':'data/morphology/provenance.json','pairs':pairs,'counts':json.loads(result.stdout),'passed':True}
    target=ROOT/'results/advanced/lemma_examples.json'
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    for pair in pairs:
        print(pair['token'],'->',pair['lemma'])
    print('PASS: словарные формы, идентификаторы и неизвестное слово')


if __name__=='__main__':
    main()
