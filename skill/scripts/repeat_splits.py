"""Repeat the few-endings experiment on five new random splits. Run it in the folder with lexique383.tsv."""
import json
import lab,numpy as np; from pathlib import Path; from collections import Counter; from concurrent.futures import ProcessPoolExecutor
def run(seed):
    n,_=lab.load(Path('lexique383.tsv')); fam=sorted({r['word'].replace('-',' ').split()[-1] for r in n}); rng=np.random.default_rng(1000+seed)
    hid=set(np.array(fam)[rng.permutation(len(fam))[:len(fam)//5]]); 
    tr=[r for r in n if r['word'].replace('-',' ').split()[-1] not in hid]; un=[r for r in n if r['word'].replace('-',' ').split()[-1] in hid]
    sz=Counter(e for r in tr for e in lab.endings(r['word'])); pick={}; now={r['word']:(0,'m') for r in tr}; res={}
    def acc(): return round(100*np.mean([next((pick[e] for e in reversed(lab.endings(r['word'])) if e in pick),'m')==r['y'] for r in un]),1)
    for k in range(1,21):
        g=Counter()
        for r in tr:
            L,s=now[r['word']]
            for e in lab.endings(r['word']):
                if len(e)>L and sz[e]>=30:
                    for y in 'mf': g[e,y]+=(y==r['y'])-(s==r['y'])
        e,y=max(g,key=g.get); pick[e]=y
        for r in tr:
            if r['word'].endswith(e) and len(e)>now[r['word']][0]: now[r['word']]=(len(e),y)
        if k in(5,10,20): res[k]=acc()
    f=np.array([r['freq'] for r in un]); top=np.argsort(-f,kind='stable')[:len(un)//10]; ok=lab.gender_right(lab.Logistic('spelling').fit(tr,seed),un); c=np.zeros(len(un),bool); c[top]=1
    return {"seed":seed,"unseen":len(un),"acc":res,"first5":[f"-{e} {y}" for e,y in list(pick.items())[:5]],"common":round(100*ok[c].mean(),1),"rare":round(100*ok[~c].mean(),1)}
if __name__=="__main__":
    with ProcessPoolExecutor(4) as p: r=list(p.map(run,range(5)))
    json.dump(r,open('repeat-splits.json','w'),ensure_ascii=False,indent=1); [print(x) for x in r]
