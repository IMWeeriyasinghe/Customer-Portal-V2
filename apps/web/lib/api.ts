import { config } from "./config";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function apiFetch<T>(path: string, accessToken: string | null): Promise<T> {
  if (!accessToken) {
    throw new ApiError(401, "Not signed in");
  }

  const response = await fetch(`${config.apiBaseUrl}${path}`, {
    headers: { Authorization: `Bearer ${accessToken}` },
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
};
