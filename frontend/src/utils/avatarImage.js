// Turns a photo the driver picked into a small square avatar, in the browser, before anything is uploaded:
// centre-cropped to a square (with optional zoom), resized to 256 x 256 and saved as JPEG (typically 15-40 KB).
// The CARA API checks the result again (type, real image bytes, size).

export const AVATAR_SIZE = 256;
export const MAX_INPUT_BYTES = 15 * 1024 * 1024; // the original photo; the uploaded avatar is far smaller
const ACCEPTED = ['image/jpeg', 'image/png', 'image/webp', 'image/gif', 'image/bmp'];
export const ACCEPT_ATTR = ACCEPTED.join(',');

export function checkFile(file) {
  if (!file) return 'No file chosen.';
  if (!ACCEPTED.includes(file.type)) return 'Choose a photo (JPEG, PNG, WebP, GIF or BMP).';
  if (file.size > MAX_INPUT_BYTES) return `That photo is ${(file.size / 1048576).toFixed(1)} MB. Choose one under 15 MB.`;
  return null;
}

export function loadImage(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => resolve({ img, url });
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error('This file could not be opened as an image.'));
    };
    img.src = url;
  });
}

// zoom 1 = the largest centred square; 2 = half of that, and so on. offsetX/offsetY in -1..1 move the crop.
export function cropToDataUrl(img, { zoom = 1, offsetX = 0, offsetY = 0 } = {}) {
  const side = Math.min(img.naturalWidth, img.naturalHeight) / zoom;
  const maxX = (img.naturalWidth - side) / 2;
  const maxY = (img.naturalHeight - side) / 2;
  const sx = maxX + offsetX * maxX;
  const sy = maxY + offsetY * maxY;
  const canvas = document.createElement('canvas');
  canvas.width = AVATAR_SIZE;
  canvas.height = AVATAR_SIZE;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#ffffff'; // transparent PNGs get a white background in JPEG
  ctx.fillRect(0, 0, AVATAR_SIZE, AVATAR_SIZE);
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(img, sx, sy, side, side, 0, 0, AVATAR_SIZE, AVATAR_SIZE);
  return canvas.toDataURL('image/jpeg', 0.86);
}
