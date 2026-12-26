#!/usr/bin/env python3
"""Independent exact native premultiplied-alpha crossfade binary oracle."""
import hashlib,json,pathlib,random,subprocess,sys,time
B=pathlib.Path(sys.argv[1]).resolve()
W,H=128,72;N=W*H*4
rng=random.Random(77);a=bytes(rng.randrange(256) for _ in range(N));b=bytes(rng.randrange(256) for _ in range(N))
def oracle(a,b,p):
    if p==0:return a
    if p==1000:return b
    out=bytearray(N)
    for i in range(0,N,4):
        aa=a[i+3]*(1000-p);bb=b[i+3]*p;alpha=aa+bb
        if alpha<500:continue
        for j in range(3):out[i+j]=(a[i+j]*aa+b[i+j]*bb+alpha//2)//alpha
        out[i+3]=(alpha+500)//1000
    return bytes(out)
count=0;times=[];hashes=[]
for steps in [1,7,10,15,30]:
    t=time.monotonic();r=subprocess.run([B,"transition-rgba8-binary",str(steps)],input=a+b,capture_output=True,timeout=10);times.append((time.monotonic()-t)*1000)
    assert r.returncode==0 and len(r.stdout)==N*(steps+1)
    for i in range(steps+1):assert r.stdout[i*N:(i+1)*N]==oracle(a,b,i*1000//steps);count+=1
    hashes.append(hashlib.sha256(r.stdout).hexdigest())
f=subprocess.check_output([B,"transition-rgba8-binary","10"],input=a+b,timeout=10);rev=subprocess.check_output([B,"transition-rgba8-binary","10"],input=b+a,timeout=10)
assert all(f[i*N:(i+1)*N]==rev[(10-i)*N:(11-i)*N] for i in range(11))
for n,blob in [(0,a+b),(31,a+b),(10,a+b[:-1]),(10,a+b+b"x")]:
    r=subprocess.run([B,"transition-rgba8-binary",str(n)],input=blob,capture_output=True,timeout=10);assert r.returncode!=0 and not r.stdout
print(json.dumps(dict(exact_frames=count,exact_rgba_bytes=count*N,reverse_exact_frames=11,refusal_cases=4,elapsed_ms=times,frame_sequence_hashes=hashes,scope="actual native bounded premultiplied RGBA crossfade, no browser interpolation/device/live rendering")))
