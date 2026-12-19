"""Pure offline synthetic validation. No sockets, SSH, build or workload."""
import asyncio
from collections import Counter
import copy
import io
import json
import os
from pathlib import Path
import random
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from plan import read,verify,plan
from check import reconcile,sample_differences,Archive,inspect
import echo
from pair import compare

D=Path(os.environ["I1_DONOR"]).resolve()
verify(D)
sys.path.insert(0,str(D/"experiments"))
import client
import metrics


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
                ("missing_field",lambda x:x["records"][0].pop("received_wire_bytes")),
                ("wrong_trial",lambda x:x["records"][0].update(trial_id="wrong")),
                ("bad_hist_units",lambda x:x["records"][0].update(bin_ns=1000)),
                ("impossible_group",lambda x:x["records"][0].update(sent_groups=2,sent_wire_bytes=1034))):
            doc=fixture("positive")
            mutate(doc)
            self.assertEqual(assess(doc)["consistency"],"invalid",label)
            if label=="zero_bytes":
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


def synthetic_archive(path, planned, invalid=False):
    """Full mocked donor archive; synthetic identities and TEST-NET addresses only."""
    case=planned["case"]
    trial="0"*32
    folder="trial"
    epoch=1800000000000000000
    begin=epoch+4*10**9
    files={}
    def put(p,v):
        files[p]=v if isinstance(v,str) else json.dumps(v)
    topo=dict(replicas=[1,2,3],clients=[6,7,8],controller_node_id=4,peer_port=7000,client_port=8000,
              nodes=[dict(id=n,tcp_ip=f"192.0.2.{n}") for n in (1,2,3,4,6,7,8)])
    put("topology.json",[topo])
    put("source.json",dict(commit=planned["server"],controller=4,clock_tolerance_ms=100,remote_dir="/tmp/rabia-synthetic"))
    put("suite.json",dict(read(HERE.parent/"golden/cap128-only.json"),repetitions=1,queue_capacity=65536,seed=case["seed"]))
    put("inventory.json",{str(n):dict(boot_id=f"synthetic-{n}",server_cpus=list(range(8)),client_cpus=list(range(6))) for n in (1,2,3,4,6,7,8)})
    put("binary-hashes.json",{str(n):"a"*64 for n in (1,2,3)})
    put("clock-preflight.json",{str(n):[-100,100] for n in (6,7,8)})
    manifest=dict(case=case,trial_id=trial,start_ns=epoch,valid=True,execution_complete=True,
        client_plan=planned["client_plan"],client_targets=planned["client_targets"],summary=dict(status="OK"),remote_folder="/tmp/rabia-synthetic/runs/"+trial,
        clock_offset_bounds_ns={str(n):[-100,100] for n in (1,2,3,6,7,8)},errors=[],cleanup_errors=[],collection_errors=[])
    for n in (1,2,3):
        put(f"build-{n}.log","Synthetic only; no cargo build")
    conf="123\n"+str(case["seed"])+"\n"+"".join(f"192.0.2.{n}:7000 192.0.2.{n}:8000\n" for n in (1,2,3))
    put(folder+"/cluster.conf",conf)
    records=[]
    for n in (1,2,3,6,7,8):
        root=f"raw/node-{n}/{trial}/"+("client/" if n>=6 else "server/")
        put(root+"exit","0")
        put(root+"pid","123")
        put(root+"launch","")
        if n<6:
            put(root+"cluster.conf",conf)
            put(root+"profile-window.json",dict(begin_ns=begin,duration_ns=10**10))
            put(root+"profile-complete","")
            put(root+"profile-threads.jsonl",json.dumps(dict(begin_ns=begin,duration_ns=10**10))+"\n"+json.dumps(dict(sampler_cpu_ns=1)))
            put(root+"node.log",f"rabia_stats replica={n-1} installed=110 merged=103 applied=101\n")
        else:
            offset,count=planned["client_plan"][str(n)]
            rows=[r for r in planned["worker_schedule"] if r["node"]==n]
            ops=sum(r["measured_ops"] for r in rows)
            groups=sum(r["measured_groups"] for r in rows)
            put(root+"client.json",dict(case,node=n,trial_id=trial,offset=offset,clients=count,
                       targets=planned["client_targets"][str(n)],host_offer_rate=ops//10,seed=case["seed"],
                       addresses=[[f"192.0.2.{i}",8000] for i in (1,2,3)]))
            put(root+"start.json",dict(start_ns=epoch))
            r=dict(node=n,trial_id=trial,clients=128,measurement_seconds=10,scheduled_measurement_ns=begin,
                   bin_ns=10000,errors=0,process_cpu_seconds=1,max_worker_cpu_seconds=.25,
                   start_late_ns=0,drain_ns=0,max_dispatch_lag_ns=0,scheduled=ops,sent=ops,sent_groups=groups,
                   unsent=0,pacing_missed=0,pool_missed=0,pre_send_failed=0,completed=ops,reads=ops//2,
                   writes=ops-ops//2,late=0,rejected=0,unknown=0,histogram={"199":ops},
                   sent_wire_bytes=0 if invalid and n==6 else 16*ops+5*groups,received_wire_bytes=3*ops)
            records.append(r)
            put(root+"node.log","READY\nRESULT "+json.dumps(r)+"\n")
    put(folder+"/client-results.json",records)
    manifest["summary"]=metrics.summarize(case,records,{6:128,7:128,8:128},trial)
    put(folder+"/manifest.json",manifest)
    with tarfile.open(path,"w:gz") as t:
        for p,v in files.items():
            data=v.encode()
            m=tarfile.TarInfo("synthetic/"+p)
            m.size=len(data)
            t.addfile(m,io.BytesIO(data))


class ArchiveTests(unittest.TestCase):
    def test_archive(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            plan(D,root/"plan",0)
            planned=read(root/"plan/planned.json")
            for invalid in (False,True):
                path=root/f"synthetic-{invalid}.tar.gz"
                synthetic_archive(path,planned,invalid)
                with Archive(path) as a:
                    _,v=inspect(a,planned)
                self.assertEqual(v["archival_candidate"],not invalid,v)
                self.assertEqual(v["upstream_verdict"],"OK")
                self.assertEqual(v["independent"]["consistency"],"invalid" if invalid else "consistent")
                print("synthetic archive",invalid,v["independent"]["issues"])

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
    def test_pair_binary_and_order(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            binary={str(n):"a"*64 for n in (1,2,3)}
            for i,name in enumerate(("A","A-prime")):
                d=root/name
                (d/"host").mkdir(parents=True)
                shared=dict(archival_candidate=True,case={"seed":2026},block=0,
                            raw_sha256=str(i)*64,proposed_order=["A","A-prime"],binary_hashes=binary,
                            independent=dict(summary=dict(client_observed_goodput=10)))
                private=dict(trial_id=str(i),cluster_id=i,topology={"synthetic":True},
                             inventory={str(n):{"boot_id":str(n)} for n in (1,2,3,4,6,7,8)})
                host={str(n):dict(boot_id=str(n),python="synthetic",executable_sha256="c"*64,
                                  stdlib_sha256="d"*64,env={},sys_path=[],matches_pin=True,
                                  binary_sha256=binary.get(str(n))) for n in (1,2,3,4,6,7,8)}
                for file,data in (("shareable.json",shared),("private.json",private),
                                  ("invocation.json",dict(exit=0,arm=name,begin_ns=2*i,end_ns=2*i+1)),
                                  ("host/private-host-fingerprints.json",host)):
                    (d/file).write_text(json.dumps(data))
            first,second=root/"A",root/"A-prime"
            self.assertFalse(compare(first,second)["issues"])
            self.assertIn("actual order",compare(second,first)["issues"])
            data=read(second/"shareable.json")
            data["binary_hashes"]["2"]="b"*64
            (second/"shareable.json").write_text(json.dumps(data))
            self.assertIn("per-host binary identity",compare(first,second)["issues"])
            print("synthetic pair: binary mismatch and reversed order detected")

if __name__=="__main__":
    unittest.main(verbosity=2)
