from evaluate import *
for k,seq in manifest['sequences'].items():
    f=seq['frames'][14]
    base=next(x for x in manifest['captures'] if x['kind']=='base' and x['sample']==seq['sample'] and x['width']==seq['width'])
    _,p=build(base)
    im=bundle(f['tag'])
    c,mix,z=p.render(f['pose'],im)
    print(k,check(im,c,mix))
    Image.fromarray(c).save(ROOT/'figures'/(k[:4]+'_preview.png'))
