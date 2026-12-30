const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');
function *exes(dir) {
  if (!fs.existsSync(dir)) return;
  for (const f of fs.readdirSync(dir,{withFileTypes:true})) {
    const name=path.join(dir,f.name);
    if (f.isDirectory()) yield* exes(name);
    else if (f.name==='chrome-headless-shell') yield {executablePath:name};
  }
}
async function launch(){
 const opts=process.env.BEAUTY_CHROME ? [{executablePath:process.env.BEAUTY_CHROME}] :
    [{channel:'chrome'}, ...exes(path.join(process.env.BEAUTY_HOME,'chrome')), {}];
 let reason='';
 for(const opt of opts){
  let browser;
  try {
   browser=await chromium.launch({...opt,headless:true,args:['--mute-audio','--disable-background-networking']});
   const page=await browser.newPage({offline:true});
   const support=await page.evaluate(()=>document.createElement('video').canPlayType('video/mp4; codecs="avc1.640028, mp4a.40.2"'));
   await page.close();
   if(support) return browser;
   reason='Missing H.264/AAC playback';
  }catch(e){reason=e.message.split('\n')[0]}
  if(browser) await browser.close();
 }
 throw new Error(reason+'. Install Chrome with dependencies or set BEAUTY_CHROME to a compatible browser.');
}
module.exports={launch};
if(require.main===module)launch().then(async browser=>{
 console.log('Chromium '+browser.version()+' H.264/AAC'); await browser.close();
}).catch(e=>{console.error(e.message);process.exitCode=1});
