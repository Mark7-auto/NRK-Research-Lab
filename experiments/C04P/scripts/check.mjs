import {launchCdpChrome} from './c04c_cdp.mjs';
const c=await launchCdpChrome(412,915);
try{
 await c.setViewport(412,915,true);
 await c.navigate(new URL('../river.html',import.meta.url).href);
 const r=await c.evaluate(`(async()=>{const wait=ms=>new Promise(r=>setTimeout(r,ms));await wait(700);await img.decode(); const orig=img.src; $('swap').click();await img.decode();let s=img.src!==orig;bar.value=37;bar.oninput();await img.decode();let a=i;$('play').click();await wait(600);$('play').click();return [img.naturalWidth,document.body.scrollWidth,innerWidth,s,a,i,playing]})()`);
 console.log(r);if(!r||r[0]!==648||r[1]>r[2]||!r[3]||r[4]!==37||r[5]<=37||r[6])throw Error('failed')
}finally{await c.close()}
process.exit(0)
