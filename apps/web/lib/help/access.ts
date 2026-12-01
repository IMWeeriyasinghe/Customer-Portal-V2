import type { Me } from "../api";

/**
 * A key that changes whenever the effective identity or its access changes.
 * Help content is only ever shown for the key it was loaded under.
 */
export function accessIdentity(me: Me, viewAsKey: string | null): string {
  return JSON.stringify([
    me.user_id,
    me.email,
    me.viewing_as?.session_id ?? null,
    viewAsKey,
    [...(me.roles ?? [])].sort(),
    [...(me.permissions ?? [])].sort(),
    me.client_relationships.map((r) => `${r.client_id}:${r.assignment_type}:${r.manager_scope}`).sort(),
    me.client_services ?? null,
  ]);
}
