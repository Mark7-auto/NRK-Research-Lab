from prepare import *
def extend(k,seq,d,center,b,good,filled,alpha,status):
    # Pick a coherent triplet segment for each large surface instead of mixing unrelated time spans.
    fits=next(q["fits"] for q in json.loads(Path(f"data/{k}.json").read_text()) if abs(q["depth"]-d)<1e-4)
    def warp(f):
        a=cv2.warpAffine(seq[f['frame']],np.array(f['matrix']),(576,768),flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP)
        return np.clip(a+f['bias'],0,255).astype('uint8')
    if len(fits)<3:return
    n,lab,stats,_=cv2.connectedComponentsWithStats(good.astype('uint8'))
    large=np.where(stats[:,4]>480)[0]
    if len(large)<2:return
    images=np.array([warp(f) for f in fits])
    dominant=None; bestscore=0
    for idx in large:
        if idx==0:continue
        seed=lab==idx
        agree=(abs(images[:,seed].astype('i2')-b[seed]).max(2)<17).mean(1)
        best=np.argsort(agree)[-3:]
        if agree[best].min()<.60:continue
        data=images[best].astype('f')
        col=np.median(data,axis=0)
        stable=(np.ptp(data,axis=0).max(2)<22)&(col.max(2)>50)
        anchor=seed&(abs(b-col).max(2)<18)&stable
        if anchor.sum()<400:continue
        score=(abs(b[good]-col[good]).max(1)<16).sum()
        if score>bestscore:bestscore=score;dominant=col,stable
        dist,ix=ndi.distance_transform_edt(~anchor,return_indices=True)
        same=(abs(col-col[tuple(ix)]).max(2)<20)
        # Reliable large flat areas may extend farther only along the same measured material.
        ok=(stable&same)&(dist<50)
        _,lab2=cv2.connectedComponents(ok.astype('uint8'))
        connected=np.bincount(lab2[anchor&ok],minlength=lab2.max()+1)
        ok &= connected[lab2]>30
        keep=ok&(center<.82*d)
        core=cv2.morphologyEx(keep.astype('uint8'),cv2.MORPH_CLOSE,np.ones((11,11),'uint8'))
        core=ndi.binary_fill_holes(core)
        if not keep.any():continue
        gap,near=ndi.distance_transform_edt(~keep,return_indices=True)
        valid=core|(gap<13)
        reliable=stable&(dist<28)&(col.max(2)>70)
        value=col[tuple(near)]
        value[reliable]=col[reliable]
        confidence=np.clip(1-gap/14,0,1)
        confidence[core]=1
        confidence=cv2.GaussianBlur(confidence.astype('f'),(7,7),1)
        use=valid&(confidence>alpha)&(center<.91*d)
        filled[use]=value[use];alpha[use]=confidence[use]
        status[use]=2;status[use&(reliable|keep)]=1
        print('triplet',idx,[fits[n]['frame'] for n in best],int(use.sum()))
    return dominant
def build(k):
    raw=np.load(f'data/{k}.npz')
    center=np.load(f'data/z{k}.npy')
    seq=np.load(I/f'data/{k}.npy',mmap_mode='r')
    a=seq[index[k]['frames'][0]]
    colors=[];weights=[];types=[]
    for d,b,w in zip(raw['depth'],raw['color'],raw['wt']):
        # Flat-material nuclei: remove speckle or moving texture not connected to a reliable surface.
        filled=b.copy()
        den=cv2.GaussianBlur((w>.35).astype('f'),(9,9),2)
        mu=cv2.GaussianBlur(b.astype('f')*(w>.35)[:,:,None],(9,9),2)/np.maximum(den[:,:,None],.001)
        deviation=abs(b-mu).max(2)
        clean=(w>.4)&(deviation<15)&(den>.58)
        clean=cv2.morphologyEx(clean.astype('uint8'),cv2.MORPH_OPEN,np.ones((5,5),'uint8'))
        n,cc,s,_=cv2.connectedComponentsWithStats(clean)
        keep=(clean>0)&(s[cc,4]>=70)
        # Suppress highly variegated regions, prefer a consistent surface for extension.
        smooth=cv2.GaussianBlur((keep&(deviation<6)).astype('f'),(11,11),2)
        good=keep&(smooth>.55)
        _,cc,s,_=cv2.connectedComponentsWithStats(good.astype('uint8'))
        good &= s[cc,4]>75
        alpha=np.zeros_like(w)
        status=np.zeros_like(w,dtype='uint8')
        if good.any():
            dist,ix=ndi.distance_transform_edt(~good,return_indices=True)
            size=s[cc[tuple(ix)],4]
            cap=np.clip(np.sqrt(size)*.57,4,33)
            gap=np.clip(1-dist/cap,0,1)
            # Extrapolate only when a measured foreground is behind the projected hole.
            strength=gap*gap*(3-2*gap)
            alpha=(strength*(center<d*.81)).astype('f')
            alpha=cv2.GaussianBlur(alpha,(7,7),1.3)
            filled=mu[tuple(ix)].clip(0,255).astype('uint8')
            # Keep measured texture at reliable nuclei. Never use reconstructed pixels as donors.
            filled[good]=b[good]
            status[alpha>0]=2;status[good]=1
        dominant=extend(k,seq,d,center,b,good,filled,alpha,status)
        # Continue only a dominant locally uniform surface across short unsupported strips.
        solid=(alpha>.75)&(filled.max(2)>55)
        n,bl,sz,_=cv2.connectedComponentsWithStats(solid.astype('uint8'))
        solid &= sz[bl,4]>900
        if solid.any():
            dist,nearest=ndi.distance_transform_edt(~solid,return_indices=True)
            conf=np.clip(1-(dist-13)/30,0,1).astype('f')
            conf*=cv2.GaussianBlur((center<d*.85).astype('f'),(21,21),4)
            replace=(conf>alpha)&(dist<43)
            filled[replace]=filled[tuple(nearest)][replace]
            alpha[replace]=conf[replace]
            status[replace]=2
        if dominant is not None:
            col,stable=dominant
            # Preserve details from the same coherent triplet across tiny edge registration gaps.
            distance,nearest=ndi.distance_transform_edt(~good,return_indices=True)
            uniform=cv2.blur(stable.astype('f'),(7,7))>.77
            same=abs(col-filled).max(2)<25
            trusted=(stable&uniform)&(distance<29)&(col.max(2)>62)&(alpha>.15)
            lock=trusted&same
            filled[lock]=col[lock]
            status[lock]=1
            alpha[lock]=np.maximum(alpha[lock],.94)
            # Broadly supported rectangular surfaces: retain measured vertical lines in donors.
            mono=cv2.cvtColor(col.astype('uint8'),cv2.COLOR_RGB2GRAY)
            lines=cv2.createLineSegmentDetector().detect(mono)[0]
            if lines is not None:
                Y,X=np.indices(alpha.shape)
                for x1,y1,x2,y2 in lines[:,0]:
                    length=abs(y2-y1)
                    if length<54 or abs(x1-x2)>.09*length:continue
                    delta=X-(x1+(Y-y1)*(x2-x1)/(y2-y1))
                    band=(abs(delta)<14)&(Y>=min(y1,y2)-3)&(Y<=max(y1,y2)+4)
                    if (band&good).sum()<130 or np.mean(stable[band])<.76:continue
                    use=band&(alpha>.14)&stable&(col.max(2)>55)&same
                    filled[use]=col[use];status[use]=1
        # Smooth isolated inconsistent specks within a patch without smoothing real long edges.
        med=cv2.medianBlur(filled,9)
        reject=(abs(filled.astype('i2')-med).max(2)>27)&(alpha>.5)
        filled[reject]=med[reject];status[reject]=2
        weights.append(alpha);colors.append(filled);types.append(status)
        print(k,round(d,2),int(good.sum()),int((alpha>.25).sum()))
    np.savez_compressed(f'data/{k}_safe.npz',depth=raw['depth'],color=colors,wt=weights,types=types)
if __name__=='__main__':
    for k in ids:build(k)
