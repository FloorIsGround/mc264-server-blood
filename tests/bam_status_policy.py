#!/usr/bin/env python3
"""Inspect the modern server list and both sides of the login to play boundary."""
from argparse import ArgumentParser
from contextlib import closing
from time import sleep
from uuid import UUID
import json
import struct

from bam_join_policy import instance,utf,why
from bam_session import add_arguments,compare,network_tag
from protocol import Client,packet,string,unvar,var


def query(addr,version=779,*,duplicate=False):
    with closing(Client(addr)) as c:
        c.state='status'
        c.sock.settimeout(3)
        try:
            c.sock.sendall(c.handshake(1,version)+packet(0))
            k,raw=c.recv()
            assert k==0
            body,tail=utf(raw)
            assert not tail
            if duplicate:
                c.send(0)
                return c.recv()[0]
            status=json.loads(body)
            ping=struct.pack('>q',-53524)
            c.send(1,ping)
            assert c.recv()==(1,ping)
            # Fixtures intentionally set different branding and icons.
            # Check those independently in primary.py.
            status.pop('description')
            status.pop('favicon',None)
            players=status.get('players',{})
            if 'sample' in players:
                players['sample'].sort(key=lambda d:(d['id'],d['name']))
            return status
        except (ConnectionResetError,BrokenPipeError):
            return 'closed'
        except AssertionError as e:
            if str(e)!='unexpected EOF':
                raise
            return 'closed'


def enter(c,name,listed=True,version=779):
    c.state='login'
    c.sock.settimeout(15)
    c.sock.sendall(c.handshake(2,version)+packet(0,string(name)+bytes(16)))
    k,raw=c.recv()
    if k==0:
        body,tail=utf(raw)
        assert not tail
        return ['refused',json.loads(body)]
    assert k==3 and raw==var(512)
    k,raw=c.recv()
    assert k==2
    player=UUID(bytes=raw[:16])
    identity,raw=utf(raw[16:])
    count,raw=unvar(raw)
    assert name==identity and count==0 and len(raw)==17 and raw[16]==2
    sid=UUID(bytes=raw[:16])
    if version!=779:
        return ['admitted']
    c.send(3)
    c.compressed=True
    c.state='configuration'
    listing(c,listed)
    c.send(7,c.until(15))
    assert not c.until(3)
    c.send(3)
    c.state='play'
    assert c.recv()[0]==51
    return [player,sid]


def listing(c,on):
    c.send(0 if c.state=='configuration' else 14,string('en_us')+bytes([2,0,1,127,1,0,int(on),0]))


def exam(args):
    out={}
    ids=[]
    for mode,settings in [
        ('public',{'status-contact-details':'Server team','hide-online-players':'false'}),
        ('hidden',{'hide-online-players':'true'}),
        ('disabled',{'enable-status':'false'}),
    ]:
        with instance(args,'plain',settings) as addr:
            out[mode+' empty']=query(addr)
            if mode=='public':
                out['repeated status']=query(addr,duplicate=True)
                for n in (47,778,780):
                    out[f'status v{n}']=query(addr,n)
                    with closing(Client(addr)) as c:
                        out[f'login v{n}']=enter(c,'VersionCheck',version=n)
            with closing(Client(addr)) as a,closing(Client(addr)) as b:
                player,sid=enter(a,'SamplePublic')
                ids.append(sid)
                out[mode+' session']=[player!=sid,sid.version,str(player)]
                if mode!='disabled':
                    other,session=enter(b,'SamplePrivate',False)
                    out[mode+' shared session']=[other!=session,session==sid]
                    sleep(5.4)
                    out[mode+' players']=query(addr)
                if mode=='public':
                    listing(a,False)
                    listing(b,True)
                    sleep(5.4)
                    out['swap visibility']=query(addr)
                    b.send(21,string('minecraft:unrequested')+b'\0')
                    out['play cookie']=why(network_tag(b.until(33))[0])
            print(mode,{k:v for k,v in out.items() if k.startswith(mode)},flush=True)
    out['new sessions']=len(set(ids))==3
    if args.reference:
        assert out['public players']['players']['online']==2
        assert not out['hidden players']['players'].get('sample')
        assert out['disabled empty']=='closed'
        assert out['public session'][:2]==[True,4] and out['new sessions']
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
