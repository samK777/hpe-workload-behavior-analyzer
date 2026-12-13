"""Hyperparameter search for member1_rl_bandits.py. Uses seeds 500000+, separate from the study seeds."""
import itertools, json, time, numpy as np, pandas as pd
import member1_rl_bandits as c
scen, _ = c.load_scen(None)
w=c.World(scen)
base={"ucb":{"c":0.3},"ts":{"s":0.2},"eps":{"eps":0.1},"q":{"alpha":0.3,"decay":0.97},"linucb":{"alpha":0.1,"lam":1.0},"lints":{"v":0.1,"lam":1.0}}
TS=500000
def regA(name,P,S=4):
    r=c.run_A_all(w,name,P,S,100,seed0=TS)
    return float(np.mean([[w.T["J"][r["rec"][i,s,-1],i]-w.jstar[i] for s in range(S)] for i in range(w.n)]))
def regB(name,P,S=3):
    return float(np.mean([c.run_stream(w,name,P,np.arange(18),np.arange(18),1800,TS+s)[1][-1] for s in range(S)]))
best={}
grids={"ucb":("ucb",{"c":[0.03,0.1,0.3,1.0]}),"ts":("ts",{"s":[0.05,0.1,0.2,0.4]}),"eps":("eps",{"eps":[0.05,0.1,0.2,0.3]}),
       "q":("q",{"alpha":[0.1,0.3,0.5],"decay":[0.9,0.95,0.98]})}
out={}
for key,(nm,g) in grids.items():
    ks=list(g); rows=[]
    for vals in itertools.product(*[g[k] for k in ks]):
        P={**base,key:dict(zip(ks,vals))}
        rows.append((regA(nm,P),dict(zip(ks,vals))))
    rows.sort(key=lambda x:x[0]); out[key]=rows; print("A",key,[(round(a,3),b) for a,b in rows[:3]],"worst",round(rows[-1][0],3),flush=True)
    base[key]=rows[0][1]
gB={"linucb":("linucb",{"alpha":[0.01,0.03,0.1,0.3],"lam":[0.1,1.0,10.0]}),"lints":("lints",{"v":[0.03,0.1,0.3],"lam":[1.0,10.0]})}
for key,(nm,g) in gB.items():
    ks=list(g); rows=[]
    for vals in itertools.product(*[g[k] for k in ks]):
        P={**base,key:dict(zip(ks,vals))}
        rows.append((regB(nm,P),dict(zip(ks,vals))))
    rows.sort(key=lambda x:x[0]); print("B",key,[(round(a,3),b) for a,b in rows[:3]],"worst",round(rows[-1][0],3),flush=True)
    base[key]=rows[0][1]
# pooled q / pooled ucb reuse A params but check q alpha for pooled
rows=[]
for al in [0.1,0.3,0.5]:
    for dec in [0.97,0.99,0.995]:
        P={**base,"q":{"alpha":al,"decay":dec}}; rows.append((regB("q_pooled",P),{"alpha":al,"decay":dec}))
rows.sort(key=lambda x:x[0]); print("B q_pooled",[(round(a,3),b) for a,b in rows[:3]])
base["q_pooled"]=rows[0][1]
json.dump(base,open("tuned_params.json","w"),indent=1); print(base)
