# What the Rabia-RS benchmark client counts

**Question.** Does a counted completion mean the client received the right value? The Rabia-RS V15b.6 scalar benchmark client checks the reply format and time. It has no model of the key-value store. Two different histories can therefore produce the same counters and histogram.

## A distinguishing history

Start with an empty store. One client sends two separate calls on the same simulated stream. It waits for the Put response before invoking Get. No other operation can affect the key.

| Event | Correct history | Deliberately incorrect history |
|---|---|---|
| Invoke | `Put(1, 8)` | `Put(1, 8)` |
| Response | `None` | `None` |
| Invoke | `Get(1)` | `Get(1)` |
| Response | `8` | `9` |
| In-window counts | One write and one read | One write and one read |
| Legal under the [sequential service](../../SPECIFICATION.md#sequential-service)? | Yes | No |

Put returns the **previous** value, so absence is correct for the first write. After it returns, key 1 maps to 8. Real-time precedence forces the write before the read in any linearization. There is no intervening writer that could explain 9. Both calls are complete. No assumption about packet timing, quorum selection or clock synchronization is needed.

The [scalar application path](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/src/binary.rs#L174-L185) delegates to a [store whose write returns the old value](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/src/binary_store.rs#L295-L312). The replay below supplies both responses directly to the real client functions. No server, network, consensus engine or store runs. This is a test of measurement scope. It provides no evidence that Rabia-RS emitted an incorrect value.

## Why the measurements coincide

1. [read_reply](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/experiments/client.py#L63-L81) accepts a scalar value encoded as a two-byte length of 9, tag 1 and eight data bytes. Values 8 and 9 differ in the last byte. Both encodings are legal.
2. [request_group](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/experiments/client.py#L82-L116) handles overload separately. For an ordinary reply it records elapsed time and increments a read or write counter if the observed time is strictly before the deadline. It never compares the data bytes with an expected value.
3. [workload](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/experiments/client.py#L374-L386) computes `completed` by adding the two counts. Aggregated counts and latencies cannot recover discarded result values.

A malformed tag and a late value are useful controls. The former raises an error. A reply exactly at the deadline increments the late counter even if it carries the correct value.

## Replay offline

Use Python 3.12 and point `RABIA_RS` at an existing checkout of [V15b.6](https://github.com/ltseng3/rabia-rs/tree/b0b058dc8ae3227ba235836b41edb1a4f4905053). The script checks both imported files, uses a scripted clock and compares the full response counters and histogram for the two histories.

```sh
python3 -I -B -S - "$RABIA_RS" <<'PY'
import asyncio
import hashlib
import io
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

src = Path(sys.argv[1]).resolve() / "experiments"
pins = {
    "client.py": "c6cfb9b1369ea6868a8e29716ecaaff94791a59c685ffcda82153269a98efae9",
    "driver_pool.py": "b2faf779ea7f22b8c86dcde7d634f23a31cb4c76502108f7a9b9849d8f2db913",
}
for name, digest in pins.items():
    if hashlib.sha256((src / name).read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected source revision for {name}")
sys.path.insert(0, str(src))
import client


class Stream:
    def __init__(self, data):
        self.buf = io.BytesIO(data)
        self.frames = []

    async def readexactly(self, n):
        chunk = self.buf.read(n)
        if len(chunk) != n:
            raise asyncio.IncompleteReadError(chunk, n)
        return chunk

    def write(self, frame):
        self.frames.append(frame)

    async def drain(self):
        pass

    def close(self):
        pass

    async def wait_closed(self):
        pass


async def observe(value, tag=1, get_time=300_000):
    # Timestamps are synthetic nanoseconds. Only the client module sees them.
    client.time = SimpleNamespace(monotonic_ns=iter([100_000, get_time]).__next__)
    previous = bytes.fromhex("00 01 00")
    result = bytes([0, 9, tag]) + value.to_bytes(8, "big")
    stream = Stream(previous + result)
    hist = Counter()
    put, get = client.Replies(), client.Replies()
    p = client.REQUEST_FRAME.pack(14, 7, 1, 1, 8)
    g = client.REQUEST_FRAME.pack(14, 7, 0, 1, 0)
    session = await client.request_group(
        (stream, stream), None, p, [1], 400_000, 0, hist, put
    )
    assert put.writes == 1
    await client.request_group(session, None, g, [0], 400_000, 200_000, hist, get)
    assert stream.frames == [p, g] and stream.buf.read() == b""
    return put, get, hist


async def main():
    correct = await observe(8)
    wrong = await observe(9)
    assert correct == wrong
    for label, (p, g, hist) in [
        ("8", correct), ("9", wrong), ("8 at deadline", await observe(8, get_time=400_000))
    ]:
        print(label, p.writes, g.reads, g.late, dict(hist))
    try:
        await observe(9, tag=2)
    except ValueError as exc:
        assert "invalid response tag" in str(exc)
        print("invalid tag", type(exc).__name__)
    else:
        raise AssertionError("malformed reply was accepted")


asyncio.run(main())
PY
```

The output columns for valid frames are case, writes, reads, late and histogram. The fixed 100 µs durations fall in zero-based bin 10 with a bin width of 10 µs. These synthetic timings have no performance interpretation.

```text
8 1 1 0 {10: 2}
9 1 1 0 {10: 2}
8 at deadline 1 0 1 {10: 1}
invalid tag ValueError
```

## What to check separately

Use the unchanged benchmark client for matched performance measurements. Exercise value semantics separately with a known initial state and a sequential oracle. With concurrent clients, another operation can legitimately overwrite the key. A last-write check based on a single client's memory could then reject a legal read.

For concurrent testing, retain invocation and response events, operation arguments, results, identities, timeouts and reliable ordering constraints. Check whether the history admits a legal linearization. Preserve uncertain effects of pending calls. Cross-host timestamps require justified clock bounds. A passing history check covers the recorded history. The [V07 and V10 proof obligations](../../VERIFICATION.md#theorem-ledger) concern response correspondence and all allowed finite histories respectively.

See the [glossary](../../GLOSSARY.md) and [measurement contract](../../EXPERIMENTS.md#measurement-contract).
