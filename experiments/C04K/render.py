from stereo import *
def raster(points,colors,types,src,quality,K,R,C,h,w):
    # One fixed point cloud, no screen-space hole editing.
    local=(points-C)@R.T
    p=local@K.T
    depth=p[:,2]
    xy=p[:,:2]/depth.clamp_min(.01)[:,None]-.5
    take=(depth>.15)&(xy[:,0]>-1)&(xy[:,0]<w)&(xy[:,1]>-1)&(xy[:,1]<h)
    xy,depth,colors,types,src,quality=[v[take] for v in [xy,depth,colors,types,src,quality]]
    base=xy.floor()
    near=torch.full((h*w,),torch.inf,device=device)
    def fragments():
        for x,y in [(0,0),(1,0),(0,1),(1,1)]:
            u=base[:,0]+x;v=base[:,1]+y
            wt=(1-(u-xy[:,0]).abs())*(1-(v-xy[:,1]).abs())
            ok=(u>=0)&(u<w)&(v>=0)&(v<h)&(wt>.045)
            yield (v[ok]*w+u[ok]).long(),wt[ok],ok
    for idx,wt,ok in fragments():
        near.scatter_reduce_(0,idx,depth[ok],reduce='amin')
    buf=torch.zeros((h*w,5),device=device)
    for idx,wt,ok in fragments():
        weight=wt*quality[ok]*(depth[ok] <= near[idx]*1.022)
        result=torch.cat([colors[ok],types[ok,None],torch.ones_like(weight[:,None])],1)
        buf.index_add_(0,idx,result*weight[:,None])
    out=(buf[:,:4]/buf[:,4:].clamp_min(1e-7)).reshape(h,w,4)
    return out[:,:,:3].round().clamp(0,255).byte().cpu().numpy(),near.reshape(h,w).cpu().numpy(),out[:,:,3].cpu().numpy()
class Scene:
    def __init__(self,cam):
        self.cam=cam
        self.cloud={}
        for i in cam.ids:
            layer=np.load(f'{cam.mode}/{i}.npz')
            z=T(layer['z']).flatten()
            sel=z>0
            pos=cam.C[i]+z[sel,None]*cam.ray[i,sel]
            typ=T(layer['mask']).flatten()[sel]
            rgb=T(layer['color']).reshape(-1,3)[sel]
            self.cloud[i]=[pos,rgb,typ,torch.ones_like(typ)*i,T(cam.color[i]).reshape(-1,3)[sel]]
    def draw(self,ids,ref,C=None,R=None):
        c=self.cam
        P,V,kind,index,actual=[torch.cat(t) for t in zip(*(self.cloud[j] for j in ids))]
        quality=T([1/(1+.3*i) for i in range(len(ids))])
        q=torch.ones(26,device=device)
        q[ids]=quality
        K=c.K[ref];C=c.C[ref] if C is None else C;R=c.R[ref] if R is None else R
        def run(m,col=actual):
            return raster(P[m],col[m],kind[m],index[m],q[index[m].long()],K,R,C,c.h,c.w)
        rgb,z,_=run(kind==0)
        full,d,alpha=run(kind>=0)
        # Measured observations have unconditional priority over inferred samples.
        use=~np.isfinite(z)&np.isfinite(d)
        full[~use]=rgb[~use]
        assert np.array_equal(full[np.isfinite(z)],rgb[np.isfinite(z)])
        telea=full.copy()
        if use.any():
            candidate=run(kind>=0,V)[0]
            telea[use]=candidate[use]
        return full,z,use,telea
def render():
    for mode in ['official','estimated']:
        c=Cameras(mode)
        scene=Scene(c)
        for i in c.hold:
            ids=json.loads(Path('official/neighbors.json').read_text())[str(i)]
            out,z,m,telea=scene.draw(ids,i)
            first,za,_,_=scene.draw(ids[:1],i)
            np.savez(f'{mode}/view{i}.npz',img=out,z=z,patch=m,first=first,single=za,telea=telea)
            print(mode,i,float(np.isfinite(z).mean()),m.sum(),flush=True)
if __name__=='__main__':render()
