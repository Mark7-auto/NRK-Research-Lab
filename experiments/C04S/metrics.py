from layers import *
def assess(k,i,tag):
 a,m=view(k,i)
 row=[]
 for s in ['', 'S',tag]:
  b,t=(a,m) if not s else view(k,i,s)
  err=abs(a.astype('f')-b).max(2)
  row.extend([int((t>.25).sum()),int(((m<.02)&(err>8)).sum()),int(((m<=.25)&(t>.25)).sum())])
 return row
if __name__=='__main__':
 tag=sys.argv[1]
 results={}
 for k in samples:
  rows=np.array([assess(k,i,tag) for i in range(44 if k=='river' else 30)])
  results[k]=rows.tolist()
  for lo,hi in [(1,30)]+([(30,44)] if k=='river' else []):
   print(k,lo,rows[[i for i in range(lo,hi) if i not in fit+farfit]].sum(0),flush=True)
  if k=='river':print(rows[30:],flush=True)
 Path('data/'+tag+'.json').write_text(json.dumps(results))
