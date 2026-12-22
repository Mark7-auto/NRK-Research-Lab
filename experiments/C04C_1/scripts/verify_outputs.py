import json,csv
from pathlib import Path
root=Path(__file__).resolve().parents[1]
data=root/'data'
seq=json.loads((data/'c04c_seq_and_perf.json').read_text())['sequences']
for k,s in seq.items():
    v=json.loads((data/(k+'_motion.json')).read_text())
    assert len(v)==47 and s['frames']==48
    moving=[r for r in v if not r['hold'] and r['n']]
    n=sum(r['n'] for r in moving)
    print(k, 'repair ms',s['repair_ms_mean'], 'hold max',max(r['p3'] for r in v if r['hold']), 'roundtrip',s['roundtrip_0deg_diff_p3'],'moving samples',n, 'weighted residual P0 P3',*[round(sum(r['n']*r[key] for r in moving)/n,3) for key in ('p0','p3')])
    assert s['roundtrip_0deg_diff_p3']<.01 and s['roundtrip_0deg_diff_p0']==0
    assert (root/'videos'/Path(s['mp4']).name).stat().st_size==s['bytes']
rows=list(csv.DictReader((data/'c04c_real_results.csv').open(encoding='utf-8-sig')))
assert len(rows)==156 and all(int(r['high_conf_mod_count'])==0 for r in rows)
print('static rows',len(rows))
for r in rows:
    if r['method']=='P3' and r['group'].startswith('repro'):
        print(r['tag'],r['src_estimated_pct'],r['src_unrepaired_pct'],r['seam_luma_jump_255'])

