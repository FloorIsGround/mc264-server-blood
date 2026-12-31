#!/usr/bin/env python3
"""Use stock command-block edit packets, redstone and inspector queries in a private world."""
from argparse import ArgumentParser
from contextlib import closing

from anvil import _state
from bam_session import add_arguments, compare, worlds
from bam_tag_queries import Inspector
from protocol import block, string, var
from reference import PROBE


START=(2,160,0)
NEXT=(3,160,0)
AUTO=(2,160,2)
FUEL=(2,159,0)
FIRST='setblock ~ ~1 ~ emerald_block'
SECOND='setblock ~ ~1 ~ gold_block'


def edit(c,at,command,mode=2,track=True,conditional=False,automatic=False):
    flags=int(track)+int(conditional)*2+int(automatic)*4
    c.send(55,block(*at)+string(command)+var(mode)+bytes([flags]))
    c.settle(.24)


def put(c,at,name):
    c.issue('setblock '+' '.join(map(str,at))+' '+name)
    c.settle(.23)


def powered(c,on=True):
    put(c,FUEL,'redstone_block' if on else 'obsidian')


def fields(tag):
    if tag is None:
        return None
    watched=('powered','auto','conditionMet','Command','TrackOutput','UpdateLastExecution','SuccessCount')
    return {**{k:tag.get(k) for k in watched},'timestamp':tag.get('LastExecution',0)>0,
            'output':bool(tag.get('LastOutput'))}


def inspect(c,out,label,pos):
    found=fields(c.query(pos))
    print(label,found,flush=True)
    out[label]=found
    return found


def lamp(c,pos):
    x,y,z=pos
    return c.state_at(x,y+1,z)


def pulse(c,out,label):
    c.feedback.clear()
    powered(c)
    c.settle(.3)
    out[label+' blocks']=[lamp(c,START),lamp(c,NEXT)]
    out[label+' feedback']=any('chat.type.admin' in str(q) for q in c.feedback)
    print(label,'blocks',out[label+' blocks'],'feedback',out[label+' feedback'],flush=True)
    inspect(c,out,label+' first',START)
    inspect(c,out,label+' next',NEXT)
    powered(c,False)


def blocks(c,out,addr):
    put(c,START,'command_block[facing=east]')
    put(c,NEXT,'chain_command_block[facing=east]')
    put(c,AUTO,'command_block[facing=east]')
    inspect(c,out,'new',START)
    with closing(Inspector(addr,'GuestEdit')) as guest:
        guest.join()
        c.issue('tp GuestEdit 0.5 160 1.5')
        guest.settle(.65)
        edit(guest,START,'setblock ~ ~1 ~ redstone_block',automatic=True)
        out['guest refused']=fields(c.query(START))==out['new'] and lamp(c,START)==0
    c.issue('gamemode survival '+PROBE)
    c.settle()
    edit(c,START,'setblock ~ ~1 ~ redstone_block')
    out['survival refused']=fields(c.query(START))==out['new']
    c.issue('gamemode creative '+PROBE)
    c.settle()
    edit(c,START,FIRST)
    edit(c,NEXT,SECOND,mode=0,conditional=True,automatic=True)
    inspect(c,out,'edited',START)
    inspect(c,out,'conditional',NEXT)
    pulse(c,out,'first pulse')
    put(c,(3,161,0),'air')
    pulse(c,out,'no change')
    c.issue('gamerule command_blocks_work false')
    c.settle()
    edit(c,START,'setblock ~ ~1 ~ redstone_block')
    inspect(c,out,'edit while disabled',START)
    put(c,(2,161,0),'air')
    pulse(c,out,'disabled')
    c.issue('gamerule command_blocks_work true')
    c.issue('gamerule command_block_output false')
    c.settle()
    edit(c,START,FIRST,track=False)
    pulse(c,out,'no feedback')
    edit(c,AUTO,'setblock ~ ~1 ~ diamond_block',mode=1,automatic=True)
    a=c.query(AUTO)
    put(c,(2,161,2),'air')
    c.settle(.3)
    b=c.query(AUTO)
    out['repeating']=[lamp(c,AUTO),b.get('LastExecution',0)>a.get('LastExecution',0)]
    inspect(c,out,'repeating block',AUTO)
    edit(c,AUTO,'setblock ~ ~1 ~ diamond_block',mode=1,automatic=False)
    put(c,(2,161,2),'air')
    c.settle(.4)
    out['stopped']=lamp(c,AUTO)
    edit(c,AUTO,'setblock ~ ~1 ~ copper_block',mode=2,automatic=True)
    out['automatic impulse']=lamp(c,AUTO)
    put(c,(2,161,2),'air')
    c.settle(.35)
    out['one shot']=lamp(c,AUTO)
    c.issue('gamerule command_block_output true')
    c.settle()


def exam(args):
    out={}
    with worlds(args) as launch:
        with launch() as (addr,console),closing(Inspector(addr)) as c:
            c.join(console,operator=True)
            c.setup()
            blocks(c,out,addr)
        with launch() as (addr,console),closing(Inspector(addr)) as c:
            c.join(console,operator=True)
            c.issue('tp '+PROBE+' 0.5 160 0.5')
            c.send(13)
            c.phase('warp',(0,0),(.5,160.,.5))
            inspect(c,out,'saved start',START)
            inspect(c,out,'saved chain',NEXT)
            out['auto stayed idle']=lamp(c,AUTO)
            put(c,(2,161,0),'air')
            put(c,(3,161,0),'air')
            pulse(c,out,'after restart')
            print('After restart',out['after restart blocks'],flush=True)
            if args.reference:
                assert out['first pulse blocks']==out['after restart blocks']==[
                    _state('minecraft:emerald_block'),_state('minecraft:gold_block')]
                assert out['guest refused'] and out['survival refused']
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
