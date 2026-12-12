import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { ProfileForm } from "@/components/profile-form";
import { Alert } from "@/components/ui/alert";
import { Page, PageHeader } from "@/components/ui/page";
import { countryOptions } from "@/lib/countries";
import { formatDateTime } from "@/lib/format";
import { roleLabel } from "@/lib/permissions";
import { currentViewer } from "@/server/auth";
import { getProfile } from "@/server/queries/profile";

export const metadata: Metadata = { title: "Profile" };
export const dynamic = "force-dynamic";

// The signed-in account's own details (FR-1721). Every account has one, the Operator included (a web_profiles
// row with account 'operator'). Changes go through POST /api/profile to n8n ui-users; the username is read only.
export default async function ProfilePage() {
  const viewer = await currentViewer();
  if (!viewer) redirect("/login?next=/profile");
  const profile = await getProfile(viewer.sub);
  const initial = { ...profile, display_name: viewer.admin ? profile.display_name : viewer.displayName };
  return (
    <Page>
      <PageHeader title="Profile"
        description={<>Your own details, signed in as <span className="font-medium text-foreground">{viewer.username}</span> ({roleLabel(viewer)}).
          {profile.updated_at ? <> Last saved {formatDateTime(profile.updated_at)}.</> : null}</>} />
      {viewer.admin ? (
        <Alert>
          <p>You are the Operator: your username and password come from the server&apos;s .env file (scripts/set-web-password.sh), so the
            username cannot be changed here. Your display name is the name shown for your changes in the logs.</p>
        </Alert>
      ) : null}
      <ProfileForm username={viewer.username} admin={viewer.admin} initial={initial} countries={countryOptions()}
        today={new Date().toISOString().slice(0, 10)} />
    </Page>
  );
}
