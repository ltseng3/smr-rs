"""Pure offline synthetic validation. No sockets, SSH, build or workload."""
import asyncio
from collections import Counter
import copy
import io
import json
import os
from pathlib import Path
import random
import re
import shutil
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from plan import read,verify,plan
from check import reconcile,sample_differences,Archive,inspect,replay_summary
import echo
from pair import compare

D=Path(os.environ["I1_DONOR"]).resolve()
verify(D)
sys.path.insert(0,str(D/"experiments"))
import client
import metrics
from profile_summary import STAGES


def fixture(name):
    return read(HERE/(name+".json"))


def assess(doc):
    expected=dict(doc["expected_hosts_in_order"])
    return reconcile(doc["case"],doc["records"],expected,doc["trial_id"],
                     1800000000000000000,{n:[64] for n in expected})


def upstream(doc):
    try:
        return metrics.summarize(doc["case"],doc["records"],dict(doc["expected_hosts_in_order"]),doc["trial_id"])
    except ValueError:
        return None


class Accounting(unittest.TestCase):
    def test_goldens(self):
        for name,total in (("positive",128),("partial",125)):
            doc=fixture(name)
            v=assess(doc)
            u=upstream(doc)
            self.assertEqual(v["consistency"],"consistent")
            self.assertEqual(v["summary"]["completed"],total)
            self.assertEqual(v["summary"]["client_observed_goodput"],u["ops_per_second"])
            self.assertEqual([v["summary"][f"p{p}_ms"] for p in (50,95,99)],[2,3,3])
            print(name,total,"p50/p95/p99 2/3/3ms; upstream OK, independent consistent")
        self.assertEqual((assess(fixture("partial"))["summary"]["late"],assess(fixture("partial"))["summary"]["unknown"]),(1,2))

    def test_negatives(self):
        for name in ("bad_unknown","bad_histogram"):
            doc=fixture(name)
            self.assertIsNone(upstream(doc))
            self.assertEqual(assess(doc)["consistency"],"invalid")
            print(name,assess(doc)["issues"])
        for label,mutate in (
                ("missing",lambda x:x["records"].pop()),
                ("duplicate",lambda x:x["records"].append(x["records"][0])),
                ("epoch",lambda x:x["records"][0].update(scheduled_measurement_ns=1)),
                ("zero_bytes",lambda x:x["records"][0].update(sent_wire_bytes=0)),
                ("449_received_bytes",lambda x:x["records"][0].update(received_wire_bytes=449)),
                ("missing_field",lambda x:x["records"][0].pop("received_wire_bytes")),
                ("wrong_trial",lambda x:x["records"][0].update(trial_id="wrong")),
                ("bad_hist_units",lambda x:x["records"][0].update(bin_ns=1000)),
                ("impossible_group",lambda x:x["records"][0].update(sent_groups=2,sent_wire_bytes=1034))):
            doc=fixture("positive")
            mutate(doc)
            self.assertEqual(assess(doc)["consistency"],"invalid",label)
            if label in ("zero_bytes","449_received_bytes"):
                self.assertEqual(upstream(doc)["status"],"OK")
            print(label,assess(doc)["issues"])

    def test_zero_completion(self):
        doc=fixture("positive")
        for r in doc["records"]:
            r.update(completed=0,reads=0,writes=0,unknown=64,histogram={},received_wire_bytes=0)
        v=assess(doc)
        self.assertEqual(v["consistency"],"consistent")
        self.assertEqual(v["summary"]["client_observed_goodput"],0)
        self.assertIsNone(v["summary"]["p99_ms"])

    def test_sample(self):
        x=sample_differences(dict(installed=110,merged=103,applied=101))
        self.assertEqual([x[k] for k in ("installed_minus_merged","merged_minus_applied","installed_minus_applied","next_logical_merge_slot")],[7,2,9,104])
        print("asynchronous sample",x)


class Writer:
    def write(self,data): self.data=data
    async def drain(self): pass
    def close(self): pass
    async def wait_closed(self): pass


class Framing(unittest.IsolatedAsyncioTestCase):
    async def request(self,data,clock,expected_error=None):
        reader=asyncio.StreamReader()
        reader.feed_data(data)
        reader.feed_eof()
        replies=client.Replies()
        hist=Counter()
        marked=[]
        with patch.object(client.time,"monotonic_ns",return_value=clock):
            call=client.request_group((reader,Writer()),None,bytes(53),[0,1,0],100,0,hist,replies,mark_sent=lambda:marked.append(True))
            if expected_error:
                with self.assertRaises(expected_error):
                    await call
            else:
                await call
        self.assertEqual(marked,[True])
        return replies,hist

    async def test_prefix_eof(self):
        r,h=await self.request(echo.ABSENT+echo.VALUE+bytes(1),99,asyncio.IncompleteReadError)
        self.assertEqual((r.count,r.received_wire_bytes,sum(h.values())),(2,14,2))
        print("prefix EOF: 2 complete, 1 unknown, 14 bytes")

    async def test_refusal(self):
        r,h=await self.request(b"\x00\x01\x03",99)
        self.assertEqual((r.rejected,r.received_wire_bytes,sum(h.values())),(3,3,0))

    async def test_invalid(self):
        r,h=await self.request(b"\x00\x01\x02",99,ValueError)
        self.assertEqual((r.count,r.received_wire_bytes,sum(h.values())),(0,0,0))

    async def test_deadline_equality(self):
        r,h=await self.request(echo.ABSENT+echo.VALUE+echo.ABSENT,100)
        self.assertEqual((r.late,r.count,sum(h.values())),(3,3,0))

    async def test_echo(self):
        ops,payload=client.make_group(dict(keys=64,write_pct=50),random.Random(1),64)
        reader=asyncio.StreamReader()
        reader.feed_data(payload)
        reader.feed_eof()
        self.assertEqual(await echo.read_group(reader),ops)
        mixed=echo.replies(ops)
        self.assertEqual(len(mixed),8*3+56*11)
        reader=asyncio.StreamReader()
        reader.feed_data(mixed)
        reader.feed_eof()
        parsed=[await client.read_reply(reader,False) for _ in ops]
        self.assertEqual(Counter(n for _,n in parsed),{3:8,11:56})
        for invalid in (b"\x00\x03\x06\x00\x01",b"\x00\x01\x07"):
            reader=asyncio.StreamReader()
            reader.feed_data(invalid)
            reader.feed_eof()
            with self.assertRaises(ValueError):
                await echo.read_group(reader)


    async def test_incomplete_group(self):
        _,payload=client.make_group(dict(keys=64,write_pct=50),random.Random(3),2)
        for cut in (1,5,21):  # partial prefix, after header, after first full subrequest
            reader=asyncio.StreamReader()
            reader.feed_data(payload[:cut])
            reader.feed_eof()
            with self.assertRaises(echo.IncompleteGroup):
                await echo.read_group(reader)
        reader=asyncio.StreamReader()
        reader.feed_eof()
        with self.assertRaises(asyncio.IncompleteReadError):
            await echo.read_group(reader)  # clean group-boundary EOF


def synthetic_topology(client_count=3):
    clients=[6,7,8][:client_count]
    return dict(replicas=[1,2,3],clients=clients,controller_node_id=4,peer_port=7000,client_port=8000,
                ssh_user="synthetic",nodes=[dict(id=n,tcp_ip=f"192.0.2.{n}",ssh_host=f"node-{n}.invalid",
                   role="replica" if n<4 else "controller" if n==4 else "client") for n in (1,2,3,4,*clients)])


def fixture_plan(root,block=0,client_count=3,client_cores=6):
    path=root/"topology.json"
    path.write_text(json.dumps(synthetic_topology(client_count)))
    out=root/"plan"
    plan(D,out,block,path,client_cores)
    return read(out/"planned.json")


def synthetic_inventory(topo,client_cores=6):
    return {str(n["id"]):dict(hostname=n["ssh_host"],boot_id=f"synthetic-{n['id']}",cpu_info="synthetic lscpu",
        uname="synthetic",tcp_ip=n["tcp_ip"],ssh_host=n["ssh_host"],data_interface="synthetic0",data_link_type="ether",
        **(dict(server_cpus=list(range(8)),client_cpus=[],profile_cpus=[8],rust="synthetic Rust 1.99.1")
            if n["role"]=="replica" else dict(client_cpus=list(range(client_cores)),server_cpus=[],profile_cpus=[client_cores])
            if n["role"]=="client" else {})) for n in topo["nodes"]}


def synthetic_files(planned, invalid=False, trial="0"*32, cluster_id=123, epoch=1800000000000000000):
    """Full mocked donor archive. Recorded summary is produced by D itself."""
    case=planned["case"]
    folder="trial"
    begin=epoch+4*10**9
    files={}
    def put(p,v):
        files[p]=v if isinstance(v,str) else json.dumps(v)
    topo=planned["requested_topology"]
    clients=topo["clients"]
    put("topology.json",[topo])
    put("topology-requested.json",[topo])
    remote="/tmp/rabia-synthetic-"+trial
    put("source.json",dict(commit=planned["server"],controller=4,clock_tolerance_ms=100,remote_dir=remote))
    put("suite.json",dict(read(HERE.parent/"golden/cap128-only.json"),repetitions=1,queue_capacity=65536,seed=case["seed"],client_cores=case["client_cores"]))
    put("inventory.json",synthetic_inventory(topo,case["client_cores"]))
    # Deliberately omit all binary hashes. Under D11 this is a valid control.
    put("clock-preflight.json",{str(n):[-100,100] for n in clients})
    manifest=dict(case=case,trial_id=trial,start_ns=epoch,valid=False,execution_complete=True,
        client_plan=planned["client_plan"],client_targets=planned["client_targets"],remote_folder=remote+"/runs/"+trial,
        clock_offset_bounds_ns={str(n):[-100,100] for n in (1,2,3,*clients)},errors=[],cleanup_errors=[],collection_errors=[])
    for n in (1,2,3):
        put(f"build-{n}.log","Synthetic only; no cargo build")
    conf=str(cluster_id)+"\n"+str(case["seed"])+"\n"+"".join(f"192.0.2.{n}:7000 192.0.2.{n}:8000\n" for n in (1,2,3))
    put(folder+"/cluster.conf",conf)
    records=[]
    for n in (1,2,3,*clients):
        root=f"raw/node-{n}/{trial}/"+("client/" if n>=6 else "server/")
        put(root+"exit","0")
        put(root+"pid","123")
        put(root+"launch","")
        if n<6:
            put(root+"cluster.conf",conf)
            gate=dict(begin_ns=begin,duration_ns=10**10)
            put(root+"profile-window.json",gate)
            put(root+"profile-complete","")
            meta=dict(gate,pid=101,ticks_per_second=100,schedstats=0,sampler_cpus=[8])
            endpoints=[dict(offset_ns=i*10**10,threads=[dict(tid=101,start_ticks=1,cpu_ticks=i,name="synthetic")]) for i in (0,1)]
            put(root+"profile-threads.jsonl","".join(json.dumps(obj)+"\n" for obj in [meta,*endpoints,dict(sampler_cpu_ns=1)]))
            lines=[]
            for i in (0,1):
                counters=" ".join(f"q_{stage}_count={i} q_{stage}_ns={i*10}" for stage in STAGES)
                lines.append(f"rabia_stats replica={n-1} profile_unix_ns={begin+i*10**9} installed=110 merged=103 applied=101 pending_batches=1 {counters}\n")
            put(root+"node.log","".join(lines))
        else:
            offset,count=planned["client_plan"][str(n)]
            rows=[r for r in planned["worker_schedule"] if r["node"]==n]
            ops=sum(r["measured_ops"] for r in rows)
            groups=sum(r["measured_groups"] for r in rows)
            put(root+"client.json",dict(case,node=n,trial_id=trial,offset=offset,clients=count,
                       targets=planned["client_targets"][str(n)],host_offer_rate=ops//10,seed=case["seed"],
                       addresses=[[f"192.0.2.{i}",8000] for i in (1,2,3)]))
            put(root+"start.json",dict(start_ns=epoch))
            r=dict(node=n,trial_id=trial,clients=count,measurement_seconds=10,scheduled_measurement_ns=begin,
                   bin_ns=10000,errors=0,process_cpu_seconds=1,max_worker_cpu_seconds=.25,
                   start_late_ns=0,drain_ns=0,max_dispatch_lag_ns=0,scheduled=ops,sent=ops,sent_groups=groups,
                   unsent=0,pacing_missed=0,pool_missed=0,pre_send_failed=0,completed=ops,reads=ops//2,
                   writes=ops-ops//2,late=0,rejected=0,unknown=0,histogram={"199":ops},
                   sent_wire_bytes=0 if invalid and n==6 else 16*ops+5*groups,received_wire_bytes=3*ops)
            if case["client_cores"]==12:
                r.update(worker_cpu_seconds=[.25]*12,process_cpu_seconds=3.0,max_worker_cpu_seconds=.25)
            records.append(r)
            put(root+"node.log","READY\nRESULT "+json.dumps(r)+"\n")
    put(folder+"/client-results.json",records)
    row,replayed,profile=replay_summary({k:v for k,v in files.items() if k.startswith("raw/")},manifest,[topo])
    assert row["status"]=="OK" and replayed["valid"] is True, replayed
    put(folder+"/manifest.json",replayed)
    for name,value in profile.items():
        put(folder+"/"+name,value)
    return files


def archive_files(path,files):
    with tarfile.open(path,"w:gz") as t:
        for p,v in files.items():
            data=v.encode()
            m=tarfile.TarInfo("synthetic/"+p)
            m.size=len(data)
            t.addfile(m,io.BytesIO(data))


def synthetic_archive(path,planned,invalid=False,**kw):
    archive_files(path,synthetic_files(planned,invalid,**kw))


class ArchiveTests(unittest.TestCase):
    def test_archive(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            planned=fixture_plan(root)
            for invalid in (False,True):
                path=root/f"synthetic-{invalid}.tar.gz"
                synthetic_archive(path,planned,invalid)
                with Archive(path) as a:
                    p,v=inspect(a,planned)
                self.assertEqual(v["archival_candidate"],not invalid,v)
                self.assertEqual(v["upstream_verdict"],"OK")
                self.assertEqual(v["replay_verdict"],"OK")
                self.assertEqual(v["profile_completeness"],"complete")
                self.assertEqual(v["independent"]["consistency"],"invalid" if invalid else "consistent")
                self.assertEqual(v["sample_differences"][0]["sample_wall_ns"],p["samples"][0]["counters"]["profile_unix_ns"])
                print("synthetic upstream replay",invalid,v["independent"]["issues"])

    def test_profile_regressions(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            planned=fixture_plan(root)
            base=synthetic_files(planned)
            p="raw/node-1/"+"0"*32+"/server/"
            def remove_endpoint(fs):
                rows=fs[p+"profile-threads.jsonl"].splitlines()
                fs[p+"profile-threads.jsonl"]="\n".join(rows[:-2]+rows[-1:])
            def missing_main(fs):
                rows=[json.loads(l) for l in fs[p+"profile-threads.jsonl"].splitlines()]
                rows[-2]["threads"]=[dict(tid=102,start_ticks=1,cpu_ticks=1,name="other")]
                fs[p+"profile-threads.jsonl"]="\n".join(json.dumps(v) for v in rows)
            for label,mutate,replay,profile in (
                ("missing endpoint",remove_endpoint,"FAILED",False),
                ("missing main identity",missing_main,"FAILED",False),
                ("one queue sample",lambda fs:fs.update({p+"node.log":fs[p+"node.log"].splitlines()[0]+"\n"}),"FAILED",False),
                ("untimed queue sample",lambda fs:fs.update({p+"node.log":re.sub(r"profile_unix_ns=\d+ ","",fs[p+"node.log"],count=1)}),"FAILED",False),
                ("missing profile-complete",lambda fs:fs.pop(p+"profile-complete"),"FAILED",False),
                ("server ERROR",lambda fs:fs.update({p+"node.log":fs[p+"node.log"]+"ERROR synthetic diagnostic\n"}),"FAILED",True),
                ("bad server exit",lambda fs:fs.update({p+"exit":"70"}),"OK",True),
                ("missing server exit",lambda fs:fs.pop(p+"exit"),"OK",True)):
                files=dict(base); mutate(files)
                path=root/(label.replace(" ","-")+".tar.gz")
                archive_files(path,files)
                with Archive(path) as a:
                    private,shared=inspect(a,planned)
                self.assertEqual(shared["upstream_verdict"],"OK")
                self.assertEqual(shared["replay_verdict"],replay)
                self.assertEqual(shared["profile_completeness"]=="complete",profile)
                self.assertEqual(shared["independent"]["consistency"],"consistent")
                self.assertFalse(shared["archival_candidate"],label)
                if label=="untimed queue sample":
                    self.assertIsNone(shared["sample_differences"][0]["sample_wall_ns"])
                print(label,"recorded OK;",replay,shared["profile_completeness"],shared["fidelity_issues"],shared["profile_issues"])

    def test_archive_unsafe(self):
        with tempfile.TemporaryDirectory() as td:
            for name,typeflag in (("../outside",tarfile.REGTYPE),("root/link",tarfile.SYMTYPE)):
                p=Path(td)/"unsafe.tar.gz"
                with tarfile.open(p,"w:gz") as t:
                    obj=tarfile.TarInfo(name)
                    obj.type=typeflag
                    t.addfile(obj)
                with self.assertRaises(ValueError):
                    Archive(p)


class PairTests(unittest.TestCase):
    def make_pair(self,root,client_count=3,client_cores=6):
        planned=fixture_plan(root,client_count=client_count,client_cores=client_cores)
        for i,name in enumerate(("A","A-prime")):
            d=root/name
            (d/"analysis").mkdir(parents=True)
            ep=1800000000000000000+i*100*10**9
            path=d/"run.tar.gz"
            synthetic_archive(path,planned,trial=str(i)*32,cluster_id=i+123,epoch=ep)
            with Archive(path) as ar:
                private,shared=inspect(ar,planned)
            private.update(archive_path=str(path),plan_path=str(d/"plan.json"),analysis_revision="synthetic-revision")
            shared["analysis_revision"]="synthetic-revision"
            invocation=dict(stage="e0",arm=name,block=0,exit=0,analysis_exit=0,begin_ns=ep-10**9,end_ns=ep+20*10**9,
                run_dir=str(d/"run"),archive_path=str(path),infra_revision="synthetic-revision",server_revision=planned["server"],
                argv=["dummy","--out",str(d/"run"),"--suite",str(d/"suite.json"),"--topology",str(d/"topology.json")])
            for file,data in (("analysis/shareable.json",shared),("analysis/private.json",private),
                              ("invocation.json",invocation),("plan.json",planned)):
                (d/file).write_text(json.dumps(data))
        return root/"A",root/"A-prime"

    def test_layout_pairs(self):
        with tempfile.TemporaryDirectory() as td:
            roots={}
            for clients in (1,2,3):
                root=Path(td)/str(clients)
                root.mkdir()
                first,second=self.make_pair(root,clients)
                roots[clients]=(first,second)
                result=compare(first,second)
                self.assertEqual(result["issues"],[],result)
                self.assertEqual(result["ratio_second_over_first"],1)
                # Missing planned client record fails archive analysis even
                # when the recorded summary still claims success.
                planned=read(first/"plan.json")
                files=synthetic_files(planned)
                files.pop("raw/node-6/"+"0"*32+"/client/node.log")
                archive=root/"missing-client.tar.gz"
                archive_files(archive,files)
                with Archive(archive) as ar:
                    _,shared=inspect(ar,planned)
                self.assertFalse(shared["archival_candidate"])
                print("valid same-layout E0 pair and rejected missing client:",clients)
            for a,b in ((1,2),(1,3),(2,3),(3,1)):
                result=compare(roots[a][0],roots[b][1])
                self.assertIn("same planned configuration/seed",result["issues"])
                self.assertIsNone(result["ratio_second_over_first"])

    def test_twelve_core_archives_and_pairing(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            twelve=root/"twelve"; twelve.mkdir()
            six=root/"six"; six.mkdir()
            first,second=self.make_pair(twelve,1,12)
            result=compare(first,second)
            self.assertEqual(result["issues"],[],result)
            old,_=self.make_pair(six,1,6)
            mixed=compare(old,second)
            self.assertIn("same planned configuration/seed",mixed["issues"])
            self.assertIsNone(mixed["ratio_second_over_first"])
            planned=read(first/"plan.json")
            for label,mutate in (
                ("six_core_inventory",lambda fs:fs.update({"inventory.json":json.dumps(synthetic_inventory(planned["requested_topology"],6))})),
                ("missing_worker_cpu",lambda fs: self.mutate_worker(fs,lambda row:row.pop("worker_cpu_seconds"))),
                ("wrong_worker_count",lambda fs: self.mutate_worker(fs,lambda row:row["worker_cpu_seconds"].pop())),
                ("wrong_cpu_sum",lambda fs: self.mutate_worker(fs,lambda row:row.update(process_cpu_seconds=5.0)))):
                files=synthetic_files(planned)
                mutate(files)
                archive=root/(label+".tar.gz")
                archive_files(archive,files)
                with Archive(archive) as ar:
                    _,shared=inspect(ar,planned)
                self.assertFalse(shared["archival_candidate"],label)

    @staticmethod
    def mutate_worker(files,mutate):
        path="raw/node-6/"+"0"*32+"/client/node.log"
        row=json.loads(files[path].splitlines()[1][7:])
        mutate(row)
        files[path]="READY\nRESULT "+json.dumps(row)+"\n"

    def test_pair_without_hashes_and_contradictions(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            first,second=self.make_pair(root)
            self.assertFalse(compare(first,second)["issues"])
            # A copied private session retains its original paths and IDs.
            moved=root/"relocated"
            shutil.copytree(first,moved/"A")
            shutil.copytree(second,moved/"A-prime")
            self.assertFalse(compare(moved/"A",moved/"A-prime")["issues"])
            print("valid E0 pair (also after relocation) without binary hashes or deployment fingerprints")
            # Optional metadata differs; does not prevent a full-workflow comparison.
            path=second/"analysis/shareable.json"
            data=read(path)
            data["binary_hashes"]={"1":"b"*64}
            path.write_text(json.dumps(data))
            self.assertFalse(compare(first,second)["issues"])
            for target,mutation,label in (
                ("invocation.json",lambda d:d.pop("end_ns"),"missing end"),
                ("invocation.json",lambda d:d.update(begin_ns=1),"overlapping executions"),
                ("invocation.json",lambda d:d["argv"].__setitem__(2,"unrelated"),"changed output"),
                ("analysis/private.json",lambda d:d["manifest"].update(trial_id="9"*32),"contradictory embedded trial"),
                ("analysis/private.json",lambda d:d["plan"]["case"].update(seed=1),"changed plan"),
                ("analysis/shareable.json",lambda d:d.update(analysis_revision="different"),"changed analysis revision"),
                ("analysis/private.json",lambda d:d["inventory"]["1"].update(boot_id="unrelated"),"changed inventory"),
                ("analysis/shareable.json",lambda d:d.update(collection_success=False),"failed collection"),
                ("analysis/shareable.json",lambda d:d.update(replay_verdict="FAILED"),"contrary replay")):
                f=second/target
                original=f.read_text()
                d=json.loads(original); mutation(d); f.write_text(json.dumps(d))
                self.assertTrue(compare(first,second)["issues"],label)
                f.write_text(original)
                print("pair rejects",label)
            self.assertTrue(compare(second,first)["issues"])


    def test_pair_requires_both_integer_zero_exits(self):
        with tempfile.TemporaryDirectory() as td:
            first,second=self.make_pair(Path(td))
            positive=compare(first,second)
            self.assertEqual(positive["issues"],[])
            self.assertEqual(positive["ratio_second_over_first"],1.0)
            for i,arm in enumerate((first,second)):
                path=arm/"invocation.json"
                good=read(path)
                for field,step in (("exit","controller execution"),("analysis_exit","analysis execution")):
                    for tag,value in (("failed",1),("negative",-1),("missing",None),("null",None),
                                      ("false",False),("true",True),("float",0.0),("string","0"),
                                      ("list",[]),("object",{})):
                        with self.subTest(arm=arm.name,field=field,case=tag):
                            receipt=dict(good)
                            if tag=="missing":
                                del receipt[field]
                            else:
                                receipt[field]=value
                            path.write_text(json.dumps(receipt))
                            try:
                                result=compare(first,second)
                                self.assertEqual(result["matching_gate"],"not established")
                                self.assertIsNone(result["ratio_second_over_first"])
                                self.assertEqual(result["trial_ids"],positive["trial_ids"])
                                self.assertEqual(result["arm_summaries"],positive["arm_summaries"])
                                observed="missing" if tag=="missing" else json.dumps(value)
                                self.assertEqual(result["issues"],[
                                    f"{('first','second')[i]} arm {arm.name} trial {positive['trial_ids'][i]}: "
                                    f"{step} (invocation.{field}) expected integer zero, got {observed}"])
                                self.assertEqual(read(path),receipt)
                            finally:
                                path.write_text(json.dumps(good))
            self.assertEqual(compare(first,second),positive)
            print("pair rejects 40 invalid receipt values across both arms and steps; ratios withheld")

if __name__=="__main__":
    unittest.main(verbosity=2)
