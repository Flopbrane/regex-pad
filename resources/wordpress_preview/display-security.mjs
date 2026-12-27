// No third-party parser dependency: use the HTML tokenizer already in WordPress.
import { readFile } from 'node:fs/promises';

export const MAX_HTML_BYTES = 8 * 1024 * 1024;

export function previewCsp({ allowExternalAssets = false } = {}) {
    const external = allowExternalAssets ? ' http: https:' : '';
    return "default-src 'none'; script-src 'none'; object-src 'none'; frame-src 'none'; " +
        "connect-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; " +
        `style-src 'self' 'unsafe-inline' data:${external}; img-src 'self' data:${external}; ` +
        `font-src 'self' data:${external}; media-src 'self' data:${external}`;
}

export function previewHeaders(headers, options = {}) {
    const entry = Object.entries(headers).find(([name]) => name.toLowerCase() === 'content-type');
    return {
        'content-type': entry ? String(entry[1]) : 'text/html; charset=utf-8',
        'content-security-policy': previewCsp(options),
        'cache-control': 'no-store', 'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer',
        'cross-origin-resource-policy': 'same-origin',
    };
}

export async function installDisplaySecurity(php) {
    const [code, policy] = await Promise.all([
        readFile(new URL('./display-security.php', import.meta.url)),
        readFile(new URL('./security-policy.json', import.meta.url)),
    ]);
    const definition = JSON.parse(policy.toString('utf8'));
    if (!definition.tags || !definition.global_attributes) throw new Error('Invalid preview display policy');
    await php.writeFile('/regexpad-display-security.php', code);
    await php.writeFile('/regexpad-display-policy.json', policy);
}

export async function sanitizePreviewHtml(php, bytes, pageUrl, options = {}) {
    if (bytes.length > MAX_HTML_BYTES) throw new Error('Preview HTML exceeds the size limit');
    const payload = Buffer.from(JSON.stringify({
        html: Buffer.from(bytes).toString('utf8'), url: pageUrl,
        assets: options.allowExternalAssets === true, links: options.allowExternalLinks === true,
    })).toString('base64');
    const result = await php.run({ code: `<?php require '/wordpress/wp-load.php';
        require_once '/regexpad-display-security.php';
        $display = json_decode(base64_decode('${payload}'), true, 32, JSON_THROW_ON_ERROR);
        echo regexpad_preview_html($display['html'], $display['url'], $display['assets'], $display['links']);` });
    if (result.exitCode !== 0) throw new Error('Preview display filtering failed');
    if (Buffer.byteLength(result.text, 'utf8') > MAX_HTML_BYTES) throw new Error('Filtered preview exceeds the size limit');
    return Buffer.from(result.text, 'utf8');
}
