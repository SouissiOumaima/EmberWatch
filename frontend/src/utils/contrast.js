// WCAG 2.1 contrast ratio between two #rrggbb colours (used to check the Saher themes).
function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrastRatio(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

// Colours of src/styles.css, kept here so that a palette change is checked by the tests.
export const THEMES = {
  light: {
    bg: '#f7f7f4', surface: '#ffffff', 'surface-2': '#f3f4f1', text: '#121714', muted: '#5b6660',
    red: '#c40012', green: '#1f5f3f', onAccent: '#ffffff', amber: '#8a5a00',
  },
  dark: {
    bg: '#0b1730', surface: '#11203d', 'surface-2': '#162849', text: '#e9f0fb', muted: '#a3b4d0',
    red: '#e0213a', green: '#6cc6ff', onAccent: '#061427', amber: '#f2b84b',
  },
};
