#!/usr/bin/env python3
"""Open one disposable save with alternating Java and BAM servers. No live input paths."""
from argparse import ArgumentParser
from contextlib import closing, contextmanager
import gzip
from hashlib import md5
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from uuid import UUID

from anvil import _EntityNBT, read_entities, read_record
from bam_rules import query
from bam_session import desktop
from bam_tag_queries import Inspector
from beichen import candidate, fixture
from beichen_reference import write_test_operator
from reference import BUNDLE, BUNDLE_DIGEST, LOCAL, PROBE, _vanilla_run, digest


SEED=34
CHEST=(-1,160,-1)
RULES=('spawn_mobs','keep_inventory','random_tick_speed','max_command_forks')
UID=UUID(bytes=md5(('OfflinePlayer:'+PROBE).encode(),usedforsecurity=False).digest(),version=3)


class Traveler(Inspector):
    def __init__(self,addr):
        super().__init__(addr)
        self.flight=None

    def recv(self):
        k,raw=super().recv()
        if self.state=='play' and k==66:
            self.flight=bool(raw[0]&2)
        return k,raw

    def fly(self,enabled):
        self.send(40,bytes([2 if enabled else 0]))
        self.flight=enabled
        self.settle(.3)


def dat(path):
    with gzip.open(path,'rb') as stream:
        data=stream.read(8*1024*1024)
    assert len(data)<8*1024*1024
    return _EntityNBT(data).root()


def items(values):
    return sorted((i.get('Slot'),i['id'],i.get('count',1)) for i in values)


def observed_world(world):
    overworld=world/'dimensions/minecraft/overworld'
    files=world/'data/minecraft'
    level=dat(world/'level.dat')['Data']
    data=dat(world/'players/data'/f'{UID}.dat')
    gen=dat(files/'world_gen_settings.dat')['data']
    rules=dat(files/'game_rules.dat')['data']
    terrain=read_record(overworld/'region',-1,-1)
    actors=read_entities(overworld/'entities',0,0)
    cows=[m for m in actors if 'transfer' in m.get('Tags',[])]
    chest=next((be for be in terrain['block_entities'] if
                (be['x'],be['y'],be['z'])==CHEST),{})
    return dict(version=level['DataVersion'],seed=gen.get('seed'),
                packs=level.get('DataPacks'),settings=level.get('difficulty_settings'),
                world_spawn=level.get('spawn'),world_mode=level.get('GameType'),
                presets=sorted(gen.get('dimensions',{})),
                rules={k:rules.get('minecraft:'+k,rules.get(k)) for k in RULES},
                player_version=data.get('DataVersion'),inventory=items(data.get('Inventory',[])),
                ender=items(data.get('EnderItems',[])),equipment=data.get('equipment'),
                pos=data.get('Pos'),rotation=data.get('Rotation'),respawn=data.get('respawn'),
                slot=data.get('SelectedItemSlot'),mode=data.get('playerGameType'),
                flight=data.get('abilities',{}).get('flying'),
                xp=[data.get('XpLevel'),data.get('XpP'),data.get('XpTotal')],
                vital=[data.get('Health'),data.get('foodLevel'),data.get('foodSaturationLevel')],
                effects=[(e.get('id'),e.get('amplifier'),e.get('duration'))
                         for e in data.get('active_effects',[])],
                chest=items(chest.get('Items',[])),chest_name=chest.get('CustomName'),
                cows=[(m.get('id'),m.get('UUID'),m.get('NoAI'),m.get('Pos'),m.get('Health')) for m in cows],
                structures=sorted(terrain.get('structures',{})),biomes=len([
                    sec for sec in terrain['sections'] if sec.get('biomes')]))


def stage(c,commands):
    for i,command in enumerate(commands):
        c.issue(command)
        if i%4==3:
            c.settle(.18)
    c.settle(.5)


def prepare(c):
    c.setup()
    stage(c,['difficulty normal','gamerule natural_health_regeneration false',
             'gamerule random_tick_speed 0','gamerule keep_inventory true',
             'gamerule max_command_forks 120','setworldspawn 0 160 0',
             f'spawnpoint {PROBE} 2 160 2','setblock -1 160 -1 chest',
             'item replace block -1 160 -1 container.6 with emerald 17',
             'summon cow 5.5 160 5.5 {Tags:["transfer"],NoAI:1b,PersistenceRequired:1b}',
             *[f'item replace entity {PROBE} hotbar.{i} with {name} {i+1}'
               for i,name in enumerate(('stick','apple','diamond','sand','dirt','iron_ingot',
                                         'gravel','redstone','cobblestone'))],
             f'item replace entity {PROBE} armor.head with iron_helmet',
             f'item replace entity {PROBE} armor.chest with diamond_chestplate',
             f'item replace entity {PROBE} armor.legs with golden_leggings',
             f'item replace entity {PROBE} armor.feet with leather_boots',
             f'item replace entity {PROBE} weapon.offhand with torch 12',
             f'item replace entity {PROBE} enderchest.4 with lapis_lazuli 9',
             f'experience set {PROBE} 9 levels',
             f'effect give {PROBE} speed infinite 1 true',
             f'tp {PROBE} 0.5 160 0.5 45 10'])
    c.choose(2)
    c.fly(True)
    c.settle(.5)


def change(c):
    stage(c,['gamerule max_command_forks 121','setblock -2 160 -2 gold_block',
             'item replace block -1 160 -1 container.7 with apple 2',
             f'item replace entity {PROBE} hotbar.5 with iron_ingot 4',
             f'item replace entity {PROBE} armor.head with golden_helmet',
             f'item replace entity {PROBE} weapon.offhand with iron_ingot 3'])
    c.choose(5)
    c.fly(False)


def witness(c):
    c.settle(.7)
    chest=c.query(CHEST)
    player=c.query(c.eid)
    cows=[]
    for eid,name in list(c.actors.items()):
        if name=='cow':
            actor=c.query(eid)
            if actor and 'transfer' in actor.get('Tags',[]):
                cows.append(actor.get('UUID'))
    return dict(box=items(chest.get('Items',[])) if chest else None,
                hotbar=c.windows[0][36:],armor=c.windows[0][5:9],cow=cows,position=c.pos,
                marker=c.state_at(-2,160,-2),held=c.held,flight=c.flight,
                level=player.get('XpLevel'),effects=[(e.get('id'),e.get('duration'))
                                                   for e in player.get('active_effects',[])],
                rules=query(c,RULES))


def differences(left,right):
    return sorted(key for key in set(left)|set(right) if left.get(key)!=right.get(key))


@contextmanager
def local_bam(args,root,save,*,tick_control=False,save_control=False):
    folder=root/'bam'
    folder.mkdir(exist_ok=True)
    ops=folder/'ops.json'
    level=4 if save_control else 3 if tick_control else 2
    ops.write_text(json.dumps([dict(uuid=str(UID),name=PROBE,level=level,bypassesPlayerLimit=False)]))
    path=folder/'world'
    if save.exists():
        save.rename(path)
    options=('--playtest-tools',) if save_control else ()
    with desktop(args.exe,folder,3,options) as server:
        yield server
    path.rename(save)


@contextmanager
def remote_bam(args,root,save,*,tick_control=False,save_control=False):
    ssh=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8',args.host]
    with fixture(ssh,full=True) as work:
        if save_control:
            # This level-4 synthetic profile exists only in the disposable loopback fixture.
            entry=dict(uuid=str(UID),name=PROBE,level=4,bypassesPlayerLimit=False)
            subprocess.run([*ssh,f'umask 077; cd {work[0]} && test ! -e ops.json && cat >ops.json'],
                           input=json.dumps([entry])+'\n',text=True,check=True)
        elif tick_control:
            from beichen_redstone import tick_operator
            tick_operator(ssh,work[0])
        else:
            write_test_operator(ssh,work[0])
        folder=work[0]
        if save.exists():
            assert not any(f.is_symlink() for f in save.rglob('*'))
            unpack=f'cd {folder} && mkdir world && cd world && tar xzf - --no-same-owner'
            with subprocess.Popen(['tar','-C',save,'-czf','-','.'],stdout=subprocess.PIPE) as writer:
                subprocess.run(ssh+[unpack],stdin=writer.stdout,check=True)
                assert writer.wait()==0
        with candidate(args.host,'vanilla',4,8,simulation=3,full=True,reuse=work,workshop=save_control,
                       workers=4,worker_sky=True,share_terrain=3,stage_regions=True,
                       save_batch_frames=16,terrain_lanes=8,flight_lead=2,batch_light=True,
                       smooth_unload=True,arenas=8,guard=True,executable=args.exe) as addr:
            yield addr,None
        with TemporaryDirectory(dir=root) as temp:
            fresh=Path(temp)/'incoming'
            fresh.mkdir()
            with subprocess.Popen(ssh+[f'cd {folder}/world && tar czf - .'],stdout=subprocess.PIPE) as reader:
                with tarfile.open(fileobj=reader.stdout,mode='r|gz') as archive:
                    for item in archive:
                        assert item.isfile() or item.isdir()
                        archive.extract(item,fresh,filter='data')
                assert reader.wait()==0
            assert (fresh/'level.dat').is_file()
            if save.exists():
                save.rename(Path(temp)/'previous')
            fresh.rename(save)


def run(args):
    if digest(BUNDLE)!=BUNDLE_DIGEST or 'eula=true' not in (LOCAL/'eula.txt').read_text().splitlines():
        raise RuntimeError('The accepted private Java reference is required')
    info=dict(binary=digest(args.exe),java=BUNDLE_DIGEST,first=args.first,records=[],problems=[])
    native=remote_bam if args.host else local_bam
    with TemporaryDirectory(dir=LOCAL,prefix='interop-') as temp:
        root=Path(temp)
        (root/'eula.txt').symlink_to(LOCAL/'eula.txt')
        save=root/f'seed{SEED}'
        other='bam' if args.first=='java' else 'java'
        prior=None
        for i,name in enumerate((args.first,other,args.first)):
            server=_vanilla_run(root,SEED,3,None,None,3,2) if name=='java' else native(args,root,save)
            print('opening',name,i,flush=True)
            with server as (address,console),closing(Traveler(address)) as c:
                c.join(console,operator=True)
                if i==0:
                    prepare(c)
                before=witness(c)
                if prior:
                    change_keys=differences(prior['after'],before)
                    print('on join',change_keys,flush=True)
                    info['problems'].extend(f'{i} live {k}' for k in change_keys)
                if i==1:
                    change(c)
                after=witness(c) if i==1 else before
                print('chest and cows',after['box'],len(after['cow']),flush=True)
            disk=observed_world(save)
            if prior:
                altered=differences(prior['disk'],disk)
                # Both dedicated servers reapply the launch profile (Peaceful)
                # over the Normal setting written by the first operator.
                expected={'rules','inventory','chest','equipment','slot','flight','settings'} if i==1 else set()
                print('on disk',altered,flush=True)
                info['problems'].extend(f'{i} disk {k}' for k in sorted(set(altered)^expected))
            prior=dict(server=name,before=before,after=after,disk=disk)
            info['records'].append(prior)
            if disk['seed']!=SEED or disk['version']!=5141 or len(disk['cows'])!=1:
                info['problems'].append(f'{i} invalid seed, version or population')
            if len(after['hotbar'])!=10 or not all(after['hotbar']) or not all(after['armor']):
                info['problems'].append(f'{i} incomplete loadout')
            if disk['settings']!=dict(difficulty='peaceful' if i else 'normal',hardcore=0,locked=0):
                info['problems'].append(f'{i} wrong difficulty transition')
            if disk['structures']!=['References','starts']:
                info['problems'].append(f'{i} missing structure records')
            if disk['presets']!=['minecraft:overworld','minecraft:the_end','minecraft:the_nether']:
                info['problems'].append(f'{i} incomplete dimension set')
            if disk['slot']!=(5 if i else 2) or bool(disk['flight'])!=(i==0):
                info['problems'].append(f'{i} stale selected slot or flight state')
            if not disk['chest'] or not disk['inventory'] or not disk['ender'] or not disk['effects']:
                info['problems'].append(f'{i} empty data')
    assert info['binary']==digest(args.exe)
    with args.output.open('x') as out:
        json.dump(info,out,indent=2,sort_keys=True,default=lambda v:v.hex())
    if info['problems']:
        raise AssertionError(info['problems'])
    print('Joined, saved and reopened all three legs')


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--first',choices=('java','bam'),required=True)
    parser.add_argument('--exe',type=Path,required=True)
    parser.add_argument('--host')
    args=parser.parse_args()
    if not __debug__ or args.output.exists() or (args.host and not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.@-]*',args.host)):
        parser.error('Use assertions, a fresh output file and a trusted host')
    os.umask(0o077)
    run(args)
