import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { UserAccess } from "@/components/user-access";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Empty, Page, PageHeader, Section } from "@/components/ui/page";
import { formatDateTime } from "@/lib/format";
import { PERMISSION_INFO, PERMISSIONS } from "@/lib/permissions";
import { currentViewer } from "@/server/auth";
import { listWebUsers } from "@/server/queries/users";

export const metadata: Metadata = { title: "Users" };
export const dynamic = "force-dynamic";

// Accounts and their permissions (FR-1719). The Operator only: anyone else gets "not found". Changes go
// through POST /api/users to n8n ui-users.
export default async function UsersPage() {
  const viewer = await currentViewer();
  if (!viewer?.admin) notFound();
  const users = await listWebUsers();
  return (
    <Page>
      <PageHeader title="Users"
        description="Accounts that signed up. A new account is a viewer: it reads every page and changes nothing. Grant tasks one by one; tasks marked AI start AI runs that cost money." />
      <Section title="Tasks" description="What each permission allows. You, the Operator, can do all of them and manage accounts.">
        <Card className="grid grid-cols-1 gap-x-6 gap-y-2 p-5 text-sm sm:grid-cols-2" data-testid="permission-list">
          {PERMISSIONS.map((p) => (
            <p key={p}><span className="font-medium">{PERMISSION_INFO[p].label}</span>{PERMISSION_INFO[p].ai ? <> <Badge tone="busy">AI</Badge></> : null}
              <span className="text-muted-foreground"> — {PERMISSION_INFO[p].detail}</span></p>
          ))}
        </Card>
      </Section>
      <Section title={`Accounts (${users.length})`}>
        {users.length === 0 ? <Empty>No account yet. Anyone who can open this site can sign up at /signup.</Empty> : (
          <div className="flex flex-col gap-3" data-testid="users">
            {users.map((u) => (
              <Card key={u.id} className="gap-3 p-5" data-user-id={u.id} data-status={u.status}>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <span className="font-medium">{u.display_name}</span>
                  <span className="text-muted-foreground">{u.username}</span>
                  {u.status === "active" ? <Badge tone="ok">active</Badge> : <Badge tone="bad">disabled</Badge>}
                  <span className="ml-auto text-xs text-muted-foreground">signed up {formatDateTime(u.created_at)}</span>
                </div>
                <UserAccess userId={u.id} permissions={u.permissions} status={u.status} />
              </Card>
            ))}
          </div>
        )}
      </Section>
    </Page>
  );
}
