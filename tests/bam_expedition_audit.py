#!/usr/bin/env python3
"""Read the chain of TV player saves from a named Survival checkpoint."""
from collections import Counter
from argparse import ArgumentParser
import json
import re
from bam_expedition import LAB,BASE,UID,player,dat
from reference import BUNDLE_DIGEST
from anvil import read_entities


def check_dragon(save,won):
    """Check the island and the dimension record independently of the client."""
    island=save/'dimensions/minecraft/the_end'
    state=dat(island/'data/minecraft/ender_dragon_fight.dat')['data']
    dragons=[e for x in range(-8,9) for z in range(-8,9)
             for e in read_entities(island/'entities',x,z) if e.get('id')=='minecraft:ender_dragon']
    assert bool(state['dragon_killed'])==bool(state['previously_killed'])==won
    order=[13,14,9,10,0,15,4,11,16,1,6,2,18,17,5,19,12,8,3,7]
    if won:
        assert not dragons and 'dragon_uuid' not in state and state['gateways']==order[:-1]
    else:
        assert len(dragons)==1 and dragons[0]['UUID']==state['dragon_uuid'] and state['gateways']==order
        assert dragons[0]['Health']==200.


def end_xp(save):
    orbs=save/'dimensions/minecraft/the_end/entities'
    return player(save)['XpTotal']+sum(
        e['Value']*e.get('Count',1) for x in range(-8,9) for z in range(-8,9)
        for e in read_entities(orbs,x,z) if e.get('id')=='minecraft:experience_orb')


def audit(end,complete=False):
    current=end
    chain=[]
    seen=set()
    distance=0
    mined=Counter()
    defeats=Counter()
    stages=Counter()
    credits=0
    stocks=[]
    arena=None
    while current!='4':
        assert re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_.-]*',current)
        assert current not in seen
        seen.add(current)
        root=LAB/current
        before=json.loads((root/'before.json').read_bytes())
        after=json.loads((root/'after.json').read_bytes())
        previous=before['source']
        assert re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_.-]*',previous)
        assert before['binary']!=BUNDLE_DIGEST
        source=BASE if previous=='4' else LAB/previous/'world'
        for actual,record in ((source,before['state']),(root/'world',after)):
            disk=player(actual)
            assert all(disk[k]==v for k,v in record.items()),(current,actual)
            assert disk['Health']>0
        if (root/'stock.json').exists():
            stock=json.loads((root/'stock.json').read_bytes())
            assert stock['permission']==0
            stocks.append(after['Dimension'])
        else:
            events=json.loads((root/'route.json').read_bytes())
            assert events[0]['stage']=='join' and events[-1]['stage']=='exit'
            last=events[-1]
            assert not last['deaths'] and last['world']==after['Dimension']
            assert not {7,8,57,64}.intersection(map(int,last['sent']))
            credits+=last.get('credits',0)
            if any(e['stage']=='victory' for e in events):
                arena=source
                if complete:
                    assert end_xp(root/'world')-end_xp(source)==12000
                    assert last['sent']['1']>0 and last['defeated']['ender_dragon']==1
            stages.update(e['stage'] for e in events)
            distance+=last['distance']
            defeats.update(last.get('defeated',{}))
            mined.update(last['mined'])
        chain.append(current)
        current=previous
    final=player(LAB/end/'world')
    print(' -> '.join(['diamond']+chain[::-1]))
    print(len(chain),'handoffs,',round(distance),'blocks of travel,',mined.total(),'blocks mined')
    print('Observed death events following player attacks',dict(defeats))
    print(final['Dimension'],final['Pos'],final['Health'],final['XpLevel'])
    print([(r['id'],r['count']) for r in final['Inventory'] if r['id'] in (
        'minecraft:ender_pearl','minecraft:blaze_rod','minecraft:ender_eye','minecraft:dragon_egg')])

    if complete:
        save=LAB/end/'world'
        assert stocks.count('minecraft:overworld')>=2 and 'minecraft:the_end' in stocks
        assert (LAB/end/'stock.json').is_file() and arena is not None
        assert final['Dimension']=='minecraft:overworld' and final['seenCredits']==1 and credits==1
        assert all(stages[key] for key in ('twelve eyes','victory','victory persisted','home'))
        assert defeats['ender_dragon']==1
        stats=json.loads((save/'players/stats'/f'{UID}.json').read_bytes())['stats']['minecraft:killed']
        for key in ('blaze','enderman','ender_dragon'):
            assert stats['minecraft:'+key]==defeats[key]>0,(key,stats,defeats)
        achievements=json.loads((save/'players/advancements'/f'{UID}.json').read_bytes())
        for key in ('story/enter_the_nether','story/follow_ender_eye','story/enter_the_end','end/kill_dragon'):
            assert achievements['minecraft:'+key]['done'],key
        check_dragon(arena,False)
        check_dragon(save,True)
        assert any(item['id']=='minecraft:diamond' and item['count']==1 for item in final['Inventory'])
        print('First victory, player statistics, advancements, credits and stock return verified')

if __name__=='__main__':
    args=ArgumentParser(description=__doc__)
    args.add_argument('checkpoint')
    args.add_argument('--complete',action='store_true',help='require the stock return and first victory evidence')
    if not __debug__:
        raise RuntimeError('Assertions must be enabled')
    a=args.parse_args()
    audit(a.checkpoint,a.complete)
