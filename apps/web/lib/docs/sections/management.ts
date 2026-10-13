import { PERMISSIONS } from "../../api";
import type { DocSection } from "../types";

export const MANAGEMENT_SECTIONS: readonly DocSection[] = [
  {
    id: "management-overview",
    title: "Management Overview",
    category: "management",
    route: "/admin?tab=overview",
    applicability: { isPortalAdmin: true },
    content: [
      "The Management area is where Portal Admins and delegated roles configure access, review activity, and manage Portal content. Each tab in the ribbon covers one area - only the tabs your permissions grant appear.",
    ],
    sortOrder: 1,
  },
  {
    id: "access-relationships",
    title: "Access & Relationships",
    category: "management",
    route: "/admin?tab=access",
    applicability: { requiresAnyPermission: [PERMISSIONS.accessUsersView, PERMISSIONS.accessRelationshipsView] },
    content: [
      "Access & Relationships manages portal users and their client relationships - Client User, Client Manager (client-wide or team-scoped), and Diji CS.",
      "Changing a relationship here changes what that person can actually see the next time they sign in - this is real authorization, not display-only.",
    ],
    sortOrder: 2,
  },
  {
    id: "portal-invitations",
    title: "Portal Invitations",
    category: "management",
    route: "/admin?tab=invitations",
    applicability: { requiresAnyPermission: [PERMISSIONS.portalInvitationsManage] },
    content: [
      "Portal Invitations shows every eligible recipient and lets you send, resend, or revoke their access invitation.",
      "The Entra match column shows whether that person's email has been matched to a real Microsoft Entra identity - a match is required before an invitation can be sent, so a never-synced or unmatched person needs a directory refresh first.",
    ],
    sortOrder: 3,
  },
  {
    id: "data-explorer",
    title: "Data Explorer",
    category: "management",
    route: "/admin?tab=explorer",
    applicability: { requiresAnyPermission: [PERMISSIONS.dataExplorerView] },
    content: [
      "Data Explorer is a read-only view into the Portal's underlying tables, for troubleshooting and verification. It never offers a mutation control from this screen.",
    ],
    sortOrder: 4,
  },
];
