"""PI-ONLY post-run fingerprint, after processes stop. No setup/build/workload."""
import argparse
import json
from pathlib import Path
import shlex
import sys

from plan import HERE,PINS,read,require,write,verify

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pi-execute",action="store_true",required=True)
    p.add_argument("--donor",type=Path,required=True)
    p.add_argument("--run-dir",type=Path,required=True)
    p.add_argument("--identity")
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    verify(a.donor.resolve())
    sys.path.insert(0,str(a.donor.resolve()/"experiments"))
    from cluster import Topology,Remote
    from run import parallel
    import re
    source=read(a.run_dir/"source.json")
    topo=Topology.from_doc(read(a.run_dir/"topology.json")[0])
    inventory=read(a.run_dir/"inventory.json")
    remote=Remote(source["ssh_user"],a.identity,local_node_id=4)
    root=source["remote_dir"]
    require(re.fullmatch(r"/tmp/rabia-[A-Za-z0-9_.-]+",root),"bad remote path")
    nodes=tuple(topo.by_id(n) for n in (1,2,3,4,6,7,8))
    prog=(HERE/"runtime_probe.py").read_text()
    def get(n):
        try:
            d=json.loads(remote.command(n,shlex.join(["python3","-B","-c",prog]),timeout=180))
            require(d["boot_id"]==inventory[str(n.id)]["boot_id"],"boot identity changed")
            if n.id!=4:
                paths=[k for k in PINS["sha256"] if k.startswith("experiments/") and k.endswith(".py")]
                paths+=["Cargo.lock"]
                check=remote.command(n,"cd "+shlex.quote(root)+" && sha256sum "+shlex.join(paths),timeout=45)
                actual={name.strip():h for h,name in (line.split(maxsplit=1) for line in check.splitlines())}
                d["deployed_module_hashes"]=actual
                d["matches_pin"]=all(actual.get(k)==PINS["sha256"][k] for k in paths)
                if n.id in topo.replicas:
                    d["binary_sha256"]=remote.command(n,"sha256sum "+shlex.quote(root+"/target/release/rabia-server")).split()[0]
            # Snapshot after run, NOT window-aligned NIC or CPU evidence.
            d["post_run_system"]=remote.command(n,"date +%s%N; cat /proc/stat /proc/net/dev; lscpu; ip -s link")
            return n.id,d
        except Exception as e:
            return n.id,dict(error=str(e))
    a.out.mkdir(parents=True,mode=0o700)
    result=dict(parallel(nodes,get))
    write(a.out/"private-host-fingerprints.json",result)
    print("Private post-run fingerprint; compare boot ID, modules, binary, interpreter and settings per host")
    raise SystemExit(int(any("error" in v or v.get("matches_pin") is False for v in result.values())))
