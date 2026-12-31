from time import sleep

from bam_expedition import DIR,add

def west(c,x,z):
    while c.here()[0]>x:
        nx,y,nz=c.here()
        assert z==nz
        for dy in (1,0):c.dig((nx-1,y+dy,z))
        c.go(nx-.5,z+.5)
        if nx%5==0:c.report('west')
def gravel(c):
    c.go(-3.5,-9.5)
    west(c,-22,-10)
    for x,z in [(-22,-10),(-23,-10),(-22,-9),(-23,-9),(-23,-11),(-22,-11),(-22,-8),(-23,-8),(-24,-10)]:
        if c.total('gravel')>=22 and c.total('flint'):break
        for y in (-14,-15):c.dig((x,y,z))
        c.go(x+.5,z+.5)
        c.dig((x,-13,z))
        c.settle(.65)
        for n in range(7):
            if c.at((x,-13,z))!='gravel':break
            c.dig((x,-13,z))
            c.settle(.6)
        c.report('gravel')
        print('flint',c.total('flint'),'gravel',c.total('gravel'),flush=True)
def shaft(c):
    c.make('flint_and_steel',('iron_ingot',[1]),('flint',[4]))
    c.close_menu()
    for x,z in [(-23,-10),(-22,-10),(-22,-11),(-23,-11),(-23,-10),(-23,-9),(-23,-8),(-23,-9),(-23,-10),(-24,-10)]:
        for y in (-14,-15):c.dig((x,y,z))
        c.go(x+.5,z+.5)
        print('Stock',c.total('gravel'),c.total('flint'),flush=True)
    if c.total('gravel')<19:
        for z in range(-10,-6):
            p=(-24,-12,z)
            for y in (-14,-15,-13): c.dig((-24,y,z))
            if c.at(p)!='water':c.dig(p)
            c.settle(1)
            for h in range(6):
                if c.at((-24,-15,z))!='gravel':break
                c.dig((-24,-15,z))
                c.settle(.5)
            for y in (-14,-15):c.dig((-24,y,z))
            c.go(-23.5,z+.5)
            print('Stock',c.total('gravel'),c.total('flint'),flush=True)
            if c.total('gravel')>=19:break
        c.go(-23.5,-9.5)
    assert c.total('gravel')>=18
    west(c,-31,-10)
    for y in range(-16,-27,-1):
        c.dig((-31,y,-10))
        c.fall(y)
    c.report('cave ceiling')

def tunnel(c):
    for z in range(c.here()[2]+1,11):
        for y in [-56,-57]:c.dig((-32,y,z))
        c.go(-31.5,z+.5)
        if z%6==0:c.report('south')

def sheltered(c):
    if c.here()[1]==-26:
        west(c,-64,-10)
    for y in range(c.here()[1]-1,-58,-1):
        assert c.at((-64,y-1,-10)) not in ('air','lava','water','cave_air'),y
        c.dig((-64,y,-10))
        c.fall(y)
    if c.here()[2]==-10:
        for x in range(c.here()[0]+1,-31):
            for y in [-56,-57]:c.dig((x,y,-10))
            c.go(x+.5,-9.5)
            if x%5==0:c.report('east')
    tunnel(c)

def tunnel_to(c,x,z):
    """Walk a straight, two-high mining run with continuous support."""
    ax,y,az=c.here()
    assert x==ax or z==az
    dx=(x>ax)-(x<ax)
    dz=(z>az)-(z<az)
    while (ax,az)!=(x,z):
        ax+=dx
        az+=dz
        assert c.at((ax,y-1,az)) not in ('air','cave_air','lava','water','?'),(ax,y,az)
        for h in [y+1,y]:
            p=(ax,h,az)
            assert all(c.at(add(p,d)) not in ('lava','?') for d in DIR),p
            if c.at(p)!='water':c.dig(p)
        c.go(ax+.5,az+.5)

def bypass(c):
    if c.here()[0]==-32:tunnel_to(c,-31,10)
    tunnel_to(c,-31,37)
    tunnel_to(c,-28,37)

def quarry(c,single=False):
    # Work from below the spring, closing each gap before moving on.
    x,y,z=c.here()
    assert y==-57
    if x==-32:tunnel_to(c,-28,37)
    path=[(-28,z) for z in range(37,32,-1)]+[(-27,z)for z in range(33,38)]
    path+=[(-26,z)for z in range(37,30,-1)]+[(-27,z)for z in range(31,33)]
    path+=[(-28,32),(-28,31),(-28,30),(-28,29),(-28,30),(-27,30)]
    for x,z in path[path.index((c.here()[0],c.here()[2])):]:
        if c.total('obsidian')>=20:break
        tunnel_to(c,x,z)
        roof=(x,-55,z)
        if c.at(roof)!='obsidian':continue
        assert all(c.at(add(roof,d)) not in ('lava','?')for d in DIR),roof
        before=c.total('obsidian')
        c.dig(roof)
        c.fence()
        print('quarry',roof,c.total('obsidian'),[c.at((x,h,z)) for h in range(-57,-53)],c.near({'item'},3)[:2],flush=True)
        if c.total('obsidian')==before:
            print('drops',[(i,p) for i,(kind,p) in c.tracked.items() if kind=='item'][-4:],flush=True)
            c.send(43,bytes([16]))
            for j in range(20):
                c.move((x+.5,-57+(j+1)*.12,z+.5),False)
                if j%3==0:
                    c.fence()
                    if c.total('obsidian')>before:break
            print("surface",c.pos,c.total("obsidian"),c.near({"item"},6),flush=True)
            c.send(43,bytes([32]))
            c.settle(.17)
            while c.pos[1]>-57:
                yy=max(-57,c.pos[1]-.14)
                c.move((x+.5,yy,z+.5),yy==-57)
            c.send(43,bytes([0]))
            c.fence()
        c.put(roof,'cobbled_deepslate',5)
        c.settle(.45)
        c.report('obsidian')
        if single:assert c.total('obsidian')==before+1
        c.wait(lambda:c.at((x,-56,z))=='air','drain',6)
        if single:return
    assert c.total('obsidian')>=20
    x,y,z=c.here()
    tunnel_to(c,-28,z)
    tunnel_to(c,-28,37)
    tunnel_to(c,-31,37)
    c.go(-30.5,10.5)
    c.go(-31.5,10.5)
    c.report('home site')

def gateway(c):
    x,y,z=c.here()
    assert x==-32 and y==-57
    c.go(-31.5,10.5)
    for j in range(9,13):
        tunnel_to(c,-32,j)
        for h in (2,3):c.dig((x,y+h,j))
        for h in (1,0,2,3,-1):
            if j in (9,12) and h in (-1,3):continue
            p=(x-1,y+h,j)
            if c.at(p)!='obsidian':c.dig(p)
        for h in ((0,1,2) if j in (9,12) else (-1,3)):
            p=(x-1,y+h,j)
            if c.at(p)!='obsidian':c.put(p,'obsidian',5)
        c.report('frame')
    c.go(-31.5,10.5)
    c.equip('flint_and_steel')
    c.useon((-33,-58,10),1)
    c.wait(lambda:all(c.at((-33,h,j))=='nether_portal' for h in (-57,-56,-55) for j in (10,11)),'portal')
    c.look((-32.5,-55.5,11))
    c.report('lit')

def through(c,world,x,z):
    n=len(c.teleports)
    c.go(x,z)
    c.wait(lambda:c.dimension=='minecraft:'+world and len(c.teleports)>n and c.at(c.here())!='?','dimension',80)
    c.settle(.4)
    c.report('arrival')
    x,y,z=c.here()
    for j in range(z-2,z+3):
        print('surroundings',j,[[c.at((i,h,j))for i in range(x-2,x+3)]for h in (y-1,y,y+1)],flush=True)

def nether(c):
    assert c.at((-33,-57,10))=='nether_portal'
    c.go(-31.5,10.5)
    through(c,'the_nether',-32.5,10.5)

def client_frames(c):
    """Use stationary position reports in a disposable branch of the route."""
    import struct
    report=struct.pack('>dddffB',*c.pos,0.,0.,1)
    for _ in range(2):
        c.send(31,report)
        c.send(32,struct.pack('>ffB',0.,0.,1))
        c.fence()
    c.report('two legal frames')
    c.send(31,report)
    c.send(32,struct.pack('>ffB',0.,0.,1))
    sleep(.2)
    c.send(31,report)
    for _ in range(150):
        k,b=c.recv()
        if k==33:
            assert b'multiplayer.disconnect.invalid_player_movement' in b,b
            c.report('duplicate position refused')
            return
    raise AssertionError('Expected the Java duplicate movement disconnect')

def rise(c):
    from bam_expedition_walk import jump,shift,AIR
    assert c.dimension=='minecraft:the_nether'
    if c.here()==(-3,36,-14):
        c.go(-3.5,-13.5)
    while c.here()[1]<68:
        x,y,z=c.here()
        assert (x,z)==(-4,-14) and c.at((x,y-1,z)) in ('netherrack','cobbled_deepslate')
        top=shift(c.here(),2)
        if c.at(top) not in AIR:
            assert c.at(top)=='netherrack',c.at(top)
            c.dig(top)
        jump(c,block='cobbled_deepslate')
        if y%6==0:c.report('pillar')

def expand(c):
    c.settings(8)
    c.phase('view eight')
    c.report('terrain')

def forest(c):
    from bam_expedition_walk import trek
    assert c.dimension=='minecraft:the_nether'
    expand(c)
    trek(c,(115,63,-22))
    c.report('forest edge')
    for y in (64,63,65):
        assert c.at((115,y,-21))=='warped_stem'
        c.dig((115,y,-21))
    c.go(115.5,-20.5)
    c.settle(.6)
    c.report('timber')

def run(leg,c):
    from bam_expedition_end import arena,dragon,home,verify_fight,prepare,tower
    from bam_expedition_combat import camp,duel,hunt,grove,cage,slot,rods,cover,farm,advance,trench,deeper,deepfight,left,sally,sweep,balcony,rush,ambush,strike,sorties,take,roof
    actions={f.__name__:f for f in (
        gravel,shaft,sheltered,bypass,quarry,gateway,nether,rise,forest,crossing,shelter,gallery,workbench,expand,forage,stew,pantry,fortress,supplies,snack,high,north,gate2,return_trip,descent,activate,island,passage,arena,dragon,home,verify_fight,prepare,tower,client_frames,camp,duel,hunt,grove,cage,slot,rods,cover,farm,advance,trench,deeper,deepfight,left,sally,sweep,balcony,rush,ambush,strike,sorties,take,roof,
    )}
    actions['inspect']=inspect_ground
    actions['sample']=lambda c:quarry(c,True)
    actions[leg](c)

def workbench(c):
    x,y,z=c.here()
    assert (x,y,z)==(115,63,-21)
    print('Enderman sightings',c.near({'enderman'},90)[:10],flush=True)
    for h in (64,63):c.dig((114,h,-21))
    c.settle(.65)
    if c.total('warped_stem'):
        c.inputs(c.index('warped_stem'),1,(0,0,1))
    assert c.total('warped_planks')>=6
    c.make('crafting_table',('warped_planks',[1,2,3,4]))
    c.make('stick',('warped_planks',[1,3]))
    c.close_menu()
    c.put((114,63,-21),'crafting_table')
    c.look((114.5,64.,-20.5))
    c.open((114,63,-21))
    c.make('diamond_sword',('diamond',[2,5]),('stick',[8]))
    c.close_menu()
    c.equip('diamond_sword')
    c.report('sword')
    c.dig((114,63,-21))
    c.go(114.5,-20.5)
    c.settle(.45)
    c.wait(lambda:c.total('crafting_table')>0,'recover table')
    c.report('armed')


def crossing(c):
    # Follow the start of the same route on both builds from a cold save.
    from bam_expedition_walk import step,route
    assert c.here()==(-4,68,-14)
    expand(c)
    assert len(c.loaded)==329
    for p in route(c,(115,63,-22))[:16]:
        step(c,p)
    c.report('crossed')

def shelter(c):
    expand(c)
    if c.here()[0]<0:tunnel_to(c,0,-14)
    if c.here()[2]<-2:tunnel_to(c,0,-2)
    for x in (10,20,30,40,50,54):
        if c.here()[0]<x:
            tunnel_to(c,x,-2)
            c.report('east gallery')

def gallery(c):
    expand(c)
    if c.here()==(54,68,-2):tunnel_to(c,54,-3)
    if c.here()[0]<59:tunnel_to(c,59,-3)
    c.look((55.5,69.6,-2.5))
    for k in ('tuff','diorite','andesite','leaf_litter','redstone','gravel','raw_copper','copper_ingot'):
        if c.total(k):c.inputs((c.index(k),1,4))
    c.close_menu()
    for point in ((59,-4),(73,-4),(73,6),(92,6),(115,6),(115,-5),(115,-21)):
        tunnel_to(c,*point)
        c.report('gallery')
    for y in range(67,62,-1):
        assert c.at((115,y-1,-21)) in ('warped_stem','netherrack','warped_nylium')
        c.dig((115,y,-21))
        c.fall(y)
    c.settle(1)
    c.report('timber')
    assert c.total('warped_stem')>=2

def lighten(c):
    """Discard only the client's replaceable materials, facing away from travel."""
    c.look(add(c.pos,(4,2,0)))
    throw=set(('warped_roots','twisting_vines','warped_wart_block','warped_fungus','dirt','flint'))
    surplus={'netherrack':2,'cobbled_deepslate':3}
    for slot,row in enumerate(c.windows[0]):
        if slot<9 or not row:continue
        kind=row[0]
        if kind in surplus:
            if surplus[kind]:
                surplus[kind]-=1
                continue
        elif kind not in throw:continue
        c.inputs((slot,1,4))
    c.close_menu()

def forage(c):
    from bam_expedition_walk import trek
    expand(c)
    assert c.total('ender_pearl')>=9
    lighten(c)
    trek(c,(87,56,-45),(85,56,-45),(84,55,-44))
    c.settle(.7)
    c.report('red mushrooms')
    assert c.total('red_mushroom')>=1
    trek(c,(119,71,-20))
    c.settle(.7)
    c.report('brown mushroom')
    assert c.total('brown_mushroom')>=1

def stew(c):
    import struct
    from protocol import var
    from bam_expedition_walk import trek,jump
    assert c.here()==(119,71,-20)
    p=(118,71,-20)
    for h in (72,71):c.dig((118,h,-20))
    if c.at(p)!='crafting_table':c.put(p,'crafting_table')
    c.look((118.5,72,-19.5))
    c.open(p)
    c.make('bowl',('warped_planks',[1,3,5]))
    c.make('mushroom_stew',('bowl',[1]),('red_mushroom',[2]),('brown_mushroom',[3]))
    c.close_menu()
    c.equip('mushroom_stew')
    c.seq+=1
    c.send(67,var(0)+var(c.seq)+struct.pack('>ff',c.yaw,c.pitch))
    c.wait(lambda:c.total('mushroom_stew')==0 and c.health[1]>=18,'eat',6)
    c.report('meal')
    c.dig(p)
    c.go(118.5,-19.5)
    c.wait(lambda:c.total('crafting_table')>0,'collect bench')
    tunnel_to(c,117,-20)
    for y in (70,69,68):
        c.dig((117,y,-20))
        c.fall(y)
    tunnel_to(c,115,-20)
    c.report('upper tunnel')

def fortress(c):
    from bam_expedition_walk import step
    expand(c)
    x,y,z=c.here()
    if x==115 and z<=6 and y==68:
        lighten(c)
        for point in ((115,6),(73,6),(73,-4),(59,-4),(59,-3),(54,-3),(54,-2),(14,-2)):
            tunnel_to(c,*point)
        c.report('fortress turn')
    assert c.here()[0]==14
    while c.here()[1]<74:
        x,y,z=c.here()
        step(c,(x,y+1,z+1))
    for z in (20,40,60,80,100,110,119,123):
        if c.here()[2]<z:
            tunnel_to(c,14,z)
            c.report('basalt crossing')
            if z==100:lighten(c)
    print('fortress cage',c.at((14,77,124)),c.near({'blaze'},24),flush=True)
    assert c.at((14,77,124))=='spawner'
    c.report('fortress')

def serve(c):
    import struct
    from protocol import var
    c.make('mushroom_stew',('bowl',[1]),('red_mushroom',[2]),('brown_mushroom',[3]))
    c.close_menu()
    c.equip('mushroom_stew')
    before=c.health[1]
    c.seq+=1
    c.send(67,var(0)+var(c.seq)+struct.pack('>ff',c.yaw,c.pitch))
    c.wait(lambda:c.total('mushroom_stew')==0 and c.health[1]>before,'eat',6)
    c.report('stew')

def pantry(c):
    from bam_expedition_walk import jump,AIR
    c.go(115.5,2.5)
    lighten(c)
    while c.here()[1]<104:
        x,y,z=c.here()
        p=(x,y+2,z)
        assert c.at(p) in AIR|{'netherrack','brown_mushroom'},(p,c.at(p))
        if c.at(p) not in AIR:c.dig(p)
        jump(c,block='netherrack')
        if y%10==0:c.report('pantry shaft')
    for x,z in ((114,2),(115,2),(115,1),(115,0),(115,1),(115,2)):
        if c.at((x,104,z))=='brown_mushroom':c.dig((x,104,z))
        assert c.at((x,104,z)) in AIR and c.at((x,105,z)) in AIR
        c.go(x+.5,z+.5)
        c.settle(.32)
    c.report('foraged')
    assert c.total('brown_mushroom')>0
    serve(c)
    for h in range(103,67,-1):
        c.dig((115,h,2))
        c.fall(h)
    c.report('back in tunnel')
    if c.total('brown_mushroom') and c.total('red_mushroom') and c.health[1]<20:serve(c)

def supplies(c):
    from bam_expedition_walk import step
    assert c.total('blaze_rod')>=5 and c.total('ender_pearl')>=9
    if c.here()[0]==10:
        c.go(10.5,120.5)
        step(c,(11,76,120))
    c.go(14.5,120.5)
    c.go(14.5,119.5)
    for y in (75,74):
        c.dig((14,y,119))
        c.fall(y)
    expand(c)
    c.go(14.5,45.5)
    c.look((14.5,75.4,49.5))
    for slot,row in list(enumerate(c.windows[0])):
        if slot>=9 and row and row[0] in ('basalt','blackstone','quartz','nether_brick_fence','nether_bricks','bowl','cobblestone_slab','wooden_pickaxe'):
            c.inputs((slot,1,4))
    c.close_menu()
    c.go(14.5,4.5)
    c.report('retrieved supplies')
    for _ in range(5):c.make('blaze_powder',('blaze_rod',[1]))
    for _ in range(9):c.make('ender_eye',('ender_pearl',[1]),('blaze_powder',[2]))
    c.close_menu()
    assert c.total('ender_eye')==9
    c.report('eyes')
    c.put((14,74,5),'crafting_table')
    c.open((14,74,5))
    c.make('stick',('warped_planks',[1,4]))
    for _ in range(3):c.make('stone_pickaxe',('cobblestone',[1,2,3]),('stick',[5,8]))
    c.close_menu()
    c.dig((14,74,5))
    c.go(14.5,5.5)
    c.wait(lambda:c.total('crafting_table')>=1,'retrieve table')
    c.go(14.5,4.5)
    c.report('resupplied')

def snack(c):
    from bam_expedition_walk import step
    if c.here()==(14,74,4):
        for z in range(3,-3,-1):step(c,(14,z+70,z))
        c.go(38.5,-1.5)
        tunnel_to(c,38,-9)
        assert c.at((38,72,-9))=='red_mushroom'
        for y in (70,71,72):c.dig((38,y,-9))
        c.settle(.8)
    if not c.total('red_mushroom'):
        from bam_expedition_walk import jump
        jump(c,block='netherrack')
        jump(c,block='netherrack')
        c.settle(.55)
        for y in [69,68]:
            c.dig((38,y,-9))
            c.fall(y)
    c.wait(lambda:c.total('red_mushroom')>0,'forage',5)
    c.put((38,70,-9),'netherrack',5)
    c.go(38.5,-1.5)
    c.go(18.5,-1.5)
    c.put((19,68,-2),'crafting_table')
    c.look((19.5,69,-1.5))
    c.open((19,68,-2))
    c.make('bowl',('warped_planks',[1,3,5]))
    c.close_menu()
    serve(c)
    c.dig((19,68,-2))
    c.go(19.5,-1.5)
    c.settle(.5)
    c.go(18.5,-1.5)
    tunnel_to(c,18,4)
    c.report('shaft foot')

def high(c):
    from bam_expedition_walk import AIR,jump
    assert c.here()[0]==18 and c.here()[2]==4
    c.conserve=True
    while c.here()[1]<112:
        x,y,z=c.here()
        p=(x,y+2,z)
        assert c.at(p) in AIR|{'netherrack','nether_quartz_ore'},(p,c.at(p))
        if c.at(p) not in AIR:
            assert all(c.at(add(p,d))!='lava' for d in DIR)
            c.dig(p)
        jump(c,block='netherrack')
        if y%8==0:c.report('rise')

def north(c):
    from bam_expedition_walk import bridge,AIR
    c.conserve=True
    expand(c)
    x,y,z=c.here()
    assert y==112 and c.total('ender_eye')==9
    if x==18 and z>-16:tunnel_to(c,18,-16)
    if x==18:
        while c.here()[2]>-20:
            target=c.here()[2]-1
            for h in (113,112):
                cur=18,h,target
                assert c.at(cur) in AIR|{'netherrack'}
                if c.at(cur) not in AIR:c.dig(cur)
            bridge(c,0,-1)
        for z in [-30,-50,-70,-90,-110,-130,-150,-170,-183]:
            if c.here()[2]>z:tunnel_to(c,18,z)
            c.report('northbound')
            if z==-90:lighten(c)
    for x in (0,-16,-29):
        if c.here()[0]>x:tunnel_to(c,x,-183)
        c.report('westbound')

def gate2(c):
    c.conserve=True
    assert c.here()[0:2]==(-29,112)
    for z in (-184,-183,-182,-181):
        tunnel_to(c,-29,z)
        for y in (114,115):c.dig((-29,y,z))
        edge=z in (-184,-181)
        for y in (113,112,114,115,111):
            if edge and y in (111,115):continue
            p=(-30,y,z)
            if c.at(p)!='obsidian':
                assert all(c.at(add(p,d)) not in ('?','lava')for d in DIR)
                c.dig(p)
        for y in ((112,113,114)if edge else(111,115)):
            p=(-30,y,z)
            if c.at(p)!='obsidian':c.put(p,'obsidian',5)
    c.go(-28.5,-182.5)
    c.equip('flint_and_steel')
    c.useon((-30,111,-183),1)
    c.wait(lambda:all(c.at((-30,y,z))=='nether_portal' for y in (112,113,114) for z in (-183,-182)),'gate')
    c.report('gate ready')

def return_trip(c):
    assert c.dimension=='minecraft:the_nether'
    assert c.at((-30,112,-183))=='nether_portal'
    through(c,'overworld',-29.5,-182.5)

def descent(c):
    """Take the clear shaft down to the roof of the portal room."""
    from bam_expedition_walk import AIR
    assert c.dimension=='minecraft:overworld' and c.total('ender_eye')==9
    if c.here()==(-239,66,-1454):
        c.go(-236.5,-1453.5)
        c.go(-236.5,-1456.5)
        c.go(-236.5,-1457.5)
        c.fall(65)
        c.go(-236.5,-1460.5)
        c.report('shaft')
    x,y,z=c.here()
    assert (x,z)==(-237,-1461)
    assert c.at((x,2,z))=='end_portal_frame'
    for h in range(y-1,6,-1):
        assert c.at((x,h-1,z)) not in AIR|{'water','lava','?'},h
        assert all(c.at(add((x,h,z),d)) not in ('water','lava','?') for d in DIR)
        c.dig((x,h,z))
        c.fall(h)
        if h%12==0:c.report('descent')
    c.report('portal room roof')

def cross_end(c,world,dz):
    """Walk off the rim. Let the server give the arrival position."""
    n=len(c.teleports)
    old=c.dimension
    x,y,z=c.pos
    for i,h in enumerate((0,0,0,0,-.0784,-.2336,-.4642,-.7685),1):
        c.move((x,y+h,z+i*dz*.17),h==0)
        c.fence()
        if c.dimension!=old or c.credits:break
    c.wait(lambda:c.dimension=='minecraft:'+world and len(c.teleports)>n and not c.loading and c.at(c.here())!='?','portal transfer',85)
    c.onfloor=True
    c.settle(.5)
    c.report('crossed')

def activate(c):
    from bam_expedition import AIR
    assert c.here()==(-237,7,-1461)
    expand(c)
    frames=[(x,2,z) for z in range(-1465,-1460) for x in range(-239,-234)
            if c.at((x,2,z))=='end_portal_frame']
    assert len(frames)==12 and c.total('ender_eye')==9
    def blank(p):
        x,y,z=p
        return c.blocks.get(p,c.columns[x//16,z//16][(y+64)*256+z%16*16+x%16]) in range(11620,11624)
    empty=list(filter(blank,frames))
    print('blank frames',empty,flush=True)
    assert len(empty)==9
    assert all(c.at((-237,y,-1461)) in AIR for y in range(3,6))
    c.dig((-237,6,-1461))
    c.fall(2.8125)
    c.report('frame')
    c.go(-236.5,-1460.8)
    c.equip('ender_eye')
    # Insert the final Eye underfoot to exercise the frame shape change.
    empty.sort(key=lambda p:p==(-237,2,-1461))
    for i,p in enumerate(empty):
        c.useon(p,1,(.5,.8125,.5))
        c.wait(lambda:not blank(p) and c.total('ender_eye')==8-i,('filled',p))
    c.wait(lambda:all(c.at((x,2,z))=='end_portal' for x in range(-238,-235) for z in range(-1464,-1461)),'complete portal')
    c.wait(lambda:c.pos[1]==3.,'standing on the raised eye')
    c.report('twelve eyes')
    c.look((-236.5,2.3,-1462.5))
    cross_end(c,'the_end',-1)
    print('platform',c.pos,c.at(add(c.here(),(0,-1,0))),flush=True)

def inspect_ground(c):
    x,y,z=c.here()
    print('floor',[(h,c.at((x,h,z))) for h in range(y-2,y+2)],flush=True)
    c.report('inspect')

def island(c):
    """Back across the void with a stream of supported side placements."""
    from bam_expedition_walk import bridge, AIR
    assert c.dimension=='minecraft:the_end' and c.here()==(100,49,0)
    assert all(c.at((x,48,z))=='obsidian' for x in range(98,103) for z in range(-2,3))
    expand(c)
    c.go(98.5,.5)
    while c.at((c.here()[0]-1,48,0)) in AIR:
        assert c.here()[0]>84
        for h in (50,49):
            p=(c.here()[0]-1,h,0)
            if c.at(p) not in AIR:
                assert c.at(p)=="end_stone"
                c.dig(p,"iron_pickaxe",.81)
        bridge(c,-1,0)
    c.report('bridge')
    assert c.at((c.here()[0]-1,48,0))=='end_stone'
    passage(c)

def passage(c):
    """Avoid the exposed island and take a turn around the eastern pillar."""
    from bam_expedition import AIR
    assert c.dimension=='minecraft:the_end' and c.here()[1]==49
    if c.here()[0]<98 and c.here()[2]==4:expand(c)
    while c.here()!=(0,49,4):
        x,y,z=c.here()
        nx,nz=(x,z+1) if x==82 and z<4 else (x-1,z)
        assert nx>=0 and c.at((nx,48,nz)) in ('end_stone','netherrack')
        for h in (50,49):
            p=(nx,h,nz)
            if c.at(p) in AIR:continue
            assert c.at(p)=='end_stone',(p,c.at(p))
            if nx>=36:c.dig(p,'iron_pickaxe',.81)
            else:c.dig(p)
        c.go(nx+.5,nz+.5)
        if nx%12==0:
            dragons=c.near({'ender_dragon'},165)
            print('boss',dragons,flush=True)
            assert len(dragons)<=1 and (nx>20 or len(dragons)==1),dragons
            c.report('sheltered')
    c.look((.5,50.,3.5))
    c.report('under the fountain')
