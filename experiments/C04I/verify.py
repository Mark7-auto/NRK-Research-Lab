from register import *
from extract import ff,sp
import hashlib
from PIL import ImageDraw,ImageFont
summary={}
for k,m in [(14,38),(4,45),(10,42),(17,37)]:
    seq=np.load(f'data/{k}.npy',mmap_mode='r')
    indices=np.load(f'data/{k}_bank.npz')['indices']
    imgs=t(seq[indices])/255
    imgs[0,:,:16]=1
    imgs[0,:,-16:]=1
    result=bank(imgs,16)[:,:,48:64].cpu().numpy()
    assert np.allclose(result,np.load(f'data/{k}_hold.npy'),atol=1e-5)
    summary[str(k)]={'source':json.loads(Path('data/names.json').read_text())[k],'sha256':hashlib.sha256(Path(f'data/{k}.jpg').read_bytes()).hexdigest(),'margin_perturbation':'pass','frames':indices.tolist()}
for f in Path('videos').glob('*.mp4'):
    b=sp.check_output([ff,'-v','error','-xerror','-i',str(f),'-vf','scale=144:192','-pix_fmt','rgb24','-f','rawvideo','-'])
    frames=np.frombuffer(b,dtype=np.uint8).reshape(-1,192,144,3)
    assert len(frames)==48
    summary[f.name]=len(frames)
assert len(summary)==8
Path('data/verified.json').write_text(json.dumps(summary,indent=2))
# Preserve original aspect ratio for visual inspection.
sheet=Image.new('RGB',(696,900),'#121820')
for j,(name,x,label) in enumerate([('17_failure',0,'原补偿'),('17_failure',116,'逐行深度'),('17_real',116,'固定深度补入实帧')]):
    im=Image.open('figures/'+name+'.png')
    sheet.paste(im.crop((x,216,x+112,637)).resize((224,842)),(232*j,44))
    ImageDraw.Draw(sheet).text((232*j+4,6),label,font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',20),fill='white')
sheet.save('figures/keyboard.png')
print(summary)
