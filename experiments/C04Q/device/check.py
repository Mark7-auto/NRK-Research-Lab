import hashlib,sys,tarfile,pathlib
d=pathlib.Path(sys.argv[1])
for k in ('private','external'):
 with tarfile.open(d/(k+'.tar')) as f:
  m={i.name:hashlib.file_digest(f.extractfile(i),'sha256').hexdigest() for i in f if i.isfile()}
 a={p:h for h,p in (l.split('  ',1) for l in (d/(k+'.sha256')).read_text().splitlines())}
 print(k,len(m),len(a),set(m)^set(a),[p for p in a if a[p]!=m.get(p)])
 assert m==a and len(a)>0
