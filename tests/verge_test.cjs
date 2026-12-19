const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = require('node:path');
const skill = process.env.TEST_SAFECLAUDE_DIR || path.join(__dirname, '..', 'skills', 'safeclaude');
const main = vm.runInNewContext(fs.readFileSync(path.join(skill,'scripts','verge.js'), 'utf8')+'\nmain');
const proxy = name => ({name, type:'http', server:'example.invalid', port:443});
const nodes = ['SC-Code','SC-Web','SC-Desktop'].map(proxy);
const base = () => ({proxies:nodes, mode:'rule', tun:{enable:true}, rules:['DOMAIN,example.invalid,REJECT','MATCH,Daily']});
const cfg = base();
const old = JSON.stringify(cfg);
const out = JSON.parse(JSON.stringify(main(cfg)));
assert.equal(JSON.stringify(cfg),old);
assert.deepEqual(out.listeners.map(item=>item.port), [18791,18792]);
assert.equal(out.rules[0],cfg.rules[0]);
assert.equal(out.rules.at(-1),'MATCH,Daily');
for (const listener of out.listeners) {
  assert.equal(listener.listen, '127.0.0.1');
  assert.equal(listener.type, 'http');
  assert.ok(out['sub-rules'][listener.rule]);
}
for (const [tag,rules] of Object.entries(out['sub-rules'])) {
  assert.equal(rules[0],'NETWORK,udp,REJECT');
  assert.equal(rules.at(-1),'MATCH,REJECT');
  assert.equal(rules.length,7);
  assert.equal(rules[1],cfg.rules[0]);
  for(const rule of rules.slice(2,-1)) assert.equal(rule.split(',').at(-1).toLowerCase(),tag);
}
const patterns = out.rules.slice(1,-1).map(r => new RegExp(r.split(',')[2].slice(0,-1)));
assert.ok(patterns[0].test('/Applications/Claude.app/Contents/MacOS/Claude'));
assert.ok(patterns[1].test('/Applications/Claude.app/Contents/Frameworks/Claude Helper (Renderer).app/Contents/MacOS/Claude Helper (Renderer)'));
assert.ok(!patterns.some(x => x.test('/Applications/Chrome.app/Contents/MacOS/Chrome') || x.test('/usr/local/bin/claude')));
assert.equal(main({proxies:[nodes[0]]}).listeners.length,1);
assert.equal(main({proxies:[nodes[1]]}).listeners[0].port,18792);
for(const bad of [
  {proxies:[]},{mode:'direct'},{mode:'global'},{'mixed-port':18791},
  {proxies:[...nodes,nodes[0]]},{proxies:[{...nodes[0],type:'direct'}]},
  {proxies:[{...nodes[0],'skip-cert-verify':true}]},
  {'proxy-groups':[{name:'SC-Code'}]},{'sub-rules':{'sc-code':['MATCH,DIRECT']}},
  {listeners:[{name:'sc-web',port:80}]},{listeners:[{port:18791}]},
  {listeners:[{port:'18790-18800'}]}, {tun:{enable:false}},{'find-process-mode':'off'},
  {rules:['DOMAIN,example.invalid,DIRECT','MATCH,Daily']},out
]) assert.throws(()=>main({...base(),...bad}),/SafeClaude/);
console.log('PASS · Verge output, macOS path patterns, collisions and 16 rejection cases (JS only)');
