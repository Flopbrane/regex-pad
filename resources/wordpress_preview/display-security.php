<?php
// Display-only serialization. This file never writes back to the editor/post.

function regexpad_preview_url($value, $page_url, $resource, $allow_external, $policy) {
    $value = trim($value);
    if ('' === $value || str_contains($value, '\\') || preg_match('/[\x00-\x1f\x7f]/', $value)) return null;
    if (str_starts_with($value, '#')) return $value;
    if ($resource && preg_match('/^data:([^;,]+)[;,]/i', $value, $match)) {
        return in_array(strtolower($match[1]), $policy['data_mimes'], true) ? $value : null;
    }
    try {
        $scheme = wp_parse_url($value, PHP_URL_SCHEME);
        if ($scheme && !in_array(strtolower($scheme), ['http', 'https'], true)) return null;
        $url = WP_Http::make_absolute_url($value, $page_url);
        $parts = wp_parse_url($url);
        $origin = wp_parse_url($page_url);
        if (!$parts || !in_array(strtolower($parts['scheme'] ?? ''), ['http', 'https'], true)
            || empty($parts['host']) || isset($parts['user']) || isset($parts['pass'])) return null;
        $same = strtolower($parts['scheme']) === strtolower($origin['scheme'])
            && strtolower($parts['host']) === strtolower($origin['host'])
            && ($parts['port'] ?? null) === ($origin['port'] ?? null);
        if (!$allow_external && (!$resource || !$same)) return null;
        return $url;
    } catch (Throwable $error) {
        return null;
    }
}

function regexpad_preview_srcset($value, $page_url, $allow_external, $policy) {
    $result = [];
    $length = strlen($value);
    $position = 0;
    while ($position < $length && count($result) < 128) {
        $position += strspn($value, " \t\r\n\f,", $position);
        $start = $position;
        $position += strcspn($value, " \t\r\n\f", $position);
        $url = substr($value, $start, $position - $start);
        if ('' === $url) break;
        $descriptor = '';
        if (str_ends_with($url, ',')) {
            $url = rtrim($url, ',');
        } else {
            $start = $position;
            $position += strcspn($value, ',', $position);
            $descriptor = trim(substr($value, $start, $position - $start));
        }
        if ('' !== $descriptor && !preg_match('/^(?:[1-9]\d*[wh]|(?:\d+(?:\.\d+)?|\.\d+)x)$/D', $descriptor)) continue;
        $url = regexpad_preview_url($url, $page_url, true, $allow_external, $policy);
        if (null !== $url) $result[] = $url . ('' !== $descriptor ? ' ' . $descriptor : '');
    }
    return implode(', ', $result);
}

function regexpad_preview_html($html, $page_url, $allow_assets, $allow_links) {
    if (strlen($html) > 8 * 1024 * 1024) throw new RuntimeException('Preview HTML exceeds the size limit');
    $policy = json_decode(file_get_contents('/regexpad-display-policy.json'), true, 32, JSON_THROW_ON_ERROR);
    $processor = new WP_HTML_Tag_Processor($html);
    $output = '<!doctype html>';
    $suppressed = [];
    while ($processor->next_token()) {
        $type = $processor->get_token_type();
        if ('#tag' !== $type) {
            if (!$suppressed && in_array($type, ['#text', '#cdata-section'], true)) {
                $output .= htmlspecialchars($processor->get_modifiable_text(), ENT_NOQUOTES | ENT_SUBSTITUTE, 'UTF-8');
            }
            continue;
        }
        $tag = strtolower($processor->get_tag());
        $closing = $processor->is_tag_closer();
        $raw = in_array($tag, $policy['raw_text_tags'], true);
        if ($suppressed) {
            if ($tag === end($suppressed)) {
                if ($closing) array_pop($suppressed);
                elseif (!$raw && !$processor->has_self_closing_flag()) $suppressed[] = $tag;
            }
            continue;
        }
        if (in_array($tag, $policy['drop_contents'], true)) {
            if (!$closing && !$raw && !$processor->has_self_closing_flag()) $suppressed[] = $tag;
            continue;
        }
        if (!array_key_exists($tag, $policy['tags'])) continue;
        if ($closing) {
            if (!in_array($tag, $policy['void_tags'], true)) $output .= '</' . $tag . '>';
            continue;
        }
        $names = $processor->get_attribute_names_with_prefix('') ?? [];
        if ('meta' === $tag && in_array('http-equiv', $names, true)) continue;
        if ('link' === $tag && !in_array(strtolower($processor->get_attribute('rel') ?? ''), ['stylesheet', 'icon'], true)) continue;
        if ('input' === $tag && !in_array(strtolower($processor->get_attribute('type') ?? ''), ['checkbox', 'radio'], true)) continue;
        $attributes = [];
        $external_link = false;
        foreach ($names as $name) {
            if (!in_array($name, $policy['global_attributes'], true) && !in_array($name, $policy['tags'][$tag], true)
                && !preg_match('/^(?:aria|data)-[a-z0-9_-]+$/D', $name)) continue;
            $value = $processor->get_attribute($name);
            if ('a' === $tag && in_array($name, ['target', 'rel'], true)) continue;
            if (is_string($value)) {
                if ('a' === $tag && 'href' === $name) {
                    $value = regexpad_preview_url($value, $page_url, false, $allow_links, $policy);
                    $external_link = null !== $value && !str_starts_with($value, '#');
                } elseif ('use' === $tag && in_array($name, ['href', 'xlink:href'], true)) {
                    if (!str_starts_with($value, '#')) $value = null;
                } elseif (in_array($name, ['src', 'poster'], true) || ('link' === $tag && 'href' === $name)) {
                    $value = regexpad_preview_url($value, $page_url, true, $allow_assets, $policy);
                } elseif ('srcset' === $name) {
                    $value = regexpad_preview_srcset($value, $page_url, $allow_assets, $policy);
                    if ('' === $value) $value = null;
                }
            }
            if (null !== $value && false !== $value) $attributes[$name] = $value;
        }
        if (in_array($tag, ['input', 'button'], true)) $attributes['disabled'] = true;
        if ('button' === $tag) $attributes['type'] = 'button';
        if ($external_link) {
            $attributes['target'] = '_blank';
            $attributes['rel'] = 'noopener noreferrer';
        }
        $output .= '<' . $tag;
        foreach ($attributes as $name => $value) {
            $output .= ' ' . $name;
            if (true !== $value) $output .= '="' . htmlspecialchars((string) $value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') . '"';
        }
        // Preserve self-closing passive SVG shapes.
        $self_closing = $processor->has_self_closing_flag();
        $output .= $self_closing && !$raw ? ' />' : '>';
        if ($raw) {
            $text = $processor->get_modifiable_text();
            $output .= 'style' === $tag ? str_replace('<', '\\3C ', $text)
                : htmlspecialchars($text, ENT_NOQUOTES | ENT_SUBSTITUTE, 'UTF-8');
            $output .= '</' . $tag . '>';
        }
    }
    if ($processor->paused_at_incomplete_token()) throw new RuntimeException('Incomplete preview HTML');
    if (strlen($output) > 8 * 1024 * 1024) throw new RuntimeException('Filtered preview exceeds the size limit');
    return $output;
}
