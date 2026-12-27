const {chromium}=require('playwright'),fs=require('fs'),{pathToFileURL}=require('url'),path=require('path');
(async()=>{
const dir=process.argv[2];process.chdir(path.resolve(dir,'media'));
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--allow-file-access-from-files']});
try{
const ctx=await browser.newContext({offline:true,viewport:{width:1280,height:720}});
await ctx.addInitScript(()=>{Object.defineProperty(navigator,'clipboard',{value:{writeText:async x=>{window.lastCopy=x}}})});
const page=await ctx.newPage();
await page.goto(pathToFileURL(path.resolve('../delivery/開始使用.html')).href);
await page.locator('#setup').click();
if(await page.evaluate(()=>window.lastCopy)!==fs.readFileSync('../delivery/安裝提示詞.txt','utf8'))throw Error('copy mismatch');
await page.locator('#use').click();
if(await page.evaluate(()=>window.lastCopy)!=='幫我翻譯')throw Error('voice action');
await page.pdf({path:'../delivery/快速上手.pdf',format:'A4',printBackground:true,preferCSSPageSize:true});
await page.setViewportSize({width:390,height:840});
if(await page.evaluate(()=>document.documentElement.scrollWidth>395))throw Error('mobile overflow');
await page.setViewportSize({width:1280,height:720});
if(process.argv.includes('--guide-only'))return;
fs.copyFileSync(path.join(__dirname,'player.html'),path.resolve('player.html'));
await page.goto(pathToFileURL(path.resolve('player.html')).href);
const clips=JSON.parse(fs.readFileSync('clips.json','utf8'));
for(const [j,part] of clips.entries()){
 let aud='',vid='',prev;
 for(const [i,c] of part.entries()){
   aud+="file '"+c.id+".wav'\n";
   for(let s=0;s<3;s++){
     await page.evaluate(async args=>await window.show(...args),[j+1,c,i,part.length,s]);
     if(await page.evaluate(()=>document.querySelector('footer').scrollHeight>135||document.querySelector('main').scrollWidth>1280)) throw Error('overflow '+c.id);
     prev=c.id+'-'+s+'.png';
     await page.screenshot({path:prev});
     vid+="file '"+prev+"'\nduration "+c.sec/3+"\n";
   }
 }
 fs.writeFileSync('video'+j+'.txt',vid+"file '"+prev+"'\n");
 fs.writeFileSync('audio'+j+'.txt',aud);
}
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
