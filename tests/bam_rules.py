#!/usr/bin/env python3
"""Compare standard game rule commands, client packets and closed-world NBT across two launches."""
from argparse import ArgumentParser
from contextlib import closing
import gzip
import json

from anvil import _Nbt
from bam_session import Witness, add_arguments, compare, worlds
from beichen_data import FULL
from protocol import string, var


def registry():
    data = json.loads((FULL/'data/registries.json').read_bytes())
    return {key.removeprefix('minecraft:'):v['protocol_id']
            for key,v in data['minecraft:game_rule']['entries'].items()}


IDS = registry()
KEYS = sorted(set(IDS)-{'max_minecart_speed','send_command_feedback'})
VALUES = dict(fire_spread_radius_around_player=-1, max_block_modifications=47,
              max_command_forks=83, max_command_sequence_length=1554, max_entity_cramming=11,
              max_snow_accumulation_height=8,players_nether_portal_creative_delay=12,
              players_nether_portal_default_delay=34,players_sleeping_percentage=51,
              random_tick_speed=1,respawn_radius=1)


def update(c,entries):
    c.send(58,var(len(entries))+b''.join(var(IDS[name])+string(value) for name,value in entries))


def command_reply(component):
    if isinstance(component,dict):
        if 'translate' in component and component['translate'].startswith('commands.gamerule.'):
            return [component['translate'],*[text(t) for t in component.get('with',[])]]
        for child in component.get('extra',[]):
            hit=command_reply(child)
            if hit:
                return hit
    return None


def text(t):
    return t if type(t) is str else t.get('text','')


def query(c,keys):
    c.feedback.clear()
    for key in keys:
        c.issue('gamerule minecraft:'+key)
    def replies():
        return [r for m in c.feedback if (r:=command_reply(m)) and r[0]=='commands.gamerule.query']
    c.wait(lambda:len(replies())>=len(keys),'query '+str(len(keys)),20)
    answers = {key:value for _,key,value in replies()}
    assert set(answers)==set(keys),answers
    return answers


def notify(c):
    return [e for e in c.changes if e[0]=='difficulty' or e[0]=='game' and e[1] in (11,12)
            or e[0]=='entity' and e[1] in (22,23)]


def take(c):
    c.settle(.22)
    result = notify(c)
    c.changes.clear()
    return result


def inspect_saved(folder,result,prefix):
    src = _Nbt(gzip.decompress((folder/'data/minecraft/game_rules.dat').read_bytes())).root()
    for key,value in sorted(src['data'].items()):
        result[prefix+' disk '+key] = value
    result[prefix+' data version'] = src['DataVersion']
    meta = _Nbt(gzip.decompress((folder/'level.dat').read_bytes())).root()
    result[prefix+' difficulty settings'] = meta['Data'].get('difficulty_settings')
    print(prefix,'keys on disk',len(src['data']),result[prefix+' difficulty settings'],flush=True)


def exam(args):
    out = {}
    with worlds(args) as launch:
        def capture(label):
            return lambda folder:inspect_saved(folder,out,label)
        with launch(on_saved=capture('first')) as (addr,console),closing(Witness(addr)) as c:
            c.join(console,operator=True)
            out['initial flags']=c.login_flags
            out['initial difficulty']=list(c.initial[11])
            before=query(c,KEYS+['send_command_feedback'])
            print('Active defaults',len(before),flush=True)
            for name,value in before.items():
                out['default '+name]=value
            with closing(Witness(addr,'WorkshopProbe')) as guest:
                guest.join()
                guest.send(4,var(3))
                guest.send(29,b'\1')
                update(guest,[('immediate_respawn','true'),('tnt_explodes','false')])
                guest.issue('gamerule mob_drops false')
                out['guest changes']=take(guest)
                out['guest observed']=take(c)
                out['guest unchanged']=query(c,['tnt_explodes','immediate_respawn','mob_drops'])
                c.changes.clear()
                # Two transitions each, including an unchanged value and an invalid integer.
                update(c,[('reduced_debug_info','true'),('immediate_respawn','true'),
                          ('limited_crafting','true'),('limited_crafting','true'),
                          ('max_snow_accumulation_height','9'),('respawn_radius','5')])
                out['packet notifications']=take(c)
                out['other notifications']=take(guest)
                out['packet values']=query(c,['reduced_debug_info','immediate_respawn','limited_crafting',
                                              'max_snow_accumulation_height','respawn_radius'])
                print('Admin update',out['packet notifications'],out['packet values'],flush=True)
                update(c,[('reduced_debug_info','false'),('immediate_respawn','false'),
                          ('limited_crafting','false'),('respawn_radius','10')])
                out['packet reset']=take(c)
                out['other reset']=take(guest)
                for label,kind,value in [('hard',4,3),('lock',29,1),('locked change',4,2),
                                        ('unlock',29,0),('easy',4,1),('relock',29,1)]:
                    c.send(kind,var(value))
                    out['difficulty '+label]=take(c)
                    out['observer '+label]=take(guest)
                    print(label,out['difficulty '+label],flush=True)
            c.feedback.clear()
            for name in KEYS:
                value = str(VALUES[name]) if name in VALUES else ('false' if before[name]=='true' else 'true')
                c.issue('gamerule '+name+' '+value)
            c.wait(lambda:len(c.feedback)>=len(KEYS),'rule change feedback',20)
            out['command events']=take(c)
            for reply in c.feedback:
                item=command_reply(reply)
                if item and item[0]=='commands.gamerule.set':
                    out['set '+item[1]]=item[2]
            c.feedback.clear()
            for name,value in [('max_command_forks','-1'),('max_block_modifications','0'),
                               ('players_sleeping_percentage','-1'),('max_snow_accumulation_height','-1'),
                               ('max_snow_accumulation_height','9'),('fire_spread_radius_around_player','-2'),
                               ('max_minecart_speed','42'),('random_tick_speed','2147483648'),
                               ('pvp','TRUE')]:
                c.issue(f'gamerule {name} {value}')
            c.settle()
            for name,value in query(c,KEYS).items():
                out['live '+name]=value
            c.issue('gamerule send_command_feedback false')
            c.settle()
            print('Command changes',sum(k.startswith('set ') for k in out),out['command events'],flush=True)
        with launch(on_saved=capture('second')) as (addr,console),closing(Witness(addr)) as c:
            c.join(console,operator=True)
            out['restart flags']=c.login_flags
            out['restart difficulty']=list(c.initial[11])
            print('Login',out['restart flags'],out['restart difficulty'],flush=True)
            c.issue('gamerule send_command_feedback true')
            c.settle()
            for name,value in query(c,KEYS+['send_command_feedback']).items():
                out['restart '+name]=value
    assert len(before)==58
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
