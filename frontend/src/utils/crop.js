// Square crop of a profile photo: the largest centred square, zoomed in and moved by the user.
// zoom >= 1 shrinks the square; panX / panY in [-1, 1] move it to the image edges.
export function squareCrop(width, height, zoom = 1, panX = 0, panY = 0) {
  const side = Math.min(width, height) / Math.max(1, zoom);
  const clamp = (v) => Math.max(-1, Math.min(1, v));
  const x = (width - side) / 2 + (clamp(panX) * (width - side)) / 2;
  const y = (height - side) / 2 + (clamp(panY) * (height - side)) / 2;
  return { x, y, side };
}

export const PHOTO_MAX_BYTES = 512 * 1024; // the server refuses larger photos
export const PHOTO_SIDE = 512; // pixels of the uploaded square (the server keeps 256)

// Bytes of a base64 data URL (what the server will decode).
export function dataUrlBytes(dataUrl) {
  const base64 = dataUrl.split(',')[1] ?? '';
  const padding = base64.endsWith('==') ? 2 : base64.endsWith('=') ? 1 : 0;
  return Math.floor((base64.length * 3) / 4) - padding;
}
