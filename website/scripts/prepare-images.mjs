// Build-time asset preparation using Astro's already installed Sharp dependency.
// Does not call any API or add a dependency. Sharp strips source metadata by default.
import fs from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const sharp=require(require.resolve('sharp',{paths:[path.dirname(require.resolve('astro'))]}));
const root=path.resolve('.');
const report=[];
for(const name of ['celebration','conference','photographer']){
 const source=path.join(root,'assets/source',name+'.png');
 for(const width of [240,480,768,1200]){
  const height=Math.round(width*(name==='celebration'?1.25:2/3));
  for(const format of ['avif','webp']){
   const file=path.join(root,'public/images',`${name}-${width}.${format}`);
   const pipeline=sharp(source).resize(width,height,{fit:'cover',position:'centre'});
   if(format==='avif') await pipeline.avif({quality:48,effort:5}).toFile(file);
   else await pipeline.webp({quality:79,effort:5}).toFile(file);
   const stat=await fs.stat(file);report.push({file:path.relative(root,file).replaceAll('\\','/'),width,height,bytes:stat.size});
  }
 }
}
await sharp(path.join(root,'assets/source/celebration.png')).resize(1200,630,{fit:'cover',position:'centre'}).jpeg({quality:84,mozjpeg:true}).toFile(path.join(root,'public/images/social-share.jpg'));
await fs.writeFile(path.join(root,'assets/image-manifest.json'),JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify(report.filter(r=>r.file.includes('celebration')&&r.file.endsWith('avif')),null,2));
