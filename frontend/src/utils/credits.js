// Credit line required by HPWREN under every FIgLib image (CC BY-NC 4.0, minimum credit line of
// https://www.hpwren.ucsd.edu/cc.html, checked on 2026-12-20).
export const HPWREN_CREDIT_TEXT = 'Data courtesy of HPWREN, University of California San Diego';
export const HPWREN_URL = 'https://www.hpwren.ucsd.edu/';

// FIgLib frames are named <unix time>_<offset from ignition, signed>.jpg (e.g. 1499546503_+00240.jpg).
export function isFigLibFrame(path) {
  if (typeof path !== 'string') return false;
  const name = path.split(/[\\/]/).pop();
  return /^\d{9,11}_[+-]\d+\.jpe?g$/i.test(name);
}
