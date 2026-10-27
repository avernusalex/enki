// Minimal offline DOM for exercising the actual generated report script.
const fs = require('fs'), vm = require('vm'), assert = require('node:assert/strict');
class Element {
  constructor(raw, parent = null) {
    this.tagName = raw.tag; this.attrs = raw.attrs; this.parentElement = parent;
    this.children = raw.children.map(x => typeof x === 'string' ? x : new Element(x, this));
    this.events = {}; this.style = {}; this.value = this.attrs.value || '';
  }
  get id() { return this.attrs.id; }
  get className() { return this.attrs.class || ''; }
  set className(value) { this.attrs.class = value; }
  get dataset() { return Object.fromEntries(Object.entries(this.attrs).filter(([key]) => key.startsWith('data-')).map(([key, value]) => [key.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase()), value])); }
  get textContent() { return this.children.map(x => typeof x === 'string' ? x : x.textContent).join(''); }
  set textContent(value) { this.children = [String(value)]; }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return this.attrs[key] ?? null; }
  appendChild(child) { child.parentElement = this; this.children.push(child); return child; }
  replaceChildren(...children) { this.children = []; children.forEach(child => this.appendChild(child)); }
  addEventListener(type, fn) { (this.events[type] ??= []).push(fn); }
  dispatch(type) { for (const fn of this.events[type] || []) fn({target: this}); }
  click() { this.dispatch('click'); }
  scrollIntoView() {}
  matches(selector) {
    if (selector.startsWith('.')) return this.className.split(/\s+/).includes(selector.slice(1));
    if (selector.startsWith('#')) return this.id === selector.slice(1);
    if (selector.startsWith('[')) {
      const match = selector.match(/^\[([^=\]]+)(?:="([^"]*)")?\]$/);
      return match && match[1] in this.attrs && (match[2] === undefined || match[2] === this.attrs[match[1]]);
    }
    return this.tagName === selector;
  }
  querySelectorAll(selector) {
    return this.children.flatMap(child => typeof child === 'string' ? [] : [...(child.matches(selector) ? [child] : []), ...child.querySelectorAll(selector)]);
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
}
const tree = new Element(JSON.parse(fs.readFileSync(process.argv[2], 'utf8')));
const root = tree.querySelector('.enki-report');
const document = {getElementById: id => tree.querySelector('#' + id), createElement: tag => new Element({tag, attrs: {}, children: []})};
const scripts = root.querySelectorAll('script').filter(script => script.getAttribute('type') !== 'application/json');
assert.equal(scripts.length, 1, 'The offline report must supply its executable interaction script');
vm.runInNewContext(scripts[0].textContent, {document, Intl, Math, JSON, String, Number}, {timeout: 2000});
const q = selector => root.querySelector(selector), qa = selector => root.querySelectorAll(selector);
const view = JSON.parse(q('.report-view-data').textContent), rows = view.invocations;
const renderedIds = () => q('.er-agents').querySelectorAll('button').map(button => button.textContent.replace(/^↳\s*/, ''));
const filter = value => { q('.filter').value = value; q('.filter').dispatch('input'); };
assert.deepEqual(renderedIds(), rows.map(row => row.id), 'Initialization must render every invocation');
assert.equal(q('.er-filter-count').textContent, `${rows.length}/${rows.length}`);

switch (process.argv[3]) {
  case 'localized_status': {
    const expected = rows.filter(row => row.status === 'completed').map(row => row.id);
    assert(q('.er-agents').textContent.includes('Завершён'), 'Fixture must expose the localized status users can search');
    filter('Завершён');
    assert.deepEqual(renderedIds(), expected, 'Displayed Russian status must be searchable');
    assert.equal(q('.er-filter-count').textContent, `${expected.length}/${rows.length}`);
    break;
  }
  case 'metadata_empty_reset':
    filter(rows[1].model);
    assert.deepEqual(renderedIds(), [rows[1].id], 'Model metadata must remain searchable');
    filter('no-agent-matches-this-query');
    assert.equal(q('.er-filter-count').textContent, `0/${rows.length}`);
    assert(q('.er-agents').textContent.includes('Нет вызовов'), 'Empty search needs visible feedback');
    filter('');
    assert.deepEqual(renderedIds(), rows.map(row => row.id), 'Clearing the query must restore every invocation');
    break;
  case 'sort': {
    const button = qa('[data-key]').find(item => item.dataset.key === 'wall_ms');
    const ascending = rows.slice().sort((a, b) => a.timing.wall_ms - b.timing.wall_ms).map(row => row.id);
    button.click();
    assert.deepEqual(renderedIds(), ascending, 'Duration sort must order the visible rows ascending');
    assert.equal(button.parentElement.getAttribute('aria-sort'), 'ascending');
    button.click();
    assert.deepEqual(renderedIds(), ascending.slice().reverse(), 'Second sort click must reverse row order');
    assert.equal(button.parentElement.getAttribute('aria-sort'), 'descending');
    break;
  }
  case 'basis':
    qa('[data-basis]').find(item => item.dataset.basis === 'api_standard_short_usd').click();
    assert(q('.er-estimate-label').textContent.includes('Short context'));
    assert(q('.er-estimate-value').textContent.includes('USD'), 'API selection must show dollar units');
    qa('[data-basis]').find(item => item.dataset.basis === 'codex_standard_credits').click();
    assert(q('.er-estimate-value').textContent.includes('credits'), 'Switching back must restore credit units');
    assert(!q('.er-estimate-value').textContent.includes('USD'));
    break;
  case 'selection':
    q('.er-agents').querySelectorAll('button').find(button => button.textContent.includes(rows[1].id)).click();
    assert(q('.er-detail').querySelector('h2').textContent.startsWith(rows[1].id));
    assert(q('.er-detail').textContent.includes(rows[1].summary), 'Row selection must show its safe summary');
    assert(q('.er-detail').textContent.includes(rows[1].findings[0]), 'Row selection must show its finding');
    qa('[data-agent-index]').find(button => button.dataset.agentIndex === '0').click();
    assert(q('.er-detail').querySelector('h2').textContent.startsWith(rows[0].id), 'Timeline selection must update the detail panel');
    break;
  default: throw new Error('Unknown report interaction scenario');
}
console.log(`PASS: ${process.argv[3]}`);
