#!/usr/bin/env python3
"""Synthetic offline profiles, isolated admission lists and a two-slot dedicated server."""
from argparse import ArgumentParser
from contextlib import closing,contextmanager
from hashlib import md5
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import UUID
import json
import subprocess

from bam_session import Witness,add_arguments,compare,desktop,network_tag
from beichen import candidate,fixture
from protocol import unvar
from reference import BUNDLE,BUNDLE_DIGEST,LOCAL,_vanilla_run,digest


HOST='ListKeeper'
GUEST='ListVisitor'


def profile(name):
    return str(UUID(bytes=md5(('OfflinePlayer:'+name).encode(),usedforsecurity=False).digest(),version=3))


def lists():
    ops=[dict(uuid=profile(name),name=name,level=level,bypassesPlayerLimit=bypass)
         for name,level,bypass in [(HOST,4,False),('Limited',1,False),('Builder',2,False),
                                   ('Moderator',3,False),('Priority',1,True)]]
    ops.append(dict(uuid=profile('IdentityA'),name='IdentityB',level=2,bypassesPlayerLimit=False))
    bans=[]
    for uid,name,expires in [
        ('Expired','Expired','2001-01-01 00:00:00 +0000'),
        ('Excluded','FormerName','forever'),
        ('Different','NewOwner','forever'),
        ('Later','Later','2099-01-01 00:00:00 +0000'),
    ]:
        bans.append(dict(uuid=profile(uid),name=name,created='2000-01-01 00:00:00 +0000',
                         source='Console',expires=expires,reason='fixture'))
    return {'ops.json':json.dumps(ops),'banned-players.json':json.dumps(bans),
            'whitelist.json':json.dumps([dict(uuid=profile(HOST),name=HOST)]),
            'server.properties':'enforce-whitelist=true\nwhite-list=false\n'}


@contextmanager
def lab(args):
    if args.host:
        ssh=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8',args.host]
        with fixture(ssh,full=True) as work:
            for name,data in lists().items():
                subprocess.run([*ssh,f'umask 077; cd {work[0]} && test ! -e {name} && cat > {name}'],
                               input=data,text=True,check=True)
            @contextmanager
            def launch():
                with candidate(args.host,'vanilla',4,args.distance,full=True,reuse=work,simulation=3,
                               workers=4,worker_sky=True,stage_regions=True,save_batch_frames=16,
                               batch_light=True,smooth_unload=True,guard=True,capacity=2,executable=args.exe) as addr:
                    yield addr
            yield launch
        return
    if 'eula=true' not in (LOCAL/'eula.txt').read_text().splitlines() or digest(BUNDLE)!=BUNDLE_DIGEST:
        raise RuntimeError('Missing accepted reference')
    with TemporaryDirectory(dir=LOCAL,prefix='admission-') as tmp:
        base=Path(tmp)
        for name,data in lists().items():
            (base/name).write_text(data)
        if args.reference:
            (base/'eula.txt').symlink_to(LOCAL/'eula.txt')
        @contextmanager
        def launch():
            run=(_vanilla_run(base,34,args.distance,None,None,3,2,capacity=2,enforce_list=True)
                 if args.reference else desktop(args.exe,base,args.distance,capacity=2))
            with run as (addr,_):
                yield addr
        yield launch


class Rejected(Exception):
    pass


def reason(tag):
    content=str(tag).lower()
    for key,candidates in [
        ('fixture',['fixture']),('kick',['kick message']),('restricted',['ban message']),
        ('banned',['banned']),('whitelist',['white-list','whitelist','white_list']),
        ('full',['full']),('duplicate',['duplicate','another location']),
    ]:
        if any(s in content for s in candidates):
            return key
    return 'unspecified'


class Member(Witness):
    def recv(self):
        kind,data=super().recv()
        if self.state=='login' and kind==0:
            n,body=unvar(data)
            assert n==len(body)
            raise Rejected(reason(json.loads(body)))
        if self.state=='play' and kind==33:
            raise Rejected(reason(network_tag(data)[0]))
        return kind,data

    def enter(self):
        self.login()
        self.phase('arrive')
        return self.op

    def action(self,line):
        self.feedback.clear()
        self.issue(line)
        self.settle(.36)

    def state_now(self):
        try:
            # The peer may have sent a final reason and closed its write
            # side already. Read that packet before sending another fence.
            end=monotonic()+.25
            while monotonic()<end:
                self.recv()
            return self.op
        except Rejected as exc:
            return str(exc)


def trial(addr,host,out,label,who):
    with closing(Member(addr,who)) as client:
        try:
            value=client.enter()
        except Rejected as exc:
            value=str(exc)
        except AssertionError as exc:
            # The supplied dedicated server closed one login without a
            # disconnect packet while removing an expired record. Keep
            # this result visible and check admission again after pruning.
            if who=='Expired' and label=='first expiry' and client.state=='login' and str(exc)=='unexpected EOF':
                value='closed during login'
            else:
                raise
    host.settle(.16)
    out[label]=value
    print(label,value,flush=True)


def exam(args):
    out={}
    with lab(args) as launch:
        with launch() as addr,closing(Member(addr,HOST)) as host:
            out['controller']=host.enter()
            assert host.op==4
            trial(addr,host,out,'first expiry','Expired')
            for who in ('Limited','Builder','Moderator','IdentityA','IdentityB','Expired','Excluded','NewOwner','Later'):
                trial(addr,host,out,'admit '+who,who)
            with closing(Member(addr,GUEST)) as player:
                out['guest']=player.enter()
                trial(addr,host,out,'full guest','Extra')
                trial(addr,host,out,'full operator','Builder')
                trial(addr,host,out,'priority','Priority')
                player.action('op '+GUEST)
                out['unauthorized change']=player.op
                host.action('op '+GUEST)
                out['granted']=player.state_now()
                host.action('deop '+GUEST)
                out['revoked']=player.state_now()
                host.action('kick '+GUEST+' Kick message')
                out['kicked']=player.state_now()
            print('permissions',out,flush=True)
            with closing(Member(addr,GUEST)) as player:
                out['after kick']=player.enter()
                host.action('ban '+GUEST+' Ban message')
                out['ban disconnect']=player.state_now()
            trial(addr,host,out,'ban active',GUEST)
            host.action('pardon '+GUEST)
            with closing(Member(addr,GUEST)) as player:
                out['pardoned']=player.enter()
                host.action('whitelist on')
                out['list enabled']=player.state_now()
            trial(addr,host,out,'missing from list',GUEST)
            trial(addr,host,out,'listed by op','Builder')
            with closing(Member(addr,'Builder')) as op:
                out['unlisted op joins']=op.enter()
                host.action('whitelist reload')
                out['unlisted op at reload']=op.state_now()
            host.action('whitelist add '+GUEST)
            with closing(Member(addr,GUEST)) as player:
                out['listed']=player.enter()
                host.action('whitelist remove '+GUEST)
                out['unlisted']=player.state_now()
            host.action('op '+GUEST)
            with closing(Member(addr,GUEST)) as player:
                out['allowed by role']=player.enter()
                host.action('deop '+GUEST)
                out['last privilege removed']=player.state_now()
            host.action('whitelist add '+GUEST)
            host.action('whitelist off')
            host.action('ban '+GUEST+' Ban message')
            print('before restart',out,flush=True)
        with launch() as addr,closing(Member(addr,HOST)) as host:
            out['admin restart']=host.enter()
            trial(addr,host,out,'ban restart',GUEST)
            host.action('pardon '+GUEST)
            host.action('whitelist on')
            trial(addr,host,out,'list restart',GUEST)
            trial(addr,host,out,'outsider restart','Extra')
            print('after restart',out,flush=True)
    if args.reference:
        assert out['guest']==0 and out['admit Expired']==0 and out['admit IdentityB']==0
        assert out['granted']>0 and out['revoked']==0
        assert out['priority']==1 and out['full operator']=='full'
        assert out['list restart']==0 and out['outsider restart']=='whitelist'
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
