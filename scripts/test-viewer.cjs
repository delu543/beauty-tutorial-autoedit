const {launch}=require('./browser.cjs');
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const {pathToFileURL}=require('node:url');
const [run,dur,num,count,target,w='1920',h='1080']=process.argv.slice(2);
const qc=target||path.join(run,'qc');
(async()=>{
 const browser=await launch();
 try{
  const page=await browser.newPage({viewport:{width:1366,height:1024},offline:true});
  const errors=[]; page.setDefaultTimeout(9000);
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',r=>{if(/^https?:/.test(r.url()))errors.push('external request')});
  await page.goto(pathToFileURL(path.resolve(run,'delivery/index.html')).href);
  await page.waitForFunction(()=>document.querySelector('video').readyState>=1);
  const meta=await page.evaluate(()=>[video.duration,video.videoWidth,video.videoHeight,clips.length,cards.length]);
  assert(Math.abs(meta[0]-Number(dur))<.045);
  assert.deepEqual(meta.slice(1),[Number(w),Number(h),Number(num),Number(count)]);
  const nav=page.locator('nav button');
  assert.equal(await nav.count(),Number(num));
  const shot=async name=>page.screenshot({path:path.join(qc,name+'.jpg'),type:'jpeg',quality:91,fullPage:true});
  await page.evaluate(()=>document.fonts.ready); await shot('desktop');
  const tested=[];
  for(let i=0;i<Number(num);i++){
   await nav.nth(i).click();
   await page.waitForFunction(i=>idx===i && video.readyState>1 && !video.seeking && !video.paused,i);
   await page.locator('aside img:visible').evaluate(el=>el.decode());
   const result=await page.evaluate(()=>[idx,clips[idx][0],video.currentTime,pic.getAttribute('src'),clips[idx][3]]);
   assert(Math.abs(result[2]-result[1])<.75);
   if(result[4])assert.equal(result[3],'mobile/'+String(result[4]).padStart(2,'0')+'.jpg');
   tested.push(result.slice(0,3));
  }
  const card=await page.evaluate(()=>clips.findIndex(c=>c[3]));
  const m=await page.evaluate(()=>clips.findIndex(c=>c[1]-c[0]>.6));
  assert(m>=0);await nav.nth(m).click();
  await page.locator('#slow').click();await page.locator('#loop').click();
  await page.waitForFunction(()=>video.playbackRate===.75&&!video.seeking&&looping);
  await page.evaluate(()=>{video.currentTime=clips[idx][1]-.16});
  await page.waitForFunction(()=>!video.paused&&!video.seeking&&video.currentTime>=clips[idx][0]-.03&&video.currentTime<clips[idx][0]+.35);
  await page.setViewportSize({width:390,height:844});
  await page.waitForFunction(()=>document.documentElement.scrollWidth<=390);
  await shot('phone');
  await page.locator('#all').click(); await page.locator('#slow').click();
  await page.waitForFunction(()=>video.playbackRate===1&&!looping);
  if(Number(num)>1){
    await page.evaluate(()=>{video.currentTime=clips[0][1]-.16});
    await page.waitForFunction(()=>idx===1&&!video.seeking);
  }
  if(card>=0){await nav.nth(card).click();
  const pp=page.waitForEvent('popup');await page.locator('#card').click();
  const pop=await pp;await pop.waitForLoadState('load');
  assert(await pop.evaluate(()=>document.images[0].naturalWidth===1800));
  assert(await page.evaluate(()=>video.paused));
  }
  assert.deepEqual(errors,[]);
  fs.writeFileSync(path.join(qc,'browser.json'),JSON.stringify({tested,meta,errors,offline:true}));
  console.log('PASS Playwright offline | '+num+' chapters, '+count+' cards, seek/loop/.75x/1x/continuous/390px'+(card>=0?'/zoom':''));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
