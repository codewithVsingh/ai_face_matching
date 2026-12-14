import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.QA_PLAYWRIGHT_MODULE).href);
const out=path.resolve('../docs/website-research/evidence/implementation/before');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
try{const context=await browser.newContext({javaScriptEnabled:false});const page=await context.newPage();
for(const route of ['/','/how-it-works/','/privacy/','/faq/','/contact/','/404.html'])for(const width of [390,768,1440]){
 await page.setViewportSize({width,height:960});await page.goto('http://127.0.0.1:4324'+route,{waitUntil:'networkidle'});const stem=route==='/'?'home':route.replaceAll('/','').replace('.html','');await page.screenshot({path:path.join(out,`${stem}-${width}.png`),fullPage:true});console.log(`HEAD before ${stem} ${width}`);
}
await fs.writeFile(path.join(out,'README.md'),'# Before captures\n\nUnmodified website source at HEAD 844b913, rebuilt in an isolated ignored directory, served only on loopback port 4324. Chrome 158; JavaScript disabled; viewport heights 960. Historical copy is not approved current product wording. New Features and audience routes have no before-state.\n');
}finally{await browser.close();}
