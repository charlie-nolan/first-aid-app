const {chromium}=require('playwright');
(async()=>{const b=await chromium.launch();const p=await b.newPage({deviceScaleFactor:1});
for(const f of process.argv.slice(2)){const fs=require('fs');const s=fs.readFileSync(f,'utf8');
const m=s.match(/width="(\d+)" height="(\d+)"/);await p.setViewportSize({width:+m[1],height:+m[2]});
await p.setContent(`<html><body style="margin:0">${s}</body></html>`);await p.screenshot({path:f.replace('.svg','.png')});}
await b.close();})();
