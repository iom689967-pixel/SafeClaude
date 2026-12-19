// Offline unit tests. Run from the repository root with Node.js.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const html = fs.readFileSync('tools/checklist.html','utf8');
assert.match(html,/connect-src 'none'/);
assert.doesNotMatch(html,/\b(?:fetch|WebSocket|sendBeacon|localStorage|sessionStorage|XMLHttpRequest)\b|\s(?:src|href)\s*=\s*["']https?:/);
const script=html.split('<script>')[1].split('</script>')[0];
let saved,downloaded;const elements={};
class El{
 constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.att={};this.value=''}
 setAttribute(key,val){this.att[key]=val}
 append(...args){this.children.push(...args)}
 replaceChildren(...args){this.children=[...args]}
 add(el){this.append(el)}
 click(){if(this.disabled)return;if(this.tag==='a'){downloaded=this.download;return}this.onclick?.()}
 showModal(){this.open=true}
 close(){this.open=false}
 remove(){}
}
for(const x of html.matchAll(/<(\w+)[^>]*\sid="([a-z]+)"/gi)){assert.ok(!elements[x[2]]);elements[x[2]]=new El(x[1])}
const env={document:{body:new El('body'),createElement:t=>new El(t),getElementById:id=>elements[id]},
 Option:class Option{constructor(label,value){this.label=label;this.value=value}},Blob,URL:{createObjectURL:obj=>{saved=obj;return 'blob:test'},revokeObjectURL:()=>{}},setTimeout:()=>{}};
vm.createContext(env);vm.runInContext(script,env);
const tabs=elements.tabs.children,items=()=>elements.items.children,
 sel=i=>items()[i].children[2],change=(i,v)=>{let e=sel(i); assert.ok(!e.disabled);e.value=v;e.onchange()},
 note=(i,t)=>{let e=items()[i].children[1].children[2].children[1];e.value=t;e.oninput()},
 line=(id,txt)=>assert.equal(elements[id].textContent,txt);
async function download(name){
 elements.export.click();assert.equal(downloaded,'clauderoute-report-'+name+'.md');assert.match(saved.type,/^text\/markdown/);
 elements.preview.click();assert(elements.report.open);const data=await saved.text();assert.equal(data,elements.output.textContent);elements.close.click();assert(!elements.report.open);
 assert.equal(data.split('\n').filter(e=>e.startsWith('| ')).length,11);return data
}
(async()=>{
 assert.equal(tabs.length,4);assert.equal(items().length,9);line('progress','0 / 9 已测');
 tabs[3].click();assert(sel(0).disabled);line('progress','2 / 9 已测');line('level','记录未完成');
 assert.match(await download('demo'),/示例报告.*Mac/);
 tabs[0].click();change(1,'p');change(3,'s');change(5,'f');note(5,'收到序号 A|B <img src=x> test[link](relative)\n第2行');
 line('level','已记录失败');tabs[1].click();line('progress','0 / 9 已测');assert.equal(sel(1).value,'u');assert.doesNotMatch(await download('web'),/第2行/);
 tabs[2].click();for(let i=0;i<9;i++)change(i,'p');line('level','待补证据');
 for(let i=0;i<9;i++)note(i,'已验证');line('level','仅本轮通过');assert.match(await download('cli'),/通过 9/);
 change(7,'s');line('level','记录未完成');
 tabs[0].click();line('level','已记录失败');const data=await download('desktop');assert.match(data,/收到序号/);assert.match(data,/第2行/);assert.match(data,/失败 1/);assert.doesNotMatch(data,/A\|B|<img|\[link\]/);
 const exhaustive=vm.runInContext(`(()=>{
 const tmp=records[active];let count=0;
 for(let n=0;n<4**9;n++){
 let v=n;
 for(const x of tmp){x.state='upfs'[v%4];x.note='证据';v=Math.floor(v/4)}
 const expect=tmp.some(x=>x.state==='f')?'已记录失败':tmp.every(x=>x.state==='p')?'仅本轮通过':'记录未完成';
 if(overview().label!==expect)throw Error('Unexpected '+n);count++;
 }return count})()`,env);
 console.log('Passed state logic across',exhaustive,'combinations; demo and 3 context isolation, report generation, download Blob, escaping, and preview checked in Node harness');
})().catch(e=>{console.error(e);process.exitCode=1});
