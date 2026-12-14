import fs from 'node:fs/promises';
import path from 'node:path';
import {execFileSync} from 'node:child_process';
const repo=path.resolve('..');const out=path.join(repo,'docs/website-research/evidence/implementation');
const gitOptions={cwd:repo,encoding:'utf8',stdio:['ignore','pipe','pipe']};
const git=args=>execFileSync('git',['-c','core.quotepath=false',...args],gitOptions).trim();
// Do not trim leading status spaces: distinguish modifications from untracked files.
const raw=execFileSync('git',['-c','core.quotepath=false','status','--porcelain=v1','-uall'],gitOptions);
const rows=raw.split(/\r?\n/).filter(Boolean).map(line=>({status:line.slice(0,2),file:line.slice(3)}));
const outside=rows.filter(r=>!r.file.startsWith('website/')&&!r.file.startsWith('docs/website-research/'));
const protectedDiff=git(['diff','--name-only','HEAD','--','portal','backend','docs/OPEN_DECISIONS.md','docs/THIRD_PARTY_NOTICES.md','website/package.json','website/pnpm-lock.yaml','pnpm-lock.yaml']);
const diff=execFileSync('git',['diff','--','website'],gitOptions);await fs.writeFile(path.join(out,'tracked-website.diff'),diff);
const diffCheck=execFileSync('git',['diff','--check'],gitOptions);
const report={date:new Date().toISOString(),head:git(['rev-parse','HEAD']),initialTurnState:'Only docs/website-research/ untracked at implementation start; HEAD 844b913; discovery package preserved',rows,counts:{tracked:rows.filter(r=>r.status!=='??').length,untracked:rows.filter(r=>r.status==='??').length},outsideAllowedScope:outside,protectedDiff:protectedDiff||null,diffCheck:diffCheck||'passed',trackedDiffFile:'tracked-website.diff',trackedDiffNote:'git diff excludes untracked new source/assets/evidence; rows above include the complete untracked path inventory',packageAndLockfilesUnchanged:!protectedDiff,pushPerformed:false,deploymentPerformed:false,publicIndexingEnabled:false,ignoredQaScratch:'website/.qa-baseline/ retained after automatic review blocked cleanup; excluded by website/.gitignore; baseline server stopped'};
await fs.writeFile(path.join(out,'scope-verification.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({head:report.head,counts:report.counts,outsideAllowedScope:outside,protectedDiff:report.protectedDiff,diffCheck:report.diffCheck},null,2));if(outside.length||protectedDiff)process.exitCode=1;
