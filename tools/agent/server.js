// static server with gzip and a bandwidth/latency limit per response (BPS, LAT env)
const http=require('http'),fs=require('fs'),path=require('path'),zlib=require('zlib');
const root=process.argv[2],port=+process.argv[3],BPS=+process.env.BPS||0,LAT=+process.env.LAT||0;const gz={};
const types={'.html':'text/html; charset=utf-8','.json':'application/json','.js':'application/javascript','.svg':'image/svg+xml','.png':'image/png','.jpg':'image/jpeg','.webmanifest':'application/manifest+json'};
function send(r,buf){let i=0;const chunk=BPS?Math.max(1024,BPS/20):buf.length;const tick=()=>{if(i>=buf.length)return r.end();r.write(buf.subarray(i,i+chunk));i+=chunk;BPS?setTimeout(tick,50):tick()};tick()}
http.createServer((q,r)=>setTimeout(()=>{let p=decodeURIComponent(q.url.split('?')[0]).replace(/^\/expert-potato/,'');if(p.endsWith('/'))p+='index.html';const f=path.join(root,p);
 // only files inside the served folder (no ../ out of it)
 const rel=path.relative(path.resolve(root),path.resolve(f));if(rel.startsWith('..')||path.isAbsolute(rel)||!fs.existsSync(f)||!fs.statSync(f).isFile()){r.writeHead(404);return r.end()}
 const t=types[path.extname(f)]||'application/octet-stream';const h={'content-type':t,'cache-control':'max-age=600'};
 let buf=fs.readFileSync(f);
 if(/json|html|javascript|svg/.test(t)){buf=zlib.gzipSync(buf,{level:6});h['content-encoding']='gzip'}
 h['content-length']=buf.length;r.writeHead(200,h);send(r,buf)},LAT)).listen(port,'127.0.0.1'); // this computer only, not the whole network
