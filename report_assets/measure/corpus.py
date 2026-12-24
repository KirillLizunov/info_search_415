"""Запуск из корня проекта после выгрузки. Вход — только texts.tsv."""
from collections import Counter
import json, hashlib, re, statistics
from pathlib import Path
import math
out = Path("measure")
out.mkdir(exist_ok=True)
manifest=json.loads(Path("data/corpus/snapshot.json").read_text())
groups = {"wiki":[], "topwar":[]}
titles = {key:[] for key in groups}
lengths = Counter()
samples=[]
ids=set()
urls=set()
bodies=set()
digest=hashlib.sha256()
with open("data/corpus/texts.tsv","rb") as f:
    for row in f:
        digest.update(row)
        idx,txt,title,url=row[:-1].split(b"\t")
        key='wiki' if b'ru.wikipedia.org/' in url else 'topwar'
        assert (key=='wiki' or b'topwar.ru/' in url) and idx not in ids
        ids.add(idx)
        urls.add(url)
        bodies.add(hashlib.sha256(txt).digest())
        words=len(txt.decode().split())
        groups[key].append(words)
        lengths[key]+=len(txt)
        title=title.decode()
        parts=re.findall('[а-яё]{4,}',title.lower())
        if len(parts)>=3:
            titles[key].append(dict(id=idx.decode(),title=title,query=" ".join(parts[:3])))
        if idx in [b"1",b"100",b"50000",b"138584"]:
            samples.append([idx.decode(), title, len(txt),words])
assert digest.hexdigest()==manifest['sha256']
full=groups['wiki']+groups['topwar']
def stats(w):
    return dict(n=len(w),words=sum(w),min=min(w),max=max(w),mean=statistics.mean(w),
                median=statistics.median(w),long=sum(n>=2000 for n in w),
                bins=[sum(a<=n<b for n in w) for a,b in [(0,500),(500,1000),(1000,2000),(2000,5000),(5000,math.inf)]])
d=dict(sha256=digest.hexdigest(),urls=len(urls),text_hashes=len(bodies),lengths=lengths,samples=samples,
       groups={k:stats(v) for k,v in groups.items()},total=stats(full),
       eligible={k:len(v) for k,v in titles.items()})
print(json.dumps(d,ensure_ascii=False,indent=2))
(out/'corpus.json').write_text(json.dumps(d,ensure_ascii=False,indent=2))
# Фиксированный набор из середины каждого из 24 интервалов по порядку экспорта.
cases=[dict(source=k,**v[(2*i+1)*len(v)//48]) for k,v in titles.items() for i in range(24)]
(out/'targets.json').write_text(json.dumps(cases,ensure_ascii=False,indent=2))

