export type BuiltinCatalogueQuery = { category?: string; q?: string };

type BuiltinModel = {
  id: string;
  name: string;
  category: string;
  width: number;
  depth: number;
  height: number;
  maxDistanceM?: [number, number, number];
  polygonCount: number;
  tags: string[];
};

const ROOT = '/assets/studio-v4/models';
const CREATED_AT = new Date('2026-12-24T00:00:00.000Z');

/** Generated from the furniture pack by the Studio's scripts/build-asset-registry.py. Do not edit by hand. */
const MODELS: BuiltinModel[] = [
 {
  "id": "sofa",
  "name": "Three-seat sofa",
  "category": "SOFA",
  "width": 2.288,
  "depth": 0.9826,
  "height": 0.9649,
  "polygonCount": 50580,
  "tags": [
   "premium",
   "living-room"
  ]
 },
 {
  "id": "sectional_sofa",
  "name": "Sectional sofa",
  "category": "SECTIONAL_SOFA",
  "width": 2.8763,
  "depth": 1.5621,
  "height": 0.9649,
  "polygonCount": 47204,
  "tags": [
   "premium",
   "living-room"
  ]
 },
 {
  "id": "chair",
  "name": "Lounge chair",
  "category": "CHAIR",
  "width": 0.7084,
  "depth": 0.7126,
  "height": 0.7868,
  "polygonCount": 9256,
  "tags": [
   "premium",
   "living-room"
  ]
 },
 {
  "id": "accent_chair",
  "name": "Accent chair",
  "category": "ACCENT_CHAIR",
  "width": 0.722,
  "depth": 0.7431,
  "height": 0.8929,
  "polygonCount": 12768,
  "tags": [
   "premium",
   "living-room"
  ]
 },
 {
  "id": "bar_stool",
  "name": "Bar stool",
  "category": "BAR_STOOL",
  "width": 0.4185,
  "depth": 0.4209,
  "height": 1.004,
  "polygonCount": 3048,
  "tags": [
   "premium",
   "kitchen"
  ]
 },
 {
  "id": "dining_chair",
  "name": "Dining chair",
  "category": "DINING_CHAIR",
  "width": 0.4623,
  "depth": 0.5124,
  "height": 0.8444,
  "polygonCount": 5580,
  "tags": [
   "premium",
   "dining"
  ]
 },
 {
  "id": "task_chair",
  "name": "Task chair",
  "category": "TASK_CHAIR",
  "width": 0.5657,
  "depth": 0.5812,
  "height": 1.0718,
  "polygonCount": 12600,
  "tags": [
   "premium",
   "study"
  ]
 },
 {
  "id": "coffee_table",
  "name": "Coffee table",
  "category": "COFFEE_TABLE",
  "width": 1.14,
  "depth": 1.14,
  "height": 0.53,
  "polygonCount": 4592,
  "tags": [
   "premium",
   "living-room"
  ]
 },
 {
  "id": "dining_table",
  "name": "Dining table",
  "category": "DINING_TABLE",
  "width": 1.8,
  "depth": 0.95,
  "height": 0.8467,
  "polygonCount": 3088,
  "tags": [
   "premium",
   "dining"
  ]
 },
 {
  "id": "round_dining_table",
  "name": "Round dining table",
  "category": "ROUND_DINING_TABLE",
  "width": 1.3,
  "depth": 1.3,
  "height": 0.72,
  "polygonCount": 2448,
  "tags": [
   "premium",
   "dining"
  ]
 },
 {
  "id": "side_table",
  "name": "Side table",
  "category": "SIDE_TABLE",
  "width": 0.5,
  "depth": 0.5,
  "height": 0.552,
  "polygonCount": 2272,
  "tags": [
   "premium",
   "living-room"
  ]
 },
 {
  "id": "desk",
  "name": "Study desk",
  "category": "DESK_TABLE",
  "width": 1.1,
  "depth": 0.55,
  "height": 0.7332,
  "polygonCount": 1632,
  "tags": [
   "premium",
   "study"
  ]
 },
 {
  "id": "king_bed",
  "name": "King bed",
  "category": "KING_BED",
  "width": 2.0011,
  "depth": 2.1723,
  "height": 1.1287,
  "polygonCount": 102164,
  "tags": [
   "premium",
   "bedroom"
  ]
 },
 {
  "id": "bed_queen",
  "name": "Queen bed",
  "category": "BED_QUEEN",
  "width": 1.7211,
  "depth": 2.1726,
  "height": 1.1284,
  "polygonCount": 100712,
  "tags": [
   "premium",
   "bedroom"
  ]
 },
 {
  "id": "bed_single",
  "name": "Single bed",
  "category": "BED_SINGLE",
  "width": 1.0611,
  "depth": 2.1726,
  "height": 1.1284,
  "polygonCount": 91644,
  "tags": [
   "premium",
   "bedroom"
  ]
 },
 {
  "id": "wardrobe",
  "name": "Four-door wardrobe",
  "category": "WARDROBE",
  "width": 1.86,
  "depth": 0.6495,
  "height": 2.25,
  "polygonCount": 3576,
  "tags": [
   "premium",
   "bedroom"
  ]
 },
 {
  "id": "wardrobe_2door",
  "name": "Two-door wardrobe",
  "category": "WARDROBE",
  "width": 1.0,
  "depth": 0.6495,
  "height": 2.1,
  "polygonCount": 1848,
  "tags": [
   "premium",
   "bedroom"
  ]
 },
 {
  "id": "nightstand",
  "name": "Nightstand",
  "category": "CABINET_NIGHTSTAND",
  "width": 0.5,
  "depth": 0.447,
  "height": 0.5206,
  "polygonCount": 1656,
  "tags": [
   "premium",
   "bedroom"
  ]
 },
 {
  "id": "console",
  "name": "Console",
  "category": "CABINET_CONSOLE",
  "width": 1.0,
  "depth": 0.368,
  "height": 0.78,
  "polygonCount": 2748,
  "tags": [
   "premium",
   "hall"
  ]
 },
 {
  "id": "tv_unit",
  "name": "TV unit with television",
  "category": "TV_UNIT",
  "width": 2.05,
  "depth": 0.42,
  "height": 1.4297,
  "polygonCount": 11244,
  "tags": [
   "premium",
   "living-room"
  ]
 },
 {
  "id": "media_console",
  "name": "TV console",
  "category": "TV_UNIT",
  "width": 1.8,
  "depth": 0.42,
  "height": 0.7041,
  "polygonCount": 10532,
  "tags": [
   "premium",
   "living-room"
  ]
 },
 {
  "id": "kitchen_counter",
  "name": "Kitchen counter with sink and hob",
  "category": "CABINET_COUNTER",
  "width": 1.9,
  "depth": 0.64,
  "height": 1.2714,
  "polygonCount": 5788,
  "tags": [
   "premium",
   "kitchen"
  ]
 },
 {
  "id": "kitchen_counter_short",
  "name": "Short counter",
  "category": "CABINET_COUNTER",
  "width": 1.3,
  "depth": 0.64,
  "height": 0.9,
  "polygonCount": 1956,
  "tags": [
   "premium",
   "kitchen"
  ]
 },
 {
  "id": "kitchen_island",
  "name": "Kitchen island",
  "category": "KITCHEN_ISLAND",
  "width": 1.88,
  "depth": 0.99,
  "height": 1.025,
  "polygonCount": 7892,
  "tags": [
   "premium",
   "kitchen"
  ]
 },
 {
  "id": "fridge",
  "name": "Refrigerator",
  "category": "CABINET_FRIDGE",
  "width": 0.72,
  "depth": 0.746,
  "height": 1.84,
  "polygonCount": 1896,
  "tags": [
   "premium",
   "kitchen"
  ]
 },
 {
  "id": "vanity",
  "name": "Vanity with mirror",
  "category": "CABINET_VANITY",
  "width": 1.22,
  "depth": 0.539,
  "height": 1.352,
  "polygonCount": 10916,
  "tags": [
   "premium",
   "bathroom"
  ]
 },
 {
  "id": "wc",
  "name": "Toilet",
  "category": "WC",
  "width": 0.4,
  "depth": 0.6821,
  "height": 0.828,
  "polygonCount": 7124,
  "tags": [
   "premium",
   "bathroom"
  ]
 },
 {
  "id": "shower",
  "name": "Glass shower",
  "category": "SHOWER",
  "width": 0.9,
  "depth": 0.935,
  "height": 2.0,
  "polygonCount": 3100,
  "tags": [
   "premium",
   "bathroom"
  ]
 },
 {
  "id": "freestanding_tub",
  "name": "Freestanding tub",
  "category": "FREESTANDING_TUB",
  "width": 1.68,
  "depth": 0.81,
  "height": 0.897,
  "polygonCount": 4408,
  "tags": [
   "premium",
   "bathroom"
  ]
 },
 {
  "id": "plant",
  "name": "Fiddle-leaf fig",
  "category": "PLANT",
  "width": 0.5093,
  "depth": 0.5592,
  "height": 1.4628,
  "polygonCount": 7004,
  "tags": [
   "premium",
   "decor"
  ]
 },
 {
  "id": "plant_palm",
  "name": "Palm",
  "category": "PLANT",
  "width": 0.8656,
  "depth": 0.8687,
  "height": 1.5442,
  "polygonCount": 23920,
  "tags": [
   "premium",
   "decor"
  ]
 },
 {
  "id": "plant_snake",
  "name": "Snake plant",
  "category": "PLANT",
  "width": 0.6774,
  "depth": 0.7334,
  "height": 1.1333,
  "polygonCount": 6720,
  "tags": [
   "premium",
   "decor"
  ]
 },
 {
  "id": "lamp",
  "name": "Arc floor lamp",
  "category": "LAMP",
  "width": 1.02,
  "depth": 0.34,
  "height": 1.812,
  "polygonCount": 3400,
  "tags": [
   "premium",
   "lighting"
  ]
 },
 {
  "id": "floor_lamp",
  "name": "Floor lamp",
  "category": "LAMP",
  "width": 0.42,
  "depth": 0.42,
  "height": 1.61,
  "polygonCount": 1904,
  "tags": [
   "premium",
   "lighting"
  ]
 },
 {
  "id": "table_lamp",
  "name": "Table lamp",
  "category": "LAMP",
  "width": 0.33,
  "depth": 0.33,
  "height": 0.485,
  "polygonCount": 1808,
  "tags": [
   "premium",
   "lighting"
  ]
 },
 {
  "id": "pendant_light",
  "name": "Pendant light",
  "category": "PENDANT_LIGHT",
  "width": 0.53,
  "depth": 0.53,
  "height": 0.975,
  "polygonCount": 2544,
  "tags": [
   "premium",
   "lighting"
  ]
 }
];

function glb(id: string, suffix = ''): string {
  return `${ROOT}/${id}${suffix}.glb`;
}

function visual(model: BuiltinModel) {
  return {
    fit: 'UNIFORM_CONTAIN',
    coordinateSystem: 'Y_UP',
    unit: 'metre',
    lods: [
      { level: 'HIGH', url: glb(model.id), maxDistanceM: 8 },
      { level: 'MEDIUM', url: glb(model.id, '_medium'), maxDistanceM: 16 },
      { level: 'LOW', url: glb(model.id, '_low'), maxDistanceM: 100 },
    ],
    collision: {
      shape: 'BOX',
      boundsM: { width: model.width, depth: model.depth, height: model.height },
      centerM: [0, model.height / 2, 0],
    },
    castShadow: true,
    receiveShadow: true,
    tags: model.tags,
  };
}

export const BUILTIN_CATALOGUE_ASSETS = MODELS.map((model) => ({
  id: `builtin:${model.id}`,
  organizationId: null,
  name: model.name,
  category: model.category,
  glbObjectKey: glb(model.id),
  thumbnailKey: null,
  dimensionsM: { width: model.width, depth: model.depth, height: model.height },
  anchor: null,
  placementRules: null,
  polygonCount: model.polygonCount,
  textureBytes: null,
  metadata: { premium: true, localAssetId: model.id, url: glb(model.id), visual: visual(model) },
  active: true,
  createdAt: CREATED_AT,
  updatedAt: CREATED_AT,
}));

export const BUILTIN_PRODUCTS = MODELS.map((model) => ({
  id: `builtin-product:${model.id}`,
  organizationId: null,
  sku: `PREMIUM-${model.id.toUpperCase()}`,
  name: model.name,
  category: model.category,
  supplier: 'Studio Premium',
  catalogueAssetId: `builtin:${model.id}`,
  metadata: { premium: true, localAssetId: model.id },
  active: true,
  createdAt: CREATED_AT,
  updatedAt: CREATED_AT,
  variants: [{
    id: `builtin-variant:${model.id}`,
    productId: `builtin-product:${model.id}`,
    name: 'Default',
    materialId: null,
    price: null,
    currency: null,
    priceVersion: null,
    availability: 'AVAILABLE',
    metadata: { bundled: true },
    createdAt: CREATED_AT,
    updatedAt: CREATED_AT,
  }],
}));

function matches(query: BuiltinCatalogueQuery, name: string, category: string): boolean {
  if (query.category && query.category !== category) return false;
  if (query.q && !name.toLowerCase().includes(query.q.toLowerCase())) return false;
  return true;
}

export function builtinCatalogueAssets(query: BuiltinCatalogueQuery = {}) {
  return BUILTIN_CATALOGUE_ASSETS.filter((asset) => matches(query, asset.name, asset.category));
}

export function builtinProducts(query: BuiltinCatalogueQuery = {}) {
  return BUILTIN_PRODUCTS.filter((product) => matches(query, product.name, product.category));
}
