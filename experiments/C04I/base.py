from extract import *
import json
s={}
for k,m in [(14,38),(4,45),(10,42),(17,37)]:
    a=frames(k,576,768)
    np.save(f'data/{k}.npy',a)
    s['I'+str(k)]=f'data/base{k}.png'
    Image.fromarray(a[m]).save(s['I'+str(k)])
Path('sources.json').write_text(json.dumps(s))
