import json,datetime as D,sys
from statistics import mean
sys.stdout.reconfigure(encoding='utf-8')
tr=json.load(open('data/morale_track.json',encoding='utf-8')); days=sorted(k for k in tr if len(k)==10); dt=D.date.fromisoformat
import re
T=[]
for l in open('data/events.jsonl',encoding='utf-8',errors='replace'):
    try:e=json.loads(l)
    except: continue
    t=str(e.get('text') or '')
    m=re.match(r"Игроку: Tell the press that you (?:are|think) (.*)",t)
    if m: T.append((e['game_date'],m[1]))
def snap(d,after,lo,hi):
    c=[k for k in days if (lo<=(dt(k)-dt(d)).days<=hi)]
    return (c[0] if after else c[-1]) if c else None
print('личные слова: сдвиг игрока минус сдвиг остальных')
for d,t in T:
    a=snap(d,False,-8,0); b=snap(d,True,1,10)
    if not a or not b: continue
    n=next((x for x in tr[a] if x.split() and x.split()[-1] in t),None)
    if not n or n not in tr[b]: continue
    oth=[tr[b][x]-tr[a][x] for x in tr[a] if x in tr[b] and x!=n]
    print(d,n.split()[-1],t[:42],tr[a][n],'→',tr[b][n],'остальные',round(mean(oth),1),'чистый',round(tr[b][n]-tr[a][n]-mean(oth),1))
M={}
for l in open('data/matches.jsonl',encoding='utf-8'):
    if l.strip(): m=json.loads(l); M[m['date']]=m
print('ключи матча',list(next(iter(M.values())))[:14],str(next(iter(M.values()))['players'][0])[:200])
G={}
for d,m in M.items():
    a=snap(d,False,-8,-1); b=snap(d,True,0,4)
    if not a or not b: continue
    b0=m.get('board') or []; gf=ga=None
    if len(b0)>=4: gf,ga=(b0[2],b0[3]) if 'Baran' in str(b0[0]) else (b0[3],b0[2])
    if gf is None:
        s=''; x=re.findall(r'\d+',s)
        if len(x)<2: continue
        gf,ga=map(int,x[:2])
    r='победа' if gf>ga else 'ничья' if gf==ga else 'поражение'
    P={p['name']:p.get('rating') for p in m['players']}
    for n in tr[a]:
        if n in tr[b]:
            q=P.get(n); k=(r,'не играл' if not q else 'оценка ≥7' if q>=7 else 'оценка ≤6')
            G.setdefault(k,[]).append(tr[b][n]-tr[a][n])
for k,v in sorted(G.items()): print(k,'n',len(v),'сдвиг %.2f'%mean(v))

print('сравнение с теми, с кем не говорили: та же мораль в начале')
base={}
said={(snap(d,False,-8,0),next((x for x in (tr[snap(d,False,-8,0)] if snap(d,False,-8,0) else {}) if x.split()[-1] in t),None)) for d,t in T}
for a in days:
    b=snap(a,True,1,10)
    if not b or b==a: continue
    for n,v in tr[a].items():
        if n in tr[b] and (a,n) not in said: base.setdefault(v,[]).append(tr[b][n]-v)
import statistics as S
net={'низкая 1–15':[], 'высокая 16–20':[]}
for d,t in T:
    if 'below' in t: continue
    a=snap(d,False,-8,0); b=snap(d,True,1,10)
    n=a and next((x for x in tr[a] if x.split()[-1] in t),None)
    if not a or not b or not n or n not in tr[b]: continue
    v=tr[a][n]; c=[x for w in range(v-1,v+2) for x in base.get(w,[])]
    net['низкая 1–15' if v<=15 else 'высокая 16–20'].append(tr[b][n]-v-mean(c))
for k,v in net.items():
    if len(v)>1: print(k,'n',len(v),'сверх обычного %+.1f ± %.1f'%(mean(v),S.stdev(v)/len(v)**.5),[round(x,1) for x in v])
print('обычный сдвиг по уровню морали',{v:(round(mean(x),1),len(x)) for v,x in sorted(base.items())})
