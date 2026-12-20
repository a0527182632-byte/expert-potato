// Builds the learned tables at the end of site/depts.js from today's product names.
// usage: node tools/build_depts.js products.json   (a JSON list of [barcode, name, maker, size] rows; see design/catalog/README)
// For the products the rules sort, it counts which shelf every first word ("גבינת", "פילה") and first two words go to,
// and which department every maker's products go to. Only clear majorities are kept; they are used for names no rule knows.
const fs=require('fs'),path=require('path');
const file=path.join(__dirname,'..','site','depts.js');
let src=fs.readFileSync(file,'utf8');const S=require(file);S.learn=null;
const P=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const W1={},W2={},M={};
const add=(o,k,a)=>{if(!k)return;const x=o[k]||(o[k]={});x[a]=(x[a]||0)+1};
let sorted=0;
for(const r of P){const [d,i]=S.of(r[1],r[2]);if(d<0)continue;sorted++;const a=d+'.'+i;
  const w=S.norm(r[1]).split(' ').filter(Boolean);if(!w.length)continue;
  if(/^\d|^[a-z]{1,2}$/i.test(w[0])&&w.length>1)w.shift();      // "3 שקיות", "x ..."
  add(W1,w[0],a);if(w.length>1)add(W2,w[0]+' '+w[1],a);add(M,S.normMaker(r[2]),a)}
const pick=(o,min,pur,byDept)=>{const out={};for(const k in o){const x=o[k];let n=0,b=null;for(const a in x){n+=x[a];if(!b||x[a]>x[b])b=a}
  if(n<min)continue;let top=x[b];if(byDept){const d=b.split('.')[0];top=0;for(const a in x)if(a.split('.')[0]===d)top+=x[a]}
  if(top/n>=pur&&k.length>1)out[k]=b}return out};
const L={w:pick(W1,5,0.85),w2:pick(W2,4,0.9),m:pick(M,8,0.85,true)};
// company names seen on many products: used to find the company inside a name when the maker is unknown
const MC={};for(const r of P){const m=S.normMaker(r[2]);if(m&&m.split(' ').length<=2&&m.length>=3&&!/^[a-z0-9 ]+$/i.test(m)===false||m&&/[א-ת]/.test(m)&&m.split(' ').length<=2&&m.length>=3)MC[m]=(MC[m]||0)+1}
// and brand names written in the names themselves: "... - קייטי", "שופרסל ...", "... תנובה"
const SUF={},WD={};for(const r of P){const s=String(r[1]||'').replace(/\{[^}]*\}/g,' ');const p=s.split(/\s[-–]\s/);
  if(p.length>1){const b=S.normMaker(p[p.length-1].trim());if(b&&b.split(' ').length<=2&&!/\d/.test(b)&&!S.NOTB.test(b))SUF[b]=(SUF[b]||0)+1}}
for(const k in SUF)if(SUF[k]>=6&&S.of(k,'')[0]<0)MC[k]=Math.max(MC[k]||0,25);
L.b=Object.keys(MC).filter(k=>MC[k]>=25&&S.of(k,'')[0]<0&&k.length>=3).sort();
// a two-word entry is needed only where it says something the first word alone does not
for(const k in L.w2)if(L.w[k.split(' ')[0]]===L.w2[k])delete L.w2[k];
const line='/*LEARN*/;(function(L){(typeof window!=="undefined"?window.SCDEP:module.exports).learn=L})('+JSON.stringify(L)+');/*END*/';
src=src.includes('/*LEARN*/')?src.replace(/\/\*LEARN\*\/[\s\S]*\/\*END\*\//,line):src.trimEnd()+'\n'+line+'\n';
fs.writeFileSync(file,src);
console.log('products',P.length,'sorted by rules',sorted,'first words',Object.keys(L.w).length,'two words',Object.keys(L.w2).length,'makers',Object.keys(L.m).length,'bytes',line.length);
