#!/usr/bin/env python3
"""Drive the configuration state machine without fetching a pack or contacting a destination."""
from argparse import ArgumentParser
from contextlib import closing,contextmanager
from hashlib import md5
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from uuid import UUID
import json
import subprocess

from bam_session import add_arguments,compare,desktop,network_tag
from beichen import candidate,fixture
from protocol import Client,packet,string,unvar,var
from reference import BUNDLE,BUNDLE_DIGEST,LOCAL,_vanilla_run,digest


PACK='https://assets.example.invalid/pack.zip'
LINK='https://issues.example.invalid/bam'
ID='12345678-abcd-4200-8080-000000000077'
HASH='0123456789abcdef0123456789abcdef01234567'
GUEST='ConfigVisitor'
CONDUCT={'en_us':'Play fair.\r\nEnjoy the test!\r\n','de_de':'§aWillkommen!\nBitte fair spielen.\n'}


def options(mode):
    if mode=='plain':
        return {}
    props={'resource-pack':PACK,'require-resource-pack':'false'}
    if mode=='required':
        props.update({'require-resource-pack':'true','enable-code-of-conduct':'true','accepts-transfers':'true',
                      'resource-pack-id':ID,'resource-pack-sha1':HASH,'bug-report-link':LINK,
                      'resource-pack-prompt':'{"text":"Install the test pack","color":"gold","bold":true}'})
    return props


@contextmanager
def instance(args,mode,extra=None,*,online=False):
    opts=options(mode)
    if extra:
        opts.update(extra)
    files={'server.properties':''.join(f'{k}={v}\n' for k,v in opts.items())}
    if mode=='required':
        files.update({'codeofconduct/'+k+'.txt':v for k,v in CONDUCT.items()})
    if args.host:
        ssh=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8',args.host]
        with fixture(ssh,full=True) as work:
            for name,content in files.items():
                subprocess.run([*ssh,f'umask 077; cd {work[0]} && mkdir -p codeofconduct && test ! -e {name} && cat >{name}'],
                               input=content.encode(),check=True)
            with candidate(args.host,'vanilla',4,args.distance,full=True,reuse=work,simulation=3,
                           workers=4,worker_sky=True,stage_regions=True,save_batch_frames=16,
                           batch_light=True,smooth_unload=True,guard=True,executable=args.exe,online=online) as addr:
                yield addr
        return
    if 'eula=true' not in (LOCAL/'eula.txt').read_text().splitlines() or digest(BUNDLE)!=BUNDLE_DIGEST:
        raise RuntimeError('Missing accepted reference')
    with TemporaryDirectory(dir=LOCAL,prefix='joining-') as tmp:
        root=Path(tmp)
        for name,content in files.items():
            path=root/name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(content.encode())
        if args.reference:
            (root/'eula.txt').symlink_to(LOCAL/'eula.txt')
            instance=_vanilla_run(root,34,3,None,None,3,2,join_properties=opts,online=online)
        else:
            instance=desktop(args.exe,root,3,online=online)
        with instance as (addr,_):
            yield addr


def utf(raw):
    size,rest=unvar(raw)
    assert size<=len(rest)
    return rest[:size].decode(),rest[size:]


def why(tag):
    if isinstance(tag,dict):
        return tag.get('translate',tag.get('text','?'))
    return tag


def pack_record(raw):
    key=raw[:16]
    url,raw=utf(raw[16:])
    hash_value,raw=utf(raw)
    required,has_prompt=raw[:2]
    assert required in (0,1) and has_prompt in (0,1)
    prompt,rest=network_tag(raw[2:]) if has_prompt else (None,raw[2:])
    assert not rest
    return [str(UUID(bytes=key)),url,hash_value,bool(required),prompt]


def sample(c,case,language,action):
    c.sock.settimeout(18)
    c.state='login'
    c.sock.sendall(c.handshake(3 if case=='transfer' else 2)+packet(0,string(GUEST)+bytes(16)))
    observation={'sequence':[]}
    def done(message):
        observation['outcome']=message
        return observation
    while True:
        k,data=c.recv()
        if k==0:
            reason,tail=utf(data)
            assert not tail
            return done(['login',why(json.loads(reason))])
        if k==3:
            assert data==var(512)
            continue
        assert k==2 and data.endswith(b'\2'),k
        c.send(3)
        c.compressed=True
        break
    c.state='configuration'
    c.send(0,string(language)+bytes([2,0,1,127,1,0,1,0]))
    key=None
    for _ in range(130):
        k,data=c.recv()
        if k==4:
            c.send(4,data)
            continue
        if k==2:
            return done(['configuration',why(network_tag(data)[0])])
        if k==7:
            observation['registries']=observation.get('registries',0)+1
            if observation['registries']>1:
                continue
        observation['sequence'].append(k)
        if k==15:
            if case=='cookie':
                c.send(1,string('minecraft:test')+b'\0')
            else:
                c.send(7,data)
        elif k==17:
            n,rest=unvar(data)
            links=[]
            for _ in range(n):
                builtin,rest=rest[0],rest[1:]
                label,rest=unvar(rest) if builtin else network_tag(rest)
                url,rest=utf(rest)
                links.append([builtin,label,url])
            assert not rest
            observation['links']=links
        elif k==20:
            rules,rest=utf(data)
            assert not rest
            observation['rules']=rules
            c.send(9)
        elif k==9:
            key=data[:16]
            observation['pack']=pack_record(data)
            if action!=1:
                c.send(6,key+var(3))
                c.send(6,key+var(4))
            c.send(6,key+var(action))
        elif k==3:
            assert not data
            c.send(3)
            c.state='play'
            first,raw=c.recv()
            if first==33:
                return done(['play rejected',why(network_tag(raw)[0])])
            assert first==51,first
            if case=='late decline' and key is not None:
                c.send(50,key+var(1))
                return done(['play',why(network_tag(c.until(33))[0])])
            return done(['joined'])
    raise RuntimeError('Configuration did not finish')


def exam(args):
    out={}
    for mode,actions in [('plain',[('transfer',0),('cookie',0)]),
                         ('optional',[('accept',0),('decline',1),('failed',2)]),
                         ('required',[('transfer',0),('decline',1),('failed',2),('bad url',5),
                                      ('reload',6),('discarded',7),('late decline',0)])]:
        with instance(args,mode) as addr:
            for case,action in actions:
                locale={'transfer':'DE_DE','decline':'fr_fr'}.get(case,'en_us')
                with closing(Client(addr)) as c:
                    got=sample(c,case,locale,action)
                sleep(.25)
                out[mode+' '+case]=got
                print(mode,case,got,flush=True)
    if args.reference:
        assert out['plain transfer']['outcome'][0]=='login'
        assert out['plain cookie']['outcome'][0]=='configuration'
        assert out['optional accept']['pack'][0]==str(UUID(bytes=md5(PACK.encode(),usedforsecurity=False).digest(),version=3))
        assert out['required transfer']['rules'].startswith('Willkommen')
        assert out['required transfer']['pack'][:4]==[ID,PACK,HASH,True]
        assert out['required decline']['outcome'][0]=='configuration'
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
