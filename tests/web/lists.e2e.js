// e2e: home screen with all lists, one-time + fixed lists, add-from-home asks which list. Needs design/tools/serve.sh running.
// Usage: node tests/web/lists.e2e.js [base_url] [width]
const {chromium}=require('playwright');const base=process.argv[2]||'http://localhost:8765';const W=+(process.argv[3]||390);
const SH=n=>'/tmp/t/'+(W>800?'d-':'')+n+'.png';
(async()=>{const b=await chromium.launch();let fail=0;const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)fail++};
 const ctx=await b.newContext({viewport:{width:W,height:W>800?860:844},deviceScaleFactor:2,serviceWorkers:'block'});
 await ctx.addInitScript(()=>{if(!localStorage.getItem('smartcart-real'))localStorage.setItem('smartcart-real',JSON.stringify({k:false,city:'ירושלים'}))});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));
 const pickFirst=async w=>{await p.fill('.add input',w);await p.waitForTimeout(800);await p.locator('.ac button').first().click();await p.waitForTimeout(500)};
 await p.goto(base+'/index.html');await p.waitForTimeout(4500);
 ok(await p.locator('#lshome .lscard[data-lsopen]').count()===1,'home shows 1 list card');
 ok(!(await p.locator('#items').isVisible()),'home hides items');
 await p.screenshot({path:SH('h1-home')});
 await p.click('[data-lsopen=main]');await p.waitForTimeout(400);
 const n0=await p.locator('#lst .it').count();ok(n0>0,'main list opens '+n0);ok(await p.locator('.lsback').isVisible(),'back button');
 await p.click('.lsback');await p.waitForTimeout(400);ok(await p.locator('#lshome .lscard').count()>=2,'back to home');
 // new one-time list from home
 await p.click('#lshome [data-lsnew]');await p.fill('#lst-t','קניות לשבת');await p.click('[data-fa=ok]');await p.waitForTimeout(400);
 ok(await p.locator('#lst .it').count()===0,'new list empty');ok((await p.textContent('#lst h2')).includes('קניות לשבת'),'title shown');
 await pickFirst('פסטה');ok(await p.locator('#lst .it').count()===1,'inside list: add goes straight in');
 // fixed list
 await p.click('.lsback');await p.waitForTimeout(300);
 await p.click('#lshome [data-lsnew]');await p.fill('#lst-t','חלב ולחם כל שבוע');await p.click('[data-f="1"]');await p.selectOption('#lst-p','14');await p.click('[data-fa=ok]');await p.waitForTimeout(400);
 for(const w of ['חלב','לחם'])await pickFirst(w);
 await p.click('[data-lsdo=lock]');await p.waitForTimeout(400);ok(await p.locator('#lst .it').count()===2,'fixed has 2');
 await pickFirst('במבה');ok(await p.locator('#lst .it').count()===2,'cannot add to fixed');
 await p.fill('.add input','');
 await p.locator('#lst .it .qty button[data-d="1"]').first().click();await p.waitForTimeout(300);
 ok((await p.locator('#lst .it .qty span').first().textContent()).trim().startsWith('1'),'qty + blocked');
 await p.locator('#lst .it .del').first().click();await p.waitForTimeout(300);ok(await p.locator('#lst .it').count()===1,'taken removed');
 ok(await p.locator('.lsgot [data-lsback]').count()===1,'taken shown');await p.screenshot({path:SH('7-taken')});
 // compare shows which list
 if(W<860){await p.click('#t-cmp');await p.waitForTimeout(500)}
 ok((await p.textContent('#lscmpn')).includes('חלב ולחם'),'compare names the list');
 if(W<860){await p.click('#t-list');await p.waitForTimeout(300)}
 // home: add from search asks which list
 await p.click('.lsback');await p.waitForTimeout(400);await p.screenshot({path:SH('h2-home3')});
 ok(await p.locator('#lshome .lscard[data-lsopen]').count()===3,'home shows 3 lists');
 await pickFirst('פסטה');ok(await p.locator('#lsdlg .lspick').isVisible(),'picker opens');
 ok(await p.locator('#lsdlg [data-pk]:disabled').count()===1,'fixed list disabled in picker');
 await p.screenshot({path:SH('h3-pick')});
 await p.click('#lsdlg [data-pk=main]');await p.waitForTimeout(400);
 ok(await p.locator('#lshome').isVisible(),'stays on home');
 await p.click('[data-lsopen=main]');await p.waitForTimeout(400);ok(await p.locator('#lst .it').count()===n0+1,'added to main');
 // compare straight from a card on the home screen
 await p.click('.lsback');await p.waitForTimeout(400);
 await p.click('#lshome .lscard.fx [data-lscmp]');await p.waitForTimeout(600);
 ok((await p.textContent('#lscmpn')).includes('חלב ולחם'),'card compare button opens that list comparison');
 if(W<860)ok(await p.locator('#cmp').isVisible(),'compare tab shown');
 await p.screenshot({path:SH('h4-cmp-from-card')});
 // time passes 15 days -> fixed list resets
 await p.evaluate(()=>{const s=JSON.parse(localStorage.getItem('smartcart-real'));const e=s.lists.find(x=>x.fix);e.start-=15*864e5;localStorage.setItem('smartcart-real',JSON.stringify(s))});
 await p.reload();await p.waitForTimeout(4500);
 ok(await p.locator('#lshome .lscard[data-lsopen]').count()===3,'lists persist, home after reload');
 const fx=p.locator('#lshome .lscard.fx');ok((await fx.locator('.ct b').textContent()).trim()==='2','fixed reset after period');
 ok(errs.length===0,'no errors '+errs.join('|'));
 await b.close();console.log(fail?fail+' FAILED':'ALL PASSED');process.exit(fail?1:0)})();
