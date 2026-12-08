function bytesToBase64Url(bytes) {
    let binary = '';
    for (let i = 0; i < bytes.length; i++) {
        binary += String.fromCharCode(bytes[i]);
    }
    const base64 = typeof btoa === 'function'
        ? btoa(binary)
        : Buffer.from(bytes).toString('base64');
    return base64.replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function base64UrlToBytes(str) {
    const padded = str.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((str.length + 3) % 4);
    if (typeof atob === 'function') {
        const binary = atob(padded);
        const bytes = new Uint8Array(binary.length);
        for (let i = 0; i < binary.length; i++) {
            bytes[i] = binary.charCodeAt(i);
        }
        return bytes;
    }
    return new Uint8Array(Buffer.from(padded, 'base64'));
}

export function encodeCodeToHashSync(code, target = '') {
    const utf8 = new TextEncoder().encode(code);
    const params = new URLSearchParams();
    params.set('code', `u:${bytesToBase64Url(utf8)}`);
    if (target) {
        params.set('target', target);
    }
    return `#${params.toString()}`;
}

export async function encodeCodeToHash(code, target = '') {
    const utf8 = new TextEncoder().encode(code);
    let encoded;
    if (typeof CompressionStream !== 'undefined') {
        try {
            const cs = new CompressionStream('deflate-raw');
            const writer = cs.writable.getWriter();
            writer.write(utf8);
            writer.close();
            const compressed = new Uint8Array(await new Response(cs.readable).arrayBuffer());
            if (compressed.length < utf8.length) {
                encoded = `z:${bytesToBase64Url(compressed)}`;
            }
        } catch {
            // Fall back to uncompressed UTF-8 base64url
        }
    }
    if (!encoded) {
        encoded = `u:${bytesToBase64Url(utf8)}`;
    }
    const params = new URLSearchParams();
    params.set('code', encoded);
    if (target) {
        params.set('target', target);
    }
    return `#${params.toString()}`;
}

export async function decodeHash(hash) {
    const result = { code: null, example: null, target: null };
    if (!hash || typeof hash !== 'string') return result;
    const raw = hash.startsWith('#') ? hash.slice(1) : hash;
    if (!raw) return result;

    try {
        const params = new URLSearchParams(raw);
        const example = params.get('example');
        const target = params.get('target');
        const codeParam = params.get('code');

        if (example) result.example = example;
        if (target) result.target = target;

        if (codeParam) {
            if (codeParam.startsWith('z:') && typeof DecompressionStream !== 'undefined') {
                const compressed = base64UrlToBytes(codeParam.slice(2));
                const ds = new DecompressionStream('deflate-raw');
                const writer = ds.writable.getWriter();
                writer.write(compressed);
                writer.close();
                const decompressed = await new Response(ds.readable).arrayBuffer();
                result.code = new TextDecoder().decode(decompressed);
            } else if (codeParam.startsWith('u:')) {
                const bytes = base64UrlToBytes(codeParam.slice(2));
                result.code = new TextDecoder().decode(bytes);
            } else {
                const bytes = base64UrlToBytes(codeParam);
                result.code = new TextDecoder().decode(bytes);
            }
        }
    } catch {
        // Ignore malformed share hashes cleanly
    }
    return result;
}
