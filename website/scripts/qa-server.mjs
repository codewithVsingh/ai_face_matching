// Temporary loopback-only static server for production-equivalent QA. Not deployment infrastructure.
import http from 'node:http';
import fs from 'node:fs/promises';
import path from 'node:path';
const root=path.resolve(process.argv[2]);const port=Number(process.argv[3]||4323);
const mime={'.html':'text/html; charset=utf-8','.css':'text/css','.xml':'application/xml','.txt':'text/plain','.svg':'image/svg+xml','.jpg':'image/jpeg','.png':'image/png','.webp':'image/webp','.avif':'image/avif'};
http.createServer(async(req,res)=>{try{
 const pathname=decodeURIComponent(new URL(req.url,'http://localhost').pathname);
 let file=path.resolve(root,'.'+pathname+(pathname.endsWith('/')?'index.html':''));
 if(!file.startsWith(root+path.sep)){res.writeHead(403).end();return;}
 let status=200;try{if(!(await fs.stat(file)).isFile())throw new Error();}catch{file=path.join(root,'404.html');status=404;}
 const data=await fs.readFile(file);res.writeHead(status,{'content-type':mime[path.extname(file)]||'application/octet-stream','cache-control':'no-cache'});res.end(data);
 }catch{res.writeHead(500).end();}
}).listen(port,'127.0.0.1',()=>console.log(`QA only: http://127.0.0.1:${port}/ from ${root}`));
