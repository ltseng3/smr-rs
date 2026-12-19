"""PI-only record an explicit controller invocation and exit, separate from donor archive."""
import argparse
import json
from pathlib import Path
import subprocess
import time

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pi-execute",action="store_true",required=True)
    p.add_argument("--record",type=Path,required=True)
    p.add_argument("--arm",required=True)
    p.add_argument("argv",nargs=argparse.REMAINDER)
    a=p.parse_args()
    argv=a.argv[1:] if a.argv and a.argv[0]=="--" else a.argv
    if not argv:
        p.error("explicit command required")
    a.record.parent.mkdir(parents=True,exist_ok=True)
    ledger=dict(arm=a.arm,argv=argv,begin_ns=time.time_ns(),end_ns=None,exit=None)
    with a.record.open("x") as f:
        json.dump(ledger,f,indent=2)
    try:
        ledger["exit"]=subprocess.call(argv)
    finally:
        ledger["end_ns"]=time.time_ns()
        tmp=a.record.with_suffix(".tmp")
        tmp.write_text(json.dumps(ledger,indent=2)+"\n")
        tmp.replace(a.record)
    raise SystemExit(ledger["exit"])
