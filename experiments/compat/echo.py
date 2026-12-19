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


class IncompleteGroup(EOFError):
    """EOF during a group, even when the final read consumed zero bytes."""


async def read_group(reader):
    try:
        size=int.from_bytes(await reader.readexactly(2),"big")
    except asyncio.IncompleteReadError as exc:
        if exc.partial:
            raise IncompleteGroup("partial frame prefix") from exc
        raise  # clean EOF between groups
    try:
        if size==3:
            tag,count=struct.unpack(">BH",await reader.readexactly(3))
            if tag!=6 or not 2<=count<=64:
                raise ValueError("invalid group")
            return [await scalar(reader,int.from_bytes(await reader.readexactly(2),"big")) for _ in range(count)]
        return [await scalar(reader,size)]
    except asyncio.IncompleteReadError as exc:
        raise IncompleteGroup("EOF inside scalar group") from exc


def replies(ops, group_index=0):
    # 7/8 long, 1/8 short, independent of operation semantics and no state.
    return b"".join(ABSENT if (group_index+i)%8==0 else VALUE for i,_ in enumerate(ops))


async def serve(args):
    # All counters below are lifetime observations, not measurement-window
    # counters. Enqueue occurs before drain; it is not delivery.
    counts=dict(parsed_groups=0,parsed_ops=0,reply_groups=0,reply_ops=0,
                short_replies=0,reply_bytes=0,invalid=0,partial_eof=0,connection_errors=0)
    stop=asyncio.Event()
    loop=asyncio.get_running_loop()
    for sig in (signal.SIGTERM,signal.SIGINT):
        loop.add_signal_handler(sig,stop.set)
    cpu0=time.process_time_ns()
    wall0=time.monotonic_ns()
    handlers=set()

    async def handler(reader,writer):
        task=asyncio.current_task()
        handlers.add(task)
        try:
            while not stop.is_set():
                ops=await read_group(reader)
                group_index=counts["parsed_groups"]
                counts["parsed_groups"]+=1
                counts["parsed_ops"]+=len(ops)
                data=replies(ops,group_index)
                if args.delay_us:
                    await asyncio.sleep(args.delay_us/1e6)
                writer.write(data)
                counts["reply_groups"]+=1
                counts["reply_ops"]+=len(ops)
                counts["short_replies"]+=(11*len(ops)-len(data))//8
                counts["reply_bytes"]+=len(data)
                await writer.drain()
        except IncompleteGroup:
            counts["partial_eof"]+=1
        except asyncio.IncompleteReadError:
            pass  # boundary EOF
        except (ConnectionError,OSError):
            counts["connection_errors"]+=1
        except ValueError:
            counts["invalid"]+=1
        finally:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(),1)
            except (OSError,TimeoutError):
                pass
            finally:
                handlers.discard(task)

    server=await asyncio.start_server(handler,args.bind,args.port,reuse_port=True,backlog=512)
    try:
        print("READY",flush=True)
        await stop.wait()
    finally:
        # Stop accepting, then close active handlers BEFORE waiting on the
        # server. Python's wait_closed may wait for active connections.
        server.close()
        active=len(handlers)
        pending=list(handlers)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending,return_exceptions=True)
        await server.wait_closed()
    print("ECHO "+json.dumps(dict(counts,scope="lifetime",active_at_stop=active,
                                  cpu_ns=time.process_time_ns()-cpu0,elapsed_ns=time.monotonic_ns()-wall0,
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
