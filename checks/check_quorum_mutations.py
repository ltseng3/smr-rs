#!/usr/bin/env python3
"""R2.1 proof sensitivity. Require the intended diagnostic in a clean copy."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence" / "quorum-mutations"
ENTRY = "spec/quorum_entry.rs"
ROW = "src/quorum.rs"
WITNESS = "spec/quorum_witnesses.rs"

# Name, file, unique before and after, expected diagnostic file and source.
CASES = [
    ("omit_present_count", "src/rules.rs",
     "received_count(s.drop_last()) + if s.last().is_some() { 1nat } else { 0nat }",
     "received_count(s.drop_last())", ROW,
     "sender_row::occupied(s) == rules::received_count(s)"),
    ("wrong_majority", "src/replica.rs", "(self.n / 2 + self.n % 2) as usize",
     "(self.n / 2) as usize", "src/replica.rs", "q == (self.size() + 1) / 2"),
    ("duplicate_success", ROW, "                        Ok(false)\n",
     "                        Ok(true)\n", ROW, "assert(!seen(w, i as int))"),
    ("hide_conflict", ROW, "                        Err(Error::ConflictingDuplicate { sender })",
     "                        Ok(false)", ROW, "r == classify(old(self).view()"),
    ("lose_call", ROW, "self._calls@ = self._calls@.push((sender, value));",
     "self._calls@ = self._calls@.push((PeerId(0), value));", ROW,
     "assert(self.selected() == w.push((sender, value)))"),
    ("count_duplicates", ROW, "&& !seen(w, a.0.0 as int)", "&& true", ROW,
     "assert(self.selected() == w);"),
    ("premature_ready", ROW, "self.row.ready()", "true", ROW,
     "r == (sender_row::occupied(self.view()) == self.threshold())"),
    ("wrong_slice", ROW, "(self.row.entries(), self.row.quorum())",
     "(&[], self.row.quorum())", ROW, "r.0@ == self.view()"),
    ("wrong_threshold", ROW, "(self.row.entries(), self.row.quorum())",
     "(self.row.entries(), 1usize)", ROW, "r.1 == self.threshold()"),
    ("proposal_wrong_q", ROW, "rules::uniform(entries, q)",
     "rules::uniform(entries, 1usize)", ROW, "rules::uniform_ok(self.view(), self.threshold(), r)"),
    ("state_wrong_q", ROW, "rules::resolve_states(entries, q)",
     "rules::resolve_states(entries, 1usize)", ROW, "rules::state_resolution_ok(self.view(), self.threshold(), r)"),
    ("vote_wrong_q", ROW, "rules::resolve_votes(entries, q)",
     "rules::resolve_votes(entries, 1usize)", ROW, "rules::resolution_ok(self.view(), self.threshold(), r)"),
    ("unjustified_self", ENTRY, "&&& e.legal.contains(p.issue)",
     "&&& (i == 0 || e.legal.contains(p.issue))", WITNESS,
     "assert(!eligible(missing, 0, c.history()[0]))"),
    ("omit_receipt", ENTRY, "&&& t[p.receive] == Event::Receive(k, msg, e.owner)",
     "&&& true", WITNESS, "assert(!eligible(with_receipt(e, wrong_slot), 3, h[3]))"),
    ("dispatch_is_emission", ENTRY, "&&& t[p.emit] == Event::Emit(k, msg, e.owner)",
     "&&& true", WITNESS, "assert(!eligible(skipped, 3, h[3]))"),
    ("sort_by_arrival", ENTRY, "(#[trigger] e.links[i]).collect < (#[trigger] e.links[j]).collect",
     "(#[trigger] e.links[i]).receive < (#[trigger] e.links[j]).receive",
     WITNESS, "assert(linked(h,5,e))"),
]


def check(name, path, old, new, source, obligation):
    with tempfile.TemporaryDirectory(prefix="quorum-") as tmp:
        root = Path(tmp)
        for part in ("src", "spec"):
            shutil.copytree(ROOT / part, root / part)
        file = root / path
        before = file.read_text()
        if before.count(old) != 1:
            raise ValueError(f"{name} mutation anchor is not unique")
        file.write_text(before.replace(old, new))
        expected = [i for i, line in enumerate((root / source).read_text().splitlines(), 1)
                    if obligation in line]
        if len(expected) != 1:
            raise ValueError(f"{name} diagnostic anchor is not unique")
        cmd = [os.environ.get("VERUS_BIN", "verus"), "--no-cheating", ENTRY]
        result = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=120)
        log = result.stdout + "\n" + result.stderr
        (OUT / (name + ".log")).write_text(log)
        count = re.search(r"verification results::\s*\d+ verified,\s*([1-9]\d*) errors?", log)
        locations = re.findall(r"^error: (assertion failed|postcondition not satisfied)\n"
                               r"\s+--> (.+?):(\d+):\d+", log, re.M)
        matched = any(os.path.normpath(p) == source and int(line) == expected[0]
                      for _, p, line in locations)
        inconclusive = re.search(r"timed out|timeout|resource limit|internal error|error\[E", log, re.I)
        passed = result.returncode == 1 and count and matched and not inconclusive
        print(f"{name}: {'PASS' if passed else 'FAIL'} exit={result.returncode} "
              f"expected={source}:{expected[0]} {obligation}", flush=True)
        return bool(passed)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    outcomes = [check(*case) for case in CASES]
    raise SystemExit(0 if all(outcomes) else 1)
