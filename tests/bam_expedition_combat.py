"""Use observed entities, ordinary melee reach, and a two-high shelter."""
from math import ceil,dist,floor
from time import monotonic
from bam_expedition import AIR,add
from bam_expedition_walk import SOFT,trek
from protocol import var

CAMP=(168,61,-62)

def visible(c,aim):
    eye=c.eye()
    steps=ceil(12*dist(eye,aim))
    for i in range(1,steps):
        p=tuple(floor(a+(b-a)*i/steps)for a,b in zip(eye,aim))
        if c.at(p)=='cobblestone_slab' and p[1] in (77,78) and 121<=p[2]<=126:
            if eye[1]+(aim[1]-eye[1])*i/steps<p[1]+.5:continue
        if c.at(p) not in AIR|SOFT|{'water','fire'}:return False
    return True

def targets(c,kind,r=60):
    eyes={'enderman':2.55,'blaze':1.53}
    return [(d,eid,p) for d,eid,_,p in c.near({kind},r)
            if eid not in c.dead and visible(c,add(p,(0,eyes[kind],0)))]

def swing(c,eid,height=1.15):
    if eid in c.dead or eid not in c.tracked:return False
    kind,p=c.tracked[eid]
    eye=c.eye()
    nearest=tuple(max(a-.28,min(a+.28,b)) if i!=1 else a+height for i,(a,b)in enumerate(zip(p,eye)))
    if dist(nearest,eye)>3 or not visible(c,nearest):return False
    if monotonic()-c.last_swing<.68:return False
    c.look(nearest)
    c.send(1,var(eid))
    c.last_swing=monotonic()
    c.attacks[eid]+=1
    c.fence()
    return True

def camp(c):
    if not c.total("crafting_table") and c.here()==(115,63,-21):
        c.go(114.5,-20.5)
        c.settle(.6)
        c.report("retrieved table")
    from bam_expedition_legs import expand
    expand(c)
    c.equip('diamond_sword')
    trek(c,CAMP)
    c.report('warped clearing')
    print('Visible',targets(c,'enderman'),flush=True)
    x,y,z=CAMP
    kind='cobbled_deepslate'
    for h in (0,1):
        p=x+2,y+h,z
        if c.at(p) in SOFT:c.dig(p)
        if c.at(p) in AIR:c.put(p,kind)
    # Step up to reach the third top face, then remove the step.
    from bam_expedition_walk import jump
    if c.at(CAMP) in SOFT:c.dig(CAMP)
    jump(c,block=kind)
    c.put((x+2,y+2,z),kind)
    c.dig(CAMP)
    c.fall(y)
    # Move under each new block so its support face is visible.
    for dx in (1,0,-1,-2):
        p=x+dx,y+2,z
        c.go(p[0]+.5,p[2]+.5)
        if c.at(p) in AIR:c.put(p,kind,4)
    for dz in (-1,1,-2,2):
        for dx in range(-2,3):
            p=x+dx,y+2,z+dz
            assert c.at((x+dx,y-1,z+dz)) in {'warped_nylium','netherrack'}
            if dx==-2:c.go(x+.5,z+.5)
            c.go(p[0]+.5,p[2]+.5)
            if c.at(p) in AIR:c.put(p,kind,2 if dz<0 else 3)
        c.go(x+.5,z+dz+.5)
    c.go(x+.5,z+.5)
    for h in (1,0):
        c.dig((x+2,y+h,z))
    c.equip('diamond_sword')
    c.report('shelter')
    print('Sightings',c.near({'enderman'},90)[:12],flush=True)

def gather(c):
    from bam_expedition_walk import SOLID
    home=c.pos
    for d,i,n,p in c.near({'item'},7):
        if c.drops.get(i,('',))[0]!='ender_pearl':continue
        x,y,z=p
        if abs(home[1]-y)>.7:continue
        safe=True
        for j in range(1,21):
            a=floor(home[0]+(x-home[0])*j/20)
            b=floor(home[2]+(z-home[2])*j/20)
            h=floor(home[1])
            if c.at((a,h-1,b)) not in SOLID or any(c.at((a,h+k,b)) not in AIR|SOFT for k in (0,1)):
                safe=False
                break
        if not safe:continue
        c.look(add(p,(0,.2,0)))
        c.go(x,z)
        c.settle(.45)
        c.go(home[0],home[2])
        c.report('recover pearl')

def duel(c):
    assert c.here() in (CAMP,(130,62,-60))
    c.equip('diamond_sword')
    gather(c)
    home=c.pos
    seen=set()
    start=monotonic()
    while monotonic()-start<45:
        assert not c.killed
        enemies=targets(c,'enderman')
        if not enemies:
            c.settle(.3)
            continue
        d,eid,p=enemies[0]
        seen.add(eid)
        for i in range(18):
            if eid not in c.tracked or eid in c.enraged:break
            c.look(add(c.tracked[eid][1],(0,2.55,0)))
            c.settle(.06)
        print('tracked gaze',eid,c.enraged,flush=True)
        c.look(add(home,(0,-1,1)))
        c.report('lure')
        for i in range(80):
            c.settle(.1)
            if eid in c.dead or eid not in c.tracked:break
            if i%15==0:print('pursuit',eid,c.tracked[eid],c.health,flush=True)
            if swing(c,eid):print('melee',eid,c.attacks[eid],flush=True)
            if c.killed:break
        c.report('duel')
        if c.attacks:break
    print('encounters',len(seen),c.attacks,c.defeated,flush=True)
    c.report('hunt')

def hunt(c):
    from bam_expedition_legs import expand
    from bam_expedition_walk import SOLID
    assert c.here() in (CAMP,(130,62,-60))
    expand(c)
    c.equip('diamond_sword')
    gather(c)
    home=c.pos
    start=last=monotonic()
    pause={}
    sweep=0
    while monotonic()-start<320 and monotonic()-last<60 and c.total('ender_pearl')<9:
        c.settle(.15)
        assert not c.killed
        near=[(d,i,p)for d,i,n,p in c.near({'enderman'},4.1) if i not in c.dead and visible(c,add(p,(0,1.4,0)))]
        enemies=near or targets(c,'enderman')
        enemies=[e for e in enemies if pause.get(e[1],0)<monotonic()]
        if not enemies:
            offsets=[(1.9,0),(1.9,1.9),(0,1.9),(-1.9,1.9),(-1.9,0),(-1.9,-1.9),(0,-1.9),(1.9,-1.9),(0,0)]
            dx,dz=offsets[sweep%len(offsets)]
            sweep+=1
            c.go(home[0]+dx,home[2]+dz)
            c.settle(.45)
            continue
        d,eid,p=enemies[0]
        if d>3.45 and eid not in c.enraged:
            for i in range(16):
                if eid not in c.tracked or eid in c.enraged:break
                c.look(add(c.tracked[eid][1],(0,2.55,0)))
                c.settle(.07)
        c.look(add(home,(0,-1,1)))
        c.go(home[0],home[2])
        print('target',eid,round(d,2),eid in c.enraged,flush=True)
        old=c.attacks[eid]
        end=monotonic()+5
        while monotonic()<end and eid not in c.dead and eid in c.tracked:
            c.settle(.07)
            assert not c.killed
            if eid not in c.tracked or eid in c.dead:break
            p=c.tracked[eid][1]
            if dist(home,p)<4.25:
                dx,dz=(p[0]-home[0],p[2]-home[2])
                scale=.5/max(1,abs(dx),abs(dz))
                x,z=home[0]+dx*scale,home[2]+dz*scale
                if dist(c.pos,(x,home[1],z))>.25:c.go(x,z)
            if swing(c,eid):
                print('swing',eid,c.attacks[eid],c.health,flush=True)
                last=monotonic()
                end=last+4
        if old==c.attacks[eid]:pause[eid]=monotonic()+6
        c.settle(.6)
        for d,i,n,p in c.near({'item'},7):
            if c.drops.get(i,('',))[0]!='ender_pearl':continue
            dx,dz=p[0]-home[0],p[2]-home[2]
            scale=min(1,2.05/max(.5,abs(dx),abs(dz)))
            x,z=home[0]+scale*dx,home[2]+scale*dz
            if c.at((floor(x),floor(home[1])-1,floor(z))) in SOLID:
                c.go(x,z)
                c.settle(.32)
        c.go(home[0],home[2])
        if eid in c.dead or eid not in c.tracked:gather(c)
        print('result',eid,c.total('ender_pearl'),c.defeated,flush=True)
        c.report('hunting')
    c.go(home[0],home[2])
    c.report('hunt')

def grove(c):
    global CAMP
    CAMP=(130,62,-60)
    c.look(add(c.pos,(1,-2,0)))
    for k in ('warped_roots','warped_wart_block','warped_fungus','dirt'):
        if c.total(k):c.inputs((c.index(k),1,4))
    c.close_menu()
    camp(c)
    hunt(c)

def cage(c):
    assert c.here()==(14,74,123)
    assert c.at((14,77,124))=='spawner'
    c.report('beneath cage')
    first=c.total('blaze_rod')
    c.look((14.5,77.5,123.5))
    for z in [123,122]:
        c.dig((14,76,z))
        c.report('opened')
    c.equip('diamond_sword')
    c.settle(.75)
    started=monotonic()
    while monotonic()-started<40 and c.total('blaze_rod')<5:
        if c.killed:break
        c.settle(.1)
        for d,eid,n,p in c.near({'blaze'},5.5):
            if any(swing(c,eid,h) for h in (.7,.2,1.2)):
                print('hit blaze',eid,c.attacks[eid],p,flush=True)
                break
        if c.health[0]<9:break
        if c.total('blaze_rod')>first:
            c.report('rod')
            first=c.total('blaze_rod')
    print('cage',c.near({'blaze'},16),c.defeated,c.total('blaze_rod'),flush=True)
    c.report('cage')

def slot(c):
    from bam_expedition_walk import jump
    from bam_expedition_legs import tunnel_to
    if c.here()==(14,74,123):
        c.go(14.5,119.5)
        for h in (76,77,78):
            c.dig((14,h,119))
            if h!=76:jump(c,block='netherrack')
    if c.here()==(14,76,119):
        for h in (77,76):c.dig((14,h,120))
        if c.at((14,75,120)) in AIR:c.put((14,75,120),'netherrack',5)
    tunnel_to(c,14,120)
    for x in (13,14,15,16,15,14,13,12,13,14):
        tunnel_to(c,x,120)
        if c.at((x,78,121))=='nether_brick_fence':
            c.dig((x,78,120))
            c.dig((x,78,121))
            c.put((x,78,121),'netherrack')
        c.report('fortress cover')
    print('blazes',c.near({'blaze'},15),flush=True)

def rods(c):
    assert c.here()[1]==76 and 120<=c.here()[2]<=126
    for x in (12,13,14,15,16):
        c.go(x+.5,120.35)
        assert c.at((x,78,121))=='netherrack'
        c.dig((x,77,121))
    c.equip('diamond_sword')
    start=last=monotonic()
    report=0
    while monotonic()-start<120 and monotonic()-last<22 and c.total('blaze_rod')<5 and c.health[0]>9:
        c.settle(.1)
        options=[(d,eid,p)for d,eid,n,p in c.near({'blaze'},10) if eid not in c.dead and p[2]>121]
        if monotonic()>report:
            print('spawns',[(eid,tuple(round(v,1)for v in p))for d,eid,p in options],flush=True)
            c.report('rods')
            report=monotonic()+6
        if not options:continue
        d,eid,p=min(options,key=lambda row:row[2][2]+abs(row[2][1]-77)*1.3)
        x=max(12.4,min(16.6,p[0]))
        if abs(x-c.pos[0])>.4:c.go(x,120.35)
        if any(swing(c,eid,h) for h in (.6,.15,1.2)):
            last=monotonic()
            print('blaze',eid,c.attacks[eid],c.health,flush=True)
    c.report('rods')

def cover(c):
    from bam_expedition_legs import lighten
    c.look((14.5,77.5,119.5))
    c.put((14,76,119),'crafting_table')
    c.open((14,76,119))
    c.make('cobblestone_slab',('cobblestone',[1,2,3]))
    c.close_menu()
    c.dig((14,76,119))
    c.go(14.5,119.5)
    c.settle(.6)
    c.go(14.5,120.55)
    for x in [14,13,12,15,16]:
        c.go(x+.5,120.55)
        p=x,77,121
        c.dig(p)
        c.put(p,'cobblestone_slab',0)
        c.report('low opening')
    c.go(14.5,120.55)
    c.equip('diamond_sword')
    print('blazes',c.near({'blaze'},15),flush=True)

def farm(c,edge=120.58):
    assert c.here()[1]==76 and 120<=c.here()[2]<=126
    c.equip('diamond_sword')
    c.send(43,bytes([32]))
    c.crouched=True
    c.settle(.35)
    last=start=monotonic()
    report=0
    while monotonic()-start<120 and monotonic()-last<18 and c.health[0]>10:
        c.settle(.09)
        options=[(d,eid,p)for d,eid,n,p in c.near({'blaze'},9)if eid not in c.dead and p[2]>121]
        if monotonic()>report:
            print('spawns',[(eid,tuple(round(v,1)for v in p))for d,eid,p in options],flush=True)
            c.report('fighting')
            report=monotonic()+6
        if not options:continue
        if any(swing(c,eid,.1)for d,eid,p in options):
            last=monotonic()
            print('hit',c.attacks,c.defeated,c.health,flush=True)
            continue
        d,eid,p=min(options,key=lambda row:row[2][2]+abs(row[2][1]-77)*4)
        x=max(12.35,min(16.65,p[0]))
        if abs(x-c.pos[0])>.4:c.go(x,edge,.065)
    if c.here()[2]>=121:c.go(c.pos[0],120.5,.065)
    c.send(43,bytes([0]))
    c.crouched=False
    c.report('farm')

def advance(c):
    from bam_expedition_legs import lighten
    c.go(14.5,120.55)
    lighten(c)
    for x in range(12,17):
        c.go(x+.5,120.55)
        assert c.at((x,77,121))=='cobblestone_slab'
        if c.at((x,75,121)) in AIR:
            c.dig((x,76,121))
            c.put((x,75,121),'netherrack',5)
        else:c.dig((x,76,121))
    c.crouched=True
    c.send(43,bytes([32]))
    c.go(14.5,121.68,.065)
    farm(c,121.68)

def trench(c):
    c.go(14.5,120.5)
    if c.total('cobblestone_slab')<5:
        c.put((14,76,119),'crafting_table')
        c.open((14,76,119))
        for i in range(3):c.make('cobblestone_slab',('cobblestone',[1,2,3]))
        c.close_menu()
        c.dig((14,76,119))
        c.go(14.5,119.5)
        c.settle(.6)
        c.go(14.5,120.55)
    c.send(43,bytes([32]))
    c.crouched=True
    c.go(12.5,121.68,.065)
    for x in range(12,17):
        c.go(x+.5,121.68,.065)
        p=x,77,122
        if c.at(p)!='cobblestone_slab':
            assert c.at(p) in AIR
            c.equip('cobblestone_slab')
            c.useon((x-1,77,122),5,(1.,.6,.5))
            c.wait(lambda:c.at(p)=='cobblestone_slab','upper slab',2)
        c.dig((x,76,122))
        c.report('trench')
    c.go(14.5,122.68,.065)
    c.settle(.6)
    c.report('pickup')
    farm(c,122.68)

def deeper(c):
    assert c.here()[1:]==(76,120)
    c.send(43,bytes([32]))
    c.crouched=True
    c.go(12.5,122.68,.065)
    for x in range(12,17):
        c.go(x+.5,122.68,.065)
        p=x,77,123
        if c.at(p)!='cobblestone_slab':
            assert c.at(p) in AIR
            c.equip('cobblestone_slab')
            c.useon((x-1,77,123),5,(1.,.6,.5))
            c.wait(lambda:c.at(p)=='cobblestone_slab','roof',2)
        c.dig((x,76,123))
    c.go(14.5,123.68,.065)
    c.equip('diamond_sword')
    c.report('extended')
    c.go(14.5,120.5,.065)
    c.send(43,bytes([0]))
    c.crouched=False

def deepfight(c):
    c.send(43,bytes([32]))
    c.crouched=True
    c.go(14.5,123.67,.065)
    farm(c,123.67)

def left(c):
    c.send(43,bytes([32]))
    c.crouched=True
    c.go(12.5,123.68,.065)
    for x in (12,13):
        c.go(x+.5,123.68,.065)
        p=(x,77,124)
        if c.at(p) in AIR:
            c.equip('cobblestone_slab')
            c.useon((x-1,77,124),5,(1.,.6,.5))
        assert c.at(p)=='cobblestone_slab'
        c.dig((x,76,124))
    c.go(12.5,124.68,.065)
    c.settle(.7)
    c.report('left')
    c.equip('diamond_sword')
    start=monotonic()
    while monotonic()-start<20 and c.health[0]>12:
        c.settle(.08)
        for d,eid,n,p in c.near({'blaze'},5):
            if swing(c,eid,.15):break
    c.go(12.5,120.5,.065)
    c.send(43,bytes([0]))
    c.crouched=False
    c.report('left')

def slay(c,seconds):
    c.equip('diamond_sword')
    start=monotonic()
    while monotonic()-start<seconds and not c.killed and c.health[0]>8:
        c.settle(.07)
        for d,eid,n,p in c.near({'blaze'},5.3):
            if any(swing(c,eid,h) for h in (.12,.42,.82,1.3)):
                print('strike',eid,p,c.attacks[eid],c.health,flush=True)
                break

def sally(c):
    c.send(43,bytes([32]))
    c.crouched=True
    c.go(16.45,123.68,.065)
    slay(c,4)
    c.go(14.5,123.2,.065)
    c.report('before opening')
    c.dig((14,77,123))
    slay(c,6)
    c.report('after opening')
    c.go(14.5,120.5,.065)
    c.send(43,bytes([0]))
    c.crouched=False

def sweep(c):
    c.send(43,bytes([32]))
    c.crouched=True
    c.go(16.45,123.68,.065)
    for n in range(6):
        for x in (16.45,12.55):
            c.go(x,123.68,.065)
            slay(c,4)
            c.report('sweep')
            if x<14:
                c.go(x,124.68,.065)
                slay(c,3)
                c.go(x,123.68,.065)
            if c.health[0]<13:break
        print('sweep',n,c.defeated,c.near({'blaze'},8)[:3],flush=True)
        if c.health[0]<13 or c.defeated['blaze']>=8 or c.total('blaze_rod')>=5:break
    c.go(c.pos[0],120.5,.065)
    c.send(43,bytes([0]))
    c.crouched=False
    c.report('covered')

def balcony(c):
    from bam_expedition_legs import tunnel_to
    from bam_expedition_walk import step,bridge
    if c.here()[1]==76:
        c.go(12.5,120.5)
        tunnel_to(c,11,120)
        step(c,(10,77,120))
    assert c.here()[0]==10 and c.here()[1]==77
    for z in range(max(121,c.here()[2]),127):
        if c.at((10,76,z)) in AIR:bridge(c,0,1)
        else:tunnel_to(c,10,z)
        if c.at((10,79,z)) not in AIR:c.dig((10,79,z))
        if c.at((11,79,z)) in AIR:c.put((11,79,z),'netherrack',3)
        if c.at((11,78,z))=='nether_brick_fence':c.dig((11,78,z))
        if c.at((11,78,z)) in AIR:c.put((11,78,z),'cobblestone_slab',0)
        c.report('balcony')
    c.send(43,bytes([32]))
    c.crouched=True
    for z in (125,123,125):
        c.go(10.68,z+.5,.065)
        slay(c,4.5)
        c.report('upper slit')
        if c.health[0]<12:break
    c.go(10.5,122.5,.065)
    c.send(43,bytes([0]))
    c.crouched=False

def rush(c):
    from bam_expedition_walk import jump
    from bam_expedition_legs import lighten
    lighten(c)
    c.go(10.5,123.5)
    c.dig((11,79,123))
    c.dig((11,78,123))
    c.equip('diamond_sword')
    jump(c,(11,78,123))
    for x,z,seconds in [(12.5,123.5,1.6),(13.5,123.5,1.5),(14.5,123.5,2.5),(14.5,122.5,.7),
                         (14.5,123.5,.5),(14.5,124.5,2.5),(14.5,123.5,.8),(12.5,123.5,1.)]:
        if c.health[0]<8:break
        assert c.at((floor(x),77,floor(z))) in ('spawner','cobblestone_slab')
        c.go(x,z)
        slay(c,seconds)
        c.report('platform')
    c.go(14.5 if c.here()[2]==124 else c.pos[0],123.5)
    c.go(11.5,123.5)
    c.go(10.5,123.5)
    c.fall(77)
    c.put((11,78,123),'netherrack')
    c.put((11,79,123),'netherrack')

def ambush(c):
    from bam_expedition_walk import jump
    c.go(10.5,123.5)
    c.dig((11,79,123))
    c.dig((11,78,123))
    c.equip('diamond_sword')
    jump(c,(11,78,123))
    c.go(12.5,123.5)
    slay(c,1.7)
    c.go(10.5,123.5)
    c.fall(77)
    c.put((11,78,123),'netherrack')
    c.put((11,79,123),'netherrack')
    c.go(10.5,122.5)
    c.settle(4)
    c.report('cover')

def strike(c):
    from bam_expedition_walk import jump
    c.go(10.5,125.5)
    c.dig((11,79,125))
    c.dig((11,78,125))
    c.equip('diamond_sword')
    jump(c,(11,78,125))
    slay(c,1.7)
    c.go(10.5,125.5)
    c.fall(77)
    c.put((11,78,125),'netherrack')
    c.put((11,79,125),'netherrack')
    c.go(10.5,122.5)
    c.settle(4)
    c.report('cover')

def sorties(c):
    start=monotonic()
    for n in range(9):
        if c.health[0]<10 or monotonic()-start>156:break
        options=[(p[2],eid) for _,eid,_,p in c.near({'blaze'},10) if p[0]<15.5 and 121<p[2]<128 and p[1]>=76]
        print('encounter',n,options,dict(c.defeated),flush=True)
        if any(z<124.7 for z,e in options):ambush(c)
        elif options:strike(c)
        else:c.settle(4)
        c.report('sortie')
        if c.total('blaze_rod')+sum(n for k,n in c.drops.values()if k=='blaze_rod')>=5:break

def take(c):
    from bam_expedition_walk import step
    c.equip('diamond_sword')
    c.send(43,bytes([32]))
    c.crouched=True
    c.go(10.68,122.5,.065)
    for _ in range(18):
        for d,eid,n,p in c.near({'blaze'},4):
            if swing(c,eid,.13):break
        c.settle(.13)
    c.send(43,bytes([0]))
    c.crouched=False
    c.report('west slit')
    c.go(10.5,120.5)
    step(c,(11,76,120))
    c.go(12.5,120.5)
    c.send(43,bytes([32]))
    c.crouched=True
    c.go(12.5,124.68,.065)
    c.settle(.6)
    c.report('rod pickup')
    c.go(12.5,123.68,.065)
    c.go(16.5,123.68,.065)
    for _ in range(30):
        for d,eid,n,p in c.near({'blaze'},4):
            if swing(c,eid,.12):break
        c.settle(.14)
    c.go(16.5,120.5,.065)
    c.send(43,bytes([0]))
    c.crouched=False
    c.report('back')

def roof(c):
    c.send(43,bytes([32]))
    c.crouched=True
    c.go(14.45,122.55,.065)
    p=(14,77,122)
    print('overhead',c.near({'blaze'},6),flush=True)
    c.dig(p)
    c.equip('diamond_sword')
    for i in range(20):
        c.settle(.06)
        for d,eid,n,at in c.near({'blaze'},4):
            if swing(c,eid,.2):break
        if c.defeated or c.killed:break
    c.settle(.55)
    c.go(14.45,121.67,.065)
    c.equip('cobblestone_slab')
    c.useon((13,77,122),5,(1.,.6,.5))
    c.go(14.5,120.5,.065)
    c.send(43,bytes([0]))
    c.crouched=False
    c.report('overhead')
