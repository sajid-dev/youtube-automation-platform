import { redirect } from "next/navigation";

// Providers, prices and quotas are tabs of the settings page; the old address opens the first of them.
export default function ProvidersPage() {
  redirect("/settings?section=providers");
}
