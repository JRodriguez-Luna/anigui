"""Turn the Design canvas's .dc.html wireframes into standalone pages that open in any browser."""
import re, sys, pathlib
RENDER = r"""<script>
// Fills in the wireframe's sample data ({{ }}, <sc-for>, <sc-if>) the way the design canvas does.
class DCLogic {}
(function () {
  const logic = document.querySelector('script[type="text/x-dc"]');
  let vals = {};
  if (logic) { const Component = new Function('DCLogic', logic.textContent + '\nreturn Component;')(DCLogic); vals = new Component().renderVals() || {}; }
  const ev = (src, scope) => new Function('scope', 'with (scope) { return (' + src + '); }')(scope);
  const fill = (text, scope) => text.replace(/\{\{\s*([\s\S]+?)\s*\}\}/g, (_, e) => { const v = ev(e, scope); return v == null ? '' : String(v); });
  const bare = (text) => text.replace(/^\s*\{\{\s*|\s*\}\}\s*$/g, '');
  function expand(node, scope) {
    if (node.nodeType === 3) return [document.createTextNode(fill(node.textContent, scope))];
    if (node.nodeType !== 1) return [];
    const tag = node.tagName.toLowerCase();
    const kids = (s) => Array.from(node.childNodes).flatMap((c) => expand(c, s));
    if (tag === 'sc-for') {
      const list = ev(bare(node.getAttribute('list')), scope) || [];
      const as = node.getAttribute('as') || 'item';
      return list.flatMap((item, i) => kids(Object.assign({}, scope, { [as]: item, index: i })));
    }
    if (tag === 'sc-if') return ev(bare(node.getAttribute('value')), scope) ? kids(scope) : [];
    const el = node.cloneNode(false);
    for (const a of Array.from(el.attributes)) {
      if (a.name.startsWith('hint-')) el.removeAttribute(a.name); else el.setAttribute(a.name, fill(a.value, scope));
    }
    kids(scope).forEach((k) => el.appendChild(k));
    return [el];
  }
  const tpl = document.getElementById('dc');
  Array.from(tpl.content.childNodes).flatMap((c) => expand(c, vals)).forEach((n) => document.body.appendChild(n));
})();
</script>"""
for src in sorted(pathlib.Path(sys.argv[1]).glob('*.dc.html')):
    html = src.read_text()
    title = re.search(r'<title>(.*?)</title>', html, re.S).group(1)
    helmet = re.search(r'<helmet>(.*?)</helmet>', html, re.S).group(1)
    logic = re.search(r'<script type="text/x-dc"[^>]*>.*?</script>', html, re.S)
    body = re.search(r'</helmet>(.*)</x-dc>', html, re.S).group(1)
    body = body.replace(logic.group(0), '') if logic else body
    out = (f'<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<title>{title}</title>\n'
           f'<meta name="viewport" content="width=1280">\n{helmet.strip()}\n</head>\n<body>\n'
           f'<template id="dc">{body}</template>\n{logic.group(0) if logic else ""}\n{RENDER}\n</body>\n</html>\n')
    name = src.name.replace('.dc.html', '.html')
    pathlib.Path(sys.argv[2], name).write_text(out)
    print('wrote', name)
