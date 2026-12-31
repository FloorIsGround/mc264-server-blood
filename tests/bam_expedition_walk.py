"""Short walking and tunnelling legs using the current client's chunk window."""
from heapq import heappop,heappush
from bam_expedition import AIR,DIR,add

AVOID={'?','boundary','lava','water','magma_block','fire','soul_fire','bedrock',
       'nether_portal','end_portal','spawner','chest','end_portal_frame','obsidian',
       'weeping_vines','weeping_vines_plant','nether_brick_fence','nether_brick_stairs'}
LOOSE={'sand','gravel'}
SOFT={'crimson_roots','warped_roots','nether_sprouts','brown_mushroom','red_mushroom',
      'warped_fungus','crimson_fungus','twisting_vines_plant','twisting_vines','twisting_vines_plant','short_grass'}
SOLID={'deepslate','cobbled_deepslate','netherrack','basalt','blackstone','crimson_nylium',
       'warped_nylium','soul_soil','nether_bricks','end_stone','stone','dirt','tuff',
       'granite','andesite','diorite','grass_block','cobblestone','nether_gold_ore',
       'nether_quartz_ore','gold_ore','gravel','obsidian','bedrock','warped_stem',
       'crimson_stem','nether_wart_block','warped_wart_block','netherite_block','shroomlight',
       'mossy_stone_bricks','stone_bricks','cracked_stone_bricks'}

def shift(p,dy):
    return p[0],p[1]+dy,p[2]

def jump(c,dest=None,block=None):
    x,y,z=c.pos
    assert c.onfloor
    dx,dz=(0.,0.) if dest is None else (dest[0]+.5-x,dest[2]+.5-z)
    assert abs(dx)+abs(dz)<=1.01
    assert c.at(shift(c.here(),2)) in AIR
    n=len(c.teleports)
    old=c.here()
    # A standing player is 1.8 blocks tall. Under a solid three-high
    # ceiling the normal jump peaks 0.052 blocks past the collision face.
    low_roof=c.at(shift(old,3)) in SOLID
    if block:c.equip(block)
    height=0.
    v=.42
    for tick in range(1,10):
        height+=v
        if low_roof and height>1.2:
            height=1.2
            v=0.
        v=(v-.08)*.98
        portion=min(1,max(0,tick-2)*.18)
        c.move((x+dx*portion,y+max(1 if tick>4 else 0,height),z+dz*portion),tick>4 and height<=1)
        if tick==5 and block:
            c.put(old,block)
        if tick>4 and height<=1:break
    c.fence()
    assert len(c.teleports)==n and c.onfloor and c.here()[1]==old[1]+1,c.pos

def route(c,goal):
    start=c.here()
    queue=[(0,0,start)]
    cost={start:0}
    prev={}
    cache={}
    def kind(p):
        if p not in cache:cache[p]=c.at(p)
        return cache[p]
    def fee(p):
        k=kind(p)
        if k in AIR:return 0
        if k in AVOID or k not in SOLID|SOFT:return 10000
        if kind(shift(p,1)) in LOOSE:return 10000
        if any(kind(add(p,d)) in {'lava','water','?'} for d in DIR):return 10000
        return 2 if k=='netherrack' or k in SOFT else 4
    if kind(shift(goal,-1)) not in SOLID:
        raise ValueError(('unsupported target',goal,kind(shift(goal,-1))))
    while queue:
        _,g,u=heappop(queue)
        if g!=cost[u]:continue
        if u==goal:
            chain=[]
            while u!=start:
                chain.append(u)
                u=prev[u]
            return chain[::-1]
        if len(cost)>18000:break
        for dx,_,dz in DIR[2:]:
            for dy in (0,1,-1):
                p=add(u,(dx,dy,dz))
                if kind(shift(p,-1)) not in SOLID:continue
                price=g+1+abs(dy)*2
                if cost.get(p,100000)<=price:continue
                price+=fee(p)+fee(shift(p,1))
                if dy==1:price+=fee(shift(u,2))
                if dy==-1:price+=fee(shift(p,2))
                if price>=10000 or price>=cost.get(p,100000):continue
                cost[p]=price
                prev[p]=u
                h=sum(abs(a-b)for a,b in zip(p,goal))
                heappush(queue,(price+4*h,price,p))
    raise ValueError(('route',start,goal,len(cost),kind(goal),kind(shift(goal,-1))))

def step(c,p):
    x,y,z=p
    old=c.here()
    dy=y-old[1]
    assert abs(old[0]-x)+abs(old[2]-z)==1 and abs(dy)<=1
    assert c.at(shift(p,-1)) in SOLID,(p,c.at(shift(p,-1)))
    if dy==1:c.dig(shift(old,2))
    if dy==-1:c.dig(shift(p,2))
    for q in [shift(p,1),p]:
        assert c.at(q) not in AVOID,(q,c.at(q))
        c.dig(q)
    if dy==1:jump(c,p)
    else:
        c.go(x+.5,z+.5)
        if dy<0:c.fall(y)
    assert c.here()==p,(c.pos,p)

def trek(c,*points):
    for point in points:
        while point!=c.here():
            path=route(c,point)
            print('walk',c.here(),point,len(path),flush=True)
            for p in path[:16]:
                # Mining a staircase can remove a later landing.
                if c.at(shift(p,-1)) not in SOLID:break
                step(c,p)
            c.report('walk')

def bridge(c,dx,dz,material='netherrack'):
    """Walk backwards onto a block placed against the exposed edge."""
    assert abs(dx)+abs(dz)==1
    face=DIR.index((dx,0,dz))
    c.send(43,bytes([32]))
    c.crouched=True
    x,y,z=c.here()
    assert c.at((x,y-1,z)) in SOLID
    assert c.at((x+dx,y-1,z+dz)) in AIR
    assert all(c.at((x+dx,y+h,z+dz)) in AIR for h in (0,1))
    c.equip(material)
    c.go(x+.5+.67*dx,z+.5+.67*dz,.063)
    c.put((x+dx,y-1,z+dz),material,face)
    c.go(x+.5+dx,z+.5+dz,.063)
    c.send(43,bytes([0]))
    c.crouched=False
