// The "Provider in use" choice of the settings page (operator request 2026-12-07): which configured provider and
// model makes scene images, AI clips and the voiceover for every channel. Choosing one saves that configuration
// with "active" ticked; the database turns off the one it replaces (apply_settings), so switching is one save.

/** The fields of a provider configuration this module needs (a ProviderConfigRow from the settings query). */
export type ChoiceRow = {
  id: number; capability: string; route: string; channel_id: number | null;
  provider: string; model: string; params: Record<string, unknown>; is_active: boolean; fallback_for: number | null;
};

const PROVIDER_NAMES: Record<string, string> = { fal: "fal.ai", elevenlabs: "ElevenLabs", anthropic: "Anthropic", voyage: "Voyage AI", openai: "OpenAI" };
// Model IDs better known by another name.
const MODEL_NAMES: [RegExp, string][] = [
  [/^gemini-3-pro-image$|nano-banana-pro/, "Nano Banana Pro"],
  [/^veo-3\.1-fast-generate/, "Veo 3.1 Fast"],
  [/^veo-3\.1-generate/, "Veo 3.1"],
];
export const MODEL_NOT_SET = "set-at-setup";

/** A configuration the choice is about: the default route for all channels, no fallback, no mock. */
export function isChoice(r: ChoiceRow, capability: string): boolean {
  return r.capability === capability && r.route === "default" && r.channel_id === null && r.fallback_for === null && !r.provider.startsWith("mock");
}

/** The configurations offered. A placeholder is left out once its provider has a configuration with a model. */
export function choiceOptions(rows: ChoiceRow[], capability: string): ChoiceRow[] {
  const all = rows.filter((r) => isChoice(r, capability));
  return all
    .filter((r) => r.model !== MODEL_NOT_SET || !all.some((o) => o.provider === r.provider && o.model !== MODEL_NOT_SET))
    .sort((a, b) => a.provider.localeCompare(b.provider) || a.model.localeCompare(b.model) || a.id - b.id);
}

/** The option selected when the page opens: the one in use, else one of its provider, else the first. */
export function choiceStart(options: ChoiceRow[], inUse: ChoiceRow | undefined): number | undefined {
  return (options.find((o) => o.id === inUse?.id) ?? options.find((o) => o.provider === inUse?.provider) ?? options[0])?.id;
}

/** "ElevenLabs · gemini-3-pro-image (Nano Banana Pro)"; a placeholder model says the model is not chosen yet. */
export function choiceLabel(r: Pick<ChoiceRow, "provider" | "model">): string {
  const provider = PROVIDER_NAMES[r.provider] ?? r.provider;
  if (r.model === MODEL_NOT_SET) return `${provider} · model not set yet`;
  const known = MODEL_NAMES.find(([re]) => re.test(r.model));
  return `${provider} · ${r.model}${known ? ` (${known[1]})` : ""}`;
}

/** The provider_config change that makes `r` the one in use, or why it cannot be used yet. */
export function choiceChange(r: ChoiceRow): { changes: Record<string, unknown> } | { refuse: string } {
  if (r.model === MODEL_NOT_SET) return { refuse: "Set the model on this configuration first (below), then choose it." };
  return { changes: { id: r.id, capability: r.capability, route: r.route, channel_id: r.channel_id, provider: r.provider,
    model: r.model, params: r.params, is_active: true, fallback_for: null } };
}
