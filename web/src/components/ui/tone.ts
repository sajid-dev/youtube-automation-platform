// Tinted icon chips (navigation, stat cards): a 12% wash of the tone behind an icon in the full tone.
// The tones are theme tokens (globals.css), so both themes recolour them; each passes 3:1 for icons.
export const TONE = {
  blue: "bg-info/12 text-info",
  purple: "bg-attention/12 text-attention",
  red: "bg-destructive/12 text-destructive",
  amber: "bg-warning/12 text-warning",
  green: "bg-success/12 text-success",
  teal: "bg-teal/12 text-teal",
  pink: "bg-pink/12 text-pink",
} as const;

export type Tone = keyof typeof TONE;
