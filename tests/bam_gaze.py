#!/usr/bin/env python3
"""Track the actual head and body angles seen by a 779 client as it changes elevation."""
from contextlib import closing
from io import BytesIO
from math import degrees,atan2,hypot
from time import monotonic,sleep
import struct

from bam_mob_encounters import Arena
from bam_navigation import run_probe
from beichen_blazes import vector
from protocol import read_var
from reference import PROBE


def signed(degrees):
    return round((degrees+180)%360-180,2)


class Gaze(Arena):
    def __init__(self, addr, console):
        super().__init__(addr,console)
        self.species = {'zombie','cow'}
        self.angles = {}

    def recv(self):
        k,b = super().recv()
        if self.state=='play' and k in (1,36,56,58,86):
            src = BytesIO(b)
            i = read_var(src.read)
            if i in self.actors:
                if k==1:
                    src.read(16)
                    read_var(src.read)
                    src.read(24)
                    vector(src)
                    pitch,yaw,head = (v*360/256 for v in src.read(3))
                else:
                    pitch,yaw,head = self.angles[i]
                    if k==36:
                        yaw,pitch,head = struct.unpack('>fff',b[-13:-1])
                    elif k==86:
                        head = b[-1]*360/256
                    else:
                        yaw,pitch = (v*360/256 for v in b[-2:])
                self.angles[i] = (pitch,yaw,head)
        return k,b

    def settle(self, seconds):
        end = monotonic()+seconds
        while monotonic()<end:
            sleep(.04)
            self.fence()


def trial(c,label):
    c.issue('difficulty normal')
    c.issue(f'summon minecraft:{label} 5.5 160 0.5 '+ '{PersistenceRequired:1b}')
    c.wait_for(lambda:any(a['mob']==label for a in c.actors.values()),label)
    eid = next(i for i,a in c.actors.items() if a['mob']==label)
    c.issue(f'effect give @e[type=minecraft:{label}] slowness 60 10 true')
    result = []
    for x,y,z in [(0,160,0),(1,162,2),(0,158,-2),(0,160,0)]:
        c.issue(f'tp {PROBE} {x+.5} {y} {z+.5}')
        c.settle(2.45 if not result else 1.55)
        assert tuple(c.pos)==(x+.5,float(y),z+.5), (c.pos,x,y,z)
        _,u,v,w=c.actors[eid]['path'][-1]
        dx,dz=x+.5-u,z+.5-w
        eye = 1.74 if label=='zombie' else 1.3
        pitch,yaw,head = c.angles[eid]
        row = dict(player=[x,y,z],mob=[round(q,3) for q in (u,v,w)],pitch=signed(pitch),
                   body=signed(yaw),head=signed(head),wanted_head=signed(degrees(atan2(-dx,dz))),
                   wanted_pitch=signed(degrees(atan2(v+eye-y-1.62,hypot(dx,dz)))))
        print(label,row,flush=True)
        result.append(row)
    c.issue(f'kill @e[type=minecraft:{label}]')
    c.wait_for(lambda:c.actors[eid]['removed'],'dead')
    c.actors.clear()
    return result


def capture(addr,console,labels,repeat):
    with closing(Gaze(addr,console)) as c:
        c.setup(8)
        c.issue('fill -2 157 -3 1 157 -1 obsidian')
        c.issue('fill -2 158 -3 1 159 -1 air')
        c.issue('setblock 1 161 2 obsidian')
        return {label:[trial(c,label) for _ in range(repeat)] for label in labels}


if __name__=='__main__':
    run_probe(__doc__,('zombie','cow'),capture)
