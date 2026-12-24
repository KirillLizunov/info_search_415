"""Повторный анализ всех частот ЛР5, включая хвост распределения."""
import numpy as np
from pathlib import Path
import json,csv,math
p=Path("measure")
p.mkdir(exist_ok=True)
report={}
for key in ('tokens','stems'):
    folder=Path("lab05/results")/key
    meta=json.loads((folder/"stats.json").read_text())
    v=meta["unique_terms"]
    freq=np.empty(v,dtype=np.int64)
    examples={}
    nchar=0
    with open(folder/"freq.txt",encoding="utf-8") as f:
        for i,line in enumerate(f,1):
            count,word=line.rstrip('\n').split(' ',1)
            freq[i-1]=int(count)
            nchar+=len(word)
            if i in [1,2,3,5,10,20,50,100,200,500,1000,10000,100000,1000000,v]:
                examples[i]=word
    assert v==i and np.all(freq[1:]<=freq[:-1]) and freq[-1]>0 and freq.sum()==meta["total_terms"]
    const=freq.sum()/np.sum(1/np.arange(1,v+1,dtype=float))
    ranks=np.arange(10,10001)
    x=np.log(ranks)
    y=np.log(freq[ranks-1])
    slope,intercept=np.polyfit(x,y,1)
    r2=1-((y-intercept-slope*x)**2).sum()/((y-y.mean())**2).sum()
    report[key]=dict(v=v,n=int(freq.sum()),mean_word=nchar/v,ones=int((freq==1).sum()),first=int(freq[0]),
        const=const,slope=slope,r2=r2,intercept=intercept,points={r:[w,int(freq[r-1]),const/r] for r,w in examples.items()})
    # Все первые 1000 рангов, логарифмическая сетка и границы каждой ступеньки.
    changes=np.flatnonzero(freq[:-1]!=freq[1:])
    ix=np.unique(np.r_[np.arange(1000),np.geomspace(1,v,900).astype(int)-1,changes,changes+1,v-1])
    with open(p/('curve_'+key+'.csv'),'w') as f:
        f.write('rank,cf\n')
        for j in ix:f.write(f'{j+1},{freq[j]}\n')
(p/'zipf.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))
print(json.dumps(report,ensure_ascii=False))
