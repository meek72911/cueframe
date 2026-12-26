#!/usr/bin/env python3
"""Verify exact frozen source manifest; no network, no unlisted file mutation."""
import hashlib,pathlib,re,sys,subprocess
root=pathlib.Path(__file__).resolve().parents[1];manifest=(root/'MANIFEST.sha256').read_text(encoding='utf-8');seen=set()
for line in manifest.splitlines():
    m=re.fullmatch(r'([a-f0-9]{64})  (.+)',line);assert m,'invalid manifest row'
    h,name=m.groups();rel=pathlib.PurePosixPath(name);assert not rel.is_absolute() and '..' not in rel.parts and '\\' not in name and name not in seen,'unsafe/duplicate manifest path';seen.add(name)
    f=root.joinpath(*rel.parts);assert f.is_file() and not f.is_symlink() and f.resolve().is_relative_to(root),'source path outside tree'
    assert hashlib.sha256(f.read_bytes()).hexdigest()==h, f'source digest differs: {name}'
assert 'blood-agent/cli.blood' in seen and 'src/main.rs' in seen and 'tests/windows_blood_recording.py' in seen
if sys.argv[1:]==['--archive-only']:
    print(f'PASS exact {len(seen)} archive source manifest files; tracked-tree verification not run')
elif not sys.argv[1:]:
    # The existing upstream Isocast gitlink must remain identical; no submodule
    # checkout, hidden new build files, removed files, or mutable dependencies.
    records=subprocess.check_output(['git','ls-files','--stage','-z'],cwd=root).split(b'\0')
    checked={}
    for row in records:
        if not row:continue
        meta,raw=row.split(b'\t',1);mode,sha,stage=meta.decode('ascii').split();name=raw.decode('utf-8')
        assert name not in checked and stage=='0','duplicate/unmerged tracked source'
        checked[name]=(mode,sha)
    assert set(checked)==seen|{'MANIFEST.sha256','upstream/isocast'},'tracked file set differs from approved source + pinned gitlink'
    assert checked['upstream/isocast']==('160000','e2b4f98f16521af163c8bbb1a74068e1f086d6f9'),'upstream gitlink differs'
    assert all(mode in ('100644','100755') for name,(mode,_) in checked.items() if name!='upstream/isocast'),'unexpected tracked file mode'
    print(f'PASS exact {len(seen)} source hashes and tracked tree with pinned upstream gitlink')
else:raise SystemExit('Use --archive-only only for private extracted archive review')
