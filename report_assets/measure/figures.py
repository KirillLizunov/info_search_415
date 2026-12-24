"""Векторные рисунки. По умолчанию используются таблицы опубликованного замера."""
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
from pathlib import Path
import numpy as np
import csv,json,sys
home=Path(__file__).resolve().parents[1]
src=Path(sys.argv[1]) if len(sys.argv)>1 else home/'evidence'
out=home/'figures'
out.mkdir(exist_ok=True)
def load(name):return json.loads((src/(name+'.json')).read_text())
def csvrows(name):return list(csv.DictReader((src/(name+'.csv')).open(encoding='utf-8-sig')))
def formatnum(n,dec=0):return f'{n:,.{dec}f}'.replace(',',' ').replace('.',',')
plum, sage, ink = '#674573', '#5D9882', '#37313D'
plt.rcParams.update({'axes.prop_cycle':plt.cycler(color=[plum,sage]),
    'axes.spines.right':False,'axes.spines.top':False,'axes.spines.left':False,
    'legend.frameon':False,'legend.handlelength':1.7,'legend.columnspacing':1.6,
    'axes.labelcolor':ink,'text.color':ink,'xtick.color':ink,'ytick.color':ink,
    'xtick.major.size':0,'ytick.major.size':0,'xtick.major.pad':5,'ytick.major.pad':5,
    'xtick.minor.visible':False,'ytick.minor.visible':False,'font.size':9.2,'axes.linewidth':.6,'legend.fontsize':8.6,'font.family':'DejaVu Sans',
    'axes.axisbelow':True,'grid.alpha':.85,'pdf.fonttype':42,'axes.labelpad':6,'axes.edgecolor':'#ADA4B3',
    'grid.color':'#DED9E1','xtick.labelsize':8.4,'ytick.labelsize':8.4,'legend.framealpha':.95})
def new(height=3):
    fig,ax=plt.subplots(figsize=(7.1,height),layout='constrained')
    ax.grid(axis='y',linewidth=.65)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda x,pos:f'{x:g}'.replace('.',',')))
    return ax
def save(name):
    plt.savefig(out/(name+'.pdf'),metadata={'CreationDate':None})
    if name=='zipf':plt.savefig(out/'zipf.png',dpi=240)
    plt.close()
def bars(labels,y,z,legend,axis,h=2.9):
    a=new(h);x=np.arange(len(y))
    a.bar(x-.17,y,.30,label=legend[0]);a.bar(x+.17,z,.30,label=legend[1])
    a.set_xticks(x,labels);a.set_ylabel(axis)
    a.set_ylim(0,max(max(y),max(z))*1.28)
    a.legend(ncol=2,loc='upper center')
    return a
groups=load('corpus')['groups']
a=bars(['до 499','500–999','1 000–1 999','2 000–4 999','от 5 000'],groups['wiki']['bins'],groups['topwar']['bins'],['Русская Википедия','Военное обозрение'],'Документы',3.2)
a.set_xlabel('Длина статьи, слов')
a.yaxis.set_major_formatter(FuncFormatter(lambda x,pos:formatnum(x)))
for v in a.containers:
    a.bar_label(v,labels=[formatnum(y) for y in v.datavalues],padding=2,fontsize=7.6)
save('corpus')
z=load('zipf')
a=new(3.92)
for key,title in [('tokens','Словоформы'),('stems','Основы')]:
    x,y=np.loadtxt(src/('curve_'+key+'.csv'),skiprows=1,delimiter=',',unpack=True)
    a.loglog(x,y,lw=1.65,label=title)
c=z['tokens']['const'];x=np.array([1,z['tokens']['v']])
a.loglog(x,c/x,color=ink,ls=(0,(4,3)),lw=1.1,label='Закон Ципфа для словоформ, C/r')
a.grid(True,which='major',linewidth=.6)
a.minorticks_off()
a.set(xlabel='Ранг по убыванию частоты',ylabel='Число вхождений в корпусе')
a.legend(loc='upper right')
save('zipf')
if (src/'benchmark_summary.csv').is_file():
    r=csvrows('benchmark_summary');a=new(2.85)
    x=[float(i['input_kib']) for i in r];y=[float(i['median_seconds']) for i in r]
    a.plot(x,y,'o-',lw=1.65,ms=5.8,markeredgecolor='white',markeredgewidth=1.1)
    a.set_xticks(x,[formatnum(round(j)) for j in x])
    a.set(xlabel='Объём текста, КиБ',ylabel='Время, с',ylim=(0,1.18*max(y)))
    for xx,yy in zip(x,y):a.annotate(formatnum(yy,4),(xx,yy),xytext=(0,6),textcoords='offset points',ha='center',fontsize=8)
    save('token_time')
b=load('boolean_lemma')['rows'];c=load('boolean_stem')['rows']
ix=[1,6,15,5]
a=bars([b[j]['query'] for j in ix],[c[j]['median'] for j in ix],[b[j]['median'] for j in ix],['Основы','Леммы'],'Медиана, мс')
a.set_xticks(range(4),['Бородинское\nсражение','британские\nколонии','история && музей','гражданские\nвойны'])
save('boolean')
if (src/'benchmark.json').is_file():
    bench=load('benchmark')['posting_passes']
    def times(key):return [np.median([v['groups'][k]['seconds']*1000 for v in bench[key]]) for k in ('all','rare','medium','frequent')]
    bars(['Все','DF ≤ 2','3 ≤ DF ≤ 100','DF > 100'],times('raw'),times('packed'),['Пары uint32','Variable Byte'],'Обход списков, мс')
    save('compression')
if (src/'skip_benchmark.json').is_file():
    r=load('skip_benchmark')
    y=[np.mean([row['seconds']*1000 for row in r['baseline'][j:j+5]]) for j in (0,5)]
    for v in r['variants']:y.extend([v['train_seconds']*1000,v['test_seconds']*1000])
    bars(['Без прыжков','Шаг 32','Шаг 128','Корень из DF'],y[::2],y[1::2],['Выбор шага','Проверка'],'Средняя медиана, мс')
    save('skips')
a=new(2.62);ts=load('titles')
for i,col,tag in [(0,plum,'Русская Википедия'),(1,sage,'Военное обозрение')]:
    x=np.arange(1+24*i,25+24*i)
    y=[1/t['ranked'] if t['ranked'] else 0 for t in ts[i*24:i*24+24]]
    a.vlines(x,0,y,color=col,alpha=.6,lw=.9)
    a.scatter(x,y,color=col,s=17,marker="o" if not i else "D",label=tag)
a.set(xlabel='Номер запроса по фрагменту заголовка',ylabel='Обратный ранг в топ-10',xlim=(0,49),ylim=(-.06,1.12))
a.axvline(24.5,lw=.7,ls='--',color='#ADA4B3')
a.legend(loc='upper right')
save('titles')
s=load('snippets')['rows'];n=load('without_snippets')['rows']
bars(['Куликовская\nбитва','Бородино &&\nНаполеон','знамя\nПобеды','британские\nколонии','оборона\nМосквы','военный\nфлот'],[a['median'] for a in n],[a['median'] for a in s],['Без фрагментов','Со сниппетами'],'Медиана, мс')
save('snippets')
