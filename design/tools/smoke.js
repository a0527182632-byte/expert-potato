// Regression smoke test of the main flows on demo data (phone and desktop size).
// Usage: node design/tools/smoke.js [base_url]   exit code 1 on any failure.
const {chromium}=require('playwright');const base=process.argv[2]||'http://localhost:8765';
(async()=>{const b=await chromium.launch();let fail=0;const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)fail++};
for(const vp of [{width:390,height:844},{width:1280,height:860}]){
 const ctx=await b.newContext({viewport:vp,serviceWorkers:'block'});
 await ctx.addInitScript(()=>{if(!localStorage.getItem('smartcart-real'))localStorage.setItem('smartcart-real',JSON.stringify({k:false,city:'ירושלים'}))});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));const w=vp.width;
 await p.goto(base+'/index.html');await p.waitForTimeout(4500);
 // 20.12 the app opens on the home screen with all lists: open the first list
 if(await p.locator('#lshome .lscard[data-lsopen]').count()){await p.locator('#lshome .lscard[data-lsopen]').first().click();await p.waitForTimeout(500)}
 const n0=await p.locator('#lst .it').count();ok(n0>0,`${w}: default list has products (${n0})`);
 const q0=await p.locator('#lst .it .qty span').first().textContent();
 await p.locator('#lst .it .qty button[data-d="1"]').first().click();await p.waitForTimeout(300);
 const q1=await p.locator('#lst .it .qty span').first().textContent();ok(q0!==q1,`${w}: + changes quantity (${q0} -> ${q1})`);
 await p.locator('#lst .it .qty button[data-d="-1"]').first().click();await p.waitForTimeout(300);
 ok((await p.locator('#lst .it .qty span').first().textContent())===q0,`${w}: − restores quantity`);
 await p.locator('#lst .it .del').first().click();await p.waitForTimeout(300);
 ok(await p.locator('#lst .it').count()===n0-1,`${w}: remove item`);
 await p.fill('.add input','פסטה');await p.waitForTimeout(800);
 ok(await p.locator('.ac button').count()>0,`${w}: search shows suggestions`);
 await p.keyboard.press('Enter');await p.waitForTimeout(1000);
 for(let i=0;i<3&&await p.locator('#dlg').isVisible();i++){const x=p.locator('#dlg #dx, #dlg #cclose, #dlg .cathd button').first();if(await x.count())await x.click();else await p.keyboard.press('Escape');await p.waitForTimeout(400)}
 ok(!(await p.locator('#dlg').isVisible()),`${w}: search results window closes`);
 if(w<860){await p.click('.tabs button:nth-child(2)');await p.waitForTimeout(800)}
 const nch=await p.locator('#cmp .ch').count();ok(nch>=3,`${w}: comparison shows chains (${nch})`);
 ok(await p.locator('#cmp .hero').count()===1,`${w}: cheapest-basket card shown`);
 if(w<860){await p.click('.tabs button:nth-child(1)');await p.waitForTimeout(400)}
 await p.click('.catbtn');await p.waitForTimeout(800);ok(await p.locator('.catc').count()>0,`${w}: catalog opens`);
 ok(errs.length===0,`${w}: no page errors ${errs.join(' | ')}`);await ctx.close()}
await b.close();console.log(fail?`${fail} FAILED`:'ALL PASSED');process.exit(fail?1:0)})();
