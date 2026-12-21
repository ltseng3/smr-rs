"""Offline lifecycle regressions. All SSH, process, socket and time operations are stubbed."""
import contextlib
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from test_i1 import D, synthetic_topology, synthetic_inventory, fixture_plan, synthetic_archive, archive_files
import calibrate
import pi_stage
import run
import cluster


def save(path,obj):
    path.write_text(json.dumps(obj))


class Clock:
    def __init__(self):
        self.t=0.
    def monotonic(self):
        return self.t
    def sleep(self,seconds):
        self.t+=seconds
    def time_ns(self):
        return 1800000000000000000+int(self.t*10**9)


class FakeRemote:
    def __init__(self,*args,**kwargs): pass
    def command(self,*args,**kwargs): return "simulated host counter snapshot"


def simulate(root,mode,client_count=3,rate=1300000,client_cores=6):
    """Run real calibration control flow with all host functions replaced."""
    pre=root/"preflight"
    pre.mkdir(exist_ok=True)
    topo=synthetic_topology(client_count)
    inv=synthetic_inventory(topo,client_cores)
    save(pre/"topology.json",[topo]); save(pre/"inventory.json",inv)
    clock=Clock()
    a=types.SimpleNamespace(preflight=pre,donor=D,rate=rate,ssh_user="no-host",identity=None,
                            out=root/mode,driver_cores=client_cores,responders=8,delay_us=500,slow_us=2000)
    launches=[];stops=[];collected=[];gates=[];polls=[]
    raw_info=[]
    def start(_,node,path,argv,watchdog):
        launches.append((node.id,path))
        clock.sleep(12 if mode=="slow-launch" else .1)
    def stop(_,node,path):
        stops.append((node.id,path))
        clock.sleep(10 if mode=="slow-stop" else .1)
        if mode=="cleanup-failure" and len(stops)==1:
            raise RuntimeError("simulated cleanup failure")
    def put(_,node,path,contents):
        if path.endswith("/start.json"):
            gates.append(node.id)
            if mode=="late-gate":
                clock.sleep(6)
    def status(*args):
        if mode=="slow-status" and not polls:
            clock.sleep(21)
        polls.append(True)
        return "READY"
    def wait(_,nodes,folder,token,timeout):
        if token=="READY" and mode=="slow-client-ready":
            clock.sleep(95)
        elif token=="RESULT":
            clock.sleep(20)
        else:
            clock.sleep(.1)
    def preflight(*args):
        save(a.out/"inventory.json",inv)
        return {int(n):v for n,v in inv.items()}
    def collect(_,nodes,remote,out):
        collected.append(True)
        m=json.loads((out/"manifest.json").read_text())
        uid=m["trial_id"]
        for r in m["expected_roles"]:
            n,role=r["node"],r["role"]
            if (n,remote+"/runs/"+uid+"/"+role) not in launches:
                continue
            path=out/"raw"/f"node-{n}"/uid/role
            if role!="client" and mode=="missing-echo":
                continue
            path.mkdir(parents=True)
            (path/"pid").write_text("123")
            (path/"launch").touch()
            (path/"exit").write_text("70\n" if mode=="malformed-echo" and role!="client" else "0\n")
            if role=="client":
                save(path/"client.json",r["config"])
                save(path/"start.json",{"start_ns":m.get("start_ns")})
                ops=sum(r["measured_worker_ops"])
                groups=sum((v+63)//64 for v in r["measured_worker_ops"])
                # Fake all completed, 3-byte replies only. The lifetime responder
                # population below includes more ops/bytes than these records.
                row=dict(node=n,trial_id=uid,clients=r["config"]["clients"],measurement_seconds=10,scheduled_measurement_ns=(m.get("start_ns") or 0)+4*10**9,
                         bin_ns=10000,errors=0,process_cpu_seconds=1,max_worker_cpu_seconds=.25,start_late_ns=0,drain_ns=0,
                         max_dispatch_lag_ns=0,scheduled=ops,sent=ops,sent_groups=groups,unsent=0,pacing_missed=0,pool_missed=0,
                         pre_send_failed=0,completed=ops,reads=ops//2,writes=ops-ops//2,late=0,rejected=0,unknown=0,
                         histogram={"199":ops},sent_wire_bytes=16*ops+5*groups,received_wire_bytes=3*ops)
                if client_cores==12 and mode!="missing-worker-cpu":
                    row.update(worker_cpu_seconds=[.25]*12,process_cpu_seconds=3.0,max_worker_cpu_seconds=.25)
                # At 1.3M tails are never singleton.
                (path/"node.log").write_text("READY\nRESULT "+json.dumps(row)+"\n")
            else:
                ops=(rate*12//24)//64*64  # lifetime across all echo workers, within schedule
                groups=ops//64
                e=dict(scope="lifetime",parsed_groups=groups,parsed_ops=ops,reply_groups=groups,reply_ops=ops,
                       short_replies=ops//8,reply_bytes=10*ops,invalid=0,partial_eof=1,connection_errors=0,
                       active_at_stop=0,elapsed_ns=30*10**9,cpu_ns=10**9,affinity=[r["cpu"]],delay_us=r["delay_us"])
                if mode=="malformed-echo":
                    e.update(invalid=1,affinity=[999],reply_ops=0)
                if mode=="wrong-affinity":
                    e["affinity"]=[999]
                if mode=="wrong-delay":
                    e["delay_us"]+=1
                if mode=="bad-lifetime-bytes":
                    e["reply_bytes"]+=1
                if mode=="zero-echo":
                    e.update(parsed_groups=0,parsed_ops=0,reply_groups=0,reply_ops=0,short_replies=0,reply_bytes=0)
                line="READY\nECHO "+json.dumps(e)+"\n"
                if mode=="duplicate-echo":
                    line+="ECHO "+json.dumps(e)+"\n"
                (path/"node.log").write_text(line)
                raw_info.append(e)
        return {n.id:("simulated transfer failure" if mode=="collection-failure" and n.id==1 else None) for n in nodes}
    def deny(*args,**kwargs):
        raise AssertionError("unexpected process or socket creation")
    with contextlib.ExitStack() as stack:
        stack.enter_context(patch.object(cluster,"Remote",FakeRemote))
        for k,v in dict(preflight=preflight,start_node=start,stop_node=stop,put=put,status=status,wait_for=wait,
                        clock_check=lambda *a:{n:[-1,1] for n in (1,2,3,*topo["clients"])},collect_sweep=collect,
                        parallel=lambda ns,fn:[fn(n) for n in ns]).items():
            stack.enter_context(patch.object(run,k,v))
        # Any accidental process or socket creation fails even with remote stubs.
        stack.enter_context(patch("subprocess.Popen",side_effect=deny))
        stack.enter_context(patch("socket.socket",side_effect=deny))
        rc=calibrate.run_pi(a,calibrate.settings(a),clock=clock)
    ledger=json.loads((a.out/"manifest.json").read_text())
    assert stops==launches[::-1], (stops,launches)
    return rc,ledger,launches,collected,gates


class CalibrationLifecycle(unittest.TestCase):
    def test_valid_missing_and_invalid_records(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            for mode in ("valid","missing-echo","malformed-echo","wrong-affinity","wrong-delay","bad-lifetime-bytes","zero-echo","duplicate-echo","collection-failure","cleanup-failure"):
                rc,m,launches,collected,gates=simulate(root,mode)
                self.assertEqual(len(launches),27)
                self.assertTrue(m["execution_complete"])
                self.assertEqual(rc,0 if mode=="valid" else 1,(mode,m))
                self.assertEqual(m["measurement_valid"],mode=="valid")
                self.assertEqual(m["cleanup_success"],mode!="cleanup-failure")
                self.assertEqual(bool(collected),mode!="cleanup-failure")
                if mode=="cleanup-failure":
                    self.assertIsNone(m["collection_success"])
                elif mode in ("missing-echo","collection-failure"):
                    self.assertFalse(m["collection_success"])
                else:
                    self.assertTrue(m["collection_success"])
                print("calibration",mode,"exit",rc,"execution/cleanup/collection/valid",*[m[k] for k in ("execution_complete","cleanup_success","collection_success","measurement_valid")])

    def test_all_layouts_and_rates(self):
        with tempfile.TemporaryDirectory() as td:
            for clients in (1,2,3):
                for rate in (650000,1000000,1300000):
                    root=Path(td)/f"{clients}-{rate}"
                    root.mkdir()
                    rc,m,launches,_,_=simulate(root,"valid",clients,rate)
                    self.assertEqual(rc,0,m)
                    self.assertEqual(len(launches),24+clients)
                    self.assertTrue(m["measurement_valid"])
                for mode in ("missing-echo","collection-failure","slow-client-ready"):
                    root=Path(td)/f"{clients}-{mode}"
                    root.mkdir()
                    rc,m,*_=simulate(root,mode,clients)
                    self.assertEqual(rc,1,m)
                    self.assertFalse(m["measurement_valid"])

    def test_twelve_core_calibration(self):
        with tempfile.TemporaryDirectory() as td:
            for rate in (650000,1000000,1300000):
                for mode in ("valid","missing-worker-cpu","collection-failure"):
                    root=Path(td)/f"{rate}-{mode}"
                    root.mkdir()
                    rc,m,launches,*_=simulate(root,mode,1,rate,12)
                    self.assertEqual(rc,0 if mode=="valid" else 1,m)
                    self.assertEqual(len(launches),25)
                    self.assertEqual(m["measurement_valid"],mode=="valid")

    def test_delayed_lifecycle(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            for mode in ("slow-launch","slow-status","slow-client-ready","late-gate","slow-stop"):
                rc,m,launches,collected,gates=simulate(root,mode)
                self.assertEqual(rc,1,(mode,m))
                self.assertFalse(m["measurement_valid"])
                self.assertTrue(m["cleanup_success"])
                self.assertTrue(m["errors"])
                self.assertEqual(m["execution_complete"],mode=="slow-stop")
                if mode in ("slow-launch","slow-status","slow-client-ready"):
                    self.assertFalse(gates)
                print("delayed lifecycle",mode,"launches",len(launches),"gates",len(gates),"reason",m["errors"][0])


class StageTests(unittest.TestCase):
    def args(self,w,stage):
        return types.SimpleNamespace(work=w,donor=D,stage=stage,allow_setup=stage=="setup",arm="A" if stage=="e0" else None,
            rate=1300000,driver_cores=6,responders=8,delay_us=0,slow_us=0,ssh_user="synthetic",identity=None,infra_revision="synthetic-revision")
    def mark_prereqs(self,w,client_count=3,client_cores=6):
        for stage in ("preflight","smoke",*[f"cal-{rate}-d{client_cores}-r8-delay0-slow0" for rate in (650000,1000000,1300000)],"baseline"):
            (w/stage).mkdir(parents=True,exist_ok=True)
            (w/stage/"SUCCESS").touch()
        save(w/"preflight/topology.json",synthetic_topology(client_count))
        save(w/"preflight/suite.json",dict(client_cores=client_cores))
    def test_fail_closed_each_stage(self):
        for stage in ("setup","preflight","smoke","calibrate","baseline","e0"):
            with tempfile.TemporaryDirectory() as td:
                w=Path(td)
                self.mark_prereqs(w)
                # Remove own stage placeholder, and for setup remove preflight.
                a=self.args(w,stage)
                name=stage if stage!="calibrate" else "cal-1300000-d6-r8-delay0-slow0"
                if (w/name).exists():
                    (w/name/"SUCCESS").unlink()
                    if stage=="preflight":
                        (w/name/"topology.json").unlink(); (w/name/"suite.json").unlink()
                    (w/name).rmdir()
                if stage=="setup":
                    (w/"preflight/SUCCESS").unlink(); (w/"preflight/topology.json").unlink(); (w/"preflight/suite.json").unlink(); (w/"preflight").rmdir()
                calls=[]
                def fail(argv,**kw):
                    calls.append(argv)
                    kw["stdout"].write("synthetic failed controller\n")
                    return 7
                planned=dict(block=0,proposed_order=["A","A-prime"])
                self.assertEqual(pi_stage.run_stage(a,planned,{},synthetic_topology(),call=fail),1)
                self.assertTrue((w/"BLOCKED").is_dir())
                with self.assertRaises(ValueError):
                    pi_stage.run_stage(self.args(w,"e0"),planned,{},synthetic_topology(),call=fail)
                self.assertEqual(len(calls),1)
                self.assertEqual("--setup" in calls[0],stage=="setup")
                attempt=Path((w/"BLOCKED/attempt").read_text().strip())
                self.assertEqual(json.loads((attempt/"invocation.json").read_text())["exit"],7)
                self.assertIn("failed controller",(attempt/"controller.log").read_text())
                print("stage failure blocks subsequent live stage:",stage)

    def test_receipt_publication_failure(self):
        for initial in (True,False):
            with tempfile.TemporaryDirectory() as td:
                w=Path(td)
                planned=dict(block=0,proposed_order=["A","A-prime"])
                calls=[]
                def call(*args,**kwargs): calls.append(args); return 0
                original=pi_stage.publish
                def fail_receipt(path,value,*,initial=False):
                    if path.name=="invocation.json" and initial==failure_initial:
                        raise OSError("synthetic receipt write failure")
                    original(path,value,initial=initial)
                failure_initial=initial
                with patch.object(pi_stage,"publish",side_effect=fail_receipt):
                    self.assertEqual(pi_stage.run_stage(self.args(w,"preflight"),planned,{},synthetic_topology(),call=call),1)
                self.assertTrue((w/"BLOCKED").exists())
                self.assertEqual(len(calls),0 if initial else 1)
                with self.assertRaises(ValueError):
                    pi_stage.run_stage(self.args(w,"smoke"),planned,{},synthetic_topology(),call=call)

    def test_successful_stages_and_analysis_failure(self):
        for clients,cores in ((1,6),(2,6),(3,6),(1,12)):
            with self.subTest(clients=clients,cores=cores):
                self.exercise_stages(clients,cores)

    def exercise_stages(self,client_count,client_cores=6):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            planned=fixture_plan(root,client_count=client_count,client_cores=client_cores)
            suite=json.loads((root/"plan/suite.json").read_text())
            topo=synthetic_topology(client_count)
            w=root/"session"
            calls=[]
            def call(argv,**kw):
                calls.append(argv)
                out=Path(argv[argv.index("--out")+1])
                script=Path(argv[2]).name
                if script=="check.py":
                    out.mkdir()
                    save(out/"shareable.json",{"archival_candidate":True})
                    return 0
                if "--preflight-only" in argv or "--setup" in argv:
                    out.mkdir()
                    for p in ("source.json","topology.json","inventory.json","clock-preflight.json"):
                        save(out/p,{})
                elif "--smoke" in argv:
                    archive_files(out.with_suffix(".tar.gz"),{"trial/manifest.json":json.dumps(dict(valid=True,execution_complete=True,
                        errors=[],collection_errors=[],cleanup_errors=[],summary={"status":"OK"}))})
                elif script=="calibrate.py":
                    out.mkdir()
                    save(out/"manifest.json",{k:True for k in ("execution_complete","cleanup_success","collection_success","measurement_valid")})
                else:
                    synthetic_archive(out.with_suffix(".tar.gz"),planned)
                return 0
            for stage,rate in (("preflight",0),("smoke",0),("calibrate",650000),("calibrate",1000000),("calibrate",1300000),("baseline",0),("e0",0)):
                a=self.args(w,stage)
                a.driver_cores=client_cores
                if rate: a.rate=rate
                self.assertEqual(pi_stage.run_stage(a,planned,suite,topo,call=call),0,stage)
                self.assertFalse((w/"BLOCKED").exists())
            self.assertFalse((w/"setup").exists())
            self.assertEqual(sum(Path(c[2]).name=="check.py" for c in calls),2)
            # A publication failure/failed offline analysis is a blocking
            # stage failure even when the controller returned success.
            for mode in ("missing-archive","analysis-failed","controller-failed-with-archive"):
                w=root/mode
                self.mark_prereqs(w,client_count,client_cores)
                (w/"baseline/SUCCESS").unlink(); (w/"baseline").rmdir()
                seen=[]
                def failed(argv,**kw):
                    seen.append(argv)
                    out=Path(argv[argv.index("--out")+1])
                    if Path(argv[2]).name=="check.py":
                        return 1 if mode=="analysis-failed" else call(argv,**kw)
                    if mode!="missing-archive":
                        synthetic_archive(out.with_suffix(".tar.gz"),planned)
                    return 1 if mode=="controller-failed-with-archive" else 0
                self.assertEqual(pi_stage.run_stage(self.args(w,"baseline"),planned,suite,topo,call=failed),1)
                self.assertTrue((w/"BLOCKED").exists())
                self.assertEqual(len(seen),1 if mode=="missing-archive" else 2)
                with self.assertRaises(ValueError):
                    pi_stage.run_stage(self.args(w,"e0"),planned,suite,topo,call=failed)
                print("stage blocks after",mode,"; offline salvage if archive exists")

    def test_setup_opt_in_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            w=Path(td)
            planned=dict(block=0,proposed_order=["A","A-prime"])
            a=self.args(w,"setup"); a.allow_setup=False
            def deny(*args,**kwargs): raise AssertionError("no command allowed")
            with self.assertRaises(ValueError):
                pi_stage.run_stage(a,planned,{},synthetic_topology(),call=deny)
            (w/"preflight").mkdir()
            (w/"preflight/controller.log").write_text("preserve")
            with self.assertRaises(ValueError):
                pi_stage.run_stage(self.args(w,"preflight"),planned,{},synthetic_topology(),call=deny)
            self.assertEqual((w/"preflight/controller.log").read_text(),"preserve")


if __name__=="__main__":
    unittest.main(verbosity=2)
