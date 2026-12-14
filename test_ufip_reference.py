import json
from datetime import date
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

import pandas as pd
import requests
import ufip_continuity as u
import ufip_reference as ref
import daily_refresh as daily
from rotterdam_corse_shared_v2 import shared_metadata


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.target = date(2026,12,13)
        self.sha = "a"*40
        self.frame = pd.DataFrame({"date":[d.date() for d in pd.bdate_range("2026-01-01","2026-12-11")],
                                   "rotterdam_eur_l":0.8})
        self.old = u.package(self.frame[self.frame.date<=date(2026,12,4)].to_csv(index=False), self.target, "old")
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            u.write_series(folder,self.frame,date(2026,12,14))
            self.obs=(folder/ref.OBS).read_bytes()
            self.daily=(folder/ref.DAILY).read_bytes()
            self.meta={"schema":ref.SCHEMA,"branch":ref.BRANCH,"previous_commit":None,
                       "source":{"kind":"c1-release","tag":"a4c-v2-shared-20261214T214817Z-49400166484"},
                       "first_observed":"2026-01-01","last_observed":"2026-12-11",
                       "calendar_through":"2026-12-14","observation_count":len(self.frame),
                       "rotterdam":shared_metadata(folder/ref.OBS,folder/ref.DAILY)}

    def mock_fetch(self):
        return self.frame.copy(), self.sha, self.meta

    def test_pinned_three_files(self):
        seen=[]
        prefix=f"https://raw.githubusercontent.com/{ref.REPO}/{self.sha}/"
        values={ref.REF_URL:json.dumps({"ref":"refs/heads/"+ref.BRANCH,
                "object":{"type":"commit","sha":self.sha}}).encode(),
                prefix+ref.MANIFEST:json.dumps(self.meta).encode(),
                prefix+ref.OBS:self.obs,prefix+ref.DAILY:self.daily}
        def getter(url):
            seen.append(url); return values[url]
        frame,commit,_=ref.fetch_snapshot(getter)
        pd.testing.assert_frame_equal(frame,self.frame)
        self.assertEqual(commit,self.sha)
        self.assertEqual(seen,[ref.REF_URL,prefix+ref.MANIFEST,prefix+ref.OBS,prefix+ref.DAILY])

    def test_corruption_and_contract_rejected(self):
        with self.assertRaises(ValueError):
            ref.validate_snapshot(self.meta,self.obs+b"\n",self.daily)
        wrong=json.loads(json.dumps(self.meta));wrong["rotterdam"]["unit"]="EUR/t"
        with self.assertRaises(ValueError):
            ref.validate_snapshot(wrong,self.obs,self.daily)
        wrong=json.loads(json.dumps(self.meta));wrong["rotterdam"]["corsica_calibration"]["k"]=.7
        with self.assertRaises(ValueError):
            ref.validate_snapshot(wrong,self.obs,self.daily)
        wrong=json.loads(json.dumps(self.meta));wrong["observation_count"]-=1
        with self.assertRaises(ValueError):
            ref.validate_snapshot(wrong,self.obs,self.daily)

    def test_wrong_daily_even_with_new_digest_rejected(self):
        changed=self.daily.replace(b"False,True",b"True,False",1)
        self.assertNotEqual(changed,self.daily)
        wrong=json.loads(json.dumps(self.meta));wrong["rotterdam"]["daily_sha256"]=sha256(changed).hexdigest()
        with self.assertRaises(AssertionError):
            ref.validate_snapshot(wrong,self.obs,changed)

    def test_new_quotes_and_future_cutoff(self):
        frame,cache,mode,errors,report=ref.select_reference(self.target,"test",self.old,self.mock_fetch)
        self.assertEqual(mode,"fresh")
        self.assertEqual(cache["last_observed"],"2026-12-11")
        self.assertEqual(report["reference_commit"],self.sha)
        earlier=date(2026,12,8)
        frame,cache,*_=ref.select_reference(earlier,"test",self.old,self.mock_fetch)
        self.assertEqual(cache["last_observed"],"2026-12-08")
        self.assertTrue((frame.date<=earlier).all())

    def test_unavailable_uses_bounded_cache_only(self):
        def offline():raise ref.ReferenceUnavailable("offline")
        frame,cache,mode,errors,report=ref.select_reference(self.target,"test",self.old,offline)
        self.assertEqual((cache,mode,report["source"]),(self.old,"cache","c3-local-cache"))
        with self.assertRaises(ValueError):
            ref.select_reference(date(2026,12,15),"test",self.old,offline)
        with self.assertRaises(ValueError):
            ref.select_reference(self.target,"test",None,offline)
        def invalid():raise ValueError("bad checksum")
        with self.assertRaises(ValueError):
            ref.select_reference(self.target,"test",self.old,invalid)

    def test_reference_behind_cache_does_not_downgrade(self):
        old=u.package(self.frame.to_csv(index=False),self.target,"newer")
        def older():return self.frame[self.frame.date<=date(2026,12,4)],self.sha,self.meta
        _,cache,mode,_,report=ref.select_reference(self.target,"test",old,older)
        self.assertEqual((cache,mode,report["reference_status"]),(old,"cache","reference_behind_cache"))

    def test_revisions_and_lost_history_blocked(self):
        changed=self.frame.copy()
        changed.loc[0,"rotterdam_eur_l"]=.9
        with self.assertRaises(ValueError):
            ref.select_reference(self.target,"test",self.old,lambda:(changed,self.sha,self.meta))
        with self.assertRaises(ValueError):
            ref.select_reference(self.target,"test",self.old,lambda:(self.frame.drop(index=5),self.sha,self.meta))

    def test_http_retry_no_token_to_raw_host(self):
        waits=[];calls=[]
        def request(url,**kwargs):
            calls.append(kwargs)
            if len(calls)<3:raise requests.Timeout()
            return Mock(status_code=200,content=b"ok")
        with patch.dict("os.environ",{"GH_TOKEN":"dummy"}):
            self.assertEqual(ref.get_bytes("https://raw.githubusercontent.com/example",request,waits.append),b"ok")
        self.assertEqual(waits,[2,4])
        self.assertTrue(all("Authorization" not in x["headers"] for x in calls))
        with self.assertRaises(ValueError):
            ref.get_bytes(ref.REF_URL,lambda *a,**k:Mock(status_code=404),waits.append)

    def test_experiment_cannot_apply(self):
        with patch("sys.argv",["daily_refresh.py","--run","test","--ufip-reference","--apply"]):
            with self.assertRaises(SystemExit) as exc:
                daily.main()
            self.assertEqual(exc.exception.code,2)


    def test_production_source_policy_and_rollback(self):
        for requested,configured,expected in [
            ("configured","","reference"),("configured","reference","reference"),
            ("configured","direct","direct"),("direct","reference","direct"),
            ("reference","direct","reference")]:
            with self.subTest(requested=requested,configured=configured):
                self.assertEqual(daily.resolve_ufip_source(requested,configured),expected)
        for requested,configured in [("bad",""),("configured","bad")]:
            with self.assertRaises(ValueError):
                daily.resolve_ufip_source(requested,configured)

    def test_production_reference_apply_is_allowed_but_transactional(self):
        root=Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(dir=root,prefix="reference-apply-") as directory:
            sandbox=Path(directory)
            for folder in ("assets","config","data","engine","maquette"):
                (sandbox/folder).mkdir()
            (sandbox/"data/current.json").write_text('{"end":"2026-12-12"}')
            (sandbox/"verify_ui.cjs").write_text("")
            import subprocess
            for source,expected in [("reference",True),("direct",False)]:
                run="failure"+source
                with patch.object(daily,"ROOT",sandbox),patch.object(daily,"expected_date",return_value=self.target),patch("sys.argv",["daily_refresh.py","--run",run,"--target",self.target.isoformat(),"--apply","--ufip-source",source]),patch.object(daily.subprocess,"run",side_effect=subprocess.CalledProcessError(1,"simulated-failure")) as execute,patch.dict("os.environ",{"C3_UFIP_SOURCE":""}):
                    with self.assertRaises(subprocess.CalledProcessError):
                        daily.main()
                    self.assertEqual("--ufip-reference" in execute.call_args.args[0],expected)
                result=json.loads((sandbox/"automation-artifacts"/run/"result.json").read_text())
                self.assertFalse(result["applied"])
                self.assertEqual(result["ufip_source"],source)
                self.assertEqual((sandbox/"data/current.json").read_text(),'{"end":"2026-12-12"}')

    def test_successful_refresh_keeps_source_identity_in_evidence_and_promotion(self):
        root=Path(__file__).resolve().parent
        for source in ("reference","direct"):
            for apply in (False,True):
                with self.subTest(source=source,apply=apply), tempfile.TemporaryDirectory(dir=root,prefix="reference-success-") as directory:
                    sandbox=Path(directory)
                    for folder in ("assets","config","data","engine","maquette"):
                        (sandbox/folder).mkdir()
                    original='{"end":"2026-12-12"}'
                    candidate='{"end":"2026-12-13"}'
                    (sandbox/"data/current.json").write_text(original)
                    (sandbox/"verify_ui.cjs").write_text("")
                    run="success"
                    def simulate(args, **kwargs):
                        if len(args)<3 or Path(args[2]).name!="run_current.py":
                            return
                        work=Path(args[2]).parent
                        self.assertEqual("--ufip-reference" in args,source=="reference")
                        (work/"data/current.json").write_text(candidate)
                        (work/"data/ufip_cache.json").write_text("candidate cache")
                        for name in ("bdr_station_brands.json","corse_station_brands.json"):
                            (work/"config"/name).write_text("{}")
                        (work/"maquette/dist").mkdir()
                        (work/"maquette/dist/index.html").write_text("candidate page")
                        (work/"maquette/C3.html").write_text("candidate page")
                        for folder in ("sources","outputs"):
                            evidence=work/folder/"runs"/run
                            evidence.mkdir(parents=True)
                            (evidence/"proof.txt").write_text(folder)
                    argv=["daily_refresh.py","--run",run,"--target",self.target.isoformat(),"--ufip-source",source]
                    if apply:
                        argv.append("--apply")
                    with patch.object(daily,"ROOT",sandbox),patch.object(daily,"expected_date",return_value=self.target),patch("sys.argv",argv),patch.object(daily.subprocess,"run",side_effect=simulate),patch.dict("os.environ",{"C3_UFIP_SOURCE":""}):
                        daily.main()
                    artifacts=sandbox/"automation-artifacts"/run
                    result=json.loads((artifacts/"result.json").read_text())
                    self.assertEqual(result["ufip_source"],source)
                    self.assertTrue(result["validated"])
                    self.assertEqual(result["applied"],apply)
                    self.assertEqual((artifacts/"sources/proof.txt").read_text(),"sources")
                    self.assertEqual((artifacts/"outputs/proof.txt").read_text(),"outputs")
                    self.assertEqual((artifacts/"candidate.json").read_text(),candidate)
                    self.assertEqual((sandbox/"data/current.json").read_text(),candidate if apply else original)
                    self.assertEqual((sandbox/"data/ufip_cache.json").exists(),apply)
                    self.assertEqual((sandbox/"maquette/dist/index.html").exists(),apply)

    def test_workflow_uses_reference_default_and_manual_override(self):
        root=Path(__file__).resolve().parent
        workflow=(root/".github/workflows/update-daily.yml").read_text()
        self.assertIn("options: [configured, reference, direct]",workflow)
        self.assertIn("vars.C3_UFIP_SOURCE",workflow)
        self.assertIn('--ufip-source "$REQUESTED_UFIP_SOURCE"',workflow)
        self.assertIn("C3_DAILY_ENABLED",workflow)
        self.assertNotIn("schedule:",workflow)

if __name__=="__main__":unittest.main()
