from pathlib import Path
import json
for path in sorted(Path('data').glob('seq?.json')):
    d=json.loads(path.read_text())
    rows=d['frames']
    moving=[r for r in rows[1:] if r.get('n',0)]
    n=sum(r['n'] for r in moving)
    print(path.stem,'init',round(d['init_ms'],2),'ms',round(sum(r['ms'] for r in rows)/len(rows),2),'mean active%',round(100*sum(r['active'] for r in rows)/sum(r['defect'] for r in rows),1),'hold',max(r['D'] for r in rows[1:] if r['hold']),'samples',n, 'residuals', [round(sum(r[k]*r['n'] for r in moving)/n,3) for k in ['P0','P3','D']])
