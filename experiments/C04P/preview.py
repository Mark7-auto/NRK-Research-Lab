from export import frames
import cv2,base64,json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
def encode(i):
 return [base64.b64encode(cv2.imencode('.webp',x,[cv2.IMWRITE_WEBP_QUALITY,88])[1]).decode() for x in frames('sprint',i)]
with ThreadPoolExecutor(5) as pool:items=list(pool.map(encode,range(120)))
html="""<!doctype html><html lang=zh-CN><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover"><title>NRK Spatial · 秋河</title>
<style>*{box-sizing:border-box}body{margin:0;background:#111614;color:#fff;font:15px system-ui;display:grid;place-items:center;min-height:100svh}main{width:min(100%,72vh,648px);padding:12px}header,footer{display:flex;justify-content:space-between;align-items:center;gap:10px}header{letter-spacing:2px;margin-bottom:12px}small{color:#c4cac3}img{display:block;width:100%;aspect-ratio:3/4;border-radius:14px;touch-action:none;user-select:none;-webkit-user-drag:none}input{width:100%;margin:15px 0;accent-color:#f5ae6f}button{border:0;background:#29332e;padding:12px 16px;color:white;border-radius:28px;font:inherit;cursor:pointer}#play{background:#ffbc81;color:#27241e;min-width:78px}#time{font-variant-numeric:tabular-nums}</style>
<main><header>秋河 <small>NRK SPATIAL</small><span id=mode>树冠补偿</span></header><img id=photo alt="划船 · 沿河推进" draggable=false><input id=bar aria-label="推进距离" type=range min=0 max=119 value=0><footer><button id=play>播放</button><small id=time></small><button id=swap>看原版</button></footer></main>
<script>const data=FRAMES,$=s=>document.getElementById(s),img=$('photo'),bar=$('bar');let side=1,i=0,playing=false,dir=1,then=0;
function show(n){i=Math.min(119,Math.max(0,Math.round(n)));img.src='data:image/webp;base64,'+data[i][side];bar.value=i;$('time').textContent=(i+1)+' / 120'}
function run(v){playing=v;$('play').textContent=v?'暂停':'播放';then=performance.now();if(v)requestAnimationFrame(step)}
function step(now){if(!playing)return;const t=Math.floor((now-then)*.024);if(t>0){show(i+t*dir);then+=t/.024;if(i===119||i===0)dir=-dir}requestAnimationFrame(step)}
$('play').onclick=()=>{if(i===119)dir=-1;if(i===0)dir=1;run(!playing)}
$('swap').onclick=()=>{side=1-side;$('mode').textContent=side?'树冠补偿':'原模型';$('swap').textContent=side?'看原版':'看新版';show(i)}
bar.oninput=()=>{run(false);show(+bar.value)}
let y=0,start=0;img.onpointerdown=e=>{img.setPointerCapture(e.pointerId);run(false);y=e.clientY;start=i};img.onpointermove=e=>{if(img.hasPointerCapture(e.pointerId))show(start+150*(y-e.clientY)/img.height)}
document.onvisibilitychange=()=>{if(document.hidden)run(false)};show(119)</script></html>"""
Path('river.html').write_text(html.replace('FRAMES',json.dumps(items)),encoding='utf8')
