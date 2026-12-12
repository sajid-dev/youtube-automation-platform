// Channel names chosen for niches (FR-209). The slug rule matches channel_slug() in the database
// (migration 20261206000020) and the onboarding form, so the preview is the slug the channel gets.

/** "Kitchen Physics!" -> "kitchen-physics": lowercase letters and digits, other runs one dash, at most 50. */
export function channelSlug(name: string): string {
  return name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 50).replace(/^-+|-+$/g, "");
}

/** Why a typed name cannot be used, or null. The database checks it again (names in use, the niche's state). */
export function channelNameProblem(name: string): string | null {
  const t = name.trim();
  if (t.length === 0) return "Choose or type a channel name.";
  if (t.length > 100) return "At most 100 characters.";
  if (channelSlug(t) === "") return "Use at least one letter or digit.";
  return null;
}
