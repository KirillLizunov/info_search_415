"""Независимая сверка точных цитат простым проходом по tokens.tsv."""
import json,re
from pathlib import Path
p=Path('measure')
f=json.loads((p/'phrases.json').read_text())['rows'][:17]
phrases=[(' '+item['query'][1:-1].lower()+' ').encode() for item in f]
counts=[dict(query=item['query'],docs=0,hits=0) for item in f]
window=[0,0]
with open('data/corpus/tokens.tsv','rb') as src:
    for row in src:
        tokens=b' '+row.split(b'\t',2)[1]+b' '
        for phrase,item in zip(phrases,counts):
            j=tokens.find(phrase)
            if j<0:continue
            item['docs']+=1
            while j>=0:
                item['hits']+=1
                j=tokens.find(phrase,j+1)
        if ' куликовская '.encode() in tokens:
            words=tokens.decode().split()
            match=sum('битва' in words[i+1:i+6] for i,t in enumerate(words) if t=='куликовская')
            window[0]+=bool(match)
            window[1]+=match
for a,b in zip(counts,f):assert a['docs']==b['hits'],(a,b)
(p/'phrase_check.json').write_text(json.dumps(dict(phrases=counts,window5=window),ensure_ascii=False,indent=2))
print(counts,window)
