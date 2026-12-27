import assert from 'node:assert/strict';
import { test } from 'node:test';
import { installDisplaySecurity, previewCsp, previewHeaders, sanitizePreviewHtml, MAX_HTML_BYTES } from '../resources/wordpress_preview/display-security.mjs';

test('live headers default to passive same-origin display and drop navigation/cookie directives', () => {
    const headers = previewHeaders({ 'Content-Type': 'text/html', Refresh: 'fixture', 'Set-Cookie': 'fixture' });
    assert.equal(headers['content-type'], 'text/html');
    for (const directive of ['script-src', 'object-src', 'frame-src', 'connect-src', 'base-uri', 'form-action', 'frame-ancestors']) {
        assert.ok(headers['content-security-policy'].includes(`${directive} 'none'`));
    }
    assert.equal(headers['cross-origin-resource-policy'], 'same-origin');
    assert.equal(headers['referrer-policy'], 'no-referrer');
    assert.equal(headers.Refresh, undefined);
    assert.equal(headers['Set-Cookie'], undefined);
    assert.ok(!previewCsp().includes('https:'));
    assert.ok(previewCsp({ allowExternalAssets: true }).includes('https:'));
    assert.ok(previewCsp({ allowExternalAssets: true }).includes("script-src 'none'"));
});

test('display policy is installed only in the disposable PHP filesystem', async () => {
    const files = new Map();
    await installDisplaySecurity({ writeFile: (name, bytes) => files.set(name, bytes) });
    assert.deepEqual([...files.keys()], ['/regexpad-display-security.php', '/regexpad-display-policy.json']);
    const policy = JSON.parse(files.get('/regexpad-display-policy.json').toString());
    assert.ok(policy.tags.table && policy.tags.details && policy.tags.svg);
    assert.equal(policy.tags.script, undefined);
    assert.equal(policy.tags.iframe, undefined);
    assert.equal(policy.tags.form, undefined);
});

test('source is passed as base64 data, and oversized output is refused', async () => {
    const source = '<p>"quoted" 日本語</p>';
    const php = { run: async ({ code }) => {
        assert.ok(!code.includes(source));
        const payload = JSON.parse(Buffer.from(code.match(/base64_decode\('([^']+)'\)/)[1], 'base64').toString());
        assert.equal(payload.html, source);
        assert.equal(payload.assets, false);
        assert.equal(payload.links, false);
        return { exitCode: 0, text: '<p>fixture</p>' };
    } };
    const output = await sanitizePreviewHtml(php, Buffer.from(source), 'http://127.0.0.1:1234/');
    assert.equal(output.toString(), '<p>fixture</p>');
    await assert.rejects(sanitizePreviewHtml(php, Buffer.alloc(MAX_HTML_BYTES + 1), 'http://127.0.0.1:1234/'));
    await assert.rejects(sanitizePreviewHtml({ run: async () => ({ exitCode: 1, text: '' }) }, Buffer.from('fixture'), 'http://127.0.0.1:1234/'));
    await assert.rejects(sanitizePreviewHtml({ run: async () => ({ exitCode: 0, text: 'x'.repeat(MAX_HTML_BYTES + 1) }) }, Buffer.from('fixture'), 'http://127.0.0.1:1234/'));
});
