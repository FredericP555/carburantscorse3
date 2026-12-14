"""Manual, independent C3 refresh. No deployment, scheduling or upstream writes."""
from pathlib import Path
import argparse,os,subprocess,sys
ROOT=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser();p.add_argument('--run',required=True);p.add_argument('--end',required=True);p.add_argument('--collect',action='store_true');p.add_argument('--ufip-reference',action='store_true');a=p.parse_args()
    if a.ufip_reference and not a.collect:p.error('--ufip-reference requires --collect')
    env=dict(os.environ)
    env['PYTHONPATH']=os.pathsep.join(filter(None,[str(ROOT/'dependencies'),env.get('PYTHONPATH')]))
    env['PYTHONDONTWRITEBYTECODE']='1'
    def run(script,*args):
        subprocess.run([sys.executable,'-B',str(ROOT/script),*args],env=env,check=True)
    if a.collect:
        # Failure HTML stays inside the run evidence, never the published C3 site.
        env['A4C_UFIP_FAILURE_DIR']=str(ROOT/'sources/runs'/a.run/'ufip-failure-html')
        run('collect_current.py','--run',a.run,'--end',a.end)
        # Preserve the 2026 baseline calibration and phase anchors in later years.
        options=['--reference'] if a.ufip_reference else []
        run('ufip_continuity.py','collect','--start','2026-01-01','--end',a.end,'--run',a.run,*options)
    # Both engines must see the same newly verified temporal identities.
    run('refresh_brands.py','--run',a.run,'--end',a.end)
    for script in ('run_regions.py','run_territories.py'):
        run(script,'--run',a.run,'--end',a.end)
    if a.collect:
        run('ufip_continuity.py','audit','--start','2026-01-01','--end',a.end,'--run',a.run)
    run('assemble_current.py','--run',a.run,'--end',a.end)
    run('build_mockup.py')
    run('test_current.py')

if __name__=='__main__':main()
