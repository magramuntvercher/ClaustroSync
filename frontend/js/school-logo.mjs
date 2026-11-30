const types = {
  'image/png': bytes => bytes.length >= 8 && [137, 80, 78, 71, 13, 10, 26, 10].every((n, i) => bytes.charCodeAt(i) === n),
  'image/jpeg': bytes => bytes.startsWith('\xff\xd8\xff'),
  'image/webp': bytes => bytes.startsWith('RIFF') && bytes.slice(8, 12) === 'WEBP',
};

export const MAX_LOGO_BYTES = 512 * 1024;
const invalid = 'Selecciona un logo PNG, JPG o WEBP válido de hasta 512 KB.';

export function validSchoolLogo(logo) {
  if (typeof logo?.name !== 'string' || !logo.name.trim() || logo.name.length > 255
      || typeof logo.dataUrl !== 'string' || logo.dataUrl.length > 700000) return false;
  const match = /^data:(image\/(?:png|jpeg|webp));base64,([A-Za-z0-9+/]+={0,2})$/.exec(logo.dataUrl);
  if (!match) return false;
  try {
    const bytes = atob(match[2]);
    return bytes.length <= MAX_LOGO_BYTES && types[match[1]](bytes);
  } catch { return false; }
}

export async function decodeSchoolLogo(logo) {
  if (!validSchoolLogo(logo)) throw new Error(invalid);
  const image = new Image();
  image.src = logo.dataUrl;
  try { await image.decode(); }
  catch { throw new Error(invalid); }
  if (image.naturalWidth > 4096 || image.naturalHeight > 4096) {
    throw new Error('El logo admite hasta 4096 × 4096 píxeles.');
  }
}

export async function readSchoolLogo(file, decode = decodeSchoolLogo) {
  const extensions = { png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp' };
  const mime = file.type || extensions[file.name.split('.').at(-1).toLowerCase()];
  if (!Object.hasOwn(types, mime) || file.size > MAX_LOGO_BYTES) throw new Error(invalid);
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = '';
  for (const byte of bytes) binary += String.fromCharCode(byte);
  const logo = { name: file.name, dataUrl: `data:${mime};base64,${btoa(binary)}` };
  if (!validSchoolLogo(logo)) throw new Error(invalid);
  await decode(logo);
  return logo;
}

export const logoPreview = (config, state) =>
  state.school_logo === undefined ? config.school_logo_url : state.school_logo?.dataUrl;
