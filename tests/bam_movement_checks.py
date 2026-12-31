#!/usr/bin/env python3
"""Exercise player movement limits and gliding with actual movement packets."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
import struct

from bam_session import add_arguments, compare, worlds
from bam_tag_queries import Inspector
from protocol import read_var, var
from reference import PROBE


class Flyer(Inspector):
    def __init__(self,addr):
        super().__init__(addr)
        self.flags=0
        self.pose=0

    def recv(self):
        kind,data=super().recv()
        if self.state=='play' and kind==102:
            stream=BytesIO(data)
            if read_var(stream.read)==self.eid:
                while (key:=stream.read(1)) and key!=b'\xff':
                    ty=read_var(stream.read)
                    if key==bytes([0]) and ty==0:
                        self.flags=stream.read(1)[0]
                    elif key==bytes([6]) and ty==20:
                        self.pose=read_var(stream.read)
                    elif ty==0:
                        stream.read(1)
                    elif ty==1:
                        read_var(stream.read)
                    else:
                        break
        return kind,data

    def position(self,x,y,z,ground=False):
        self.send(31,struct.pack('>dddffB',x,y,z,0,0,int(ground)))
        self.send(13)

    def reset(self,mode,player,elytra=True,ground=False):
        self.issue('gamemode '+mode+' '+PROBE)
        self.issue('gamerule player_movement_check '+str(player).lower())
        self.issue('gamerule elytra_movement_check '+str(elytra).lower())
        n=len(self.teleports)
        y=160. if ground else 190.
        self.issue(f'tp {PROBE} 0.5 {y} 0.5')
        self.wait(lambda:len(self.teleports)>n,'reset')
        self.settle(.16)
        self.position(.5,y,.5,ground)
        self.settle(.22)

    def glide(self):
        self.send(42,var(self.eid)+var(6)+var(0))
        self.send(13)
        self.settle(.22)

    def flight_state(self):
        tag=self.query(self.eid)
        return [bool(tag.get('FallFlying')),bool(self.flags&128),self.pose]

    def attempt(self,dx,dy=0.,dz=0.):
        n=len(self.teleports)
        self.position(.5+dx,190.+dy,.5+dz)
        self.settle(.25)
        tag=self.query(self.eid)
        pos=[round(struct.unpack('>d',v)[0],3) for v in tag['Pos']]
        return [len(self.teleports)-n,pos]


def limits(c,out):
    for mode in ['survival','creative','adventure','spectator']:
        for enabled,dx in [(True,10.),(True,10.1),(False,18.)]:
            c.reset(mode,enabled)
            label=f'{mode} player={enabled} dx={dx}'
            out[label]=c.attempt(dx)
            print(label,out[label],flush=True)
    for name,delta in [('diagonal',(8.,0.,8.)),('up',(0.,12.,0.)),('down',(0.,-12.,0.))]:
        c.reset('survival',True,False)
        out[name]=c.attempt(*delta)
        print(name,out[name],flush=True)


def wings(c,out):
    c.reset('survival',True)
    c.glide()
    out['no wings']=c.flight_state()
    c.issue('item replace entity '+PROBE+' armor.chest with elytra')
    c.settle(.25)
    c.reset('survival',True,ground=True)
    c.glide()
    out['grounded']=c.flight_state()
    c.reset('survival',True)
    c.glide()
    out['started']=c.flight_state()
    c.settle(2.02)
    out['wear']=c.windows[0][6]
    print('glide',out['started'],out['wear'],flush=True)
    for y in [182,174,166,160]:
        c.position(.5,float(y),.5,y==160)
        c.settle(.12)
    out['landed']=c.flight_state()
    for player,glide,dx in [(True,True,17.),(True,True,18.),(True,False,18.),(False,True,19.)]:
        c.reset('survival',player,glide,ground=True)
        c.reset('survival',player,glide)
        c.glide()
        label=f'glide player={player} elytra={glide} dx={dx}'
        out[label]=[c.flight_state(),c.attempt(dx)]
        print(label,out[label],flush=True)
    c.issue('item replace entity '+PROBE+' armor.chest with iron_chestplate')
    c.settle(.36)
    out['unequip']=c.flight_state()
    c.reset('survival',True)
    c.issue('item replace entity '+PROBE+' armor.chest with elytra[damage=431]')
    c.settle(.3)
    out['damaged equipment']=c.windows[0][6]
    c.glide()
    out['broken']=c.flight_state()


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Flyer(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        c.issue('gamerule fall_damage false')
        c.issue('gamerule natural_health_regeneration false')
        limits(c,out)
        wings(c,out)
        print('states',[(k,out[k]) for k in ['no wings','grounded','started','landed','unequip','broken']],flush=True)
        if args.reference:
            assert out['survival player=True dx=10.1'][0]==1
            assert out['survival player=False dx=18.0'][0]==0
            assert out['started'][0] and not out['landed'][0]
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
