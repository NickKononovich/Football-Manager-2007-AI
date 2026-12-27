import random, math
R=random.Random(7)
def rnd(n):
    n=int(n); return R.randrange(n) if n>0 else 0
# scales (no modifiers)
s100=lambda a:2*a+8            # flag 0x100
s1010=lambda a:(4*a+37)/3      # Finishing/LongShots/Composure/Heading(FA4)
sphy=lambda a:0.75*a+14.6      # Pace/Acc/Agi/Bal/Str
sjump=lambda a:0.75*a+4.6
sgkagi=lambda a:(0.75*5*a+21)/2
def bf4(T,P):  # steady-state ball control /100
    m=sum(rnd(T+5)*rnd(T+5) for _ in range(200))/200
    b=2*(m-P); b=500+(b-500)/10 if b>500 else b
    return b/100
N=40000
def shot(att,d,P0):
    S=int(s1010(att['Fin'])); Cm=int(s1010(att['Comp'])); B=bf4(int(s100(att['Tech'])),P0)
    ok=0; errs=0
    for _ in range(N):
        P=P0; C=rnd(max(2,Cm+2)); Q=rnd(S); E0=min(30,20+P/10)
        if C==0: Q=rnd(Q)
        elif C>15:
            Q+=(C-15)//3; E0*=2/3; c=3*d/max(2,10+C-10)
            if P>c: P=c+(P-c)/((C-12)/2)
        r=20+rnd(20); E=E0-(S-r) if S>r else E0
        E=max(E,min(P,100)/10)
        if C!=0 and P>50: P=50+(P-50)/4
        if rnd(P)<Q+C and P>E: P=E+(P-E)/(C+1)
        X=B-P+Q
        err=min(max(E-X,0),E)*0.65
        h=min(rnd(err),(d+2*max(0,d-150))/10)
        sub=h/2 if d<=200 else max(0,h/2-(d-200)/max(1,Q))
        A=max(0,err-sub)
        dev=R.uniform(-A-1,A); lim=max(5,(40-(S+Q)/2)/2); dev=max(-lim,min(lim,dev))
        out=math.degrees(math.atan(10/d)); inn=math.degrees(math.atan(70/d))
        ok+= (dev<=out) if R.random()<0.5 else (-dev<=inn) if False else (abs(dev)<=out if R.random()<0.5 else (dev>=-out and dev<=inn))
        errs+=err
    return ok/N, errs/N
def passing(att,L,P0,power,key='Pass',tol=15):
    Ps=int(s100(att[key])); Cm=int(s1010(att['Comp'])); Cc=int(s100(att['Conc'])); B=bf4(int(s100(att['Tech'])),P0)
    if key=='Cross': power=(4*Ps+400+600)/2
    ok=0; es=0
    for _ in range(N):
        P=P0; Cr=rnd(max(2,Cm+2)); Co=rnd(Cc+2); Rr=rnd(Ps)
        if P<=Cr and Co!=0: Rr=Rr+rnd(max(Rr+1,Ps)-Rr)
        M=min(30,20+P/(Cr/2+10)); E=max(0,P-Cr)
        Q=B-E/4+Rr-max(0,(power-200)/20)
        e=min(max(M-Q,0),M); e=max(min(e,L/20+E/2),L/10-Ps-20)
        if Rr<2: e+=min(e/2,400/(25*(Rr+1)))
        if Co!=0 and (E==0 or Cr!=0) and (Rr!=0 or (Cc>20 and Cr>E)): e/=2
        th=math.degrees(math.atan(tol/L)); ok+= 1 if e<=2*th else 2*th/e; es+=e
    return ok/N, es/N
def dribble(att,dfn,Dpos=19.6,dist=20):
    D=int(s100(att['Drib'])); Pp=int(s100(dfn['Pos'])); An=int(s100(dfn['Ant']))
    w=0
    for _ in range(N):
        Rr=rnd(D+2)*rnd(D+2)/10; V=dist+Dpos*rnd(Pp+10)*rnd(An+2)/20
        w+= V<Rr
    return w/N
def tackle(me,own):
    Tk=int(s100(me['Tack'])); Sm=sphy(me['Str']); So=sphy(own['Str']); Bo=sphy(own['Bal']); Ag=sphy(me['Agi']); Dt=0.8*me['Det']+3.6
    w=0
    for _ in range(N):
        a=R.uniform(0,120); a2=a*a/90 if a<90 else a
        D=rnd(6)+(max(0,So-Sm-a2+45)/2 if a<45 else 0)
        dr=rnd(Dt+2); x=dr*Ag/75; x= x if x<=5 else (5+(x-5)/2 if x<=10 else 7.5+(x-10)/4); T=10+x
        if D>T: continue
        sc=20*(rnd(Tk+2)-D)+0-100*0 - rnd(So+2)*rnd(Bo+2)*rnd(D)/10
        w+= rnd(500)<sc
    return w/N
def keeper(g,z_high=0.5):
    Rf=int(s100(g['Ref'])); Ag=int(sgkagi(g['Agi'])); J=int(sjump(g['Jump'])); H=int(s100(g['Hand']))
    reach=0; hold=0
    for _ in range(N):
        Rc=0.65*(rnd(Ag)+rnd(Rf+2)); dist=R.uniform(0,40); T0=40; tp=max(T0/5,T0-2*rnd(Rf+2))
        hp=0
        if R.random()<z_high: hp=max(0,2*22-25-rnd(Rf+2)-rnd(J+2))
        need=dist+tp+hp
        if Rc>=need:
            reach+=1
            q=Rc-(tp+hp)/2+3*rnd(H+2)-(5*5*(tp+hp)/10)/(rnd(H+2)+1)
            hold+= q>60
    return reach/N, hold/N
def aerial(me,op):
    Jm=sjump(me['Jump']); Jo=sjump(op['Jump']); w=0
    for _ in range(N):
        dm=R.uniform(0,20); do=R.uniform(0,20)
        rm=(Jm-0+2)/4+20; ro=(Jo+2)/4+20
        vm=dm-Jm-R.uniform(-10,10)-rm; vo=do-Jo-R.uniform(-10,10)-ro
        w+= vm<vo
    return w/N
def firsttouch(att,hi=0.4):
    F=int(s100(att['FT'])); T=int(s100(att['Tech'])); w=0
    for _ in range(N):
        h= R.uniform(5,25) if R.random()<hi else 0; v=R.uniform(200,700)
        if T*T/2 >= (h+1)*v/5 and R.random()<0.5: w+=1; continue
        d=R.uniform(0,30)+max(0,(v-400)/75)**2; d=max(d/5,d-rnd(F+5))
        w+= rnd(F*F)-d*d>=0
    return w/N
def penalty(att):
    v=int(1.6*att['Pen']+16); good=0
    for _ in range(N):
        r=rnd(v); Q= rnd(v) if r==0 else v//2+rnd(v//2)
        if rnd(10)<Q: good+= (Q>=40-0)*1.0 + (Q<40)*0.75
        else: good+=0.5
    return good/N
def fkshot(att):
    v=(4*att['FK']+18)/5; v=2*v-10 if v>10 else v
    return v
base={k:13 for k in ['Fin','LS','Comp','Tech','Pass','Conc','Cross','Drib','Pos','Ant','Tack','Str','Bal','Agi','Det','Ref','Jump','Hand','FT','Pen','FK']}
def deriv(fn,keys,*a,**kw):
    out={}
    b=fn(dict(base),*a,**kw)
    for k in keys:
        up=dict(base); up[k]=15; dn=dict(base); dn[k]=11
        u=fn(up,*a,**kw); d=fn(dn,*a,**kw)
        if isinstance(u,tuple): out[k]=tuple(round((x-y)/4,4) for x,y in zip(u,d))
        else: out[k]=round((u-d)/4,4)
    return b,out
#print('shot_close d120 P70', deriv(shot,['Fin','Comp','Tech'],120,70))
sl=lambda att,d,P: shot(dict(att,Fin=att['LS']),d,P)
#print('shot_long d250 P30', deriv(sl,['LS','Comp','Tech'],250,30))
#print('pass_short', deriv(passing,['Pass','Comp','Conc','Tech'],150,30,250))
#print('pass_long', deriv(passing,['Pass','Comp','Conc','Tech'],350,40,450,tol=25))
#print('cross', deriv(passing,['Cross','Comp','Conc','Tech'],300,20,0,key='Cross',tol=25))
def drb(att): return dribble(att,att)
#print('dribble vs CB', deriv(drb,['Drib','Pos','Ant']))
def drbm(att): return dribble(att,att,Dpos=8)
#print('dribble vs mid', deriv(drbm,['Drib','Pos','Ant']))
def tk(att): return tackle(att,att)
#print('tackle', deriv(tk,['Tack','Str','Bal','Agi','Det']))
#print('keeper', deriv(keeper,['Ref','Agi','Jump','Hand']))
def ae(att): return aerial(att,dict(base))
#print('aerial', deriv(ae,['Jump']))
#print('firsttouch', deriv(firsttouch,['FT','Tech']))
#print('penalty', deriv(penalty,['Pen']))
print('---fix')
def tk2(att): return tackle(att,dict(base))
print('tackle me', deriv(tk2,['Tack','Str','Agi','Det']))
def tk3(att): return tackle(dict(base),att)
print('tackle owner', deriv(tk3,['Str','Bal']))
