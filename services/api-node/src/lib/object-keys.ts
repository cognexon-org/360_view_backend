/**
 * Private-bucket keys are signed on request, so a key typed in by a user must never be able to name
 * another organization's files. Catalogue uploads live under catalogue/{organizationId}/.
 */
export function ownsObjectKey(key: string, organizationId: string): boolean {
  if (key.includes('..') || key.includes('\\') || key.startsWith('//')) return false;
  if (key.startsWith('/assets/')) return true; // bundled with the Studio, not in the bucket
  if (/^https:\/\//i.test(key)) return true; // a supplier's own public file; nothing is signed
  return key.startsWith(`catalogue/${organizationId}/`) || key.startsWith(`org/${organizationId}/`);
}

export function foreignKeys(value: unknown, organizationId: string): string[] {
  if (typeof value === 'string') return ownsObjectKey(value, organizationId) ? [] : [value];
  if (Array.isArray(value)) return value.flatMap((entry) => foreignKeys(entry, organizationId));
  if (value && typeof value === 'object') return Object.values(value).flatMap((entry) => foreignKeys(entry, organizationId));
  return [];
}

/** Finds every storage key hidden in free-form asset metadata (LODs, urls), ignoring ordinary text. */
export function foreignMetadataKeys(metadata: unknown, organizationId: string): string[] {
  const found: string[] = [];
  const walk = (value: unknown, name = '') => {
    if (typeof value === 'string') { if (/(key|url|file|glb|path)$/i.test(name) && !ownsObjectKey(value, organizationId)) found.push(value); return; }
    if (Array.isArray(value)) { value.forEach((entry) => walk(entry, name)); return; }
    if (value && typeof value === 'object') Object.entries(value).forEach(([key, entry]) => walk(entry, key));
  };
  walk(metadata);
  return found;
}
