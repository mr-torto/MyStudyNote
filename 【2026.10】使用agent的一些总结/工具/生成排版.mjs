import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {marked} from '/Users/yiyanggui/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/marked/lib/marked.esm.js';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const source=await fs.readFile(path.join(root,'4月之后继续用Agent干活的一些总结.md'),'utf8');
const title=source.split('\n')[0].replace(/^# /,'');
let body=marked.parse(source);
const styles={
  h1:'font-size:25px;line-height:1.6;color:#173b36;font-weight:700;margin:8px 0 28px;',
  h2:'font-size:20px;line-height:1.65;color:#176b59;font-weight:700;margin:42px 0 22px;padding-bottom:10px;border-bottom:1px solid #d7e5df;',
  h3:'font-size:17px;line-height:1.8;color:#173b36;font-weight:700;margin:29px 0 17px;',
  p:'font-size:16px;line-height:1.95;color:#303934;margin:0 0 21px;letter-spacing:.2px;overflow-wrap:anywhere;',
  strong:'font-weight:700;color:#173b36;',
  a:'color:#176b59;text-decoration:underline;overflow-wrap:anywhere;',
  code:'font-family:Menlo,Consolas,monospace;font-size:14px;overflow-wrap:anywhere;',
  em:'font-size:13px;line-height:1.75;font-style:normal;color:#728078;',
  ul:'padding-left:22px;margin:0 0 24px;',
  li:'font-size:16px;line-height:1.95;color:#303934;margin-bottom:13px;overflow-wrap:anywhere;',
  img:'display:block;max-width:100%;width:100%;height:auto;margin:28px auto 12px;border-radius:8px;',
};
for(const [tag,style] of Object.entries(styles))body=body.replace(new RegExp('<'+tag+'(?=[ >])','g'),'<'+tag+' style="'+style+'"');
const matches=[...body.matchAll(/src="([^"]+)"/g)];
for(const m of matches){
 const data=await fs.readFile(path.join(root,decodeURIComponent(m[1])));
 body=body.replace(m[0],`src="data:image/png;base64,${data.toString('base64')}"`);
}
const html=`<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${title}</title>
<style>*{box-sizing:border-box}body{margin:0;background:#f1f5f1;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif}.tools{max-width:740px;margin:22px auto;padding:0 20px;color:#607267;font-size:13px;line-height:1.8}button{font:inherit;border:0;background:#176b59;color:#fff;border-radius:6px;padding:9px 15px;cursor:pointer;margin:0 6px 8px 0}.muted{background:#e0e8e0;color:#244b3c}article{max-width:390px;margin:0 auto 50px;padding:30px 22px 35px;background:#fff;box-shadow:0 7px 35px #244b3c0b}article.wide{max-width:700px;padding:42px}#status{display:block;min-height:24px;margin-top:6px}@media(max-width:440px){.tools{margin:16px auto}article{width:100%;box-shadow:none}}@media print{.tools{display:none}body{background:white}article{max-width:700px;box-shadow:none}}</style></head>
<body><div class="tools"><button id="copy">复制正文文字与排版</button><button id="width" class="muted">切换宽屏阅读</button><button id="title" class="muted">复制标题</button><span id="status" role="status">手机宽度预览。复制正文后，请在公众号后台按顺序上传配图文件夹中的 01—05 号 PNG，并替换插图位置。图片已内嵌，离线打开也可预览。</span></div>
<article id="article" style="font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;text-align:left;">${body}</article>
<script>
const article=document.getElementById('article'),status=document.getElementById('status');
document.getElementById('width').onclick=function(){article.classList.toggle('wide');this.textContent=article.classList.contains('wide')?'切换手机宽度':'切换宽屏阅读'};
async function copyRich(html,plain){try{await navigator.clipboard.write([new ClipboardItem({'text/html':new Blob([html],{type:'text/html'}),'text/plain':new Blob([plain],{type:'text/plain'})})]);return true}catch(e){const onCopy=event=>{event.preventDefault();event.clipboardData.setData('text/html',html);event.clipboardData.setData('text/plain',plain)};document.addEventListener('copy',onCopy);try{return document.execCommand('copy')}finally{document.removeEventListener('copy',onCopy)}}}
document.getElementById('copy').onclick=async()=>{const clone=article.cloneNode(true);clone.querySelector('h1').remove();clone.querySelectorAll('img').forEach((img,i)=>{const marker=document.createElement('span');marker.style.cssText='display:block;color:#728078;font-size:13px';marker.textContent='【此处上传第 '+String(i+1).padStart(2,'0')+' 张配图】';img.replaceWith(marker)});const ok=await copyRich('<section style="font-family:PingFang SC,Microsoft YaHei,sans-serif;text-align:left">'+clone.innerHTML+'</section>',clone.innerText||clone.textContent);status.textContent=ok?'文字与排版已复制。请按正文标记上传 5 张 PNG 图片，再检查后台手机预览。':'浏览器未允许复制，请手动选中正文复制。'};
document.getElementById('title').onclick=async()=>{const title=article.querySelector('h1').textContent;const ok=await copyRich(title,title);status.textContent=ok?'标题已复制。':'请手动复制标题。'};
</script></body></html>`;
await fs.writeFile(path.join(root,'公众号排版.html'),html);
console.log(JSON.stringify({title,illustrations:matches.length,htmlBytes:Buffer.byteLength(html)}));
