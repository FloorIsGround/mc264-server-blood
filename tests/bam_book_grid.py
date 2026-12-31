#!/usr/bin/env python3
"""Compare real PlaceRecipe, ghost, book settings, seen flags and restart packets."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO

from bam_inventory import Player
from bam_recipe_catalog import catalog,display,vint
from bam_session import add_arguments,compare,worlds
from protocol import var
from reference import PROBE


class Cook(Player):
    def __init__(self,addr):
        super().__init__(addr)
        self.recipes=[]
        self.flags=[]
        self.previews=[]

    def recv(self):
        k,raw=super().recv()
        if self.state=='play':
            if k==76:
                self.recipes.append(raw)
            if k==78:
                self.flags.append(list(raw))
            if k==65:
                src=BytesIO(raw)
                menu=vint(src)
                self.previews.append([menu==self.menu,display(src)])
                assert not src.read()
        return k,raw

    def grant(self,title):
        self.issue('recipe take '+PROBE+' '+title)
        self.settle(.2)
        self.recipes.clear()
        self.issue('recipe give '+PROBE+' '+title)
        self.wait(lambda:self.recipes,'give '+title)
        self.settle(.15)
        got=catalog(self.recipes)
        assert len(got)==1,(title,len(got))
        return next(iter(got))

    def prepare(self,recipe,station,ingredients):
        self.close_menu()
        self.issue('clear '+PROBE)
        self.issue('gamemode creative '+PROBE)
        self.settle(.16)
        for i,(kind,n) in enumerate(ingredients):
            self.set_slot(36+i,kind,n)
        self.settle(.3)
        self.issue('gamemode survival '+PROBE)
        self.settle(.15)
        key=self.grant('minecraft:'+recipe)
        if station:
            self.issue('setblock 2 160 0 air')
            self.issue('setblock 2 160 0 '+station)
            self.settle(.25)
            self.open((2,160,0))
        else:
            self.inputs((-999,0,0))
        return key

    def place(self,key,maximum=False):
        self.previews.clear()
        self.send(39,var(self.menu)+var(key)+bytes([int(maximum)]))
        self.settle(.32)
        self.inputs((-999,0,0))
        parts=self.sparse()
        n=len(self.windows[self.menu])
        top=3 if n==39 else 10 if self.menu else 5
        from_inv=n-36 if self.menu else 9
        grid=[row for row in parts['items'] if row[0]<top]
        bag=[[row[0]-from_inv,*row[1:]] for row in parts['items'] if row[0]>=from_inv]
        return [grid,bag,parts['cursor'],list(self.previews)]


def exam(args):
    out={}
    with worlds(args) as launch:
        with launch() as (addr,console),closing(Cook(addr)) as c:
            c.join(console,operator=True)
            out['first settings']=list(c.flags)
            c.setup()
            cases=[
                ('grid','oak_planks',None,[('oak_log',11)]),
                ('grid','stick',None,[('oak_planks',11)]),
                ('grid','crafting_table',None,[('birch_planks',17)]),
                ('grid','wooden_pickaxe',None,[('oak_planks',12),('stick',6)]),
                ('empty','oak_planks',None,[]),
                ('bench','oak_planks','crafting_table',[('oak_log',11)]),
                ('bench','stick','crafting_table',[('spruce_planks',11)]),
                ('bench','crafting_table','crafting_table',[('oak_planks',17)]),
                ('bench','wooden_pickaxe','crafting_table',[('oak_planks',12),('stick',6)]),
                ('split','crafting_table','crafting_table',[('oak_planks',2),('birch_planks',6)]),
                ('empty','wooden_pickaxe','crafting_table',[('stick',3)]),
                ('furnace','iron_ingot_from_smelting_raw_iron','furnace',[('raw_iron',12)]),
                ('empty','iron_ingot_from_smelting_raw_iron','furnace',[]),
            ]
            for label,recipe,station,items in cases:
                key=c.prepare(recipe,station,items)
                tag=f'{label} {recipe}'
                for step in ('once','again','max','max again') if items else ('missing',):
                    row=c.place(key,step.startswith('max'))
                    out[tag+' '+step]=row
                    print(tag,key,step,str(row)[:152],flush=True)
            c.close_menu()
            c.issue('clear '+PROBE)
            c.issue('recipe take '+PROBE+' *')
            c.settle(.45)
            a=c.grant('minecraft:diamond_axe')
            b=c.grant('minecraft:crafting_table')
            c.send(48,var(a))
            flags=[1,1,0,1,1,0,0,1]
            for i in range(4):
                c.send(47,var(i)+bytes(flags[2*i:2*i+2]))
            c.settle(.4)
        with launch() as (addr,console),closing(Cook(addr)) as c:
            c.join(console,operator=True)
            c.settle(.3)
            out['read settings']=c.flags
            known={}
            for raw in c.recipes:
                for k,record in catalog([raw],replace=bool(raw[-1])).items():
                    known[k]=record[-1]
            out['seen after restart']=[known.get(a),known.get(b)]
        if args.reference:
            assert out['read settings']==[flags]
            assert out['seen after restart']==[0,2]
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
