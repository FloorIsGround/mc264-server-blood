#!/usr/bin/env python3
"""Measure login timeouts, paused configuration tasks and heartbeat replies together."""
from argparse import ArgumentParser
from contextlib import ExitStack,closing
from time import monotonic,sleep
from uuid import UUID
import json

from bam_join_policy import ID,instance,utf,why
from bam_session import add_arguments,compare,network_tag
from protocol import Client,packet,string,var


def held(c,name,stage):
    c.sock.settimeout(39)
    c.state='login'
    assert c.hello(name)==(3,var(512))
    assert c.recv()[0]==2
    if stage=='login':
        return
    c.send(3)
    c.compressed=True
    c.state='configuration'
    c.settings(2)
    c.send(7,c.until(15))
    raw,rest=utf(c.until(20))
    assert raw.startswith('Play fair.') and not rest
    if stage=='conduct':
        return
    c.send(9)
    key=c.until(9)[:16]
    assert key==UUID(ID).bytes
    c.send(6,key+var(3))
    if stage=='accepted':
        return
    c.send(6,key+var(4))
    if stage=='downloaded':
        return
    finish(c)


def finish(c):
    c.send(6,UUID(ID).bytes+var(0))
    assert c.recv()==(3,b'')
    c.send(3)
    c.state='play'
    assert c.recv()[0]==51
    c.send(44)


def wrong(client,k,challenge):
    assert len(challenge)==8
    client.send(k,challenge[:-1]+bytes([challenge[-1]^1]))
    return why(network_tag(client.until(33 if k==28 else 2))[0])


def login_reason(c,waiting_ack=False):
    try:
        k,p=c.recv()
    except AssertionError as exc:
        if not waiting_ack or str(exc)!='unexpected EOF':
            raise
        # After LoginFinished the server may have retired its login encoder.
        return 'closed'
    assert k==0
    body,rest=utf(p)
    assert not rest
    return why(json.loads(body))


def in_window(label,start,target):
    duration=monotonic()-start
    print(label,round(duration,3),flush=True)
    return target-1<=duration<=target+3


def exam(args):
    out={}
    with instance(args,'required') as addr,ExitStack() as pool:
        with closing(Client(addr)) as c:
            c.sock.sendall(c.handshake(2)+packet(4,string('minecraft:test')+b'\0'))
            out['cookie at login']=login_reason(c)
        with closing(Client(addr)) as c:
            held(c,'BackSoon','conduct')
        # Share one 30-second interval among five independent connections.
        login=pool.enter_context(closing(Client(addr)))
        login_start=monotonic()
        login.sock.settimeout(39)
        login.sock.sendall(login.handshake(2))
        sessions={}
        for stage in ('conduct','accepted','downloaded','play'):
            c=pool.enter_context(closing(Client(addr)))
            sessions[stage]=(c,monotonic())
            held(c,'BackSoon' if stage=='conduct' else 'Hold'+stage,stage)
            if stage=='play':
                sessions[stage]=(c,monotonic())
        # Keep the socket read timeout separate from the login deadline.
        sleep(1)
        login.send(0,string('HoldLogin')+bytes(16))
        assert login.recv()==(3,var(512)) and login.recv()[0]==2
        for stage,(c,start) in sessions.items():
            k,raw=c.recv() if stage!='play' else (46,c.until(46))
            out[stage+' held']=[k,in_window(stage,start,15)]
            if stage=='conduct':
                assert k==4
                # Keep reads active while deliberately ignoring this heartbeat.
                c.settings(2)
            elif stage=='accepted':
                assert k==4
                c.send(4,raw)
                c.send(6,UUID(ID).bytes+var(4))
                finish(c)
                out['acknowledged and joined']=c.state=='play'
            elif stage=='downloaded':
                assert k==4
                out['wrong configuration reply']=wrong(c,4,raw)
            else:
                out['wrong play reply']=wrong(c,28,raw)
        out['login timeout']=[login_reason(login,True),in_window('login',login_start,30)]
        print('login deadline',out['login timeout'],flush=True)
        c,start=sessions['conduct']
        k,data=c.recv()
        assert k==2
        out['configuration timeout']=[why(network_tag(data)[0]),in_window('conduct timeout',start,30)]
        with closing(Client(addr)) as retry:
            held(retry,'BackSoon','play')
            out['reconnect']=retry.state=='play'
        print(out,flush=True)
        if args.reference:
            assert all(out[s+' held'][1] for s in sessions)
            assert out['acknowledged and joined'] and out['reconnect']
            assert out['configuration timeout'][1] and out['login timeout'][1]
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
