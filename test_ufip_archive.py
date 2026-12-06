"""Branch-only integration audit, using exact archived C3 station inputs.
The intentionally altered quotation is confined to the comparison arm.
No network call to UFIP and no published-history write is performed here.
"""
import json,shutil,sys
from datetime import date
from pathlib import Path
import ufip_continuity as u

def main(folder):
    archive=next(p.parent.parent for p in Path(folder).rglob('sources/rotterdam_gazole_observed.csv'))
    target=date.fromisoformat(json.loads((archive/'result.json').read_text())['target'])
    original=json.loads((archive/'result.json').read_text())
    assert original['validated'] and original['applied']
    assert target==date(2026,12,5)
    before=(u.ROOT/'data/current.json').read_bytes()
    run='archivedcrossing'
    src=u.ROOT/'sources/runs'/run; out=u.ROOT/'outputs/runs'/run
    shutil.copytree(archive/'sources',src)
    shutil.copytree(archive/'outputs',out)
    raw=(src/'rotterdam_gazole_observed.csv').read_text()
    actual=u.package(raw,target,'run47634102139attempt1')
    assert actual['sha256']=='8961254c884b73f1d047bbbdb4a6e9e5af222f2d125903ad8a6370d8aea97e89'
    synthetic=u.verify_cache(actual)
    synthetic.loc[synthetic.date==date(2026,11,30),'rotterdam_eur_l']=.1
    old=u.package(synthetic.to_csv(index=False,lineterminator='\n'),target,'SIMULATED-THRESHOLD-CROSSING')
    u.dump(out/'ufip_previous.json',old);u.dump(out/'ufip_selected.json',actual)
    try:
        u.audit(run,target)
        report=json.loads((out/'ufip_replay.json').read_text())
        assert report['mode']=='compared' and report['alert'] and not report['historical_rewrite'],report
        # Independent audit of the archived trace predicts exactly 59 flips per engine.
        assert report['regional']['eligibility_changes']==59 and report['territorial']['eligibility_changes']==59,report
        assert (u.ROOT/'data/current.json').read_bytes()==before
        print('ARCHIVED R2 CROSSING AUDIT:',json.dumps(report))
    finally:
        destination=u.ROOT/'automation-artifacts'/run;destination.mkdir(parents=True,exist_ok=True)
        for file in out.glob('ufip_*'):
            shutil.copyfile(file,destination/file.name)

if __name__=='__main__':main(sys.argv[1])
