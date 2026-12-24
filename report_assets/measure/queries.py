"""Пакеты к собранному ir_engine. Запуск из корня проекта после corpus.py."""
from pathlib import Path
import json, csv, statistics as stats, math, sys, subprocess, struct
from hashlib import sha256
p=Path("measure")
base=Path(sys.argv[1]) if len(sys.argv)>1 else Path('.')
sys.path.insert(0,str(Path.cwd()))
from lab13.evaluate import metrics
def dump(key,value):
    (p/(key+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2))
def search(req,limit=0,mode='lemma',snippets=False,pos=False):
    ind={'stem':'lab11_index/index.ir','lemma':'advanced/index.ir','raw':'advanced/raw.ir'}[mode]
    args=['build/ir_engine','search','--index',base/'data'/ind,'--limit',str(limit),'--protocol','--profile','--no-skips']
    if mode!='stem':
        args+=['--lemmas',base/'data/morphology/lemmas.tsv']
        if pos:args+=['--positions',base/'data/advanced/positions.ir']
        if snippets:args+=['--texts',base/'data/corpus/texts.tsv','--text-offsets',base/'data/advanced/texts.offsets']
    lines=''.join(f"{r}\t0\t{q}\n" for r,q in req)
    out=subprocess.run(args,input=lines,text=True,capture_output=True,check=True)
    rows=[json.loads(line) for line in out.stdout.splitlines()]
    assert len(rows)==len(req)
    for (_,q),row in zip(req,rows):
        assert q==row['query'] and 'error' not in row,row
        assert len(row['results'])==min(limit,row['count'])
    return rows

def bench(qs,repeats,name,**kwargs):
    rows=search(qs*(repeats+1),**kwargs)
    results=[]
    for i,(r,q) in enumerate(qs):
        copies=rows[i::len(qs)]
        assert all((a['count'],a['results'])==(copies[0]['count'],copies[0]['results']) for a in copies)
        ms=[a['search_seconds']*1000 for a in copies[1:]]
        results.append(dict(query=q,mode=r,hits=copies[0]['count'],ms=ms,median=stats.median(ms),top=copies[0]['results']))
    values=[v for row in results for v in row['ms']]
    allrows=dict(mean=stats.mean(values),p50=stats.median(values),p95=sorted(values)[math.ceil(.95*len(values))-1],
                 maximum=max(values),runs=len(values),rows=results)
    dump(name,allrows)
    print(name,allrows['p50'],flush=True)
    return results

q=['Бородино','Бородинское сражение','Куликовская битва','война 1812 года','Тридцатилетняя война','гражданские войны','британские колонии',
   'Бородино && Наполеон','пехота || кавалерия','танк !самолёт','(танк || самолёт) && фронт','(флот || эскадра) !корабль','оборона && (Москва || Ленинград)',
   'Сталинград','подвиг','история && музей','(архив || музей) && !выставка','!несуществующийтермин',
   '(в || и) && !(архив && музей)','1812 год','Суворов','рейхстаг','военный флот','Брестская крепость','Т-34','Гагарин || Циолковский','армия && флот']
phrases=['Куликовская битва','битва Куликовская','Куликовской битве','Бородинское сражение','Великая Отечественная война','Красная армия','Вторая мировая война','во время','на фронте','Советский Союз','в в','Брестская крепость','Куликовская неизвестнословоxyz битва','Отечественная война','военно-морской флот','оборона Москвы','1812 года']
bools=[('boolean',v) for v in q]
ranked=[('ranked',v) for v in q[:8]+['Бородинское && сражение','Куликовская && битва','оборона Москвы']]
stem=bench(bools,10,'boolean_stem',mode='stem')
raw=bench(bools,10,'boolean_raw',mode='raw')
lemma=bench(bools,10,'boolean_lemma')
assert [r['hits'] for r in raw]==[r['hits'] for r in lemma]
bench(ranked,5,'ranked')
bench([('boolean','"'+v+'"') for v in phrases]+[('boolean','"Куликовская битва" && Донской'),('boolean','"Куликовская битва" !Донской')],5,'phrases',pos=True)
dump("top",search(bools+ranked,5))
short=[('ranked',s) for s in ['Куликовская битва','Бородино && Наполеон','знамя Победы','британские колонии','оборона Москвы','военный флот']]
no=bench(short,5,'without_snippets',limit=5)
yes=bench(short,5,'snippets',limit=5,snippets=True)
for a,b in zip(no,yes):
    assert a['hits']==b['hits']
    for d,e in zip(a['top'],b['top']):
        assert all(e[k]==v for k,v in d.items())
        assert len(''.join(i['text'] for i in e['snippet_parts']))<=280
targets=json.loads((p/'targets.json').read_text())
cases=[(m,' || '.join(t['query'].split())) for t in targets for m in ['boolean','ranked']]
rows=search(cases,10)
for i,t in enumerate(targets):
    assert rows[2*i]['count']==rows[2*i+1]['count']
    t['count']=rows[2*i]['count']
    for j,key in enumerate(['boolean','ranked']):
        result=rows[2*i+j]['results']
        t[key]=next((k for k,d in enumerate(result,1) if d['id']==t['id']),0)
        t[key+'_first']=result[0]['title'] if result else ''
dump("titles",targets)
# Полная выдача с измерением позиций внутри размеченного набора.
with open("lab04/review_10000/review_10000.csv",encoding='utf-8-sig') as file:
    labels={}
    for d in csv.DictReader(file):
        labels.setdefault(d['query'],{})[d['doc_id']]=int(d['relevant'])
evalqs=[(r,' || '.join(q.split())) for q in labels for r in ['boolean','ranked']]
summary=[]
for mode in ('raw','lemma'):
    scores=search(evalqs,1000000,mode)
    for (r,query),row in zip(evalqs,scores):
        pool=labels[query.replace(' || ',' ')]
        ids=[d['id'] for d in row['results'] if d['id'] in pool]
        summary.append(dict(query=query,mode=mode,ranking=r,ids=ids,metrics=[metrics(ids,pool,k) for k in (1,3,5)]))
        if mode=='lemma':assert summary[-1]['ids']==summary[-5]['ids']
dump('lemma_relevance',summary)
print('Completed',flush=True)
