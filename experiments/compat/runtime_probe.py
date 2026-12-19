"""PI-side interpreter/module/OS fingerprint. Run outside all measured windows."""
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import sysconfig


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def fingerprint():
    stdlib=Path(sysconfig.get_path("stdlib"))
    h=hashlib.sha256()
    count=0
    for p in sorted(stdlib.rglob("*")):
        rel=p.relative_to(stdlib)
        if (not p.is_file() or any(x in ("__pycache__","site-packages","dist-packages") for x in rel.parts)
                or p.suffix in (".pyc",".pyo")):
            continue
        h.update(str(rel).encode()+b"\0"+digest(p).encode()+b"\n")
        count+=1
    return dict(python=sys.version,executable=sys.executable,executable_sha256=digest(Path(sys.executable)),
                stdlib_sha256=h.hexdigest(),stdlib_files=count,sys_path=sys.path,
                boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                platform=platform.platform(),cpu_affinity=sorted(os.sched_getaffinity(0)),
                env={k:v for k,v in os.environ.items() if k in ("PYTHONPATH","PYTHONHOME","PYTHONHASHSEED","RUSTFLAGS","CARGO_ENCODED_RUSTFLAGS","RUSTUP_TOOLCHAIN","LD_PRELOAD","LD_LIBRARY_PATH")},
                loaded_modules={name:digest(Path(mod.__file__)) for name,mod in list(sys.modules.items())
                                if getattr(mod,"__file__",None) and Path(mod.__file__).is_file()})


if __name__=="__main__":
    print(json.dumps(fingerprint(),sort_keys=True))
