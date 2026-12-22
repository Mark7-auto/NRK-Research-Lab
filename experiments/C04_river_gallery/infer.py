from pathlib import Path
import json
import torch
from sharp.cli.predict import PredictorParams,create_predictor,io,predict_image,save_ply
from PIL import Image,ImageOps
base=Path('../../ML-SHARP')
ck=base/'workspace/.cache/torch/hub/checkpoints/sharp_2572gikvuh.pt'
model=create_predictor(PredictorParams())
model.load_state_dict(torch.load(ck,map_location='cpu',weights_only=True))
model.eval().to('cuda')
for k,path in json.loads(Path('sources.json').read_text()).items():
    p=Path(path)
    print(k,p,flush=True)
    img,_,f=io.load_rgb(p)
    img=img[:int(img.shape[0]*.88)].copy()
    h,w=img.shape[:2]
    print(w,h,f,flush=True)
    g=predict_image(model,img,f,torch.device('cuda'))
    save_ply(g,f,(h,w),Path('models')/(k+'.ply'))
    del g

