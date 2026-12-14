import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
const out=path.resolve('../docs/website-research/evidence/implementation');const root=path.resolve('dist');
async function walk(dir){const rows=[];for(const entry of await fs.readdir(dir,{withFileTypes:true})){const file=path.join(dir,entry.name);if(entry.isDirectory())rows.push(...await walk(file));else rows.push(file);}return rows;}
const files=await walk(root);const rows=[];const errors=[];
for(const file of files){const data=await fs.readFile(file);const name=path.relative(root,file).replaceAll('\\','/');const row={file:name,bytes:data.length,sha256:createHash('sha256').update(data).digest('hex')};
if(file.endsWith('.html')){const html=data.toString();Object.assign(row,{scripts:(html.match(/<script\b/gi)||[]).length,inlineHandlers:/\son\w+\s*=/i.test(html),apiCalls:/\b(fetch\(|XMLHttpRequest|\/api\/)/.test(html),noindex:html.includes('noindex, nofollow'),h1:(html.match(/<h1\b/g)||[]).length});if(row.scripts||row.inlineHandlers||row.apiCalls||!row.noindex||row.h1!==1)errors.push({file:name,...row});}
rows.push(row);}
const javascript=rows.filter(r=>/\.(m?js|cjs)$/.test(r.file));if(javascript.length)errors.push({javascript});
const publicSources=rows.filter(r=>/\.png$/.test(r.file));if(publicSources.length)errors.push({unoptimisedPng:publicSources});
const size=async name=>(await fs.stat(path.join(root,'images',name))).size;
const heroBudget={method:'Conservative whole-composition bound: largest 1200px main + largest 1200px conference + fixed guest capture; no below-fold assets; both AVIF and WebP fallbacks',avifBytes:await size('celebration-1200.avif')+await size('conference-1200.avif')+await size('portal-guest.webp'),webpBytes:await size('celebration-1200.webp')+await size('conference-1200.webp')+await size('portal-guest.webp'),mobileTargetBytes:300000,desktopTargetBytes:450000};
if(heroBudget.avifBytes>300000||heroBudget.webpBytes>300000)errors.push({heroBudget});
const report={date:new Date().toISOString(),htmlPages:rows.filter(r=>r.file.endsWith('.html')).length,javascriptFiles:javascript.length,rows,heroBudget,errors};await fs.writeFile(path.join(out,'static-output-qa.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({htmlPages:report.htmlPages,javascriptFiles:report.javascriptFiles,heroBudget,errors},null,2));if(errors.length)process.exitCode=1;
