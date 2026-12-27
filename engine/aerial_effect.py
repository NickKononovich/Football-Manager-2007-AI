"""Даёт ли прыжок наших ЦЗ и нападающих удары и голы (с поправкой на разницу уровня). Повторять при 50+ матчах."""
import json,glob,sys,struct
import numpy as np
sys.path[:0]=['auto','engine','fmhook']   # запуск из fmmod; sys.stdout.reconfigure(encoding='utf-8')
import fmmem as M, rating as R, scout as SC
M.attach(); gd=R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
ms=[]
for p in sorted(glob.glob('data/match_live/2*.json')):
    m=json.load(open(p,encoding='utf-8'))
    if 'crash' not in p and m['frames'] and m['frames'][-1]['min']>=80: ms.append(m)
need={r[0] for m in ms for s in m['frames'][0]['rows'] for r in s}; J={};CA={}
for pv in SC.all_players():
    u=struct.unpack('<i',M.mem(pv+0xEC,4))[0]
    if u in need:
        try: a=R.ES.read_player(pv,gd)['attrs']; J[u]=(a.get('Jumping',0),a.get('Pace',0)); CA[u]=struct.unpack('<h',M.mem(pv+0x14,2))[0]
        except Exception: pass
rows=[]
for m in ms:
    F={n:i for i,n in enumerate(m['fields'])};us=m['us'];E=m['frames'][-1]['rows']
    x=lambda s,a,b,d,k=None:[ (d[r[0]] if k is None else d[r[0]][k]) for r in E[s][a:b] if r[0] in d]
    if len(x(1-us,0,11,CA))<7 or len(x(us,9,11,J))<2 or len(x(us,3,5,J))<2: continue
    t=lambda s,k:sum((r[F[k]] or 0) for r in E[s])
    rows.append([np.mean(x(us,0,11,CA))-np.mean(x(1-us,0,11,CA)),np.mean(x(us,9,11,J,0)),np.mean(x(us,3,5,J,0)),np.mean(x(us,9,11,CA)),np.mean(x(us,5,9,J,0)),
        t(us,'shots')-t(1-us,'shots'),E and m['frames'][-1]['score'][us]-m['frames'][-1]['score'][1-us]])
A=np.array(rows,float);n=len(A);print('матчей',n)
names=['разница уровня','прыжок нападающих','прыжок ЦЗ','уровень нападающих','прыжок полузащиты']
for j,y in ((5,'удары'),(6,'голы')):
    print(y,{names[i]:round(float(np.corrcoef(A[:,i],A[:,j])[0,1]),2) for i in range(5)})
    Z=np.hstack([np.ones((n,1)),A[:,:4]]);b=np.linalg.lstsq(Z,A[:,j],rcond=None)[0];e=A[:,j]-Z@b;se=np.sqrt(np.diag(np.linalg.pinv(Z.T@Z))*(e@e)/(n-5))
    print('  вместе:',{names[i]:f'{b[i+1]:+.2f} ± {se[i+1]:.2f}' for i in range(4)})
