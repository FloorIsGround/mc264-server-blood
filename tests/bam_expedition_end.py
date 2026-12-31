"""Seed 5. Approach under the island, attack the perched Dragon and walk out."""
from math import dist,hypot
from time import monotonic
from bam_expedition import AIR,add
from bam_expedition_walk import jump
from bam_expedition_legs import expand,cross_end
from bam_expedition_combat import visible
from protocol import var

def boss(c):
    dragons=c.near({'ender_dragon'},160)
    assert len(dragons)==1,dragons
    return dragons[0][1],dragons[0][3]

def arena(c):
    assert c.dimension=='minecraft:the_end' and c.here()==(0,49,4)
    expand(c)
    eid,_=boss(c)
    assert c.dragon_hp[eid]==200
    assert c.at((0,59,-1)) in AIR
    for z in range(3,-7,-1):
        for y in (50,49):
            p=0,y,z
            assert c.at(p)=='end_stone'
            c.dig(p,'iron_pickaxe',.81)
        c.go(.5,z+.5)
    while c.here()[1]<57:
        p=add(c.here(),(0,2,0))
        assert c.at(p)=='end_stone'
        c.dig(p,'iron_pickaxe',.81)
        jump(c,block='netherrack')
    c.report('below the perch')
    for x in range(1,13):
        for y in (58,57):
            p=x,y,-6
            assert c.at(p)=='end_stone' and c.at((x,56,-6))=='end_stone'
            c.dig(p)
        c.go(x+.5,-5.5)
    c.go(1.5,-5.5)
    c.dig((1,59,-6))
    c.go(.5,-5.5)
    c.dig((0,59,-6))
    c.look((.5,66,-5.5))
    c.report('escape shaft')
    assert c.dragon_hp[eid]==200 and not c.killed

def plunge(c,eid):
    """Jump, wait for downward motion, then aim inside the neck part."""
    x,y,z=c.pos
    h=0.
    velocity=.42
    assert c.onfloor and c.here()==(0,61,-6)
    assert all(c.at((0,j,-6)) in AIR for j in (61,62,63,64))
    while True:
        h+=velocity
        velocity=(velocity-.08)*.98
        c.move((x,y+max(h,0.),z),h<=0)
        if h<=0:break
        if velocity<-.1 and h>1.10:
            c.fence()
            if eid not in c.tracked:continue
            bx,by,bz=c.tracked[eid][1]
            # The Dragon faces north when perched in this build.
            aim=(bx,by+.05,bz-5.5)
            if dist(c.eye(),aim)<3 and visible(c,aim) and monotonic()-c.last_swing>=.65:
                c.look(aim)
                c.send(1,var(eid+2))
                c.attacks[eid]+=1
                c.last_swing=monotonic()
                c.fence()
    c.fence()

def climb(c):
    assert c.here()==(1,57,-6)
    assert all(c.at((1,y,-6))=='ladder' for y in range(57,61))
    c.yaw,c.pitch=90.,-30.
    c.send(43,bytes([1]))
    for i in range(1,21):
        c.move((1.4875,57.+.2*i,-5.5),False)
    c.send(43,bytes([0]))
    # Step left onto the full block beside the ladder.
    for i in range(1,6):
        c.move((1.4875-.1975*i,61.,-5.5))
    c.fence()
    assert c.here()==(0,61,-6)

def retreat(c):
    # Sprint off the pillar, passing across the ladder before free fall.
    assert c.here()==(0,61,-6) and c.at((2,56,-6))=='end_stone'
    assert all(c.at((2,h,-6)) in AIR for h in range(57,63))
    c.send(43,bytes([65]))
    c.yaw,c.pitch=-90.,0.
    y=61.
    v=0.
    for tick in range(1,20):
        x=min(2.5,.5+tick*.265)
        if x>1.3:
            v=(v-.08)*.98
            if x<2.:v=max(v,-.15)
            y=max(57.,y+v)
        c.move((x,y,-5.5),y==57. or x<=1.3)
        if y==57.:break
    c.fence()
    assert c.here()==(2,57,-6)
    sprint(c,19.5)

def dragon(c):
    assert c.dimension=='minecraft:the_end' and c.here()==(19,57,-6)
    expand(c)
    eid,_=boss(c)
    assert c.dragon_hp[eid]==200 and c.at((0,59,1)) in AIR
    c.equip('diamond_sword')
    for cycle in range(12):
        # Use the last part of the orbit to run back under cover.
        staging(c)
        sprint(c,1.4875)
        def radius():
            _,(x,_,z)=boss(c)
            return hypot(x,z)
        if radius()>19:c.wait(lambda:radius()<19,'perch',10)
        start=monotonic()
        assert not c.killed and c.health[1]>6
        print('clouds',[(round(x,1),round(y,1),round(z,1))for _,_,_,(x,y,z) in c.near({'area_effect_cloud'},9)],flush=True)
        c.report('approach')
        climb(c)
        while monotonic()-start<6.55 and not c.killed and eid in c.tracked and not c.defeated['ender_dragon']:
            plunge(c,eid)
            c.settle(.06)
        print('perch',cycle,round(monotonic()-start,2),c.attacks[eid],c.dragon_hp.get(eid),c.health,flush=True)
        c.report('volley')
        if c.defeated['ender_dragon'] or eid not in c.tracked:break
        assert c.attacks[eid] and c.dragon_hp[eid]<200 and not c.killed
        retreat(c)
        c.report('under cover')
    c.wait(lambda:c.at((0,59,1))=='end_portal','exit fountain',20)
    c.wait(lambda:c.at((0,63,0))=='dragon_egg','egg')
    c.wait(lambda:c.defeated['ender_dragon']==1,'dragon death')
    assert c.attacks[eid]>0 and not c.killed
    c.report('victory')

def verify_fight(c):
    assert c.dimension=='minecraft:the_end'
    expand(c)
    assert c.at((0,59,-1))=='end_portal' and c.at((0,63,0))=='dragon_egg'
    assert not c.near({'ender_dragon'},160)
    assert c.at((-57,75,77))=='end_gateway'
    c.report('victory persisted')

def home(c):
    verify_fight(c)
    assert c.here()==(0,61,-6)
    c.equip('diamond_sword')
    c.go(.5,-4.5)
    c.fall(60)
    c.go(.5,-2.5)
    c.settle(2.5)
    c.report('exit rim')
    c.look((.5,59.2,-1.5))
    cross_end(c,'overworld',1)
    assert c.credits==1 and c.total('diamond')==1
    c.report('home')

def prepare(c):
    assert c.here()==(0,57,-6)
    c.go(12.5,-5.5)
    c.look((10.5,58,-5.5))
    for slot,row in list(enumerate(c.windows[0])):
        if slot>=9 and row and row[0] in ('andesite','diorite','stone_bricks','dirt'):
            c.inputs((slot,1,4))
    c.close_menu()
    for x in range(13,20):
        assert c.at((x,56,-6))=='end_stone'
        for y in (58,57):
            p=x,y,-6
            if c.at(p) not in AIR:c.dig(p,'iron_pickaxe',.81)
        c.go(x+.5,-5.5)
    c.make('warped_planks',('warped_stem',[1]))
    c.close_menu()
    c.put((18,57,-6),'crafting_table')
    c.open((18,57,-6))
    for _ in range(4):c.make('stick',('warped_planks',[1,4]))
    for _ in range(2):c.make('ladder',('stick',[1,3,4,5,6,7,9]))
    c.close_menu()
    c.dig((18,57,-6))
    c.go(2.5,-5.5)
    c.dig((2,59,-6))
    c.go(1.5,-5.5)
    c.report('ladder kit')

def staging(c):
    c.go(19.5,-5.5)
    def clear():
        return all(hypot(x-.5,z+5.5)>7 or y<57 or y>64
                   for _,_,_,(x,y,z) in c.near({'area_effect_cloud'},28))
    c.wait(clear,'lingering breath',55)
    def returning():
        _,(x,_,z)=boss(c)
        return x<0 and z<-10 and hypot(x,z)>21
    c.wait(returning,'return leg',25)

def sprint(c,x):
    c.send(43,bytes([65]))
    c.go(x,-5.5,.266)
    c.send(43,bytes([0]))
    c.fence()

def tower(c):
    assert c.here()==(1,57,-6) and c.total('ladder')==6
    expand(c)
    staging(c)
    sprint(c,.5)
    c.wait(lambda:hypot(boss(c)[1][0],boss(c)[1][2])<18,'perch',10)
    for _ in range(4):jump(c,block='netherrack')
    c.go(1.5,-5.5)
    c.fall(57)
    for h in (60,59,58,57):
        c.put((1,h,-6),'ladder',5)
    c.equip('diamond_sword')
    sprint(c,19.5)
    c.report('permanent ladder')
