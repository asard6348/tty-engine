import os, sys, random, hashlib
os.environ.setdefault("TTYENGINE_AUTOPURE","0")
os.environ.setdefault("COLUMNS","140"); os.environ.setdefault("LINES","45")
from ttyengine import scene as sm
SHAPES=["###\n# #\n###","@@@@","##\n##","#####","o","#","##"]
COLORS=["red","green","cyan","yellow",None,None]
def base():
    sc=sm.Scene(); sc.canvas.width,sc.canvas.height,sc.view.width,sc.view.height=140,45,140,45
    sc.camera.transform.x,sc.camera.transform.y=-70,22; return sc
def run(name, seed, frames=24):
    rng=random.Random(seed); sc=base(); h=hashlib.sha256(); step=None
    if name=="spin":
        sc.physics.gravity=(0,0)
        objs=[sc.obj().create(rng.choice(SHAPES),rng.randint(-65,65),rng.randint(-20,20),dynamic=False,solid=False,color=rng.choice(COLORS)) for _ in range(120)]
        def step(f):
            for o in objs: o.transform.rotation=o.transform.rotation+rng.choice([3,7,11,45,90])
            if f==10: objs[0].transform.text="@@\n@@"
    elif name=="pan":
        sc.physics.gravity=(0,0)
        objs=[sc.obj().create(rng.choice(SHAPES),rng.randint(-65,65),rng.randint(-20,20),dynamic=False,solid=True,color=rng.choice(COLORS)) for _ in range(250)]
        def step(f):
            sc.camera.transform.x+=rng.choice([-2,-1,1,2]); sc.camera.transform.y+=rng.choice([-1,0,1])
            if f==8: objs[3].discard()
            if f==12: sc.obj().create("##",rng.randint(-30,30),0,dynamic=False,solid=True,color="red")
    elif name=="lit":
        sc.physics.gravity=(0,0)
        objs=[sc.obj().create(rng.choice(SHAPES),rng.randint(-65,65),rng.randint(-20,20),dynamic=False,solid=True) for _ in range(150)]
        lights=[sc.obj().create("*",rng.randint(-60,60),rng.randint(-18,18),dynamic=False,light={"radius":rng.choice([8,14,20]),"color":rng.choice(["yellow","red","cyan"]),"shadows":True}) for _ in range(6)]
        def step(f):
            for l in lights: l.transform.x+=rng.choice([-2,1,3])
            if f==9: lights[0].light.on=False
            if f==14: lights[0].light.on=True
    elif name=="phys":
        sc.physics.gravity=(0,-1)
        sc.obj().create("#"*138,-69,-20,dynamic=False,solid=True)
        objs=[sc.obj().create(rng.choice(["O","@@","##\n##","###\n# #"]),rng.randint(-60,60),rng.randint(-10,18),dynamic=True,solid=True,color=rng.choice(COLORS)) for _ in range(70)]
        def step(f): pass
    elif name=="fog":
        sc.physics.gravity=(0,0); sc.fog.distance=0.5; sc.fog.start=5; sc.camera.lens.far=40
        objs=[sc.obj().create(rng.choice(SHAPES),rng.randint(-65,65),rng.randint(-20,20),dynamic=False,solid=True,color=rng.choice(COLORS)) for _ in range(150)]
        def step(f):
            sc.camera.transform.x+=rng.choice([-2,-1,1,2])
            for o in rng.sample(objs,6): o.transform.rotation=o.transform.rotation+rng.choice([5,30])
    if name=="multi":
        from ttyengine.ascii_styler import Styler
        sc.physics.gravity=(0,0)
        objs=[]
        for _ in range(60):
            base_shape=rng.choice(["###\n# #\n###","@@@@","##\n##"])
            sp=Styler.sprite([base_shape, rng.choice(["#","o"])])
            o=sc.obj().create(None,rng.randint(-60,60),rng.randint(-18,18),sprite=sp,dynamic=False,solid=True,color=rng.choice(COLORS))
            objs.append(o)
        for o in rng.sample(objs,10):
            o.transform.text=Styler.scale(o.transform.text,2) if rng.random()<.5 else o.transform.text
        def step(f):
            sc.camera.transform.x+=rng.choice([-1,1])
            for o in rng.sample(objs,5): o.transform.rotation=o.transform.rotation+rng.choice([15,45,90])
    for f in range(frames):
        step(f); sc.tick(True); out=sc.render(); sc.flush(); h.update(repr(out).encode())
    h.update(repr(sc.render(full=True)).encode())
    return h.hexdigest()[:14]
if __name__=="__main__":
    scenes=(("spin",1),("pan",2),("lit",3),("phys",4),("fog",5),("spin",6),("pan",7),("lit",8),("fog",9),("multi",10),("multi",11))
    for n,sd in scenes:
        print("%s %d %s"%(n,sd,run(n,sd)))
