const {launch}=require('../../scripts/browser.cjs');
const path=require('node:path'),assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const base=process.argv[2];
(async()=>{
 const browser=await launch();
 try {
  const page=await browser.newPage({offline:true,viewport:{width:540,height:950},deviceScaleFactor:2});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',req=>{if(/^https?:/.test(req.url()))errors.push('network')});
  page.setDefaultTimeout(6500);
  await page.goto(pathToFileURL(path.join(base,'brief.html')).href);
  await page.evaluate(async()=>{
    await document.fonts.ready;
    await Promise.all([...document.images].map(x=>x.decode()));
  });
  await page.locator('#key').fill('视觉检查');
  await page.locator('#next').click();
  await page.locator('.choice').first().click();
  await page.locator('#next').click();
  await page.locator('#next').click();
  const body=await page.locator('#result').inputValue();
  assert(body.includes('视觉检查')&&body.includes('A')&&!body.includes('剪辑提醒'));
  const download=page.waitForEvent('download');await page.locator('#save').click();
  const tmp=await download;
  assert(require('node:fs').readFileSync(await tmp.path(),'utf8').includes('视觉检查'));
  await page.reload();
  await page.addStyleTag({content:'[data-step]{display:block!important;margin-top:18px}nav,#controls,#privacy,#end,textarea,.field,.formrow,.clear,.note,.after{display:none!important}body{padding:8px}main{box-shadow:none}#backup{display:block!important}.question{padding:13px 0}'});
  await page.evaluate(()=>document.fonts.ready);
  assert.deepEqual(errors,[]);
  await page.screenshot({path:path.join(base,'brief.png'),fullPage:true});
  console.log('PASS brief | six topics, poster, offline reply, skip/download');
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
