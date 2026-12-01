import {chromium} from '/Users/yiyanggui/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/index.mjs';
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const out=path.join(root,'排版核对');
await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
try{
 const page=await browser.newPage({viewport:{width:390,height:844},deviceScaleFactor:2});
 await page.goto(pathToFileURL(path.join(root,'公众号排版.html')).href);
 await page.locator('img').last().waitFor();
 await page.evaluate(()=>document.fonts.ready);
 const stats=await page.evaluate(()=>({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,sections:document.querySelectorAll('h2').length,headings:[...document.querySelectorAll('h2')].map(h=>h.textContent),images:[...document.images].map(i=>({alt:i.alt,complete:i.complete,width:i.naturalWidth,height:i.naturalHeight,displayWidth:i.getBoundingClientRect().width})),lastParagraph:document.querySelector('article').lastElementChild.textContent}));
 if(stats.scrollWidth>stats.width||stats.images.length!==5||stats.images.some(i=>!i.complete||!i.width))throw new Error('排版或图片检查未通过');
 await page.screenshot({path:path.join(out,'手机预览-开头.png')});
 for(let i=0;i<5;i++)await page.locator('article img').nth(i).screenshot({path:path.join(out,`手机配图-${i+1}.png`)});
 await page.locator('article').last().screenshot({path:path.join(out,'手机全文.png')});
 await page.getByRole('button',{name:'切换宽屏阅读'}).click();
 await page.setViewportSize({width:1000,height:900});
 await page.evaluate(()=>window.scrollTo(0,0));
 await page.screenshot({path:path.join(out,'宽屏预览-开头.png')});
 stats.wide=await page.evaluate(()=>({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,articleWidth:document.querySelector('article').getBoundingClientRect().width}));
 await fs.writeFile(path.join(out,'布局检查.json'),JSON.stringify(stats,null,2));
 console.log(JSON.stringify(stats));
}finally{await browser.close()}
