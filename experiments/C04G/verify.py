from combine import *
def verify():
    hashes=json.loads((ROOT/'data/changes.json').read_text())
    raw=json.loads((ROOT/'data/raw.json').read_text())['captures']
    assert len(raw)==175
    lookup={f['tag']:f for f in raw}
    records={}
    for group in ('safe','wide','auto'):
        for cap in json.loads((ROOT/'data'/(group+'.json')).read_text())['captures']:
            assert cap['pose']==lookup[cap['tag'].replace(group,'raw')]['pose']
    for k in samples:
        photo,path=files(k)
        assert hashes[k]['model']==sha(path) and hashes[k]['photo']==sha(photo)
        r=json.loads((ROOT/'data'/(k+'_results.json')).read_text())
        assert r['return_MAE']<.01
        if r['strict_points']:
            a,_=parse_ply_vertices_and_meta(path)
            for group in ('wide','safe'):
                b,_=parse_ply_vertices_and_meta(ROOT/'data'/(k+group+'.ply'))
                assert all(np.array_equal(a[field],b[field]) for field in a.dtype.names if field!='opacity')
                assert np.count_nonzero(a['opacity']!=b['opacity'])==r['strict_points' if group=='safe' else 'proposal_points']
        ref=np.asarray(Image.open(ROOT/'figures'/(k+'_ref.png'))).astype(float)
        old=frame(k+'raw_24')
        new=np.asarray(Image.open(ROOT/'figures'/(k+'_final.png')))
        valid=support_rect(k,lookup[k+'raw_24']['pose'])
        diff=abs(old.astype(float)-new).max(2)>5
        roi=np.zeros_like(valid)
        if k in ('10','15'):
            x,y={'10':(478,392),'15':(220,610)}[k]
            roi[y:y+380,x:x+268]=True
        def stat(m):
            return [int(m.sum()),*[round(float(abs(im-ref)[m].mean()),3) for im in (old,new)]] if m.any() else [0]
        record={'roi':stat(roi&valid),'affected':stat(diff&valid),'out_of_view':int((diff&~valid).sum()),'dark':r['combined']['dark'],'edge':r['combined']['edge'],'grad':r['combined']['gradient'],'bg':r['bg_changed_mean']}
        print(k,record)
        records[k]=record
    for p in (ROOT/'videos').glob('*.mp4'):
        a=subprocess.check_output([str(ROOT.parents[1]/'tools/ffmpeg-win-x86_64-v7.1.exe'),'-xerror','-v','error','-i',str(p),'-progress','pipe:1','-f','null','-']).decode()
        assert 'frame=24\n' in a.replace('\r',''),p
    assert len(list((ROOT/'videos').glob('*.mp4')))==9
    (ROOT/'data/verified.json').write_text(json.dumps(records,indent=2))
if __name__=='__main__':verify()
