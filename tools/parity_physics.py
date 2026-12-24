import os, random, sys, importlib
os.environ.setdefault("TTYENGINE_AUTOPURE","0")
os.environ.setdefault("COLUMNS","140"); os.environ.setdefault("LINES","45")
from ttyengine import scene as sm
P=importlib.import_module("ttyengine.components.physics")
stats={'native':0,'bail':0}
orig=sm._nat_run
def counting(sc,objs,start):
    r=orig(sc,objs,start)
    if r is not None:
        stats['native']+=r[0]-start
        stats['bail']+=r[1]!=0
    return r
sm._nat_run=counting
SH=["O","#","##","##\n##","###\n# #\n###","@@@@@@","#"*70,"##\n"*3+"##","  #\n ###\n#####","#\n#\n#\n#"]
def build(seed,native):
    saved=P._nat_mod
    if not native: P._nat_mod=None
    try:
        rng=random.Random(seed)
        sc=sm.Scene(); sc.canvas.width,sc.canvas.height,sc.view.width,sc.view.height=140,45,140,45
        sc.camera.transform.x,sc.camera.transform.y=-70,22; sc.physics.gravity=(0,rng.choice([-1,-1,-0.5,-2]))
        if rng.random()<.3: sc.physics.drag=rng.choice([0.99,0.95])
        if rng.random()<.3: sc.physics.precision=rng.choice([0.25,1,0.4])
        sc.obj().create("#"*130,-65,-20,dynamic=False,solid=True)
        sc.obj().create("#\n"*40,-66,-20,dynamic=False,solid=True)
        sc.obj().create("#\n"*40,65,-20,dynamic=False,solid=True)
        for k in range(rng.randint(0,3)):
            sc.obj().create(rng.choice(["#####\n#####","###"]),rng.randint(-40,40),rng.randint(-15,0),dynamic=False,solid=True)
        made=[]
        for _ in range(rng.randint(8,60)):
            kw={}
            if rng.random()<.4: kw['friction']=rng.choice([0.3,0.5,1])
            if rng.random()<.4: kw['bounciness']=rng.choice([0.2,0.5,0.9])
            if rng.random()<.3: kw['mass']=rng.choice([1,3,0.5,10])
            if rng.random()<.5: kw['slope']=False
            if rng.random()<.15: kw['hitbox']=True
            if rng.random()<.08: kw['phantom']=True
            if rng.random()<.05: kw['solid']=False
            if rng.random()<.1: kw['drag']=rng.choice([0.9,0.99])
            if rng.random()<.1: kw['precision']=rng.choice([0.25,1])
            if rng.random()<.1: kw['bouncethreshold']=rng.choice([0.1,2])
            o=sc.obj().create(rng.choice(SH),rng.randint(-60,55),rng.randint(-12,25),dynamic=rng.random()<.92,**kw)
            made.append(o)
            if rng.random()<.2:
                kind=rng.randint(0,3)
                def cb(other,cells,o=o,kind=kind):
                    pp=getattr(other,'physics',None)
                    if kind==0: o._hits=getattr(o,'_hits',0)+1
                    elif kind==1 and pp is not None: pp.yvel=pp.yvel+2
                    elif kind==2: o.transform.x=o.transform.x+1
                    elif kind==3 and other.transform.text!='O': other.transform.text='O'
                o.physics._touch_callbacks.append(cb)
            if rng.random()<.4: o.physics.xvel=rng.choice([-3,-1.5,2,4]); 
            if rng.random()<.2: o.physics.yvel=rng.choice([-5,3])
        for _ in range(rng.randint(0,8)):
            if len(made)<2: break
            a,b=rng.sample(made,2); kind=rng.randint(0,3)
            if kind==0: a.physics.ghost(b)
            elif kind==1:
                def mk1(thr):
                    return lambda partner: partner.transform.x>thr
                a.physics.ghost(mk1(rng.randint(-20,20)))
            elif kind==2:
                def mk2(a):
                    def gh(partner):
                        a._g=getattr(a,'_g',0)+1
                        return a._g%7==0
                    return gh
                a.physics.ghost(mk2(a))
            else:
                a.physics.ghost(b); b.physics.ghost(a)
        return sc
    finally: P._nat_mod=saved
def snap(sc):
    out=[]
    for o in sc.objs:
        p=getattr(o,'physics',None)
        if p is None: continue
        t=o.transform
        out.append((t.x,t.y,t.rotation,p._xvel,p._yvel,p._avel,p.touch,p.sides,p._depenskip,p._good))
    return out
bad=0
lo,hi=int(sys.argv[1]),int(sys.argv[2])
for seed in range(lo,hi):
    a,b=build(seed,True),build(seed,False)
    for f in range(70):
        a.tick(True); b.tick(True)
        sa,sb=snap(a),snap(b)
        if sa!=sb:
            bad+=1
            i=next(i for i,(x,y) in enumerate(zip(sa,sb)) if x!=y)
            print("seed",seed,"frame",f,"obj",i,"\n  native",sa[i],"\n  pure  ",sb[i]); break
print("seeds",hi-lo,"diverged",bad,stats)
