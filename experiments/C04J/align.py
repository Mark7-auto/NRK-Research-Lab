from depth import *
seq=np.load(src/'data/4.npy',mmap_mode='r')
ids=[77,82,86,89]
def align():
    obs=rgb(seq[ids])
    target=rgb(seq[45].copy())
    # Manual control points on door; fit only common upper trim and exposed panel.
    y,x=torch.meshgrid(torch.arange(768,device=target.device),torch.arange(576,device=target.device),indexing='ij')
    fit=(((x>422)&(x<478)&(y>81)&(y<155))|((x>402)&(x<457)&(y>146)&(y<177))|((x>444)&(x<455)&(y>186)&(y<276)))
    fit &= tensor(np.load('data/z.npy'))>4.5
    initial=tensor([[-27,-20],[-32,-22],[-36,-23],[-41,-24]])
    # x=436 -> 408,403,399,395
    param=torch.zeros((4,2,3),device=x.device,requires_grad=True)
    opt=torch.optim.Adam([param],lr=.12)
    def grid(x,y):
        mat=torch.stack([x*0+1,(x-430)/110,(y-180)/190],-1).float()
        delta=mat@((param if mat.dim()==2 else param[:,None]).transpose(-2,-1))
        return delta
    def coords(x,y):
        v=torch.stack([x,y],-1)+initial[:,None,:]+grid(x,y)
        return (v+.5)*tensor([2/576,2/768])-1
    def sample(x,y):
        return F.grid_sample(obs.permute(0,3,1,2),coords(x,y)[:,None],align_corners=False)[:,:,0].transpose(1,2)
    for i in range(100):
        loss=(sample(x[fit],y[fit])-target[fit]).abs().mean()+.0003*param.square().mean()
        opt.zero_grad();loss.backward();opt.step()
    print(param.detach(),loss.item())
    out=sample(x.flatten(),y.flatten()).detach().reshape(4,768,576,3)
    # Right-hand boundary of donor person, conservative manual landmarks.
    mask=[]
    for j in range(4):
        boundary=tensor(np.interp(np.arange(768),[0,55,120,165,190,235,290,360,430,768],
            np.array([400,400,381,385,405,413,420,427,430,430])-[0,4,7,9][j]))
        # boundary expressed in aligned coords; refine using visible donor jacket.
        dark=(out[j].amax(2)<.22)&(x>344)&(x<430)&(y>=190)&(y<385)
        end=(dark*x).amax(1)
        boundary=torch.maximum(boundary,end+3)
        mask.append(x>boundary[:,None])
    m=torch.stack(mask)
    # In upper wall area head actually ends near x=390 after alignment.
    color=out.median(0).values
    diff=(out-color).abs().amax(3)
    good=m&(diff<.061)
    n=good.sum(0)
    c=(out*good[...,None]).sum(0)/n[...,None].clamp_min(1)
    valid=(n>=3)&(y>66)&(y<374)&(x<460)
    c=torch.where(valid[...,None],c,target)
    np.savez('data/door.npz',rgb=c.cpu().numpy(),valid=valid.cpu().numpy(),params=param.detach().cpu().numpy(),initial=initial.cpu().numpy(),ids=ids,fit=fit.cpu().numpy())
    strip([byte(v)[55:390,320:490] for v in [target,*out,c]],['底图','77','82','86','89','一致区']).save('figures/align.png')
if __name__=='__main__':align()
