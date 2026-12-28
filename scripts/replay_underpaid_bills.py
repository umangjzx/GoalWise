"""Why did change 1 still underpay some affordable bills in the engine test? (diagnostic, changes nothing)

    python scripts/replay_underpaid_bills.py      # a few minutes

Replays the three distinct decisions behind the six affordable bills that strategy B paid short (docs/engine-test-results.md),
as run, with an almost exact solve, and with no shortfall limit on the goals still to come.
"""
import os,sys; sys.path[:0]=[os.getcwd(),os.path.join(os.getcwd(),'scripts')]
import warnings,logging; warnings.filterwarnings('ignore')
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import numpy as np
class Stop(Exception): pass
def job(a):
    h,s,d,kk,label=a
    logging.disable(logging.CRITICAL)
    from pathlib import Path
    from src.backtest import run as bt
    from src.backtest.engine import draw_event_years, run_path
    from src.model.io import load_case
    from src.data.lifetable import read_life_table
    from src.data.config import resolve
    bt._init(); c=bt._G['cfg']; L=read_life_table(resolve(c,c['lifetable']['csv']),'total',c['lifetable']['max_age'])
    hh,goals,par=load_case(Path(f'data/inputs/households_enginetest/{h}.yaml'),L); bt._G.update(hh=hh,goals=goals,params=par)
    ev=draw_event_years(goals,10,np.random.default_rng(s*1000+d)); pol=bt.make_policy(dict(kind='sp',name='B',prior_weight=.5,due_now_strict=True,retry_time_limit=180.)); dec,plan=pol.decide,pol._plan_goals
    out={}
    def f(ctx):
        if ctx.k==kk:
            if label=='tight gap': pol.kw.update(mip_gap=1e-4,time_limit=90)
            if label=='no limit on later goals': pol._plan_goals=lambda c:[replace(g,cvar_limit=1.0) if g.high_priority and not (g.type.value=='FIXED' and g.year==0) else g for g in plan(c)]
        r=dec(ctx)
        if ctx.k==kk: out.update(pay={k:round(v,4) for k,v in r.pay.items()}); raise Stop
        return r
    pol.decide=f
    try: run_path(bt._G['R'],s,10,hh,goals,pol,ev,par.tax)
    except Stop: pass
    return a,out,'relaxed',pol.relaxed,'fail',pol.failures
if __name__=='__main__':
    J=[(h,s,d,k,l) for h,s,d,k in (('h01',2009,0,5),('h10',2012,0,2),('h10',2012,2,2)) for l in ('as run','tight gap','no limit on later goals')]
    with ProcessPoolExecutor(8) as ex:
        for r in ex.map(job,J,chunksize=1): print(*r,flush=True)
