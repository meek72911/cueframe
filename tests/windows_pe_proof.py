#!/usr/bin/env python3
"""Check actual linked x64 PE binaries, not IR or GNU substitute."""
import hashlib,json,pathlib,struct,sys
names=['cueframe-core.exe','cueframe.exe'];out=pathlib.Path(sys.argv[1]);result=[]
for name in names:
    path=out/name;data=path.read_bytes();assert data[:2]==b'MZ' and len(data)>64
    offset=struct.unpack_from('<I',data,0x3c)[0];assert offset+26<len(data) and data[offset:offset+4]==b'PE\0\0';assert struct.unpack_from('<H',data,offset+4)[0]==0x8664;assert struct.unpack_from('<H',data,offset+24)[0]==0x20b
    result.append({'file':name,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data),'machine':'x86_64','format':'PE32+'})
(out/'pe-proof.json').write_text(json.dumps({'scope':'actual linked Windows x64 binary headers; hardware/media not inferred','files':result},indent=2),encoding='utf-8');print('PASS linked x64 PE headers')
