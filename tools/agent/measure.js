// Measures the site like a mid-range phone sees it: CPU 4x slower, 3G and 4G, first and repeat visit,
// search speed (the search itself, without the 180ms typing pause), page errors. Usage: node measure.js <site dir> [city] > result.json
// Prints JSON: {city, list:n, '3G':{first,repeat}, '4G':{...}, searchMs:[..], errors:[..]}
const {chromium}=require('playwright');const {spawn}=require('child_process');const fs=require('fs');const path=require('path');
const dir=process.argv[2],city=process.argv[3]||'ירושלים';
const idx=JSON.parse(fs.readFileSync(path.join(dir,'data/index.json')));const ce=idx.cities.find(c=>c.city===city);
const full=JSON.parse(fs.readFileSync(path.join(dir,'data',ce.file)));
// a fixed basket of 15 products sold in at least 3 chains (same every day, so days compare)
const LIST=[];for(let i=0;i<full.products.length&&LIST.length<15;i+=Math.floor(full.products.length/40)){const r=full.products[i];if(full.prices[i].filter(Boolean).length>=3)LIST.push({bc:r[0],q:1,n:r[1],b:r[2],s:r[3],kg:!!r[4],k:r[5],sup:r[6]})}
const NETS={'3G':[200000,300],'4G':[1125000,150]};
(async()=>{const out={city,at:new Date().toISOString(),list:LIST.length,errors:[]};let port=8400;
 for(const [name,[bps,lat]] of Object.entries(NETS)){const srv=spawn('node',[path.join(__dirname,'server.js'),dir,String(++port)],{env:{...process.env,BPS:String(bps),LAT:String(lat)},stdio:'ignore'});
  await new Promise(r=>setTimeout(r,700));const b=await chromium.launch();
  const ctx=await b.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
  await ctx.addInitScript(([c,l])=>{if(!localStorage.getItem('smartcart-real'))localStorage.setItem('smartcart-real',JSON.stringify({city:c,mode:'store',k:false,unk2:1,list:l}))},[city,LIST]);
  await ctx.route(/^https?:\/\/(?!localhost)/,r=>r.abort());
  const p=await ctx.newPage();p.on('pageerror',e=>out.errors.push(name+': '+e.message));
  const cdp=await ctx.newCDPSession(p);await cdp.send('Emulation.setCPUThrottlingRate',{rate:4});
  const url=`http://localhost:${port}/expert-potato/`;out[name]={};
  for(const visit of ['first','repeat']){const t0=Date.now();await p.goto(url,{waitUntil:'commit'});
   try{await p.waitForFunction(()=>document.querySelectorAll('#chains article').length>0,null,{timeout:60000});out[name][visit]=+((Date.now()-t0)/1000).toFixed(1)}
   catch(e){out[name][visit]=null;out.errors.push(name+' '+visit+': prices did not show in 60s: '+(await p.evaluate(()=>document.getElementById('chains').innerText.slice(0,120)).catch(()=>'')))}
   await p.waitForTimeout(3000)}
  if(name==='4G'){out.searchMs=await p.evaluate(()=>{const q=document.getElementById('q');const ts=[];for(const v of ['חל','חלב','טונה','במבה','קפה']){const t=performance.now();q.value=v;if(typeof ac==='function')ac();else q.dispatchEvent(new Event('input'));ts.push(Math.round(performance.now()-t))}return ts});
   out.chains=await p.evaluate(()=>document.querySelectorAll('#chains article').length)}
  await b.close();srv.kill()}
 console.log(JSON.stringify(out))})().catch(e=>{console.log(JSON.stringify({error:String(e)}));process.exit(1)});
