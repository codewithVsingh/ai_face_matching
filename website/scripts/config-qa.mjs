import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.QA_PLAYWRIGHT_MODULE).href);
const root=path.resolve('../docs/website-research/evidence/implementation');
const routes=['/','/how-it-works/','/features/','/for-photographers/','/for-event-organisers/','/privacy/','/faq/','/contact/','/404.html'];
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
const errors=[],results=[];const check=(value,message)=>{if(!value)errors.push(message);};
try{
 for(const [name,port,indexing] of [['staging',4322,false],['indexable',4323,true]]){
  const origin=`http://127.0.0.1:${port}`;const requests=[];
  const context=await browser.newContext({javaScriptEnabled:false});
  // Outage simulation: all non-website origins are denied; do not stop user-owned services.
  await context.route('**/*',route=>route.request().url().startsWith(origin+'/')?route.continue():route.abort());
  const page=await context.newPage();page.on('request',r=>requests.push(r.url()));
  const rows=[];
  for(const route of routes){
   const response=await page.goto(origin+route,{waitUntil:'networkidle'});
   const row=await page.evaluate(()=>({title:document.title,description:document.querySelector('meta[name=description]')?.content,robots:document.querySelector('meta[name=robots]')?.content||null,canonical:document.querySelector('link[rel=canonical]')?.href||null,og:document.querySelector('meta[property="og:image"]')?.content,ogWidth:document.querySelector('meta[property="og:image:width"]')?.content,ogHeight:document.querySelector('meta[property="og:image:height"]')?.content,scripts:document.scripts.length,links:[...document.querySelectorAll('a[href]')].map(a=>({href:a.getAttribute('href'),text:a.textContent.trim()})),ids:[...document.querySelectorAll('[id]')].map(a=>a.id),images:[...document.images].map(i=>({src:i.getAttribute('src'),alt:i.getAttribute('alt'),width:i.getAttribute('width'),height:i.getAttribute('height')}))}));
   row.route=route;row.status=response.status();row.setCookie=response.headers()['set-cookie']||null;rows.push(row);
   check(row.scripts===0,`${name}${route}: executable script`);
   check(!row.setCookie,`${name}${route}: Set-Cookie`);
   check(row.title&&row.description,`${name}${route}: missing metadata`);
   check(row.ogWidth==='1200'&&row.ogHeight==='630',`${name}${route}: OG dimensions`);
   check(row.images.every(i=>i.alt!==null&&i.width&&i.height),`${name}${route}: image alternatives/dimensions`);
   check(route==='/404.html'?!row.canonical:row.canonical===(indexing?'https://eventlens.example':'http://localhost:4321')+route,`${name}${route}: canonical`);
   check((!indexing||route==='/404.html')?row.robots==='noindex, nofollow':!row.robots,`${name}${route}: indexing`);
   for(const l of row.links){
    if(l.href.startsWith('#'))check(row.ids.includes(l.href.slice(1)),`${name}${route}: missing anchor ${l.href}`);
    else if(/^https?:/.test(l.href))check(indexing?/^https:\/\/portal\.example\/product\/(login|register)$/.test(l.href):/^http:\/\/localhost:5173\/(login|register)$/.test(l.href),`${name}${route}: unexpected portal link ${l.href}`);
   }
  }
  check(new Set(rows.map(r=>r.title)).size===routes.length,`${name}: duplicate title`);
  check(new Set(rows.map(r=>r.description)).size===routes.length,`${name}: duplicate description`);
  for(const row of rows)for(const link of row.links.filter(l=>l.href.startsWith('/'))){const url=new URL(link.href,origin);const target=rows.find(r=>r.route===url.pathname);check(Boolean(target),`${name}${row.route}: broken route ${link.href}`);if(url.hash&&target)check(target.ids.includes(url.hash.slice(1)),`${name}${row.route}: missing destination anchor ${link.href}`);}
  const contact=rows.find(r=>r.route==='/contact/');check(indexing?contact.links.some(l=>l.href==='mailto:hello@example.invalid'):!contact.links.some(l=>l.href.startsWith('mailto:')),`${name}: email configuration`);
  const missing=await context.request.get(origin+'/missing-qa-route/');check(missing.status()===404,`${name}: HTTP 404`);
  const robots=await (await context.request.get(origin+'/robots.txt')).text();check(indexing?robots.includes('Sitemap: https://eventlens.example/sitemap-index.xml'):!robots.includes('Sitemap:'),`${name}: robots sitemap`);check(robots.includes('Allow: /'),`${name}: noindex must remain crawlable`);
  const sitemap=await context.request.get(origin+'/sitemap-0.xml');let sitemapText=await sitemap.text();check(indexing?sitemap.status()===200:sitemap.status()===404,`${name}: sitemap presence`);
  if(indexing){const urls=[...sitemapText.matchAll(/<loc>(.*?)<\/loc>/g)].map(m=>m[1]);check(urls.length===8&&!urls.some(u=>u.includes('404')),`${name}: sitemap routes`);for(const r of routes.filter(r=>r!=='/404.html'))check(urls.includes('https://eventlens.example'+r),`${name}: sitemap missing ${r}`);}
  check(requests.every(u=>u.startsWith(origin+'/')),`${name}: external dependency`);check((await context.cookies()).length===0,`${name}: cookies`);
  results.push({name,origin,indexing,rows,robots,missingStatus:missing.status(),sitemapStatus:sitemap.status(),requests,cookies:await context.cookies(),outageSimulation:'All non-site origins blocked; no product services stopped'});await context.close();
 }
 const report={date:new Date().toISOString(),browser:browser.version(),results,errors};await fs.writeFile(path.join(root,'config-qa.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({builds:results.length,pages:results.reduce((n,r)=>n+r.rows.length,0),errors},null,2));if(errors.length)process.exitCode=1;
}finally{await browser.close();}
