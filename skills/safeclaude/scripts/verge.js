// Optional per-profile script for an authorized, isolated Clash Verge Rev test copy.
// Reserved proxy aliases opt in independently. No URL, account or password here.
function main(config) {
  const jobs = [
    ["SC-Code", "sc-code", 18791],
    ["SC-Web", "sc-web", 18792],
    ["SC-Desktop", "sc-desktop", 0]
  ];
  function check(ok, reason) {
    if (!ok) throw new Error("SafeClaude: " + reason);
  }
  const nodes = config.proxies || [];
  const groups = config["proxy-groups"] || [];
  const rules = (config.rules || []).slice();
  const inbound = (config.listeners || []).slice();
  const subs = Object.assign({}, config["sub-rules"] || {});
  const routes = [];
  check(String(config.mode || "rule").toLowerCase() === "rule", "仅支持规则模式");
  check(Array.isArray(nodes) && Array.isArray(groups) && Array.isArray(rules) &&
    Array.isArray(inbound), "配置结构异常");
  const denies = rules.filter(r => /,REJECT(?:-DROP|-NO-DROP)?(?:,no-resolve)?$/.test(r));
  let count = 0;
  for (const [alias, tag, port] of jobs) {
    check(!groups.some(g => g.name === alias), "保留名称不能指向策略组");
    const matches = nodes.filter(p => p.name === alias);
    if (!matches.length) continue;
    const node = matches[0];
    check(matches.length === 1 &&
      ["http", "socks5", "ss", "ssr", "vmess", "vless", "trojan", "hysteria2", "tuic",
       "wireguard", "snell", "anytls"].includes(node.type) && node.server &&
      !node["dialer-proxy"] && !node["skip-cert-verify"], "请使用单个已批准的独立节点并保留证书校验");
    check(!Object.prototype.hasOwnProperty.call(subs, tag), "子规则已存在，请从未修改副本生成");
    const allow = ["claude.ai", "anthropic.com", "claude.com", "claudeusercontent.com"];
    subs[tag] = ["NETWORK,udp,REJECT", ...denies, ...allow.map(d => "DOMAIN-SUFFIX," + d + "," + alias),
                 "MATCH,REJECT"];
    if (port) {
      check(!["port", "mixed-port", "socks-port", "redir-port", "tproxy-port"]
        .some(k => Number(config[k]) === port), "本机端口与主配置冲突");
      check(!inbound.some(p => p.name === tag || !/^\d+$/.test(String(p.port)) ||
        Number(p.port) === port), "监听名称、端口或端口范围冲突");
      inbound.push({ name: tag, type: "http", listen: "127.0.0.1", port, rule: tag });
    } else {
      check(config.tun && config.tun.enable === true &&
        ["strict", "always"].includes(config["find-process-mode"] || "strict"),
        "请先确认测试副本已启用 TUN 和进程识别");
      check(rules.length && /^MATCH,/.test(rules[rules.length - 1]) &&
        rules.slice(0, -1).every(r => /,REJECT(?:,no-resolve)?$/.test(r)),
        "桌面试验仅接受前置拒绝规则加一条兜底规则，避免覆盖其他策略");
      const scope = "^/Applications/Claude[.]app/Contents/";
      for (const path of ["MacOS/Claude$", "Frameworks/Claude Helper[^/]*/Contents/MacOS/Claude Helper[^/]*$"]) {
        routes.push("SUB-RULE,(PROCESS-PATH-REGEX," + scope + path + ")," + tag);
      }
    }
    count += 1;
  }
  check(count > 0, "未找到已约定的独立节点别名");
  if (routes.length) rules.splice(rules.length - 1, 0, ...routes);
  return Object.assign({}, config, {listeners: inbound, rules, "sub-rules": subs});
}
