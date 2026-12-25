import { describe, expect, it } from 'vitest';
import { foreignKeys, foreignMetadataKeys, ownsObjectKey } from '../object-keys.js';

describe('private object keys', () => {
  it('only accepts keys inside the caller organization', () => {
    expect(ownsObjectKey('catalogue/org1/sofa.glb', 'org1')).toBe(true);
    expect(ownsObjectKey('/assets/studio-v4/models/sofa.glb', 'org1')).toBe(true);
    for (const key of ['org/org2/capture/x/photo.jpg', 'designs/their-home/renders/1.png', 'catalogue/org10/sofa.glb', 'catalogue/org1/../org2/a.glb', 'http://minio:9000/x']) expect(ownsObjectKey(key, 'org1')).toBe(false);
  });

  it('finds foreign keys hidden in texture sets and metadata', () => {
    expect(foreignKeys({ baseColor: 'catalogue/org1/a.webp', normal: 'org/org2/n.webp' }, 'org1')).toEqual(['org/org2/n.webp']);
    expect(foreignMetadataKeys({ finish: 'matt', visual: { lods: [{ objectKey: 'org/org2/a.glb' }] } }, 'org1')).toEqual(['org/org2/a.glb']);
  });
});
