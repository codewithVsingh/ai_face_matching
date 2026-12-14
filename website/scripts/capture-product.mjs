// Read-only captures of the unchanged portal. All API requests are intercepted in a fresh browser
// context; no account, event, grant, biometric record or database entry is created.
import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const sharp=require(require.resolve('sharp',{paths:[path.dirname(require.resolve('astro'))]}));
const {chromium}=await import(pathToFileURL(process.env.QA_PLAYWRIGHT_MODULE).href);
const out=path.resolve('public/images');
const source=path.resolve('assets/source');
const evidence=path.resolve('../docs/website-research/evidence/implementation');
await fs.mkdir(evidence,{recursive:true});
const now='2026-12-14T10:00:00Z';
const event={id:'sample-event',org_id:'sample-studio',name:'A celebration · sample event',event_date:'2026-12-14',state:'active',face_search_enabled:false,watermark_text:null,created_at:now,asset_count:3};
const album={id:'sample-album',event_id:event.id,title:'The gathering',position:0,asset_count:3};
const names=['celebration','conference','photographer'];
const assets=names.map((name,i)=>({id:'sample-photo-'+i,event_id:event.id,album_id:album.id,folder_id:null,original_filename:name+'.jpg',content_type:'image/jpeg',byte_size:100000,status:'ready',failure_reason:null,width:1200,height:name==='celebration'?1500:800,captured_at:null,faces_detected:null,faces_indexed:null,hidden:false,faces_excluded:true,created_at:now,thumb_url:'/sample-images/'+name,preview_url:'/sample-images/'+name,duplicate:false}));
const guestAssets=assets.map(a=>({id:a.id,album_id:a.album_id,width:a.width,height:a.height,captured_at:null,thumb_url:a.thumb_url,preview_url:a.preview_url,download_url:'/sample-download/'+a.id,favorite:false}));
const requests=[];
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
try{
 const context=await browser.newContext({viewport:{width:1100,height:800}});
 await context.route('**/api/**',async route=>{
  const req=route.request(),p=new URL(req.url()).pathname;
  if(!p.startsWith('/api/')) return route.continue();
  requests.push({method:req.method(),path:p});
  if(req.method()!=='GET')return route.abort();
  const data={
   '/api/auth/me':{id:'sample-photographer',email:'sample@example.invalid',display_name:'Sample photographer',memberships:[{org_id:'sample-studio',org_name:'Sample studio',role:'owner'}]},
   '/api/events':[event],['/api/events/'+event.id]:event,
   ['/api/events/'+event.id+'/albums']:[album],['/api/events/'+event.id+'/assets']:{total:3,items:assets},
   ['/api/events/'+event.id+'/processing']:{assets:{ready:3},jobs:{},faces_indexed:0,face_search_enabled:false},
   ['/api/events/'+event.id+'/grants']:[],['/api/events/'+event.id+'/guest-activity']:{guest_sessions:0,active_guest_sessions:0,searches:0,consents_active:0,consents_withdrawn:0},
   '/api/guest/session':{event:{id:event.id,name:'A celebration · sample event',event_date:'2026-12-14'},album_id:null,can_download:true,download_quality:'web',expires_at:'2030-01-01T00:00:00Z',face_search:{available:false,consent_given:false,searches_remaining:0,photos_pending:0}},
   '/api/guest/albums':[{id:album.id,title:album.title,photo_count:3}],'/api/guest/assets':{total:3,items:guestAssets},'/api/guest/favorites':{total:0,items:[]},'/api/guest/exports':[],
  }[p];
  if(data===undefined)return route.fulfill({status:404,contentType:'application/json',body:'{"detail":"Not included in read-only sample"}'});
  await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(data)});
 });
 await context.route('**/sample-images/*',async route=>{const name=new URL(route.request().url()).pathname.split('/').pop();await route.fulfill({contentType:'image/webp',body:await fs.readFile(path.join(out,name+'-480.webp'))});});
 await context.route('**/sample-download/**',route=>route.abort());
 const page=await context.newPage();
 page.on('pageerror',error=>console.log('PAGE ERROR: '+error.message));
 await page.goto('http://localhost:5173/app/events/sample-event',{waitUntil:'networkidle'});
 console.log(JSON.stringify({url:page.url(),title:await page.title(),text:(await page.locator('body').innerText()).slice(0,500),requests}));
 await page.getByRole('heading',{name:event.name,exact:true}).waitFor();
 await page.locator('main img').first().waitFor();
 await page.screenshot({path:path.join(evidence,'portal-gallery-sample.png'),fullPage:true});
 await page.locator('main').screenshot({path:path.join(source,'portal-gallery.png')});
 await page.goto('http://localhost:5173/app/events/sample-event/sharing',{waitUntil:'networkidle'});
 await page.getByRole('button',{name:'New link',exact:true}).click();
 const dialog=page.getByRole('dialog',{name:'Create a share link'});await dialog.waitFor();
 // Change local, unsaved controls only. Do not submit the form.
 await dialog.getByRole('radio',{name:/Link \+ password/}).check();
 await dialog.getByRole('checkbox').check();
 await dialog.screenshot({path:path.join(source,'portal-sharing.png')});
 await page.screenshot({path:path.join(evidence,'portal-sharing-sample.png'),fullPage:true});
 await page.setViewportSize({width:390,height:620});
 await page.goto('http://localhost:5173/guest/',{waitUntil:'networkidle'});
 await page.locator('main img').first().waitFor();
 await page.screenshot({path:path.join(source,'portal-guest.png')});
 await page.screenshot({path:path.join(evidence,'portal-guest-sample.png'),fullPage:true});
 for(const name of ['portal-gallery','portal-sharing','portal-guest']){
  const raw=path.join(source,name+'.png');const meta=await sharp(raw).metadata();
  await sharp(raw).resize({width:name==='portal-guest'?390:1000,withoutEnlargement:true}).webp({quality:84,effort:5}).toFile(path.join(out,name+'.webp'));
  console.log(JSON.stringify({name,width:meta.width,height:meta.height}));
 }
 await fs.writeFile(path.join(evidence,'portal-capture-requests.json'),JSON.stringify({date:new Date().toISOString(),requests,noMutations:requests.every(r=>r.method==='GET'),sampleOnly:true,matchingDisabled:true},null,2));
}finally{await browser.close();}
