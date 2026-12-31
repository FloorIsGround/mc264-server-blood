#!/usr/bin/env python3
"""Build the private, offline companion to the BAM 26.4.1 parity checklist.

The reports contain identifiers and test instructions only. No reference
server, world, registry blobs, player profiles or property values are copied.
"""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from zipfile import ZipFile
import base64
import csv
import json
import re
import struct

from reference import ROOT, LOCAL, BUNDLE, BUNDLE_DIGEST, digest

PKG = ROOT/'engine/pkg'
GUIDE = ROOT/'docs/parity-779.md'
FIELDS = ['Scope','Group','Entry','Priority','Status','Evidence','Action']
REVIEW = 'Verify'
GAP = 'Gap'
LIMIT = 'Partial'
CONTEXT = 'Conditional'


def read_json(path):
    return json.loads(path.read_bytes())


def source(name):
    return (PKG/(name+'.blood')).read_text()


def section(text, start, end='\n}'):
    return text.split(start,1)[1].split(end,1)[0]


def checklist():
    area = None
    for line in GUIDE.read_text().splitlines():
        if line.startswith('## '):
            area = line[3:]
        if line.startswith(('- [ ] ','- [x] ')):
            key,priority,status,action = line[6:].split(' | ',3)
            assert area and priority in ('P0','P1','P2','P3') and status in (GAP,LIMIT,REVIEW,CONTEXT,'Target','Verified')
            assert (line[3]=='x')==(status=='Verified'),key
            yield ['Work',area,key,priority,status,'docs/parity-779.md',action.replace(chr(96),'')]


def properties_and_rules(data):
    # Names only. Do not include comments, property values or paths from the installation.
    keys = {s.partition('=')[0] for s in (LOCAL/'server.properties').read_text().splitlines()
            if '=' in s and re.fullmatch('[a-z0-9.-]+',s.partition('=')[0])}
    properties = section(source('xb_config/config'),'fn cfg_apply_properties(')
    branches = set(re.findall(r'key == "([^"]+)"',properties))
    for key in sorted(keys):
        branch = key in branches
        yield ['Reference','server.properties',key,'P1',REVIEW if branch else GAP,
               'xb_config/config.cfg_apply_properties',
               'Compare default, parse, precedence, runtime effect and restart.' if branch else
               'No explicit property branch. Add the Java setting or verify an alternate path, then check its effect.']
    rules = source('xb_rules/gamerules')
    # The active table preserves the registry order (including disabled slots).
    order = re.findall(r'"([a-z0-9_]+)"',section(rules,'pub const GAME_RULE_KEYS:',']\n'))
    entries = data['minecraft:game_rule']['entries']
    assert order==[k.removeprefix('minecraft:') for k in sorted(entries,key=lambda key:entries[key]['protocol_id'])]
    methods = [section(rules,'fn GameRules.'+method+'(') for method in ('get_bool','set_bool','get_int','set_int')]
    persist = source('xb_server/persistence_bridge')
    load = section(persist,'fn pb_load_gamerules(')
    save = section(persist,'fn pb_gamerules_overlay(')
    for name in sorted(order):
        literal = '"'+name+'"'
        found = any(literal in methods[i] and literal in methods[i+1] for i in (0,2))
        value_type = 'bool' if literal in methods[0] else 'int'
        saved = ('GAME_RULE_KEYS' in load and 'GAME_RULE_KEYS' in save
                 and '.set_'+value_type+'(' in load and '.put_'+value_type+'(' in save)
        if name=='max_minecart_speed' and not found:
            status,action = CONTEXT,'Check the minecart experiment separately from the standard profile.'
        elif not found:
            status,action = GAP,'No paired typed getter/setter. Check feature gating and implement rule, event, persistence and gameplay.'
        elif not saved:
            status,action = GAP,'Test non-default values and the world save and reload paths.'
        else:
            status,action = REVIEW,'Check rule effects separately from commands, default values and disk persistence.'
        yield ['Reference','Game rule',name,'P1',status,'xb_rules/gamerules + xb_server/persistence_bridge',action]


def packet_rows(packets):
    extra = source('xb_server/play_extra')
    ignored = section(extra,'// --- knowingly ignored','\n}')
    ids = {k.lower() for k in re.findall(r'PLAY_SB_(\w+)',ignored)}
    assert ids <= {s.removeprefix('minecraft:') for s in packets['play']['serverbound']}
    for phase,by_direction in sorted(packets.items()):
        for direction,table in sorted(by_direction.items()):
            group = f'Packet / {phase} / {direction}'
            for key,record in sorted(table.items(),key=lambda kv:kv[1]['protocol_id']):
                name = key.removeprefix('minecraft:')
                status,task = REVIEW,'Exercise both endpoints. Check field codecs, ordering, permissions, state effects and disconnect handling.'
                if phase=='play' and direction=='serverbound':
                    if name in ids:
                        status,task = GAP,'Explicit empty handler. Compare eligible and denied Java cases, responses and side effects.'
                    elif name=='resource_pack':
                        status,task = LIMIT,'One configured pack and late refusal were compared. Test multiple packs and removal during play.'
                    elif name in ('chat_command_signed','chat'):
                        status,task = LIMIT,'Verify session, signatures, acknowledgements, filtering and delivery.'
                if phase=='configuration' and direction=='serverbound' and name not in (
                        'finish_configuration','select_known_packs','client_information','accept_code_of_conduct',
                        'cookie_response','keep_alive','resource_pack'):
                    status,task = LIMIT,'Check the configuration state transition and response. Inspect session_play before relying on acceptance.'
                yield ['Reference',group,f"{record['protocol_id']:03d} {name}",'P1',status,
                       'xb_proto + xb_server/session_play + play_extra',task]


def command_rows(tree):
    core = set(re.findall(r'cmd_name == "([^"]+)"',source('xb_commands/parser')))
    extra = set(re.findall(r'"([a-z-]+)"',section(source('xb_commands/parser_extra'),'fn extra_command_roots()')))
    routed = core | extra | {'advancement'}
    for name,node in sorted(tree['children'].items()):
        status = REVIEW if name in routed else GAP
        task = 'Compare player, console, command block and function execution, permission, feedback and result.'
        if name in ('publish','unpublish'):
            status,task = CONTEXT,'Integrated-server context. Verify absence from dedicated command trees.'
        elif status==GAP:
            task = 'No ordinary parser route found. Check dedicated availability and alternate dispatch before implementing.'
        evidence = 'xb_commands/parser + parser_extra + xb_server/advancement_triggers'
        yield ['Reference','Command root','/'+name,'P1',status,evidence,task]
        def visit(current,path):
            if current.get('executable'):
                yield ['Reference','Command path',path,'P1',status,evidence,task]
            for key,child in sorted(current.get('children',{}).items()):
                token = key if child['type']=='literal' else '<'+key+'>'
                yield from visit(child,path+' '+token)
        yield from visit(node,'/'+name)


def registry_task(group):
    return {
        'entity_type':'Check spawn and variants, tracked metadata, controls, AI, sounds, drops, removal and reload.',
        'item':'Check acquisition, stack components, use, durability, interactions, recipes, drops and reload.',
        'block':'Test all listed states, placement, collision, updates, drops, light and persistence.',
        'block_entity_type':'Compare creation, ticking, menu, client update tags, copy, break and reload.',
        'menu':'Run every legal click and rejection, simultaneous viewers, shift/double click, close and reopen.',
        'mob_effect':'Check sources, stacking, tick cadence, immunity, modifiers, expiry, cures and persistence.',
        'potion':'Compare contents, brewing, consumption, splash, lingering, arrows, durations and tooltips.',
        'data_component_type':'Compare defaults, add/remove patches, command, network, save and gameplay round trips.',
        'trigger_type':'Compare criterion evaluation, progress, revocation, rewards and save.',
        'sound_event':'Confirm source, recipients, timing, category, volume, pitch and suppression of duplicate playback.',
        'particle_type':'Compare payload, range, recipient selection, count, speed and conditions.',
        'incoming_rpc_methods':'Check management method access, result, errors and subscription behavior.',
        'outgoing_rpc_methods':'Check management notifications, payloads, subscriptions and ordering.',
        'attribute':'Verify base, modifier types, item slots, clamping, cleanup and sync.',
    }.get(group,'Identify the live consumer. Compare registration, inputs, output, edge cases and relevant persistence.')


def inventory(data,archive):
    reports = data/'data'
    def get(name):
        return read_json(reports/(name+'.json'))
    regs = get('registries')
    yield from properties_and_rules(regs)
    yield from packet_rows(get('packets'))
    yield from command_rows(get('commands'))
    for key,record in sorted(regs.items()):
        group = key.removeprefix('minecraft:')
        if group=='game_rule':
            continue
        for name,entry in sorted(record['entries'].items()):
            yield ['Reference','Registry / '+group,name,'P2',REVIEW,
                   'protocol ID '+str(entry['protocol_id']),registry_task(group)]
    blocks = get('blocks')
    seen = set()
    for block in blocks['blocks']:
        for index in range(block['state_min'],block['state_max']+1):
            assert index not in seen
            seen.add(index)
            values = blocks['states'][index][0]
            props = ','.join(f'{k}={v}' for k,v in zip(block['property_keys'],values,strict=True))
            state = block['name']+('['+props+']' if props else '')
            yield ['Reference','Block state',state,'P2',REVIEW,f'State {index}',
                   'Compare shape, support, transformations, light, fluid, signals, drops, wire ID and save round trip.']
    assert len(seen)==len(blocks['states'])
    meta = get('entity_data')
    for owner,accessors in sorted(meta['accessors'].items()):
        for row in accessors:
            yield ['Reference','Entity field',owner+'.'+row['field'],'P2',REVIEW,
                   f"Index {row['id']} serializer {row['serializer']}",'Compare defaults, inheritance, spawn and dirty updates.']
    for group,values in [('Entity event',get('entity_events')),('Entity serializer',meta['serializers'])]:
        for name,value in sorted(values.items()):
            yield ['Reference',group,name,'P2',REVIEW,str(value),'Compare meaning, payload, recipients and order on a stock client.']
    for table in get('synced_registries')['registries']:
        for row in table['entries']:
            yield ['Reference','Sync / '+table['name'],row['name'],'P2',REVIEW,'synced_registries',
                   'Verify network ID, known-pack elision, data contents and references after reconfiguration.']
    for group,tags in sorted(get('tags').items()):
        for name,members in sorted(tags.items()):
            yield ['Reference','Synced tag / '+group,name,'P2',REVIEW,f'{len(members)} members',
                   'Compare resolved membership, reload and use in all dependent mechanics.']
    for filename in sorted(archive.namelist()):
        if not filename.startswith('data/minecraft/') or filename.endswith('/'):
            continue
        path = filename.removeprefix('data/minecraft/')
        group,_,name = path.partition('/')
        if group in ('worldgen','tags','datapacks'):
            second,_,name = name.partition('/')
            group += '/'+second
        optional = group.startswith('datapacks/')
        action = 'Compare load, overrides, references and resultant behavior under identical inputs.'
        if group=='recipe':
            action = 'Compare valid and invalid grids or inputs, output components, remainders, recipe book and automation.'
        if group=='advancement':
            action = 'Compare criteria, event context, progress, rewards, revocation and persistence.'
        if group=='loot_table':
            action = 'Compare valid contexts, conditions, bonus rolls, functions, random sequence and contents.'
        if group.startswith('worldgen/') or group=='structure':
            action = 'Compare deterministic passes and random draws, transformed placements, border writes and saved results.'
        yield ['Reference','Data / '+group,name,'P3' if optional else 'P2',CONTEXT if optional else REVIEW,
               '26.4.1 server archive',action]


def reference_rows(data):
    assert digest(BUNDLE)==BUNDLE_DIGEST, 'Wrong reference bundle'
    path = LOCAL/'versions/26.4.1/server-26.4.1.jar'
    with ZipFile(BUNDLE) as outer:
        versions = outer.read('META-INF/versions.list').decode().splitlines()
        assert any(row.split()[:2]==[digest(path),'26.4.1'] for row in versions)
    with ZipFile(path) as archive:
        version = json.loads(archive.read('version.json'))
        report = read_json(data/'meta.json')
        for k,value in [('id','26.4.1'),('protocol_version',779),('world_version',5141)]:
            assert report[k]==version[k]==value
        yield from inventory(data,archive)


def require_comparison(folder,summary):
    lines=(folder/'mismatches.txt').read_text().splitlines()
    verdict=(folder/'native.log').read_text().splitlines()
    if lines!=[summary] or not any(re.fullmatch(
            'ok listed=[0-9]+ picked=1 executed=1 passed=1 failed=0 skipped=0 refused=0',line)
            for line in verdict):
        raise ValueError('Missing clean native comparison for '+folder.name)


def component_coverage(folder):
    """Match each actual item and component ID to observed Java byte samples."""
    from bam_components import audit
    path=folder/'rows.bin'
    checked=audit(path)
    if json.loads(json.dumps(checked))!=read_json(folder/'coverage.json'):
        raise ValueError('Component IDs or capture digest changed')
    require_comparison(folder,f"rows {checked['total']} mismatches 0 items 1686 types 123")
    counts=Counter()
    with path.open('rb') as stream:
        stream.read(4)
        while header:=stream.read(12):
            item,_,n=struct.unpack('>iiI',header)
            stream.seek(n,1)
            if item>=0:
                counts[item]+=1
    assert set(counts)==set(range(1686))
    return {'item':counts,'data_component_type':checked['counts']}


def harvest_coverage(folder):
    """Require a complete matrix, including the checked empty-hand control."""
    data=folder/'harvest.bin'
    meta=read_json(folder/'coverage.json')
    if (meta['bundle']!=BUNDLE_DIGEST or meta['data']!=digest(data)
            or meta['experience']!=digest(folder/'experience.tsv')):
        raise ValueError('Harvest inputs differ from the capture')
    with data.open('rb') as stream:
        protocol,states,tools=struct.unpack('>iii',stream.read(12))
        if (protocol,states,tools)!=(779,37840,40) or states!=meta['states']:
            raise ValueError('Expected a full protocol 779 tool matrix')
        required=stream.read(states*5)[4::5]
        assert set(required)=={0,1} and sum(required)==meta['requires']
        rows=[]
        for _ in range(tools):
            rows.append(list(struct.unpack('>ii?',stream.read(9))))
            if len(stream.read(states*5))!=states*5:
                raise ValueError('Truncated harvest row')
        assert rows==meta['tools'] and not stream.read()
        assert rows[0][0]==0 and len({r[0] for r in rows})==tools
    require_comparison(folder,f'states {states} tools {tools} pairs {states*tools} mismatches 0')
    return required


def attach_comparisons(data,rows,components=None,harvest=None):
    if not components and not harvest:
        return
    for report in ('registries.json','blocks.json','items.json'):
        if digest(data/'data'/report)!=digest(LOCAL/'beichen-full-779/data'/report):
            raise ValueError('Comparison needs the same runtime IDs as the native probes')
    by_type=component_coverage(components) if components else {}
    tools=harvest_coverage(harvest) if harvest else None
    observed=Counter()
    for row in rows:
        group=row[1].removeprefix('Registry / ')
        if group in by_type:
            key=int(row[5].removeprefix('protocol ID '))
            count=by_type[group][key]
            assert count>0
            row[5]+=f' · Desktop matched {count} Java component value'+('s' if count!=1 else '')
        elif group=='Block state' and tools is not None:
            key=int(row[5].removeprefix('State '))
            rule='required' if tools[key] else 'optional'
            row[5]+=f' · Desktop matched Java speed and harvest in 40 tool and hand cases · Correct tool {rule} for drops'
        else:
            continue
        # No single matrix covers an entire item, block or component.
        assert row[0]=='Reference' and row[4]==REVIEW
        row[4]=LIMIT
        observed[group]+=1
    for group,counts in by_type.items():
        assert observed[group]==len(counts)
    if tools is not None:
        assert observed['Block state']==len(tools)
    print('Rows with partial desktop comparison evidence',dict(observed))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--data',type=Path,default=LOCAL/'beichen-full-779')
    parser.add_argument('--out',type=Path,default=ROOT/'build/parity-779')
    parser.add_argument('--components',type=Path,help='Completed bam_components.py run')
    parser.add_argument('--harvest',type=Path,help='Completed bam_harvest.py run')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run with assertions enabled')
    work = list(checklist())
    assert work and len({row[2] for row in work})==len(work)
    reference = list(reference_rows(args.data))
    attach_comparisons(args.data,reference,args.components,args.harvest)
    rows = work+reference
    assert len({(r[1],r[2]) for r in rows})==len(rows)
    counts = Counter(row[1] for row in rows)
    assert counts['Block state']==37840 and counts['Command root']==94 and counts['Command path']==1424
    assert counts['Game rule']==59 and sum(n for k,n in counts.items() if k.startswith('Packet / '))==264
    assert all(len(row)==len(FIELDS) and all(row) for row in rows)
    page = (ROOT/'tests/compat/parity.html').read_text()
    payload = json.dumps(rows,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    logo = base64.b64encode((ROOT/'assets/logo.svg').read_bytes()).decode('ascii')
    page = page.replace('FOUNDRY_LOGO',logo)
    assert page.count('/*CHECKLIST*/')==1
    args.out.mkdir(parents=True,exist_ok=True)
    for key,part in [('actions',work),('inventory',rows[len(work):])]:
        with (args.out/(key+'.csv')).open('w',encoding='utf-8-sig',newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(FIELDS)
            writer.writerows(part)
    (args.out/'parity.html').write_text(page.replace('/*CHECKLIST*/',payload))
    print(len(work),'actions',dict(Counter(row[4] for row in work)))
    print(len(rows)-len(work),'reference checks',len(counts),'groups')
    for group in ('server.properties','Game rule','Packet / play / serverbound','Command root'):
        print(group,dict(Counter(r[4] for r in rows if r[1]==group)))


if __name__=='__main__':
    main()
