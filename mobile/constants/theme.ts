export const colors = {
  primary: '#16834D',
  background: '#FAFCF8',
  text: '#263D31',
  primaryDark: '#105C38',
  muted: '#4C6356',
  surface: '#FFFFFF',
  border: '#DCE7DD',
  inputBorder: '#829888',
  soft: '#E6F3E9',
  danger: '#9C2B29',
  errorBackground: '#FCEDEA',
} as const;

export const spacing = {
  small: 8,
  medium: 16,
  large: 24,
  extraLarge: 40,
} as const;

export const typography = {
  title: { fontSize: 44, fontWeight: '700' },
  body: { fontSize: 20 },
} as const;
