import { AsyncLocalStorage } from 'node:async_hooks';
import type { IncomingHttpHeaders } from 'node:http';

/** The address in the browser or phone that made the request, for example http://192.168.1.5:8088. */
export interface PublicAddress { host: string; port: number; ssl: boolean; origin: string }

const current = new AsyncLocalStorage<PublicAddress>();

const first = (value: string | string[] | undefined): string => (Array.isArray(value) ? value[0] : value)?.split(',')[0]?.trim() ?? '';

/** Reads the address from the request; null when it is missing or is not a plain host name or IPv4 address. */
export function parseAddress(headers: IncomingHttpHeaders): PublicAddress | null {
  const match = /^([a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?)(?::(\d{1,5}))?$/i.exec(first(headers['x-forwarded-host']) || first(headers.host));
  if (!match) return null;
  const host = match[1].toLowerCase();
  const ssl = first(headers['x-forwarded-proto']).toLowerCase() === 'https';
  const standard = ssl ? 443 : 80;
  const port = match[2] ? Number(match[2]) : standard;
  if (port < 1 || port > 65535) return null;
  return { host, port, ssl, origin: `${ssl ? 'https' : 'http'}://${host}${port === standard ? '' : `:${port}`}` };
}

export const currentAddress = (): PublicAddress | undefined => current.getStore();

/** Runs the rest of the request with its address remembered, so links can be made for it. */
export function withAddress(headers: IncomingHttpHeaders, next: () => void): void {
  const address = parseAddress(headers);
  if (address) current.run(address, next); else next();
}

/**
 * Published pages store full links, made at the address used that day. This points links to the public
 * bucket at the address being used now, and leaves every other link alone.
 */
export function followAddress<T>(value: T, publicBucket: string): T {
  const address = currentAddress();
  if (!address || value === null || value === undefined) return value;
  const prefix = `/${publicBucket}/`;
  return JSON.parse(JSON.stringify(value), (_key, item: unknown) => {
    if (typeof item !== 'string' || !/^https?:\/\//i.test(item)) return item;
    try {
      const url = new URL(item);
      return url.pathname.startsWith(prefix) ? `${address.origin}${url.pathname}${url.search}` : item;
    } catch { return item; }
  }) as T;
}
