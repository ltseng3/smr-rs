"""Calibration-only scalar framing responder, NOT a KV service or correctness oracle.

No socket is opened on import; the PI explicitly invokes --serve.
"""
import argparse
import asyncio
import json
import os
import signal
import struct
import time

ABSENT=b"\x00\x01\x00"
VALUE=b"\x00\x09\x01"+bytes(8)


async def scalar(reader, size):
    if size!=14:
        raise ValueError("invalid scalar size")
    tag,op,key,value=struct.unpack(">BBIQ",await reader.readexactly(size))
    if tag!=7 or op not in (0,1):
        raise ValueError("invalid scalar tag/op")
    return op


async def read_group(reader):
    size=int.from_bytes(await reader.readexactly(2),"big")
    if size==3:
        tag,count=struct.unpack(">BH",await reader.readexactly(3))
        if tag!=6 or not 2<=count<=64:
            raise ValueError("invalid group")
        return [await scalar(reader,int.from_bytes(await reader.readexactly(2),"big")) for _ in range(count)]
    return [await scalar(reader,size)]


def replies(ops, group_index=0):
    # 7/8 long, 1/8 short, independent of operation semantics and no state.
    return b"".join(ABSENT if (group_index+i)%8==0 else VALUE for i,_ in enumerate(ops))


async def serve(args):
    counts=dict(groups=0,ops=0,invalid=0,partial_eof=0,reply_bytes=0)
    stop=asyncio.Event()
    loop=asyncio.get_running_loop()
    for sig in (signal.SIGTERM,signal.SIGINT):
        loop.add_signal_handler(sig,stop.set)
    cpu0=time.process_time_ns()
    wall0=time.monotonic_ns()

    async def handler(reader,writer):
        try:
            while True:
                ops=await read_group(reader)
                data=replies(ops,counts["groups"])
                if args.delay_us:
                    await asyncio.sleep(args.delay_us/1e6)
                writer.write(data)
                await writer.drain()
                counts["groups"]+=1
                counts["ops"]+=len(ops)
                counts["reply_bytes"]+=len(data)
        except asyncio.IncompleteReadError as e:
            if e.partial:
                counts["partial_eof"]+=1
        except (ConnectionError,OSError):
            pass
        except ValueError:
            counts["invalid"]+=1
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    async with await asyncio.start_server(handler,args.bind,args.port,reuse_port=True,backlog=512):
        print("READY",flush=True)
        await stop.wait()
    print("ECHO "+json.dumps(dict(counts,cpu_ns=time.process_time_ns()-cpu0,elapsed_ns=time.monotonic_ns()-wall0,
                                  affinity=sorted(os.sched_getaffinity(0)),delay_us=args.delay_us)),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--serve",action="store_true",required=True)
    p.add_argument("--bind",required=True)
    p.add_argument("--port",type=int,required=True)
    p.add_argument("--delay-us",type=int,default=0)
    a=p.parse_args()
    if not 0<=a.delay_us<=1000000:
        p.error("delay must be 0..1000000 us")
    asyncio.run(serve(a))
