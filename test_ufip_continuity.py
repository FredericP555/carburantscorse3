import json,tempfile,unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
import pandas as pd
import requests
import ufip_continuity as u

class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.target=date(2026,12,5)
        # Fixed test series, independent of the production cache as it advances.
        dates=[d.date() for d in pd.bdate_range('2026-01-01','2026-11-30')]
        self.frame=pd.DataFrame({'date':dates,'rotterdam_eur_l':[1.0]*len(dates)})
        self.old=u.package(self.frame.to_csv(index=False,lineterminator='\n'),self.target,'fixed-test-fixture')
    def test_seed_integrity(self):
        path=Path(__file__).parent/'data/ufip_cache.json'
        if path.exists():
            actual=json.loads(path.read_text())
            frame=u.verify_cache(actual)
            self.assertEqual(frame.date.iloc[-1].isoformat(),actual['last_observed'])
            self.assertTrue(u.CALIBRATION.issubset({d.isoformat() for d in frame.date}))
    def test_retry_backoff_and_fallback(self):
        waits=[];calls=[]
        def unavailable(a,b):
            calls.append(1);raise requests.ConnectionError('offline')
        frame,cache,mode,errors=u.select(self.target,'test',self.old,unavailable,waits.append)
        self.assertEqual(waits,[30,60,90]);self.assertEqual(len(calls),4)
        self.assertEqual(mode,'cache');self.assertEqual(cache,self.old);self.assertEqual(len(errors),4)
        pd.testing.assert_frame_equal(frame,self.frame)
    def test_success_after_retry(self):
        waits=[];calls=[]
        def fetch(a,b):
            calls.append(1)
            if len(calls)==1: raise requests.Timeout('temporary')
            return self.frame.copy()
        frame,cache,mode,errors=u.select(self.target,'test',self.old,fetch,waits.append)
        self.assertEqual(mode,'fresh');self.assertEqual(waits,[30]);self.assertEqual(cache['validated_run'],'test')
        self.assertEqual(len(errors),1)
    def test_outage_no_cache_or_too_old(self):
        def offline(a,b): raise requests.Timeout('offline')
        with self.assertRaises(RuntimeError):u.select(self.target,'test',None,offline,lambda _:None)
        too_late=self.frame.date.iloc[-1]+pd.Timedelta(days=11)
        with self.assertRaises(ValueError):u.select(too_late,'test',self.old,offline,lambda _:None)
        at_limit=self.frame.date.iloc[-1]+pd.Timedelta(days=10)
        self.assertEqual(u.select(at_limit,'test',self.old,offline,lambda _:None)[2],'cache')
    def test_semantic_failure_never_falls_back(self):
        def bad(a,b):raise RuntimeError('UFIP source contract changed: Rotterdam unit is no longer EUR/litre')
        with self.assertRaises(RuntimeError):u.select(self.target,'test',self.old,bad,lambda _:None)
    def test_missing_section_only_uses_bounded_cache(self):
        def bad(a,b):raise RuntimeError('UFIP source contract changed: Rotterdam quotation section not found')
        self.assertEqual(u.select(self.target,'test',self.old,bad,lambda _:None)[2],'cache')
    def test_invalid_fresh_and_corrupt_cache_rejected(self):
        with self.assertRaises(ValueError):u.select(self.target,'test',self.old,lambda a,b:self.frame.iloc[:-1],lambda _:None)
        corrupted=dict(self.old,sha256='x')
        with self.assertRaises(ValueError):u.select(self.target,'test',corrupted,lambda a,b:self.frame,lambda _:None)
    def test_carry_not_mislabeled(self):
        with tempfile.TemporaryDirectory() as d:
            u.write_series(Path(d),self.frame,self.target)
            daily=pd.read_csv(Path(d)/'rotterdam_gazole_daily.csv')
            self.assertFalse(bool(daily.iloc[-1].rotterdam_observed))
            self.assertTrue(bool(daily.iloc[-1].rotterdam_carried))
            self.assertAlmostEqual(daily.iloc[-1].rotterdam_eur_l,self.frame.iloc[-1].rotterdam_eur_l)
    def test_real_corsica_r2_threshold_crossing(self):
        # Exercise the unchanged engine, not merely a fabricated Boolean diff.
        from datetime import datetime
        from r2_guard_v2 import corsica_shield_price_admissible
        phase={'SP95':{'ranges':[{'d1':'2026-03-12','d2':'2026-12-05'}],'phases':[{'d1':'2026-03-12','d2':'2026-12-05','cap':1.99,'phase_id':'fixture'}]}}
        # Flat historical series -> k=1, R1=1, R2=1 EUR/L.
        changed=self.frame.copy()
        changed.loc[changed.date==date(2026,11,30),'rotterdam_eur_l']=.8
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); a=root/'a';b=root/'b';a.mkdir();b.mkdir()
            u.write_series(a,self.frame,self.target);u.write_series(b,changed,self.target)
            def decision(folder):
                return corsica_shield_price_admissible(datetime(2026,9,1),self.target,'SP95',
                    bouclier_metadata=phase,observed_file=folder/'rotterdam_gazole_observed.csv',
                    daily_file=folder/'rotterdam_gazole_daily.csv')
            self.assertTrue(decision(a));self.assertFalse(decision(b))
    def test_replay_detects_r2_flip_without_modifying_input(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); a=root/'a';b=root/'b';a.mkdir();b.mkdir()
            rows=[dict(date='2026-11-29',region='corse',station_id='20001',fuel='Gazole',price=2.25,source_timestamp='2026-09-01',eligible=True,reason='bouclier_total_ufip_admissible')]
            x=pd.DataFrame(rows); y=x.copy();y.loc[0,'eligible']=False;y.loc[0,'reason']='bouclier_total_ufip_verrouille'
            x.to_csv(a/'station.csv',index=False);y.to_csv(b/'station.csv',index=False)
            original=(a/'station.csv').read_bytes()
            r=u.station_changes(a,b,'station.csv',['date','region','station_id','fuel'],'eligible','2026-11-29',root/'report.csv')
            self.assertEqual(r,{'compared':1,'eligibility_changes':1,'reason_changes':1})
            self.assertEqual((a/'station.csv').read_bytes(),original)
            y.loc[0,'price']=2.24;y.to_csv(b/'station.csv',index=False)
            with self.assertRaises(ValueError):u.station_changes(a,b,'station.csv',['date','region','station_id','fuel'],'eligible','2026-11-29',root/'report.csv')

if __name__=='__main__':unittest.main()
