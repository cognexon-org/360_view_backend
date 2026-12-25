import { Client } from 'minio';
import { config } from '../config.js';
import { currentAddress } from './public-address.js';

export const minio = new Client({
  endPoint: config.MINIO_ENDPOINT,
  port: config.MINIO_PORT,
  useSSL: config.MINIO_USE_SSL,
  accessKey: config.MINIO_ACCESS_KEY,
  secretKey: config.MINIO_SECRET_KEY
});

export function publicAssetUrl(objectKey: string): string {
  const address = currentAddress();
  const base = address ? `${address.origin}/${config.MINIO_BUCKET_PUBLIC}` : config.MINIO_PUBLIC_BASE_URL.replace(/\/$/, '');
  return `${base}/${objectKey}`;
}

const signerFor = (endPoint: string, port: number, useSSL: boolean) => new Client({
  endPoint, port, useSSL,
  accessKey: config.MINIO_ACCESS_KEY,
  secretKey: config.MINIO_SECRET_KEY,
  region: 'us-east-1'
});

const configuredSigner = signerFor(config.MINIO_PRESIGN_ENDPOINT, config.MINIO_PRESIGN_PORT, config.MINIO_PRESIGN_USE_SSL);
const signers = new Map<string, Client>();

/** A signed link only works at the address it was signed for, so it has to be the one the caller is using. */
function signer(): Client {
  const address = currentAddress();
  if (!address) return configuredSigner;
  let client = signers.get(address.origin);
  if (!client) {
    if (signers.size >= 50) signers.clear(); // the address comes from the request, so it must not grow without limit
    client = signerFor(address.host, address.port, address.ssl);
    signers.set(address.origin, client);
  }
  return client;
}

/**
 * Makes upload and download links. They point at MINIO_PRESIGN_*, or with LINKS_FOLLOW_REQUEST at the
 * address the request came to, which must then serve the buckets too (see deploy/gateway.conf.template).
 */
export const minioSigner = {
  presignedGetObject: (bucket: string, objectKey: string, expirySeconds: number): Promise<string> => signer().presignedGetObject(bucket, objectKey, expirySeconds),
  presignedPutObject: (bucket: string, objectKey: string, expirySeconds: number): Promise<string> => signer().presignedPutObject(bucket, objectKey, expirySeconds)
};
