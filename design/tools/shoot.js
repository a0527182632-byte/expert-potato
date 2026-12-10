// Screenshots of one SmartCart screen, same phone size (390x844 @2x) and same demo data every time.
// Usage: node design/tools/shoot.js <screen> <before|after> [base_url]
//   screens: design-system, price-comparison, shopping-list, product-catalog
// Writes design/screenshots/<screen>/<tag>.png (+ <tag>-<state>.png for extra states).
const {chromium}=require('playwright');const path=require('path');
const [screen,tag,base='http://localhost:8765']=process.argv.slice(2);
const out=path.join(__dirname,'..','screenshots',screen);
(async()=>{const b=await chromium.launch();
const ctx=await b.newContext({viewport:{width:390,height:844},deviceScaleFactor:2,serviceWorkers:'block',locale:'he-IL'});
await ctx.addInitScript(()=>{if(!localStorage.getItem('smartcart-real'))localStorage.setItem('smartcart-real',JSON.stringify({k:false,city:'ירושלים'}))});
const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));
const shot=async n=>{await p.waitForTimeout(400);await p.screenshot({path:path.join(out,n+'.png'),fullPage:screen==='design-system'})};
if(screen==='design-system'){
  await p.goto(base+'/design.html');await p.waitForSelector('body[data-ready]');await p.focus('#focusme');await shot(tag);
}else{
  await p.goto(base+'/index.html');await p.waitForTimeout(4500);
  if(screen==='shopping-list')await shot(tag);
  if(screen==='price-comparison'){await p.click('.tabs button:nth-child(2)');await shot(tag);}
  if(screen==='product-catalog'){await p.click('.catbtn');await shot(tag);}
}
console.log(screen,tag,errs.length?'PAGE ERRORS: '+errs.join(' | '):'no page errors');await b.close();if(errs.length)process.exit(1)})();
