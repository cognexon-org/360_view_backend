import { describe, expect, it, vi } from 'vitest';
import { currentAddress, followAddress, parseAddress, withAddress } from '../public-address.js';

vi.mock('../../config.js', () => ({ config: {
  MINIO_ENDPOINT: 'minio', MINIO_PORT: 9000, MINIO_USE_SSL: false, MINIO_ACCESS_KEY: 'key', MINIO_SECRET_KEY: 'secret-secret',
  MINIO_PRESIGN_ENDPOINT: 'files.example.com', MINIO_PRESIGN_PORT: 443, MINIO_PRESIGN_USE_SSL: true,
  MINIO_BUCKET_PUBLIC: 'pub', MINIO_PUBLIC_BASE_URL: 'https://files.example.com/pub/'
} }));

const at = <T,>(headers: Record<string, string>, work: () => T): T => { let result!: T; withAddress(headers, () => { result = work(); }); return result; };

describe('links follow the address people open', () => {
  it('reads the address behind and without a proxy', () => {
    expect(parseAddress({ host: '192.168.1.5:8088' })?.origin).toBe('http://192.168.1.5:8088');
    expect(parseAddress({ host: 'localhost:8088', 'x-forwarded-host': 'demo.trycloudflare.com', 'x-forwarded-proto': 'https' })).toEqual({ host: 'demo.trycloudflare.com', port: 443, ssl: true, origin: 'https://demo.trycloudflare.com' });
    expect(parseAddress({ host: 'a.example', 'x-forwarded-proto': 'https,http' })?.origin).toBe('https://a.example');
  });

  it('ignores anything that is not an address', () => {
    for (const host of ['', 'evil.com/path', 'user@evil.com', 'a b', 'x:99999', '-bad', '"><script>']) expect(parseAddress({ host })).toBeNull();
  });

  it('signs uploads and downloads for that address, and for the configured one otherwise', async () => {
    const { minioSigner, publicAssetUrl } = await import('../minio.js');
    const phone = await at({ host: '192.168.1.5:8088' }, () => minioSigner.presignedPutObject('priv', 'org/a.zip', 60));
    expect(phone).toMatch(/^http:\/\/192\.168\.1\.5:8088\/priv\/org\/a\.zip\?.*X-Amz-Signature=/);
    const online = await at({ host: 'gateway', 'x-forwarded-host': 'demo.trycloudflare.com', 'x-forwarded-proto': 'https' }, () => minioSigner.presignedGetObject('priv', 'org/a.zip', 60));
    expect(online).toMatch(/^https:\/\/demo\.trycloudflare\.com\/priv\/org\/a\.zip\?/);
    expect(await minioSigner.presignedGetObject('priv', 'org/a.zip', 60)).toMatch(/^https:\/\/files\.example\.com\/priv\//);
    expect(at({ host: '192.168.1.5:8088' }, () => publicAssetUrl('x.glb'))).toBe('http://192.168.1.5:8088/pub/x.glb');
    expect(publicAssetUrl('x.glb')).toBe('https://files.example.com/pub/x.glb');
  });

  it('keeps the address across awaits and separate requests', async () => {
    const seen = await Promise.all(['a.example', 'b.example'].map((host) => at({ host }, async () => { await new Promise((resolve) => setTimeout(resolve, 5)); return currentAddress()?.host; })));
    expect(seen).toEqual(['a.example', 'b.example']);
    expect(currentAddress()).toBeUndefined();
  });

  it('moves stored public links to the current address and leaves others alone', () => {
    const stored = { rooms: [{ panoramaUrl: 'http://192.168.1.5:8088/pub/r/1.jpg?v=2' }], site: 'https://builder.example/pub', count: 2, none: null };
    expect(at({ host: 'c.example' }, () => followAddress(stored, 'pub'))).toEqual({ rooms: [{ panoramaUrl: 'http://c.example/pub/r/1.jpg?v=2' }], site: 'https://builder.example/pub', count: 2, none: null });
    expect(followAddress(stored, 'pub')).toBe(stored);
  });
});
