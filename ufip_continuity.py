"""C3-only UFIP continuity. No publication or changes to reliability rules.
The previous validated observations are retained, never fabricated or relabelled.
A retrospective replay uses exactly the same station inputs in both arms.
"""
from pathlib import Path
from datetime import date
import argparse, csv, hashlib, io, json, math, os, shutil, subprocess, sys
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT/'engine/profile1/scripts'))
from fetch_ufip import fetch_rotterdam_with_retries, fetch_rotterdam_gazole, expand_daily

CONTRACT = 'UFIP Rotterdam Gazole EUR/L Thomson-Reuters 5-day moving average'
MAX_LAG_DAYS = 10
ATTEMPTS = 4
DELAY = 30
START = date(2026,1,1)
COLS = ['date','rotterdam_eur_l']
CALIBRATION = {'2026-04-03','2026-04-06','2026-04-07','2026-05-20','2026-05-21',
               '2026-05-22','2026-05-29','2026-06-01','2026-06-02'}

def digest(raw):
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()

def observations(raw, target):
    reader=csv.DictReader(io.StringIO(raw))
    if reader.fieldnames != COLS:
        raise ValueError('UFIP cache: unexpected columns')
    rows=[]; previous=None
    for row in reader:
        if None in row or None in row.values():
            raise ValueError('UFIP cache: malformed row')
        d=date.fromisoformat(row['date']); v=float(row[COLS[1]])
        if (previous is not None and d<=previous) or not START<=d<=target or not math.isfinite(v) or not .05<=v<=5:
            raise ValueError('UFIP cache: invalid date, order or value')
        rows.append((d,v)); previous=d
    if not rows or rows[0][0]!=START or not CALIBRATION.issubset({d.isoformat() for d,_ in rows}):
        raise ValueError('UFIP: incomplete calibration history')
    return pd.DataFrame(rows,columns=COLS)

def package(raw, target, run):
    frame=observations(raw,target)
    return {'version':1,'contract':CONTRACT,'validated_target':target.isoformat(),
            'validated_run':run,'last_observed':frame.date.iloc[-1].isoformat(),
            'sha256':digest(raw),'csv':raw}

def verify_cache(cache):
    if cache.get('version')!=1 or cache.get('contract')!=CONTRACT or digest(cache['csv'])!=cache['sha256']:
        raise ValueError('UFIP cache: contract or checksum mismatch')
    validated=date.fromisoformat(cache['validated_target'])
    if not cache.get('validated_run'):
        raise ValueError('UFIP cache: missing provenance')
    frame=observations(cache['csv'],validated)
    if cache['last_observed']!=frame.date.iloc[-1].isoformat():
        raise ValueError('UFIP cache: inconsistent last observation')
    return frame

def check_lag(frame,target):
    lag=(target-frame.date.iloc[-1]).days
    if not 0<=lag<=MAX_LAG_DAYS:
        raise ValueError(f'UFIP lag {lag} days outside 0..{MAX_LAG_DAYS}')
    return lag

def temporary(exc):
    # Explicit changes of unit, provider or moving-average semantics and
    # invalid exports are NOT eligible for fallback. Missing section is
    # ambiguous and only permits bounded reuse of an already validated series.
    if isinstance(exc,(requests.Timeout,requests.ConnectionError)):
        return True
    if isinstance(exc,requests.HTTPError):
        return exc.response is not None and (exc.response.status_code==429 or 500<=exc.response.status_code<=599)
    if isinstance(exc,RuntimeError):
        return str(exc)=='UFIP source contract changed: Rotterdam quotation section not found' or (
            str(exc)=='UFIP source contract unavailable after browser-header retry; first=UFIP source contract changed: Rotterdam quotation section not found; retry=UFIP source contract changed: Rotterdam quotation section not found')
    return False

def select(target,run,previous,fetcher=fetch_rotterdam_gazole,sleeper=None):
    if previous is not None:
        old=verify_cache(previous)
    errors=[]
    def attempt(start,end):
        try:
            return fetcher(start,end)
        except Exception as exc:
            errors.append(exc)
            raise
    opts={'attempts':ATTEMPTS,'delay_seconds':DELAY,'fetcher':attempt}
    if sleeper is not None: opts['sleeper']=sleeper
    try:
        frame=fetch_rotterdam_with_retries(START,target,**opts)
    except (RuntimeError,ValueError,requests.RequestException):
        if previous is None or not errors or not all(temporary(e) for e in errors):
            raise
        if date.fromisoformat(previous['validated_target'])>target:
            raise ValueError('UFIP cache cannot be used for an earlier target')
        check_lag(old,target)
        return old,previous,'cache', [str(e) for e in errors]
    raw=frame.to_csv(index=False,lineterminator='\n')
    new=package(raw,target,run)
    frame=verify_cache(new)
    check_lag(frame,target)
    if previous is not None and date.fromisoformat(previous['validated_target'])<=target:
        # A partial export must not silently erase any previously observed date.
        if not set(old.date).issubset(set(frame.date)):
            raise ValueError('UFIP fresh export lost previously observed dates')
    return frame,new,'fresh',[str(e) for e in errors]

def write_series(src,frame,target):
    frame.to_csv(src/'rotterdam_gazole_observed.csv',index=False)
    expand_daily(frame,START,target).to_csv(src/'rotterdam_gazole_daily.csv',index=False)

def dump(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf8')

def collect(run,target,reference=False):
    src=ROOT/'sources/runs'/run; out=ROOT/'outputs/runs'/run
    src.mkdir(parents=True,exist_ok=True);out.mkdir(parents=True,exist_ok=True)
    path=ROOT/'data/ufip_cache.json'
    previous=json.loads(path.read_text(encoding='utf8')) if path.exists() else None
    if previous is not None: dump(out/'ufip_previous.json',previous)
    try:
        if reference:
            from ufip_reference import select_reference
            frame,new,mode,errors,provenance=select_reference(target,run,previous)
        else:
            frame,new,mode,errors=select(target,run,previous)
            provenance={}
        write_series(src,frame,target)
        dump(out/'ufip_selected.json',new)
        report={'mode':mode,'last_observed':new['last_observed'],'lag_days':check_lag(frame,target),
                'validated_run':new['validated_run'],'sha256':new['sha256'],'errors':errors,**provenance}
        dump(out/'ufip_status.json',report)
        # Still only in staging. Promotion is done by daily_refresh after validation.
        if mode=='fresh': dump(path,new)
        print('UFIP continuity:',json.dumps(report,ensure_ascii=False))
        if mode=='cache':
            print('::warning title=C3 UFIP::Source unavailable; bounded validated cache used')
    except Exception as exc:
        dump(out/'ufip_status.json',{'mode':'blocked','error':str(exc)})
        raise

def station_changes(before,after,filename,keys,flag,last,outfile):
    cols=keys+['price','source_timestamp',flag,'reason']
    def read(folder):
        frame=pd.read_csv(folder/filename,usecols=cols,dtype={k:str for k in keys})
        return frame[frame.date<=last]
    a=read(before); b=read(after)
    if a.duplicated(keys).any() or b.duplicated(keys).any():
        raise ValueError('Duplicate station key in UFIP audit')
    joined=a.merge(b,on=keys,how='outer',suffixes=('_before','_after'),indicator=True,validate='one_to_one')
    if not joined['_merge'].eq('both').all():
        raise ValueError('Different station populations in UFIP-only replay')
    for col in ('price','source_timestamp'):
        x,y=joined[col+'_before'],joined[col+'_after']
        if not (x.eq(y)|(x.isna()&y.isna())).all():
            raise ValueError('Different station inputs in UFIP-only replay')
    changed=joined[flag+'_before'].ne(joined[flag+'_after'])
    reasons=joined.reason_before.ne(joined.reason_after)
    joined.loc[changed|reasons].drop(columns='_merge').to_csv(outfile,index=False)
    return {'compared':len(joined),'eligibility_changes':int(changed.sum()),'reason_changes':int(reasons.sum())}

def metric_changes(before,after,last,out):
    a=pd.read_csv(before/'regions.csv'); b=pd.read_csv(after/'regions.csv')
    keys=['date','region','fuel']; a=a[a.date<=last]; b=b[b.date<=last]
    j=a.merge(b,on=keys,how='outer',suffixes=('_before','_after'),indicator=True,validate='one_to_one')
    if not j['_merge'].eq('both').all(): raise ValueError('Different regional keys in UFIP audit')
    for field in ('ttc','ht'): j[field+'_delta_cents']=100*(j[field+'_after']-j[field+'_before'])
    changed=j[j[['ttc_delta_cents','ht_delta_cents']].abs().max(axis=1)>1e-8]
    changed.to_csv(out/'ufip_regional_impacts.csv',index=False)
    ga=json.loads((before/'gaps.json').read_text());gb=json.loads((after/'gaps.json').read_text())
    rows=[];count=0
    for fuel,scopes in ga.items():
        for scope,series in scopes.items():
            x={r['date']:r for r in series if r['date']<=last}
            y={r['date']:r for r in gb[fuel][scope] if r['date']<=last}
            if x.keys()!=y.keys(): raise ValueError('Different territorial keys in UFIP audit')
            for d in x:
                count+=1
                if x[d]!=y[d]:
                    rows.append({'date':d,'fuel':fuel,'scope':scope,'before':x[d],'after':y[d]})
    dump(out/'ufip_gap_impacts.json',rows)
    return {'regional_points_compared':len(j),'regional_points_changed':len(changed),
            'gap_points_compared':count,'gap_points_changed':len(rows)}

def audit(run,target):
    out=ROOT/'outputs/runs'/run; src=ROOT/'sources/runs'/run
    oldpath=out/'ufip_previous.json'
    new=json.loads((out/'ufip_selected.json').read_text())
    report={'historical_rewrite':False,'mode':'not_needed','new_sha256':new['sha256']}
    if not oldpath.exists():
        report['mode']='initial_cache_no_comparison';dump(out/'ufip_replay.json',report);return
    old=json.loads(oldpath.read_text());oldframe=verify_cache(old);newframe=verify_cache(new)
    report['old_sha256']=old['sha256']
    if oldframe.equals(newframe):
        dump(out/'ufip_replay.json',report);return
    last=json.loads((ROOT/'data/current.json').read_text())['end']
    # Audit previous versus newly observed series across all previously published
    # days, including historical calibrations and phase thresholds.
    if date.fromisoformat(old['validated_target'])>target:
        report['mode']='earlier_dry_run_no_comparison';dump(out/'ufip_replay.json',report);return
    alt=run+'ufipbefore'; alt_src=ROOT/'sources/runs'/alt; alt_out=ROOT/'outputs/runs'/alt
    if alt_src.exists() or alt_out.exists(): raise ValueError('UFIP replay directory already exists')
    try:
        shutil.copytree(src,alt_src)
        write_series(alt_src,oldframe,target)
        alt_out.mkdir(parents=True)
        shutil.copyfile(out/'brand_refresh.json',alt_out/'brand_refresh.json')
        env=dict(os.environ);env['PYTHONDONTWRITEBYTECODE']='1'
        for script in ('run_regions.py','run_territories.py'):
            subprocess.run([sys.executable,'-B',str(ROOT/script),'--run',alt,'--end',target.isoformat()],check=True,env=env)
        for folder in (alt_out,out):
            engine=json.loads((folder/'territorial_audit.json').read_text())['engine']
            if engine.get('r2_errors') or engine.get('r2_unavailable'):
                raise ValueError('UFIP replay: R2 unavailable')
        report.update(mode='compared',through=last,
            regional=station_changes(alt_out,out,'regional_stations.csv.gz',['date','region','station_id','fuel'],'eligible',last,out/'ufip_regional_decisions.csv'),
            territorial=station_changes(alt_out,out,'territorial_stations.csv.gz',['date','department','station_id','fuel'],'eligible_publication',last,out/'ufip_territorial_decisions.csv'),
            metrics=metric_changes(alt_out,out,last,out))
        report['alert']=any(report[k]['eligibility_changes'] or report[k]['reason_changes'] for k in ('regional','territorial')) or bool(report['metrics']['regional_points_changed'] or report['metrics']['gap_points_changed'])
        dump(out/'ufip_replay.json',report)
        if report['alert']: print('::warning title=C3 UFIP::Historical R2 replay differs; review archived report; historical values unchanged')
    except Exception as exc:
        report.update(mode='blocked',error=str(exc));dump(out/'ufip_replay.json',report);raise
    finally:
        for folder in (alt_src,alt_out,ROOT/'runtime/runs'/alt):
            if folder.exists(): shutil.rmtree(folder)
    print('UFIP retrospective audit:',json.dumps(report,ensure_ascii=False))

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['collect','audit'])
    p.add_argument('--run',required=True);p.add_argument('--start',required=True);p.add_argument('--end',required=True)
    p.add_argument('--reference',action='store_true',help='Experimental read-only C1 reference collection')
    a=p.parse_args()
    if a.reference and a.action!='collect': p.error('--reference is only valid for collect')
    if not a.run.isalnum() or date.fromisoformat(a.start)!=START: raise ValueError('Invalid UFIP run or calibration start')
    if a.action=='collect': collect(a.run,date.fromisoformat(a.end),reference=a.reference)
    else: audit(a.run,date.fromisoformat(a.end))

if __name__=='__main__': main()
