/**
 * clip_audit.js —— 浏览器端通用「内容被容器无声裁掉」体检（A/B × X/Y，带三侧自检）。
 *
 * 用法：在真浏览器页面的控制台或 CDP Runtime.evaluate 中执行，返回 JSON 对象。
 * 调用方必须先证明「量到了」：切页成功 + 正文非空 + scanned > 0；否则本结果判「没量」。
 *
 * 判据：
 *   A-X / A-Y：自身 overflow 是 hidden/clip，且 scroll > client（刻意截断排除：
 *              横向 text-overflow:ellipsis、纵向 -webkit-line-clamp / ellipsis）。
 *   B-X / B-Y：自身没裁，但边缘越过最近的 overflow != visible 祖先的对应边；
 *              祖先停在第一个 overflow != visible 处（auto/scroll 用户滚得到，不算缺陷）。
 *
 * 自检（任一失败 -> verdict = self_check_failed，整轮读数作废）：
 *   敏感性：四个注入缺陷按名字被对应类别报出；
 *   特异性：每个注入缺陷只出现在自己的类别，不串轴；
 *   非空性：未注入时页面已被扫描到 >= minScanned 个可见元素。
 */
(function () {
  'use strict';
  const HOST_ID = '__clip_audit_self__';
  const EPS = 1;
  const minScanned = 20;

  function desc(el) {
    const id = el.id ? '#' + el.id : '';
    const cls = (el.className && typeof el.className === 'string')
      ? '.' + el.className.trim().split(/\s+/).slice(0, 3).join('.') : '';
    return (el.tagName || '?').toLowerCase() + id + cls;
  }

  function visible(el) {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0') return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }

  function firstClipAncestor(el, axis) {
    let p = el.parentElement;
    while (p && p !== document.body && p !== document.documentElement) {
      const cs = getComputedStyle(p);
      const ov = axis === 'x' ? cs.overflowX : cs.overflowY;
      if (ov !== 'visible') return p;
      p = p.parentElement;
    }
    return null;
  }

  function isClip(ov) { return ov === 'hidden' || ov === 'clip'; }

  function scan(root) {
    const els = Array.from(root.querySelectorAll('*')).filter(function (el) {
      return !el.closest('#' + HOST_ID) && visible(el);
    });
    const findings = { 'A-X': [], 'A-Y': [], 'B-X': [], 'B-Y': [] };
    for (const el of els) {
      const cs = getComputedStyle(el);
      const overX = el.scrollWidth - el.clientWidth;
      const overY = el.scrollHeight - el.clientHeight;

      if (isClip(cs.overflowX) && overX > EPS && cs.textOverflow !== 'ellipsis') {
        findings['A-X'].push({ el: desc(el), over: overX, w: el.clientWidth });
      }
      const clamp = cs.webkitLineClamp;
      if (isClip(cs.overflowY) && overY > EPS &&
          cs.textOverflow !== 'ellipsis' && (!clamp || clamp === 'none')) {
        findings['A-Y'].push({ el: desc(el), over: overY, h: el.clientHeight });
      }

      const ax = firstClipAncestor(el, 'x');
      if (ax && isClip(getComputedStyle(ax).overflowX)) {
        const r = el.getBoundingClientRect(), a = ax.getBoundingClientRect();
        if (r.right > a.right + EPS || r.left < a.left - EPS) {
          findings['B-X'].push({ el: desc(el), overRight: Math.round(r.right - a.right),
                                 overLeft: Math.round(a.left - r.left), ancestor: desc(ax) });
        }
      }
      const ay = firstClipAncestor(el, 'y');
      if (ay && isClip(getComputedStyle(ay).overflowY)) {
        const r = el.getBoundingClientRect(), a = ay.getBoundingClientRect();
        if (r.bottom > a.bottom + EPS || r.top < a.top - EPS) {
          findings['B-Y'].push({ el: desc(el), overBottom: Math.round(r.bottom - a.bottom),
                                 overTop: Math.round(a.top - r.top), ancestor: desc(ay) });
        }
      }
    }
    return { scanned: els.length, findings: findings };
  }

  function selfCheck() {
    const host = document.createElement('div');
    host.id = HOST_ID;
    host.style.cssText = 'position:fixed;left:-99999px;top:0;width:400px;height:300px;overflow:visible;';
    const expected = {
      'A-X': '__clip_audit_ax', 'A-Y': '__clip_audit_ay',
      'B-X': '__clip_audit_bx', 'B-Y': '__clip_audit_by'
    };
    let base;
    try {
      base = scan(document.body);
      const ax = document.createElement('div');
      ax.className = expected['A-X'];
      ax.style.cssText = 'width:80px;overflow:hidden;white-space:nowrap;font-size:13px;';
      ax.textContent = 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA';
      host.appendChild(ax);

      const ay = document.createElement('div');
      ay.className = expected['A-Y'];
      ay.style.cssText = 'height:18px;overflow:hidden;font-size:13px;line-height:20px;';
      ay.textContent = 'YYYY YYYY YYYY YYYY YYYY';
      host.appendChild(ay);

      const bxBox = document.createElement('div');
      bxBox.style.cssText = 'width:100px;overflow:hidden;position:relative;height:20px;';
      const bx = document.createElement('div');
      bx.className = expected['B-X'];
      bx.style.cssText = 'width:200px;height:10px;';
      bxBox.appendChild(bx); host.appendChild(bxBox);

      const byBox = document.createElement('div');
      byBox.style.cssText = 'height:20px;overflow:hidden;position:relative;width:300px;';
      const by = document.createElement('div');
      by.className = expected['B-Y'];
      by.style.cssText = 'height:60px;width:50px;';
      byBox.appendChild(by); host.appendChild(byBox);

      document.body.appendChild(host);
      const inj = scan(host);
      const failures = [];

      for (const [cat, marker] of Object.entries(expected)) {
        const hits = inj.findings[cat].filter(function (f) { return f.el.indexOf(marker) >= 0; });
        if (hits.length === 0) failures.push('敏感性失败：' + cat + ' 未报出 ' + marker);
        for (const [other, otherMarker] of Object.entries(expected)) {
          if (other === cat) continue;
          if (inj.findings[other].some(function (f) { return f.el.indexOf(marker) >= 0; })) {
            failures.push('特异性失败：' + marker + ' 串入 ' + other);
          }
        }
      }
      if (base.scanned < minScanned) {
        failures.push('非空性失败：真实页面仅扫到 ' + base.scanned + ' 个可见元素，需 >= ' + minScanned);
      }
      return { ok: failures.length === 0, failures: failures, baseScanned: base.scanned,
               injectedScanned: inj.scanned };
    } finally {
      if (host.parentNode) host.parentNode.removeChild(host);
    }
  }

  const selfCheckResult = selfCheck();
  const result = scan(document.body);
  const counts = {};
  for (const k of Object.keys(result.findings)) counts[k] = result.findings[k].length;
  const total = Object.values(counts).reduce(function (a, b) { return a + b; }, 0);

  let verdict;
  if (!selfCheckResult.ok) verdict = 'self_check_failed';
  else if (result.scanned === 0) verdict = 'not_measured';
  else if (total > 0) verdict = 'findings';
  else verdict = 'pass';

  return {
    verdict: verdict,
    scanned: result.scanned,
    counts: counts,
    total: total,
    findings: result.findings,
    selfCheck: selfCheckResult
  };
})();
