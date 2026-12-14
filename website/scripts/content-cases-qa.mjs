import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.QA_PLAYWRIGHT_MODULE).href);
const out=path.resolve('../docs/website-research/evidence/implementation');
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
const rows=[],errors=[];const widths=[320,360,390,430,768,1024,1280,1440,1920];
try{const context=await browser.newContext({javaScriptEnabled:false});const page=await context.newPage();
await page.goto('http://127.0.0.1:4322/faq/',{waitUntil:'networkidle'});await page.evaluate(()=>document.querySelectorAll('.faq-item').forEach(el=>el.open=true));
for(const width of widths){await page.setViewportSize({width,height:960});const row={scenario:'All FAQ answers expanded',width,overflow:await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)};rows.push(row);if(row.overflow)errors.push(row);if([390,1440].includes(width))await page.screenshot({path:path.join(out,`faq-all-open-${width}.png`),fullPage:true});}
const configured=await fs.readFile(path.join(out,'indexable-build/contact/index.html'),'utf8');
const longEmail='event-photography.enquiries.international@preview-team.example.invalid';
// Stress only the text value in genuine configured-build markup; no source/product mutation.
await page.route('http://127.0.0.1:4322/contact/',r=>r.fulfill({contentType:'text/html',body:configured.replaceAll('hello@example.invalid',longEmail)}));
await page.goto('http://127.0.0.1:4322/contact/',{waitUntil:'networkidle'});
for(const width of widths){await page.setViewportSize({width,height:960});const row={scenario:'Long contact label stress fixture',width,overflow:await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),mailto:await page.locator('.contact-primary a[href^="mailto:"]').getAttribute('href')};rows.push(row);if(row.overflow||row.mailto!=='mailto:'+longEmail)errors.push(row);if(width===320)await page.screenshot({path:path.join(out,'contact-long-label-320.png'),fullPage:true});}
await fs.writeFile(path.join(out,'content-cases-qa.json'),JSON.stringify({date:new Date().toISOString(),javaScriptEnabled:false,method:'Actual FAQ answers opened in browser; configured contact HTML value replaced only in read-only network fixture for long-label stress. Actual environment-switch builds are tested separately in config-qa.json.',rows,errors},null,2));console.log(JSON.stringify({cases:rows.length,errors},null,2));if(errors.length)process.exitCode=1;
}finally{await browser.close();}
