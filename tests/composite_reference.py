#!/usr/bin/env python3
"""Native Blood typed scene reference vs independent exact rational RGBA oracle.
Input is synthetic memory only. Pillow only packs Blood output into PNG.
"""
import hashlib,json,pathlib,subprocess,sys,time
from fractions import Fraction
from PIL import Image
B=pathlib.Path(sys.argv[1]).resolve()
width,height=96,64
def src(s,w,h,pattern):
    rgba=[]
    for y in range(h):
        for x in range(w):rgba+=pattern(x,y)
    return dict(id=s,size=dict(width=w,height=h),rgba=rgba)
def rect(x,y,w,h,cl=0,ct=0,cr=0,cb=0,op=1000):
    return dict(x=x,y=y,width=w,height=h,crop_left=cl,crop_top=ct,crop_right=cr,crop_bottom=cb,opacity_permille=op)
sources=[src(1,12,8,lambda x,y:[20+8*x,40+y*10,70,255]),src(2,6,6,lambda x,y:[225,50+x*10,112+y*6,64+29*y]),src(3,3,3,lambda x,y:[90,230,170,0 if x==1 and y==1 else 255])]
layers=[
    dict(id=14,source=2,order=40,visible=True,rect=rect(51,29,47,31,op=650)),
    dict(id=10,source=1,order=0,visible=True,rect=rect(-8,0,90,64,cl=4,cb=3)),
    dict(id=13,source=3,order=35,visible=False,rect=rect(15,10,8,8)),
    dict(id=12,source=3,order=30,visible=True,rect=rect(72,-9,20,30,ct=2,op=750)),
    dict(id=11,source=2,order=20,visible=True,rect=rect(8,11,56,44,cl=4,ct=3,cr=5,cb=6,op=800)),
]
request=dict(canvas=dict(width=width,height=height),sources=sources,layers=layers)
def run(inp):
    return subprocess.run([B,"compose-scene-reference",json.dumps(inp,separators=(",",":"))],capture_output=True,timeout=10)
def halfup(f):
    return (f.numerator*2+f.denominator)//(2*f.denominator)
def oracle(req):
    buf=[0]*(width*height*4)
    touched=0
    for l in sorted(req["layers"],key=lambda x:x["order"]):
        if not l["visible"]:continue
        r=l["rect"]
        img=next(x for x in req["sources"] if x["id"]==l["source"])
        w,h=img["size"]["width"],img["size"]["height"]
        for y in range(height):
            for x in range(width):
                lx,ly=x-r["x"],y-r["y"]
                if not r["crop_left"]<=lx<r["width"]-r["crop_right"] or not r["crop_top"]<=ly<r["height"]-r["crop_bottom"]:continue
                sx=lx*w//r["width"];sy=ly*h//r["height"]
                source=img["rgba"][(sy*w+sx)*4:(sy*w+sx)*4+4]
                tgt=(y*width+x)*4
                dest=buf[tgt:tgt+4]
                alpha=Fraction(halfup(Fraction(source[3]*r["opacity_permille"],1000)),255)
                if not alpha:continue
                da=Fraction(dest[3],255)
                oa=alpha+da*(1-alpha)
                colors=[halfup(Fraction(sc)*alpha/oa+Fraction(dc)*da*(1-alpha)/oa) for sc,dc in zip(source[:3],dest[:3])]
                buf[tgt:tgt+4]=[*colors,halfup(oa*255)]
                touched+=1
    return bytes(buf),touched
started=time.perf_counter();answer=run(request);elapsed=(time.perf_counter()-started)*1000
assert answer.returncode==0,answer.stderr
got=json.loads(answer.stdout)
pixels=bytes(got["rgba"]);expected,touched=oracle(request)
assert got["width"]==width and got["height"]==height and got["touched"]==touched and pixels==expected
permuted=dict(request,layers=list(reversed(layers)))
assert json.loads(run(permuted).stdout)["rgba"]==got["rgba"]
assert run(dict(request,layers=[*layers,dict(layers[0],id=99)])).returncode!=0 # duplicate painter order
assert run(dict(request,layers=[dict(layers[0],source=999)])).returncode!=0
assert run(dict(request,layers=[dict(layers[0],rect=rect(0,0,0,10))])).returncode!=0
assert run(dict(request,sources=[dict(sources[0],rgba=[256]*len(sources[0]["rgba"]))])).returncode!=0
assert run(dict(request,canvas=dict(width=129,height=64))).returncode!=0
assert run(dict(request,path="not a permitted path")).returncode!=0
if len(sys.argv)>2:
    Image.frombytes("RGBA",(width,height),pixels).save(sys.argv[2])
print(json.dumps(dict(width=width,height=height,rgba_bytes=len(pixels),exact=True,source_count=len(sources),layers=len(layers),touched=touched,input_list_order_independent=True,invalid_cases=6,roundtrip_ms=elapsed,pixel_sha256=hashlib.sha256(pixels).hexdigest())))
