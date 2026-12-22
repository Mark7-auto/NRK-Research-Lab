import {spawn} from 'node:child_process';
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {launchCdpChrome} from './c04c_cdp.mjs';
import {fileURLToPath} from 'node:url';
process.chdir(fileURLToPath(new URL('..',import.meta.url)));
const server=spawn(process.execPath,['scripts/c04c_server.mjs','0'],{stdio:['ignore','pipe','inherit']});
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const port=await new Promise(r=>server.stdout.once('data',s=>r(String(s).trim().split('=')[1])));
let c;
try{
 c=await launchCdpChrome(360,800);
 const ev=c.evaluate;
 const shot=async name=>fs.writeFileSync('figures/'+name+'.png',Buffer.from((await c.call('Page.captureScreenshot',{format:'png'})).data,'base64'));
 const click=async id=>ev("document.getElementById('nrk-"+id+"').click()");
 const results=[];
 for(const key of ['river','lamp','building','person']){
  await c.setViewport(360,800,true);
  await c.navigate('http://127.0.0.1:'+port+'/index.html?content=/scene.ply?sample='+key+'&settings=/settings.json?sample='+key+'&sample='+key+'&mode=prod&noanim');
  await wait(500);
  for(let i=0;i<140;i++){if(await ev('!!window.__nrkControls?.controller.nearDepth'))break;await wait(200)}
  const stat=await ev("window.__nrkControls?.sampleInfo()");console.log(key,stat);assert.equal(stat.status,'ready');
  await click('route');await wait(700);
  const state=()=>ev("(()=>{let c=window.__nrkControls.controller;return [c.route,c.progress,c.nearDepth,c.currentPose.position.z,c.autoEnabled]})()");
  let s=await state();console.log(s);assert.equal(s[0],'push');assert(s[2]>0);
  if(key==='river'){
   await shot('dock');
   await wait(2600);s=await state();console.log('auto',s);assert(s[1]>0);
   await click('auto-toggle');
   const touch=(type,y)=>c.call('Input.dispatchTouchEvent',{type,touchPoints:y?[{x:180,y}]:[]});
   await touch('touchStart',380);await touch('touchMove',160);await touch('touchEnd');await wait(300);
   const moved=await state();console.log('scrub',moved);assert(moved[1]>s[1]);await wait(350);assert.equal((await state())[1],moved[1]);
   for(const [w,h] of [[360,800],[412,915],[800,360]]){
    await c.setViewport(w,h,true);await wait(650);
    const ok=await ev("Array.from(document.querySelectorAll('#nrk-tools button,#nrk-joystick-base')).every(b=>{let r=b.getBoundingClientRect();return r.top>=0&&r.left>=0&&r.bottom<=innerHeight&&r.right<=innerWidth})");
    await shot('ui'+w);assert(ok);
   }
   await c.setViewport(360,800,true);await wait(500);
   for(const mode of ['low','rise']){await click('route');await wait(600);assert.equal((await state())[0],mode);await shot(mode)}
   await click('recenter');await wait(720);assert.equal((await state())[1],0);
   await click('route');await wait(600);assert.equal((await state())[0],'orbit');
  }
  results.push([key,...s]);
 }
 fs.writeFileSync('data/browser.json',JSON.stringify(results));console.log('PASS');
}finally{if(c)await c.close();server.kill()}

