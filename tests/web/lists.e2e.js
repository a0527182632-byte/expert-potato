const {chromium}=require('playwright');const base='http://localhost:8765';
(async()=>{const b=await chromium.launch();let fail=0;const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)fail++};
 const ctx=await b.newContext({viewport:{width:390,height:844},deviceScaleFactor:2,serviceWorkers:'block'});
 await ctx.addInitScript(()=>{if(!localStorage.getItem('smartcart-real'))localStorage.setItem('smartcart-real',JSON.stringify({k:false,city:'ירושלים'}))});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));
 await p.goto(base+'/index.html');await p.waitForTimeout(4500);
 const n0=await p.locator('#lst .it').count();ok(n0>0,'main list '+n0);
 ok(await p.locator('#lsbar button').count()===2,'bar: main + new');
 await p.screenshot({path:'/tmp/t/1-main.png'});
 // new one-time list
 await p.click('[data-lsnew]');await p.fill('#lst-t','קניות לשבת');await p.screenshot({path:'/tmp/t/2-new.png'});
 await p.click('[data-fa=ok]');await p.waitForTimeout(400);
 ok(await p.locator('#lst .it').count()===0,'new list empty');
 ok((await p.textContent('#lst h2')).includes('קניות לשבת'),'title shown');
 await p.fill('.add input','פסטה');await p.waitForTimeout(800);await p.locator('.ac button').first().click();await p.waitForTimeout(500);
 const sh=await p.locator('#lst .it').count();ok(sh>=1,'added to shabbat list '+sh);
 await p.locator('[data-ls=main]').click();await p.waitForTimeout(400);
 ok(await p.locator('#lst .it').count()===n0,'main list unchanged');
 // fixed list
 await p.click('[data-lsnew]');await p.fill('#lst-t','חלב ולחם כל שבוע');await p.click('[data-f="1"]');await p.selectOption('#lst-p','14');
 await p.screenshot({path:'/tmp/t/3-fixed-form.png'});await p.click('[data-fa=ok]');await p.waitForTimeout(400);
 for(const w of ['חלב','לחם']){await p.fill('.add input',w);await p.waitForTimeout(800);await p.locator('.ac button').first().click();await p.waitForTimeout(500)}
 await p.screenshot({path:'/tmp/t/4-building.png'});
 await p.click('[data-lsdo=lock]');await p.waitForTimeout(400);
 const nf=await p.locator('#lst .it').count();ok(nf===2,'fixed has 2: '+nf);
 await p.waitForTimeout(3600);await p.screenshot({path:'/tmp/t/5-locked.png'});
 await p.fill('.add input','במבה');await p.waitForTimeout(800);await p.locator('.ac button').first().click();await p.waitForTimeout(400);
 ok(await p.locator('#lst .it').count()===2,'cannot add to fixed');ok(await p.locator('.lsmsg').count()===1,'message shown');
 await p.screenshot({path:'/tmp/t/6-blocked.png'});await p.fill('.add input','');
 await p.locator('#lst .it .qty button[data-d="1"]').first().click();await p.waitForTimeout(300);
 ok((await p.locator('#lst .it .qty span').first().textContent()).trim().startsWith('1'),'qty + blocked');
 await p.locator('#lst .it .del').first().click();await p.waitForTimeout(300);ok(await p.locator('#lst .it').count()===1,'bought removed');ok(await p.locator('.lsgot [data-lsback]').count()===1,'taken shown');await p.screenshot({path:'/tmp/t/7-taken.png'});await p.click('.lsgot [data-lsback]');await p.waitForTimeout(300);ok(await p.locator('#lst .it').count()===2,'undo taken');await p.locator('#lst .it .del').first().click();await p.waitForTimeout(300);
 // simulate time passing 15 days
 await p.evaluate(()=>{const s=JSON.parse(localStorage.getItem('smartcart-real'));const e=s.lists.find(x=>x.fix);e.start-=15*864e5;localStorage.setItem('smartcart-real',JSON.stringify(s))});await p.reload();await p.waitForTimeout(4500);
 ok(await p.locator('#lst .it').count()===2,'reset after period');
 // reload persists
 await p.reload();await p.waitForTimeout(4500);
 ok(await p.locator('#lsbar button').count()===4,'3 lists persist');
 ok(errs.length===0,'no errors '+errs.join('|'));
 await b.close();process.exit(fail?1:0)})();
