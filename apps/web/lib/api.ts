import { config } from "./config";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function apiFetch<T>(
  path: string,
  accessToken: string | null,
  init?: { method?: string; body?: unknown }
): Promise<T> {
  if (!accessToken) {
    throw new ApiError(401, "Not signed in");
  }

  const response = await fetch(`${config.apiBaseUrl}${path}`, {
    method: init?.method ?? "GET",
    headers: {
      Authorization: `Bearer ${accessToken}`,
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
    },
    body: init?.body ? JSON.stringify(init.body) : undefined,
  });

  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = body.detail ?? detail;
    } catch {
      // response body wasn't JSON — keep statusText
    }
    throw new ApiError(response.status, typeof detail === "string" ? detail : JSON.stringify(detail));
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}

export interface ClientRelationship {
  client_id: string;
  assignment_type: string;
  manager_scope: string | null;
}

export interface Me {
  user_id: string;
  email: string;
  display_name: string;
  is_portal_admin: boolean;
  client_relationships: ClientRelationship[];
  visible_client_count: number;
  visible_employee_count: number;
}

export interface Announcement {
  id: string;
  title: string;
  subtitle: string;
  cta_label: string;
  cta_url: string;
  image_url: string;
  display_area: string;
}

export interface Dashboard {
  hero: Announcement[];
  news: Announcement[];
}

export interface StaffListItem {
  employee_id: string;
  display_name: string;
  job_title: string;
  status: string;
  client_id: string | null;
  client_name: string | null;
}

export interface StaffDetail extends StaffListItem {
  first_name: string;
  last_name: string;
  work_email: string;
  photo_url: string;
  work_pattern: string;
  public_holiday_calendar: string;
}

export interface LeaveBalance {
  leave_type_name: string;
  as_of_date: string;
  balance: number;
  used_year_to_date: number;
  units: string;
}

export interface LeaveRequestItem {
  leave_type_name: string;
  bamboo_request_id: string;
  status: string;
  start_date: string;
  end_date: string;
  amount: number;
  units: string;
}

export interface AdminUser {
  id: string;
  email: string;
  display_name: string;
  is_portal_admin: boolean;
  is_active: boolean;
}

export interface AdminClient {
  id: string;
  name: string;
  is_active: boolean;
}

export interface Relationship {
  id: string;
  user_id: string;
  user_email: string;
  client_id: string;
  client_name: string;
  assignment_type: string;
  manager_scope: string | null;
  status: string;
  revoked_at: string | null;
}

export interface AuditEvent {
  id: string;
  actor_user_id: string;
  action: string;
  correlation_id: string;
  target_type: string;
  target_id: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface SyncRun {
  id: string;
  correlation_id: string;
  status: string;
  mode: string;
  started_at: string;
  completed_at: string | null;
  step_results: Record<string, unknown>;
  sanitized_error: string;
}

export const api = {
  getMe: (token: string | null) => apiFetch<Me>("/api/v1/me", token),
  getDashboard: (token: string | null) => apiFetch<Dashboard>("/api/v1/dashboard", token),
  listStaff: (token: string | null, clientId?: string) =>
    apiFetch<StaffListItem[]>(`/api/v1/staff${clientId ? `?client_id=${clientId}` : ""}`, token),
  getStaffDetail: (token: string | null, employeeId: string) =>
    apiFetch<StaffDetail>(`/api/v1/staff/${employeeId}`, token),
  getLeaveBalances: (token: string | null, employeeId: string) =>
    apiFetch<LeaveBalance[]>(`/api/v1/staff/${employeeId}/leave-balances`, token),
  getLeaveRequests: (token: string | null, employeeId: string) =>
    apiFetch<LeaveRequestItem[]>(`/api/v1/staff/${employeeId}/leave-requests`, token),

  listAdminUsers: (token: string | null) => apiFetch<AdminUser[]>("/api/v1/admin/users", token),
  listAdminClients: (token: string | null) => apiFetch<AdminClient[]>("/api/v1/admin/clients", token),
  listRelationships: (token: string | null) => apiFetch<Relationship[]>("/api/v1/admin/relationships", token),
  grantRelationship: (
    token: string | null,
    body: { user_id: string; client_id: string; assignment_type: string; manager_scope?: string | null }
  ) => apiFetch<Relationship>("/api/v1/admin/user-client-assignments", token, { method: "POST", body }),
  revokeRelationship: (token: string | null, id: string) =>
    apiFetch<Relationship>(`/api/v1/admin/user-client-assignments/${id}`, token, {
      method: "PATCH",
      body: { status: "REVOKED" },
    }),
  listAuditEvents: (token: string | null) => apiFetch<AuditEvent[]>("/api/v1/admin/audit-events", token),
  listSyncRuns: (token: string | null) => apiFetch<SyncRun[]>("/api/v1/admin/sync-runs", token),
  startViewAs: (token: string | null, targetUserId: string, reason: string) =>
    apiFetch<{ id: string }>("/api/v1/admin/view-as", token, {
      method: "POST",
      body: { target_user_id: targetUserId, reason },
    }),
  endViewAs: (token: string | null, sessionId: string) =>
    apiFetch<void>(`/api/v1/admin/view-as/${sessionId}`, token, { method: "DELETE" }),
};
