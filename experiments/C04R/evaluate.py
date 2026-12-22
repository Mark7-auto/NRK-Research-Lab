from scene import *
import csv
def run(k):
 rows=[]
 for i in range(32):
  (a,u),(b,v),(c,w)=[read(f'{k}{t}_{i}',Path('.')) for t in ['', 'B','R']]
  def count(m):return int((m>.25).sum())
  def changed(im):
   err=abs(im.astype('f')-a).max(2)
   return int(((u<.02)&(err>8)).sum())
  rows.append([k,i,count(u),count(v),count(w),changed(b),changed(c),int(((u>.25)&(w<=.25)).sum()),int(((u<=.25)&(w>.25)).sum())])
 for ids in [[0],[20],[29],[j for j in range(1,29) if j!=20],[30,31]]:
  print(k,ids[0],np.array([rows[j][2:] for j in ids]).sum(0))
 return rows
if __name__=='__main__':
 rows=[]
 for k in sys.argv[1:] or samples:rows.extend(run(k))
 if len(rows)==128:
  with open('data/metrics.csv','w',newline='') as f:
   writer=csv.writer(f);writer.writerow(['model','frame','raw','Q','R','changeQ','changeR','filledR','newHolesR']);writer.writerows(rows)
  poses=[[r['pose'] for r in json.loads(Path('data/poses_'+k+'.json').read_text())['captures']] for k in ('raw','B','R')]
  assert poses[0]==poses[1]==poses[2] and len(poses[0])==128
  print('128 matching poses')
