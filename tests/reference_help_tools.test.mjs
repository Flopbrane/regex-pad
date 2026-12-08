// Unit tests for tool state and clipboard handling; no browser rendering claims.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { runInNewContext } from 'node:vm';

const script = readFileSync(new URL('../resources/help/js/help_tools.js', import.meta.url), 'utf8');

function element(value = '') {
  return {
    value, textContent: '', dataset: {}, style: {}, listeners: {},
    addEventListener(event, callback) { this.listeners[event] = callback; },
    setAttribute() {}, focus() { this.focused = true; },
    select() { this.selected = true; },
    after(other) { this.inserted = other; },
  };
}

function fixture(kind, values, clipboard) {
  const elements = Object.fromEntries(Object.entries(values).map(([id, value]) => [id, element(value)]));
  for (const id of ['tool-preview', 'tool-code', 'font-parent', 'computed-size', 'copy-status']) {
    elements[id] = element();
  }
  const tool = element();
  tool.dataset.tool = kind;
  tool.querySelectorAll = () => [];
  const button = element();
  button.dataset.copy = 'tool-code';
  runInNewContext(script, {
    document: {
      querySelectorAll: () => [button],
      querySelector: () => tool,
      getElementById: id => elements[id],
      createElement: () => element(),
    },
    navigator: { clipboard },
    getComputedStyle: () => ({ fontSize: 'computed by browser' }),
    queueMicrotask,
  });
  return { elements, tool, button };
}

test('spacing inputs update only preview style and generated CSS; reset follows defaults', async () => {
  const { elements, tool } = fixture('spacing', { margin: '16', padding: '24' });
  assert.equal(elements['tool-code'].value, 'margin: 16px; padding: 24px;');
  elements.margin.value = '40';
  tool.listeners.input();
  assert.equal(elements['tool-preview'].style.cssText, 'margin: 40px; padding: 24px;');
  tool.listeners.reset();
  elements.margin.value = '16';
  await Promise.resolve();
  assert.equal(elements['tool-code'].value, 'margin: 16px; padding: 24px;');
});

test('font units and parent size are reflected without converting stored values', () => {
  for (const unit of ['px', 'pt', 'em', 'rem']) {
    const { elements } = fixture('font', { size: '1.5', unit, parent: '20' });
    assert.equal(elements['tool-code'].value, `font-size: 1.5${unit};`);
    assert.equal(elements['font-parent'].style.fontSize, '20px');
  }
});

test('colors and table layout generate selected CSS', () => {
  const { elements } = fixture('colors', {
    foreground: '#24445c', background: '#edf9ed', 'border-width': '3', 'border-color': '#79b7d8',
  });
  assert.equal(elements['tool-code'].value, 'color: #24445c; background-color: #edf9ed; border: 3px solid #79b7d8; padding: 16px;');
  const table = fixture('table', { width: '400', layout: 'fixed' });
  assert.equal(table.elements['tool-code'].value, 'width: 400px; table-layout: fixed; overflow-wrap: anywhere;');
});

test('copy sends the exact generated CSS to clipboard', async () => {
  let copied;
  const { button, elements } = fixture('spacing', { margin: '16', padding: '24' }, {
    writeText: async text => { copied = text; },
  });
  await button.listeners.click();
  assert.equal(copied, elements['tool-code'].value);
  assert.equal(elements['copy-status'].textContent, 'コピーしました。');
});

test('clipboard unavailable or denied exposes selected text for manual copy', async () => {
  for (const clipboard of [undefined, { writeText: async () => { throw new Error('denied'); } }]) {
    const { button, elements } = fixture('spacing', { margin: '16', padding: '24' }, clipboard);
    await button.listeners.click();
    assert.equal(button.inserted.value, elements['tool-code'].value);
    assert.equal(button.inserted.selected, true);
    assert.match(elements['copy-status'].textContent, /Ctrl\+C/);
  }
});
