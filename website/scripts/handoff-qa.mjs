import fs from 'node:fs/promises';
import path from 'node:path';
const root=path.resolve('../docs/website-research');const errors=[];let checked=0;
for(const file of ['README.md','WEBSITE_IMPLEMENTATION_REPORT.md','WEBSITE_PERFORMANCE_AND_QA_REPORT.md','WEBSITE_RELEASE_READINESS_REPORT.md','WEBSITE_ASSET_AND_LICENCE_REGISTER.md','WEBSITE_VISUAL_REVIEW.html']){
 const s=await fs.readFile(path.join(root,file),'utf8');
 const urls=file.endsWith('.html')?[...s.matchAll(/(?:href|src)="([^"]+)"/g)].map(m=>m[1]):[...s.matchAll(/\]\(([^)]+)\)/g)].map(m=>m[1]);
 for(const url of urls){if(/^(https?:|#|mailto:)/.test(url))continue;const target=path.resolve(root,url.split('#')[0]);try{await fs.access(target);checked++;}catch{errors.push({file,url});}}
}
const response=await fetch('http://127.0.0.1:4322/');const html=await response.text();
const result={date:new Date().toISOString(),checkedDocumentLinks:checked,errors,reviewPreview:{status:response.status,noindex:html.includes('noindex, nofollow'),newHeading:html.includes('Great moments.'),scripts:(html.match(/<script\b/gi)||[]).length}};
await fs.writeFile(path.join(root,'evidence/implementation/handoff-check.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result,null,2));if(errors.length||!result.reviewPreview.noindex||result.reviewPreview.status!==200)process.exitCode=1;
