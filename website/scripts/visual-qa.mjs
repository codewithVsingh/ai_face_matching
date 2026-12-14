import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.QA_PLAYWRIGHT_MODULE).href);
const mode=process.argv[2]||'initial';
const root=path.resolve('../docs/website-research/evidence/implementation');
const out=path.join(root,mode);
await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
const pages=['/','/how-it-works/','/features/','/for-photographers/','/for-event-organisers/','/privacy/','/faq/','/contact/','/404.html'];
const widths=mode==='final'?[320,360,390,430,768,1024,1280,1440,1920]:[390,768,1440];
const rows=[];const errors=[];const requests=new Set();
try{
 const context=await browser.newContext({javaScriptEnabled:false,deviceScaleFactor:1});
 const page=await context.newPage();
 page.setDefaultTimeout(15000);
 page.on('pageerror',e=>errors.push({type:'pageerror',message:e.message}));
 page.on('request',r=>requests.add(r.url()));
 page.on('response',r=>{if(r.status()>=400)errors.push({type:'http',url:r.url(),status:r.status()});});
 for(const route of pages){
  for(const width of widths){
   console.log(`${mode}: ${route} at ${width}px`);
   await page.setViewportSize({width,height:960});
   const response=await page.goto('http://127.0.0.1:4322'+route,{waitUntil:'networkidle'});
   await page.evaluate(()=>document.fonts.ready);
   // Scroll normally to load native lazy images, then return to the top for the capture.
   const pageHeight=await page.evaluate(()=>document.documentElement.scrollHeight);
   for(let y=0;y<Math.min(pageHeight,30000);y+=800){await page.evaluate(y=>scrollTo({top:y,behavior:'instant'}),y);await page.waitForTimeout(45);}
   await page.evaluate(()=>scrollTo({top:0,behavior:'instant'}));
   const result=await page.evaluate(()=>({title:document.title,h1:document.querySelectorAll('h1').length,overflow:document.documentElement.scrollWidth>innerWidth,overflowElements:[...document.querySelectorAll('main *,header *')].filter(el=>{const r=el.getBoundingClientRect();return r.width>0&&(r.right>innerWidth+1||r.left< -1)&&getComputedStyle(el).position!=='absolute'&&getComputedStyle(el).position!=='fixed'}).slice(0,8).map(el=>({tag:el.tagName,class:el.className})),scripts:document.scripts.length,images:[...document.images].map(i=>({src:i.currentSrc,loaded:i.complete&&i.naturalWidth>0,width:i.naturalWidth})),robots:document.querySelector('meta[name=robots]')?.content,canonical:document.querySelector('link[rel=canonical]')?.href}));
   rows.push({route,width,status:response.status(),...result});
   if(result.overflow||result.h1!==1||result.scripts!==0||result.images.some(i=>!i.loaded))errors.push({type:'page-check',route,width,...result});
   if([390,768,1440].includes(width)){
    const stem=route==='/'?'home':route.replaceAll('/','').replace('.html','');
    await page.screenshot({path:path.join(out,`${stem}-${width}.png`),fullPage:true});
    if(route==='/')await page.screenshot({path:path.join(out,`home-hero-${width}.png`)});
   }
  }
 }
 await page.setViewportSize({width:390,height:844});await page.goto('http://127.0.0.1:4322/',{waitUntil:'networkidle'});
 await page.locator('.mobile-nav>summary').click();
 const menuOpen=await page.locator('.mobile-nav').evaluate(el=>el.open);
 await page.screenshot({path:path.join(out,'mobile-menu-390.png')});
 await page.locator('.mobile-nav a[href="/features/"]').click();
 const mobileNavigation=page.url().endsWith('/features/');
 await page.goto('http://127.0.0.1:4322/faq/',{waitUntil:'networkidle'});
 const disclosure=page.locator('.faq-item').first();
 await disclosure.locator('summary').focus();await page.keyboard.press('Enter');
 const faqKeyboard=await disclosure.evaluate(el=>el.open);
 await page.keyboard.press('Space');const faqClosed=await disclosure.evaluate(el=>!el.open);
 await page.setViewportSize({width:1440,height:960});await page.goto('http://127.0.0.1:4322/',{waitUntil:'networkidle'});
 await page.locator('.nav-group>summary').first().focus();await page.keyboard.press('Enter');
 const desktopMenu=await page.locator('.nav-group').first().evaluate(el=>el.open);
 await page.locator('.nav-group>summary').nth(1).click();
 const exclusiveMenus=await page.locator('.nav-group[open]').count()===1;
 await page.locator('.nav-group[open] a').first().click();const desktopNavigation=page.url().endsWith('/for-photographers/');
 await page.goto('http://127.0.0.1:4322/',{waitUntil:'networkidle'});await page.keyboard.press('Tab');
 const skipFocused=await page.evaluate(()=>document.activeElement?.textContent==='Skip to content');
 await page.keyboard.press('Enter');const skipTarget=await page.evaluate(()=>document.activeElement?.id==='main');
 const cookies=await context.cookies();
 const functional={menuOpen,mobileNavigation,faqKeyboard,faqClosed,desktopMenu,exclusiveMenus,desktopNavigation,skipFocused,skipTarget,cookies};
 if(Object.entries(functional).some(([k,v])=>k!=='cookies'&&v!==true)||cookies.length)errors.push({type:'functional',...functional});
 const externalRequests=[...requests].filter(u=>!u.startsWith('http://127.0.0.1:4322/'));
 if(externalRequests.length)errors.push({type:'externalRequests',externalRequests});
 const result={date:new Date().toISOString(),browser:browser.version(),javaScriptEnabled:false,rows,functional,externalRequests,errors};
 await fs.writeFile(path.join(root,mode+'-visual-qa.json'),JSON.stringify(result,null,2));
 console.log(JSON.stringify({mode,pages:pages.length,widths,checks:rows.length,functional,errors},null,2));
 if(errors.length)process.exitCode=1;
}finally{await browser.close();}
