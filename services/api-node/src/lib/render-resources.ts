import { prisma } from './prisma.js';
import { config } from '../config.js';
import { materialTextureContract, visualAssetContract } from './visual-registry.js';
import { ownsObjectKey } from './object-keys.js';

type Ref = { bucket: string; objectKey: string };
export type RenderResources = {
  objects: Record<string, Ref>;
  materials: Record<string, { textureSet: Record<string, Ref>; realWorldSizeM: unknown }>;
  materialNames: Record<string, string>;
};

function strings(values: unknown[]): string[] {
  return [...new Set(values.filter((value): value is string => typeof value === 'string' && value.length > 0))];
}

/** Supplier products and materials used by this design, as private files the renderer may read. */
export async function renderResources(model: unknown, organizationId: string): Promise<RenderResources> {
  const out: RenderResources = { objects: {}, materials: {}, materialNames: {} };
  const rooms = (Array.isArray((model as { rooms?: unknown })?.rooms) ? (model as { rooms: unknown[] }).rooms : []) as Array<Record<string, any>>;
  const objects = rooms.flatMap((room) => (Array.isArray(room.objects) ? room.objects : []) as Array<Record<string, any>>);
  const walls = rooms.flatMap((room) => (Array.isArray(room.walls) ? room.walls : []) as Array<Record<string, any>>);
  const assetIds = strings(objects.map((item) => item.catalogueAssetId)).filter((id) => !id.startsWith('builtin:'));
  const materialIds = strings([...objects.map((item) => item.materialId), ...walls.map((wall) => wall.materialId)]);
  const scope = { active: true, OR: [{ organizationId }, { organizationId: null }] };
  const [assets, materials] = await Promise.all([
    assetIds.length ? prisma.catalogueAsset.findMany({ where: { id: { in: assetIds }, ...scope } }) : [],
    materialIds.length ? prisma.material.findMany({ where: { id: { in: materialIds }, ...scope } }) : []
  ]);
  const usable = (key: string | undefined, shared: boolean) => Boolean(key && !/^https?:|^\//i.test(key) && (shared || ownsObjectKey(key, organizationId)));
  const assetKeys = new Map<string, string>();
  for (const asset of assets as any[]) {
    const lod = visualAssetContract(asset).lods.find((entry) => entry.level === 'HIGH');
    const key = lod?.objectKey ?? asset.glbObjectKey;
    if (usable(key, asset.organizationId === null)) assetKeys.set(asset.id, key);
  }
  for (const item of objects) {
    const key = assetKeys.get(String(item.catalogueAssetId));
    if (key && item.id) out.objects[String(item.id)] = { bucket: config.MINIO_BUCKET_PRIVATE, objectKey: key };
  }
  for (const material of materials as any[]) {
    out.materialNames[material.id] = material.name;
    const textureSet: Record<string, Ref> = {};
    for (const [channel, key] of Object.entries(materialTextureContract(material.textureSet))) {
      if (usable(key as string, material.organizationId === null)) textureSet[channel] = { bucket: config.MINIO_BUCKET_PRIVATE, objectKey: key as string };
    }
    if (Object.keys(textureSet).length) out.materials[material.id] = { textureSet, realWorldSizeM: material.realWorldSizeM };
  }
  return out;
}
