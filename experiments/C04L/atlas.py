import cv2,numpy as np,sys,json
from pathlib import Path
from scipy import ndimage as ndi
L=Path(__file__).resolve().parent
J=L.parent/'C04J'
def make_atlas():
    data=np.load(J/'data/door.npz')
    img=np.load(J.parent/'C04I/data/4.npy',mmap_mode='r')[45].copy()
    z=np.load(J/'data/z.npy')
    y,x=np.indices(z.shape)
    # Scene-specific planes in the original calibrated view. No target frame colors.
    edge=np.rint(405.3+(y-92)*.014).astype(int)
    top=np.rint(93-(x-405)*.022)
    wall=(x>=320)&(x<467)&(y>=60)&(y<360)&((x<edge)|(y<top))
    trim=(x>=edge)&(x<467)&(y>=top)&(y<355)&((x<edge+11)|(y<141))
    wood=(x>=edge+11)&(x<467)&(y>=141)&(y<355)
    pane=wood&(x>=436)&(x<=460)&(y>=199)&(y<=278)
    metal=wood&(y>=302)&(y<=315)&(x>437)
    wood &= ~(pane|metal)
    labels=np.select([wall,trim,wood,pane,metal],[1,2,3,4,5],0).astype('uint8')
    # Reject unreliable donor silhouette with a guard around the dark jacket and white collar.
    live=data['rgb']*255
    good=data['valid']&(x>np.interp(y,[55,140,162,177,190,212,240,283,340],[400,379,384,399,414,425,427,435,440]))
    good&=(x<=456)&(live.max(2)>52)
    good&=~(wall&(live.min(2)<150))
    good&=~(wood&((live[:,:,2]>88)|(live[:,:,0]<live[:,:,1]+28)))
    good&=~(pane&((live.min(2)<130)|(live[:,:,0]-live[:,:,2]>74)))
    good&=labels>0
    # Shared visible areas supply robust exposure offsets by material.
    support=(z>4.45)&(z<7.8)
    known=ndi.minimum_filter(support,size=5)&(labels>0)
    known &= ~(wall&(img.min(2)<147))
    known &= ~(wood&((img[:,:,2]>88)|(img[:,:,0]<img[:,:,1].astype(float)+28)))
    known &= ~(pane&((img.min(2)<130)|(img[:,:,0].astype(float)-img[:,:,2]>74)))
    info={}
    for k in range(1,6):
        area=good&known&(labels==k)
        use=area&((x+2*y)%3!=0)
        check=area&~use
        bias=np.clip(np.median(img[use]-live[use],axis=0),-12,12) if use.sum()>24 else np.zeros(3)
        before=abs(img[check]-live[check]).mean() if check.any() else None
        live[labels==k]+=bias
        after=abs(img[check]-live[check]).mean() if check.any() else None
        info[k]=[int(check.sum()),bias.tolist(),None if before is None else float(before),None if after is None else float(after)]
    prov=np.select([known,good],[1,2],0).astype('uint8')
    a=np.where(known[...,None],img,live).clip(0,255).astype('uint8')
    a[prov==0]=0
    # Solve narrow enclosed gaps in each isolated material separately.
    for k in range(1,6):
        zone=labels==k
        valid=zone&(prov>0)
        if not valid.any():continue
        dist,idx=ndi.distance_transform_edt(~valid,return_indices=True)
        seeds=a[tuple(idx)]
        small=(dist<=2.1)&zone&~valid&ndi.binary_closing(valid,iterations=3)
        holes=zone&~valid
        fixed=cv2.inpaint(seeds,small.astype('uint8'),1.5,cv2.INPAINT_NS)
        a[small]=fixed[small];prov[small]=3
        # Outside measured support continue a low frequency wall or a strip of the door frame.
        if k==1:
            base=a[112:151,388:401]
            seeds[:]=np.median(base.reshape(-1,3),axis=0)
        if k==2:
            cols=np.clip(x-edge+406,406,416)
            seeds[y>=170]=np.median(a[146:166],axis=0)[cols[y>=170]]
        if k==4:seeds[:]=np.median(a[valid],axis=0)
        if k==3:
            # Sample only a verified rectangular donor inside the wooden panel.
            patch=a[147:180,421:452].copy()
            assert (labels[147:180,421:452]==3).all() and (prov[147:180,421:452]>0).all()
            tile=cv2.GaussianBlur(patch,(5,5),1.1)
            seeds=tile[y%len(tile),x%tile.shape[1]]
        missing=holes&~small
        mix=np.clip((dist-2)/6,0,1)[...,None]
        near=a[tuple(idx)]
        a[missing]=(near*(1-mix)+seeds*mix)[missing].astype('uint8')
        prov[missing]=4
    assert np.array_equal(img[known],a[known])
    # Replace only extrapolated frame below the last dependable vertical samples.
    # Subpixel continuation avoids one-pixel jumps every few dozen rows.
    profile=np.median(a[142:157,401:422],axis=0)
    for row in range(158,355):
        pos=np.arange(397,425)
        coord=pos-401-(row-149)*.014
        reconstructed=np.stack([np.interp(coord,np.arange(len(profile)),c) for c in profile.T],1)
        use=(prov[row,pos]==4)&(coord<17)
        a[row,pos[use]]=reconstructed[use]
    assert np.array_equal(img[known],a[known])
    np.savez(L/'data/atlas.npz',color=a,labels=labels,source=prov)
    print(info,np.bincount(prov.ravel()))
    (L/'data/color.json').write_text(json.dumps(info))
    key=np.array([[0,0,0],[125,150,185],[40,210,165],[255,240,55],[246,148,50]],np.uint8)
    pic=np.hstack([b[60:355,320:467] for b in (img,a,key[prov])])
    cv2.imwrite(str(L/'figures/static.png'),cv2.resize(pic[:,:,::-1],None,fx=2,fy=2,interpolation=cv2.INTER_NEAREST))
if __name__=='__main__':make_atlas()
