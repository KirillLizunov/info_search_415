"""Проверка полных ответов независимым проходом по текстам лемм."""
import json, subprocess, hashlib
from pathlib import Path
terms='бородино наполеон пехота кавалерия танк самолет фронт архив музей выставка история рейхстаг бородинский сражение куликовский битва в и'.split()
post={term:set() for term in terms}
keys={term.encode():post[term] for term in terms}
docs=set()
with open('data/advanced/lemmas.tsv','rb') as f:
    for row in f:
        ident, words, _ = row.split(b'\t',2)
        ident=ident.decode()
        docs.add(ident)
        for word in keys.keys() & set(words.split()):
            keys[word].add(ident)
assert len(docs)==138209
b,n,p,k,t,s,f,a,m,v,h,r,bs,sr,ku,bi,pre,con=[post[key] for key in terms]
cases={
    'Бородино':b,
    'Бородинское сражение':bs & sr,
    'Куликовская битва':ku & bi,
    'Бородино && Наполеон':b & n,
    'пехота || кавалерия':p | k,
    'танк !самолёт':t - s,
    '(танк || самолёт) && фронт':(t | s) & f,
    'история && музей':h & m,
    '(архив || музей) && !выставка':(a | m) - v,
    'рейхстаг':r,
    '(в || и) && !(архив && музей)':(pre | con) - (a & m),
}
cmd=['build/ir_engine','search','--index','data/advanced/index.ir','--lemmas','data/morphology/lemmas.tsv','--limit','150000','--no-skips']
answers=subprocess.check_output(cmd,input=('\n'.join(cases)+'\n').encode()).splitlines()
assert len(answers)==len(cases)
out=[]
for (query, expected),raw in zip(cases.items(), answers):
    result=json.loads(raw)
    actual=[r['id'] for r in result['results']]
    assert result['query']==query and sorted(expected)==actual and len(expected)==result['count'],(query,len(expected),len(actual))
    out.append(dict(query=query,documents=len(actual),first=actual[:3],passed=True,ids_sha256=hashlib.sha256('\n'.join(actual).encode()).hexdigest()))
Path('measure/boolean_check.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
print('Проверено полных ответов',len(out))
