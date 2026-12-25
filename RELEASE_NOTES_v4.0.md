# Backend 4.0.3

- Publishing a tour answers with a link the phone can open. It always said `localhost:9000`.
- "Passage" marks from the AR scan reach the designer as opening proposals. They were ignored, because the app calls them `OPEN_PASSAGE`.
- GitHub's check no longer stops at `prisma validate`, which needs an address to be set.

# Backend 4.0.2

- The start files use the newest studio they find and show which folder that is. With an older copy in the same place, such as a fresh download from GitHub, 4.0.1 could start the old studio.

# Backend 4.0.1

- **One-step start** on Windows, Mac and Linux, with one address for studio, backend, files and phone (`START-HERE.md`).
- File links follow the address people open (`LINKS_FOLLOW_REQUEST`), so phones and public links need no settings.
- **360 capture:** the server refused captures of more than 12 photos, or 24 for a full sphere, although the app takes up to 16 per ring. Ordinary phones hit this. It now accepts what the app takes.
- The render image builds on Apple Silicon Macs and ARM servers. Their Blender has no denoiser, so pictures are grainier.
- A finished render can no longer hold up the queue when Blender does not close.
- Known: if one photo of a 360 capture is completely blank, stitching uses only the phone's own angles for that room, so joins can be slightly off. That code is one of the protected panorama files and was left as it is.

# Backend 4.0

## New
- Render engine: photographs, 360 rooms, films, dollhouse, furnished plan, clay (`docs/RENDERING.md`).
- 36 modelled furniture pieces and 16 materials, shared with the Studio.
- Albums (every room in one request), live progress, cancelling, choosing which pictures a client sees.
- Plan exports to true scale: PDF, SVG, layered DXF, PNG and JPEG. `GLB_FULL` is now furnished.

## Fixed
- Server renders showed an unfurnished, grey, mirrored house on its side. 360 and depth requests returned a floor plan.
- AI renders could never be queued: the job type was missing from the database schema.
- 2D plans and exports were mirrored relative to the 3D model and the phone scan.
- Jobs longer than five minutes were cut off. Renders blocked capture processing.
- Share links showed the live draft instead of the version that was shared.

## Security
- Catalogue and material files must belong to the caller's organisation.
- The AI server address comes only from server settings, never from a request.
- Sign-in codes: 5 requests and 8 attempts per phone per 10 minutes. The general limit counts per user.

## Upgrading
- The database gains one enum value, `AI_RENDER`. Compose applies it at start with `prisma db push`.
- The vision image now uses Python 3.13 and installs Blender 5.3.1 from PyPI (about 900 MB).
- New settings are listed at the end of `.env.example`.
- Plans sketched by hand before 4.0 may need Mirror once (`docs/RENDERING.md`).
- Panorama stitching is untouched: the six files in `MODE_A_BASELINE_HASHES.sha256` are identical.
