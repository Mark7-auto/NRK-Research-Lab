from render import *
from score import metric
def run():
    table={}
    for mode in ['official','estimated']:
        scene=Scene(Cameras(mode))
        for i in scene.cam.hold:
            ids=json.loads(Path('official/neighbors.json').read_text())[str(i)]
            row=np.load(f'{mode}/view{i}.npz')
            near=row['z']
            votes=np.zeros_like(near,dtype=int)
            for j in ids:
                one=scene.draw([j],i)[1]
                valid=np.isfinite(one)&np.isfinite(near)
                votes[valid]+=one[valid]<near[valid]*1.022
            table[mode+str(i)]=votes
    info={}
    plan=json.loads(Path('split.json').read_text())
    for i in scene.cam.hold:
        truth=cv2.resize(cv2.imread(plan['files'][i],cv2.IMREAD_COLOR|cv2.IMREAD_IGNORE_ORIENTATION),(400,268),interpolation=cv2.INTER_AREA).astype(float)
        stats={}
        both=[]
        for mode in ('official','estimated'):
            votes=table[mode+str(i)]
            img=np.load(f'{mode}/view{i}.npz')['img'].astype(float)
            e=abs(truth-img).mean(2)
            shared=votes>=2
            both.append(shared&(e>35))
            m=votes>0
            # Diagnostic only: subtract local mean on identical support.
            def local(a):
                return cv2.boxFilter(a*m[...,None],-1,(11,11))/np.maximum(cv2.boxFilter(m.astype(float),-1,(11,11))[:,:,None],1e-5)
            residual=abs((truth-local(truth))-(img-local(img))).mean(2)
            stats[mode]=dict(one=metric(votes==1,e),multi=metric(shared,e),signed=float((img-truth)[m].mean()),local=metric(m,residual))
        stats['shared_bad']=int((both[0]&both[1]).sum())
        print(i,stats['official'],stats['shared_bad'])
        info[i]=stats
    np.savez('results/votes.npz',**table)
    Path('results/diagnosis.json').write_text(json.dumps(info,indent=2))
if __name__=='__main__':run()
