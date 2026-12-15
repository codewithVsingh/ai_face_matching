// Built portal browser QA with a closed, synthetic API fixture; no live API mutations.
import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.QA_PLAYWRIGHT_MODULE).href);
const out=path.resolve(process.env.QA_OUTPUT_DIR||'../docs/portal-ui-refresh/evidence');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
const event={id:'sample-event',org_id:'sample-studio',name:'A celebration · sample event',event_date:'2026-12-14',state:'active',face_search_enabled:false,watermark_text:null,created_at:'2026-12-14T00:00:00Z',asset_count:3};
const album={id:'sample-album',event_id:event.id,title:'Reception',position:0,asset_count:3};
let me={id:'sample-user',display_name:'Sample Photographer',email:'sample@example.invalid',memberships:[{org_id:event.org_id,org_name:'The Sample Studio',role:'owner'}]};
const workspace={...me.memberships[0],original_bytes:10000000,preview_bytes:2000000,thumbnail_bytes:300000,export_bytes:0,total_bytes:12300000,photo_count:3,event_count:1,pending_deletions:0};
const assets=[1,2,3].map((n)=>({id:'sample-photo-'+n,event_id:event.id,album_id:album.id,folder_id:null,original_filename:`sample-${n}.jpg`,content_type:'image/jpeg',byte_size:3333333,status:'ready',failure_reason:null,width:1122,height:1402,captured_at:null,faces_detected:null,faces_indexed:null,hidden:false,faces_excluded:false,created_at:'2026-12-14T00:00:00Z',thumb_url:'/qa/sample.webp',preview_url:'/qa/sample.webp',duplicate:false}));
let signedIn=true;const mutations=[],errors=[],rows=[];
const pages=['/login','/register','/app','/app/events/sample-event','/app/events/sample-event/albums','/app/events/sample-event/people','/app/events/sample-event/sharing','/app/events/sample-event/settings','/app/activity','/app/account','/app/account/security','/app/storage'];
const controlsOnly=process.argv.includes('--controls-only');const openStates=[];
const dropdownsOnly=process.argv.includes('--dropdowns-only');const dropdownChecks=[];
try{
 const context=await browser.newContext({acceptDownloads:true});const page=await context.newPage();page.setDefaultTimeout(15000);
 page.on('pageerror',e=>errors.push({type:'pageerror',message:e.message}));
 await context.route('**/qa/sample.webp',r=>fs.readFile('../website/public/media/celebration.webp').then(body=>r.fulfill({contentType:'image/webp',body})));
 await context.route('**/api/**',async r=>{
  const req=r.request(),p=new URL(req.url()).pathname;
  if(req.method()!=='GET'){
   const b=req.postDataJSON();mutations.push({method:req.method(),path:p});
   if(p==='/api/auth/me'){me={...me,display_name:b.display_name};return r.fulfill({json:me});}
   if(p==='/api/auth/password')return r.fulfill({status:204,body:''});
   if(p.endsWith('/grants'))return r.fulfill({status:201,json:{id:'synthetic-grant',event_id:event.id,label:'QA only',kind:b.kind,album_id:b.album_id,can_download:b.can_download,download_quality:'web',expires_at:null,revoked_at:null,active_sessions:0,created_at:'2026-12-14T00:00:00Z',token:'qa-only-nonfunctional-token',path:'/g/qa-only-nonfunctional-token',url:'http://127.0.0.1:5175/g/qa-only-nonfunctional-token'}});
   return r.fulfill({status:405,json:{detail:'No live mutation permitted in QA'}});
  }
  if(p==='/api/auth/me'&&!signedIn)return r.fulfill({status:401,json:{detail:'Not authenticated'}});
  const data={
   '/api/auth/me':me,'/api/account/usage':{total_bytes:workspace.total_bytes,organizations:[workspace]},'/api/events':[event],['/api/events/'+event.id]:event,
   ['/api/events/'+event.id+'/albums']:[album],['/api/albums/'+album.id+'/folders']:[],['/api/events/'+event.id+'/assets']:{total:3,items:assets},['/api/events/'+event.id+'/processing']:{assets:{ready:3},jobs:{},faces_indexed:0,face_search_enabled:event.face_search_enabled},['/api/events/'+event.id+'/grants']:[],['/api/events/'+event.id+'/guest-activity']:{guest_sessions:0,active_guest_sessions:0,searches:0,consents_active:0,consents_withdrawn:0},['/api/events/'+event.id+'/exports']:[],['/api/events/'+event.id+'/people']:{threshold:.45,faces:0,people:0,seen_once:0,offset:0,limit:24,items:[]},
   '/api/activity':{items:[{id:1,created_at:'2026-12-14T00:00:00Z',action:'event.create',actor:'Sample Photographer',event_id:event.id,event_name:event.name,object_type:'event',decision:'allow',details:{}}],next_before:null},'/api/deletions':[],
  }[p];
  return data===undefined?r.fulfill({status:404,json:{detail:'Not included in synthetic QA'}}):r.fulfill({json:data});
 });
 const auditOpen=async label=>{if(!process.env.QA_AXE_PATH)return;await page.addScriptTag({path:process.env.QA_AXE_PATH});const violations=await page.evaluate(async()=>{const r=await window.axe.run();return r.violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)}))});openStates.push({label,violations});};
 const inspectDropdown=async(label,stem)=>{const dialog=page.locator('dialog[open]').last();const scope=await dialog.count()?dialog:page;const combo=scope.getByRole('combobox',{name:label,exact:true});await combo.click();const list=page.getByRole('listbox',{name:label,exact:true});await list.waitFor({state:'visible'});const visible=await list.evaluate(el=>{const r=el.getBoundingClientRect();return{insideViewport:r.left>=0&&r.right<=innerWidth+1&&r.top>=0&&r.bottom<=innerHeight+1,topLayer:el.matches(':popover-open'),options:el.querySelectorAll('[role=option]').length}});dropdownChecks.push({label,width:page.viewportSize().width,...visible});if(!visible.insideViewport||!visible.topLayer)errors.push({dropdown:label,...visible});await auditOpen(label+' dropdown open');await page.screenshot({path:path.join(out,`dropdown-${stem}-${page.viewportSize().width}.png`),fullPage:true});await page.keyboard.press('Escape');};
 if(dropdownsOnly)for(const width of [320,390,768,1440]){
  signedIn=true;await page.setViewportSize({width,height:960});await page.goto('http://127.0.0.1:5175/app',{waitUntil:'networkidle'});await inspectDropdown('Event status','event-status');
  await page.goto('http://127.0.0.1:5175/app/events/sample-event',{waitUntil:'networkidle'});await inspectDropdown('Upload into','upload-album');await page.getByRole('combobox',{name:'Upload into',exact:true}).click();await page.getByRole('option',{name:'Reception',exact:true}).click();await inspectDropdown('Folder','upload-folder');await inspectDropdown('Show','photo-filter');
  await page.getByRole('button',{name:'Download…',exact:true}).click();await inspectDropdown('What to include','download-quality');await page.getByRole('button',{name:'Close',exact:true}).click();
  await page.getByRole('button',{name:'Select photo 1',exact:true}).click();await page.getByRole('button',{name:'Move…',exact:true}).first().click();await inspectDropdown('Album','move-album');await page.getByRole('combobox',{name:'Album',exact:true}).click();await page.getByRole('option',{name:'Reception',exact:true}).click();await inspectDropdown('Folder','move-folder');await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  event.face_search_enabled=true;await page.goto('http://127.0.0.1:5175/app/events/sample-event/people',{waitUntil:'networkidle'});await inspectDropdown('Show people in at least','people-filter');event.face_search_enabled=false;
  await page.goto('http://127.0.0.1:5175/app/activity',{waitUntil:'networkidle'});await inspectDropdown('Event','activity-filter');
  await page.goto('http://127.0.0.1:5175/app/events/sample-event/albums',{waitUntil:'networkidle'});await page.getByRole('button',{name:'Share & QR code',exact:true}).click();await inspectDropdown('What they can see','share-audience');await page.getByRole('checkbox',{name:/Allow downloads/}).check();await inspectDropdown('What a download contains','share-download-quality');await page.getByRole('button',{name:'Cancel',exact:true}).click();
 }
 for(const route of controlsOnly||dropdownsOnly?[]:pages){signedIn=!['/login','/register'].includes(route);for(const width of [320,390,768,1024,1440]){
  await page.setViewportSize({width,height:960});await page.goto('http://127.0.0.1:5175'+route,{waitUntil:'networkidle'});await page.locator('h1').waitFor();
  const row=await page.evaluate(()=>({h1:document.querySelectorAll('h1').length,overflow:document.documentElement.scrollWidth>innerWidth,images:[...document.images].filter(i=>!i.complete||!i.naturalWidth).map(i=>i.src)}));rows.push({route,width,...row});if(row.h1!==1||row.overflow||row.images.length)errors.push({route,width,...row});
  if([390,768,1440].includes(width))await page.screenshot({path:path.join(out,`${route.replaceAll('/','-').slice(1)}-${width}.png`),fullPage:true});
 }}
 signedIn=true;await page.setViewportSize({width:390,height:844});await page.goto('http://127.0.0.1:5175/app',{waitUntil:'networkidle'});
 await page.locator('.account-menu summary').click();const profileMenu=await page.getByRole('link',{name:'Profile & settings',exact:true}).isVisible();if(controlsOnly)await auditOpen('Account menu open');await page.keyboard.press('Escape');const escapeClosed=await page.locator('.account-menu').evaluate(el=>!el.open);
 await page.locator('.workspace-mobile-menu summary').click();await page.getByRole('navigation',{name:'Mobile dashboard'}).getByRole('link',{name:'Storage usage'}).click();const mobileNavigation=page.url().endsWith('/app/storage');
 await page.goto('http://127.0.0.1:5175/app/events/sample-event/albums',{waitUntil:'networkidle'});await page.getByRole('button',{name:'Share & QR code'}).click();
 const albumSelected=await page.getByLabel('What they can see').getAttribute('data-value')==='sample-album';await page.getByRole('radio',{name:/Link \+ password/}).check();await page.getByLabel('Password',{exact:true}).fill('qa-only-password');if(controlsOnly)await auditOpen('Password sharing dialog');await page.getByRole('button',{name:'Create link',exact:true}).click();await page.getByRole('button',{name:'Download QR code'}).waitFor();if(controlsOnly)await auditOpen('QR result dialog');
 const downloadPromise=page.waitForEvent('download');await page.getByRole('button',{name:'Download QR code'}).click();const download=await downloadPromise;const qrDownloaded=download.suggestedFilename()==='album-qr.png';await download.saveAs(path.join(out,'synthetic-album-qr.png'));
 await page.screenshot({path:path.join(out,'album-qr-ready-390.png'),fullPage:true});await page.getByRole('button',{name:'Done',exact:true}).click();
 const extra={};if(controlsOnly){await page.goto('http://127.0.0.1:5175/app/activity',{waitUntil:'networkidle'});const region=page.getByRole('region',{name:'Activity table',exact:true});await region.focus();await page.keyboard.press('ArrowRight');await page.waitForTimeout(100);extra.keyboardTableScroll=await region.evaluate(el=>el.scrollLeft>0);signedIn=false;await page.goto('http://127.0.0.1:5175/login',{waitUntil:'networkidle'});await page.getByRole('button',{name:'Show password',exact:true}).click();extra.passwordShown=await page.getByLabel('Password',{exact:true}).getAttribute('type')==='text';await page.getByRole('button',{name:'Hide password',exact:true}).click();extra.passwordHidden=await page.getByLabel('Password',{exact:true}).getAttribute('type')==='password';}
 const a11y=[];if(process.env.QA_AXE_PATH&&!controlsOnly&&!dropdownsOnly)for(const route of pages){signedIn=!['/login','/register'].includes(route);for(const width of [390,1440]){await page.setViewportSize({width,height:960});await page.goto('http://127.0.0.1:5175'+route,{waitUntil:'networkidle'});await page.addScriptTag({path:process.env.QA_AXE_PATH});const result=await page.evaluate(async()=>{const r=await window.axe.run();return{violations:r.violations.map(v=>({id:v.id,impact:v.impact,nodes:v.nodes.map(n=>({target:n.target,summary:n.failureSummary}))})),incomplete:r.incomplete.map(v=>({id:v.id,targets:v.nodes.map(n=>n.target)}))}});a11y.push({route,width,...result});}}
 const functional={profileMenu,escapeClosed,mobileNavigation,albumSelected,qrDownloaded,...extra};if(Object.values(functional).some(v=>!v))errors.push({functional});
 await fs.writeFile(path.join(out,dropdownsOnly?'dropdowns-qa.json':controlsOnly?'controls-qa.json':'browser-qa.json'),JSON.stringify({date:new Date().toISOString(),browser:browser.version(),syntheticApiOnly:true,liveMutations:0,rows,functional,mutations,a11y,openStates,dropdownChecks,errors},null,2));console.log(JSON.stringify({pages:controlsOnly||dropdownsOnly?0:pages.length,viewportChecks:rows.length,dropdownChecks:dropdownChecks.length,functional,axeViolations:a11y.reduce((n,r)=>n+r.violations.length,0),openStates,errors},null,2));
 if(errors.length||a11y.some(r=>r.violations.length)||openStates.some(r=>r.violations.length))process.exitCode=1;
}finally{await browser.close();}
