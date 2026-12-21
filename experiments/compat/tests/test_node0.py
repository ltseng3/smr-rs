"""Offline only. Use donor dry runs and simulated stage outputs, never SSH or apt."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

C = Path(__file__).resolve().parents[1]
D = Path(os.environ["I1_DONOR"]).resolve()
sys.path[:0] = [str(C), str(D / "experiments")]
import prepare_fresh_pilot as pilot
from cluster import Topology
import pi_stage
from plan import plan, role_check


class Controller(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "smr-pilot"
        self.root.mkdir()
        self.enterContext(patch.multiple(pilot, ROOT=self.root, C=C, D=D))
        self.enterContext(patch.object(pilot, "sources"))
        self.enterContext(patch.object(pilot.socket, "gethostname", return_value="node0.example"))

    def test_controller_address(self):
        for name, ip, flags, valid in (("node0.example", "10.10.1.1", ["UP"], True),
                                       ("node0", "10.10.1.1", [], False),
                                       ("node0", "10.10.1.4", ["UP"], False),
                                       ("node3", "10.10.1.1", ["UP"], False)):
            interfaces = [dict(flags=flags, addr_info=[dict(local=ip)])]
            with self.subTest(name=name, ip=ip, flags=flags), patch.object(pilot.socket, "gethostname", return_value=name), \
                    patch.object(subprocess, "check_output", return_value=json.dumps(interfaces)):
                if valid:
                    pilot.check_controller()
                else:
                    self.assertRaises(ValueError, pilot.check_controller)
        pilot.sources.assert_not_called()

    def test_profile_and_upstream_dry_runs(self):
        for bad in [4, 8]:
            self.assertRaises(ValueError, pilot.topology, bad, "pi")
        for n in (5, 6, 7):
            path = self.root / f"nodes-{n}.json"
            path.write_text(json.dumps(pilot.topology(n, "pi")))
            topo = Topology.load(path)
            self.assertEqual(topo.by_id(topo.controller_node_id).tcp_ip, "10.10.1.1")
            self.assertEqual([topo.by_id(i).ssh_host for i in topo.replicas],
                             ["10.10.1.2", "10.10.1.3", "10.10.1.4"])
            self.assertEqual([topo.by_id(i).tcp_ip for i in topo.clients],
                             [f"10.10.1.{i}" for i in range(5, n + 1)])
            self.assertEqual(role_check(topo),tuple(topo.clients))
            for block in (0,1):
                out=self.root / f"plan-{n}-{block}"
                plan(D, out, block, path)
                planned=json.loads((out/"planned.json").read_text())
                self.assertEqual(planned["case"]["client_hosts"],n-4)
                self.assertEqual(planned["case"]["seed"],2026+1000003*block)
                self.assertEqual(len(planned["worker_schedule"]),6*(n-4))
                self.assertEqual(planned["totals"]["measured_ops"],13000000)
                self.assertEqual([planned["totals"][f"sockets_r{i}"] for i in range(3)],[128]*3)
                self.assertTrue(all(v[1]==384//(n-4) for v in planned["client_plan"].values()))
            for mode in ("--setup", "--preflight-only", "--smoke"):
                output = subprocess.check_output([sys.executable, "-B", "experiments/run.py",
                    "--dry-run", mode, "--topology", path, "--suite", C / "golden/cap128-only.json",
                    "--repetitions", "1"], cwd=D, text=True)
                case, = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
                self.assertEqual(case["client_hosts"], n - 4)
                if mode == "--smoke":
                    self.assertEqual((case["total_clients"], case["duration_seconds"]), (2*(n-4), 3))

    def simulate(self, fail=False):
        original = pi_stage.run_stage
        self.enterContext(patch("pi_stage.git_revision"))
        self.enterContext(patch("pi_stage.verify"))
        # Model a separate checkout under the fake home even when the
        # local test runner puts temporary files inside its repository.
        self.enterContext(patch.object(pi_stage,"HERE",self.root.parent/"checkout/experiments/compat"))
        calls = []

        def controller(argv, **kwargs):
            calls.append(argv)
            run = Path(argv[argv.index("--out") + 1])
            run.mkdir()
            if fail:
                kwargs["stdout"].write("simulated SSH permission denied\n")
                return 255
            if Path(argv[2]).name=="calibrate.py":
                (run/"manifest.json").write_text(json.dumps({k:True for k in
                    ("execution_complete","cleanup_success","collection_success","measurement_valid")}))
            elif "--smoke" in argv:
                data = json.dumps(dict(valid=True, execution_complete=True, summary=dict(status="OK"),
                                       errors=[], cleanup_errors=[], collection_errors=[])).encode()
                info = tarfile.TarInfo("run/trial/manifest.json")
                info.size = len(data)
                with tarfile.open(run.with_suffix(".tar.gz"), "w:gz") as archive:
                    archive.addfile(info, io.BytesIO(data))
            else:
                for name in ("source", "topology", "inventory", "clock-preflight"):
                    (run / f"{name}.json").write_text("{}")
            return 0

        actual_script=pilot.run_script
        def dispatch(script,*args):
            if Path(script).name=="plan.py":
                actual_script(script,*args)  # real upstream dry-runs only
                return
            assert Path(script).name=="pi_stage.py"
            with patch.object(sys,"argv",[str(script),*map(str,args)]):
                if pi_stage.main():
                    raise ValueError(f"{args[0]} did not pass")
        self.enterContext(patch.object(pilot,"run_script",side_effect=dispatch))
        self.enterContext(patch.object(pi_stage, "run_stage", side_effect=lambda *a: original(*a, call=controller)))
        self.enterContext(patch.object(pilot, "check_controller"))
        self.enterContext(patch.object(os, "geteuid", return_value=1000))
        self.enterContext(patch.object(os, "umask"))
        self.enterContext(patch.dict(os.environ, {"PYTHONPATH": "/wrong", "TOPO": "", "D": ""}))
        return calls

    def invoke(self, *argv):
        with patch.object(sys, "argv", ["pilot.py", *argv]):
            pilot.main()

    def test_one_setup_then_explicit_smoke(self):
        calls = self.simulate()
        self.invoke("setup", "5")
        self.assertEqual(len(calls), 2)
        self.assertIn("--setup", calls[0])
        self.assertIn("--preflight-only", calls[1])
        self.invoke("smoke")
        self.assertIn("--smoke", calls[2])
        self.assertTrue((self.root / "current/smoke/SUCCESS").exists())
        self.assertEqual(len(calls), 3)
        with self.assertRaisesRegex(ValueError, "required earlier stage incomplete"):
            self.invoke("baseline")
        self.invoke("calibrate","650000")
        self.assertTrue((self.root / "current/cal-650000-d6-r8-delay0-slow0/SUCCESS").is_file())
        self.assertEqual(len(calls),4)

    def test_twelve_core_launcher_and_prerequisites(self):
        calls=self.simulate()
        # This remains a distinct configuration with its own session.
        self.invoke("setup","5","--client-cores","12")
        work=(self.root/"current").resolve()
        self.assertIn("n5-c12-",work.name)
        planned=json.loads((work/"block0/planned.json").read_text())
        self.assertEqual(planned["case"]["client_cores"],12)
        self.assertEqual(len(planned["worker_schedule"]),12)
        self.invoke("smoke")
        for rate in ("650000","1000000","1300000"):
            with self.assertRaisesRegex(ValueError,"required earlier stage incomplete"):
                self.invoke("baseline")
            self.invoke("calibrate",rate)
            argv=calls[-1]
            self.assertEqual(argv[argv.index("--driver-cores")+1],"12")
            self.assertTrue((work/f"cal-{rate}-d12-r8-delay0-slow0/SUCCESS").is_file())
        # No host calls after accidental plan/preflight allocation drift.
        suite=work/"preflight/suite.json"
        before=suite.read_text()
        suite.write_text(json.dumps(dict(client_cores=6)))
        count=len(calls)
        with self.assertRaisesRegex(ValueError,"allocation differs"):
            self.invoke("baseline")
        self.assertEqual(len(calls),count)
        suite.write_text(before)
        with self.assertRaisesRegex(ValueError,"only for five nodes"):
            self.invoke("setup","6","--client-cores","12","--new")
        self.assertEqual((self.root/"current").resolve(),work)

    def test_failed_setup_stops_and_preserves(self):
        calls = self.simulate(fail=True)
        with self.assertRaisesRegex(ValueError, "setup did not pass"):
            self.invoke("setup", "6")
        old = (self.root / "current").resolve()
        self.assertFalse((old / "preflight").exists())
        self.assertTrue((old / "BLOCKED").is_dir())
        self.assertRaises(ValueError, self.invoke, "smoke")
        self.assertRaises(ValueError, self.invoke, "setup", "6")
        self.assertEqual(len(calls), 1)
        self.assertRaises(ValueError, self.invoke, "setup", "6", "--new")
        self.assertNotEqual((self.root / "current").resolve(), old)
        self.assertIn("permission denied", (old / "setup/controller.log").read_text())

    def test_all_layouts_use_same_stage_cli(self):
        self.simulate()
        for n in (5,6,7):
            with self.subTest(n=n), patch.object(pilot, "run_script") as runner:
                self.invoke("setup", str(n),"--new")
                self.assertEqual([call.args[0].name for call in runner.call_args_list],
                                 ["plan.py", "plan.py", "pi_stage.py", "pi_stage.py"])
                self.assertIn("--allow-setup", runner.call_args_list[2].args)
                self.assertIn("preflight", runner.call_args_list[3].args)
                self.invoke("e0", "1", "A-prime")
                self.assertEqual(runner.call_args.args[-3:],
                                 ((self.root / "current").resolve() / "block1", "--arm", "A-prime"))
