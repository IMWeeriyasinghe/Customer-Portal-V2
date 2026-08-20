# External API & Field Inventory

**Purpose:** Complete inventory of every external API this backend calls, and the exact fields extracted/sent for each, as evidence for the synchronization ownership matrix required by `CLAUDE.md`.

**Date produced:** 2026-08-20
**Evidence type:** Proven by current code (read-only source inspection of `app/*.py`).

**Note:** `app/config.py` and `app/utils.py` are empty (0 bytes). Each sync module inlines its own `BAMBOO_*` / `DATAVERSE_*` environment variables and its own Dataverse GET/POST/PATCH/DELETE helpers rather than sharing a common client.

Three external services are called:

1. BambooHR REST API v1
2. Microsoft Dataverse Web API (OData v9.2)
3. Microsoft Graph API v1.0

Auth to Dataverse and Graph is via Azure AD client-credentials (MSAL, or raw `requests.post` to `login.microsoftonline.com/{tenant}/oauth2/v2.0/token`). BambooHR uses HTTP Basic Auth (`BAMBOO_API_KEY`, `"x"`).

---

## 1. BambooHR API

| Endpoint | Method | Used in | Fields extracted / sent |
|---|---|---|---|
| `/employees` | GET | `app/sync_employees.py :: fetch_bamboo_list_employees_all` | `employeeId`/`id`, `firstName`, `lastName`, `preferredName`, `jobTitleName`/`jobTitle`, `status`, `photoUrl`, `workEmail`, `department`, `location`, `mobilePhone`, `4561` (Client Name) |
| `/employees` (full population, incl. inactive, cursor-paginated) | GET | `app/sync_employee_client_assignments.py :: BambooClient.get_full_employee_status_index` | `id`/`employeeId`, `firstName`, `lastName`, `workEmail`, `status` |
| `/employees/{employeeId}` | GET | `app/sync_employees.py :: fetch_bamboo_supervisor_eid` (used by `app/supervisor_eid_sync.py`) | `supervisorEId` |
| `/employees/{employeeId}` | GET | `app/sync_employee_client_assignments.py :: BambooClient.get_employee_fields` | `firstName, lastName, preferredName, workEmail, jobTitle, department, division, location, status, hireDate, dateOfBirth, reportsTo` + custom field IDs `3, 4, 6, 15, 17, 18, 91, 1355, 387` |
| `/employees/directory` | GET | `app/sync_employees.py :: fetch_bamboo_directory`, `app/sync_employee_client_assignments.py :: BambooClient.get_directory`, `app/sync_clients.py :: fetch_bamboo_active_employee_ids` | `id`, `displayName`, `firstName`, `lastName`, `preferredName`, `jobTitle`, `mobilePhone`, `workEmail`, `location`, `supervisor`, `photoUploaded`, `photoUrl`, `canUploadPhoto` |
| `/reports/custom` (`format=JSON`) | POST | `app/sync_employees.py :: fetch_bamboo_custom_report` | `id`, `15`(workEmail), `1`(firstName), `2`(lastName), `387`(status), `6`(DOB), `3`(hireDate), `4`(department), `17`(jobTitle), `18`(location), `13`(mobilePhone), `1358`(preferredName), `4561`(Client Name), `4562`(Public Holiday Calendar), `4589`(Manager Name), `4590`(Manager Email), `4591`(Work Pattern), plus `BAMBOO_REPORT_EXTRA_FIELDS` |
| `/reports/custom` | POST | `app/sync_clients.py :: fetch_bamboo_client_report` (legacy path, not called from `main()`) | employee id, `387`(status), `4561`(Client Name), `15`(workEmail), optional client code, `customAustralianWorkingDaysandHours`(Manager Name), `customManagerEmail`, `customManagerPhoneNumber`, `4562`, `4588`, `4589` |
| `/reports/custom` | POST | `app/sync_leave_balances.py :: fetch_bamboo_leave_balance_report` | `employeeNumber`, `workEmail`, `firstName`, `lastName`, `status`, `4561`(Client Name); Leave fields `4535.1–.8` (accrued/policy/available/taken/scheduled/adjustments/current/effective date); TOIL fields `4526.1–.8`; Leave (US) fields `4608.0–.8` |
| `/employees/{employeeId}/tables/customWorkPattern` ("Client Details" table — authoritative current-client source) | GET | `app/sync_employee_client_assignments.py :: BambooClient.get_client_details_table`, `app/sync_clients.py :: fetch_bamboo_client_details_rows` | `id` (row id), `customClientName`/`4561` (client name), `customAustralianWorkingDaysandHours`/`4562` (manager name), `customManagerPhoneNumber`/`4588` (manager phone), `customManagerEmail`/`4589` (manager email), `customWorkPattern1`/`4590` (work pattern), `customPublicHolidayCalendar`/`4591` (public holiday calendar) |
| `/employees/{employeeId}/tables/jobInfo` | GET | `app/sync_employee_client_assignments.py :: BambooClient.get_job_info` | `id`, `department`, `division`, `location`, `jobTitle`, `date`/`startDate` |
| `/meta/time_off/types` | GET | `app/sync_leave_types.py :: fetch_bamboo_time_off_types` | `id`/`timeOffTypeId`/`typeId`, `name`/`displayName`/`label`, `units`/`unit`, `color`/`colour`, `icon`, `defaultHours`/`default_hours`/`defaultHoursJson` |
| `/time_off/requests?start=YYYY-01-01&end=YYYY-12-31` | GET | `app/sync_time_off_requests.py :: fetch_bamboo_time_off_requests` / `parse_bamboo_time_off_request` | `id`/`requestId`/`bambooRequestId`, `employeeId`/`employee.id`/`employee.employeeId`, `type.id`/`leaveTypeId`/`timeOffTypeId`/`bambooLeaveTypeId`, `status.status`/`status`/`requestStatus`, `amount.amount`/`amount`, `amount.unit`/`amountUnit`/`unit`, `start`/`startDate`, `end`/`endDate`, `created`/`createdDate`/`requestedOn`/`requestCreated`, `lastChanged`/`status.lastChanged`/`lastChangedDate`, `actions` (dict), `dates` (dict), `notes.employee`/`notesEmployee`/`employeeNote` |

---

## 2. Microsoft Dataverse Web API (OData v9.2)

Generic verbs used throughout: `GET/POST/PATCH/DELETE {DATAVERSE_URL}/api/data/{version}/{entity_set}`, plus `EntityDefinitions` metadata queries (`$select=LogicalName,EntitySetName,SchemaName`, `PrimaryIdAttribute`, `/Attributes?$select=LogicalName`) used for schema-presence checks before optional-field writes.

### `ds_bambooemployeedirectories` (logical name `ds_bambooemployeedirectory`)
- **Files:** `sync_employees.py`, `sync_time_off_requests.py`, `sync_leave_balances.py`, `supervisor_eid_sync.py`, `portal_access_reconciliation.py`
- **Read:** `ds_bambooemployeedirectoryid`, `ds_employeeid`, `ds_workemail`, `ds_clientname`, `_ds_clientlookup_value`, `ds_supervisoreid`, `ds_displayname`, `_ds_dijibp_value`, optional `ds_employeestatus`
- **Write:** employee upsert fields — `ds_employeeid`, `ds_workemail`, `ds_clientname`, `ds_ClientLookup@odata.bind`, display name/job title/department/location/mobile phone/DOB/hire date/status/supervisor/photo fields; `ds_supervisoreid` (written by `supervisor_eid_sync.py`)

### `ds_clientdirectories` (logical name `ds_clientdirectory`)
- **Files:** `sync_employees.py`, `sync_clients.py`, `sync_leave_balances.py`
- **Read:** `ds_clientdirectoryid` (pk), `ds_clientname`, `ds_clientnamenormalized`, `ds_clientcode`, `ds_clientsequence` (read-only autonumber), `ds_alloweddomains`, `ds_status`, `ds_clientmanagername`, `ds_clientmanageremail`, `ds_clientmanagerphone`
- **Write:** `ds_clientname`, `ds_clientnamenormalized`, `ds_clientcode`, `ds_alloweddomains`, `ds_clientmanagername`, `ds_clientmanageremail`, `ds_clientmanagerphone`, `ds_status`. **Never writes `ds_clientsequence`.**

### `ds_bambooemployeeclientassignments` (logical name `ds_bambooemployeeclientassignment`)
- **Files:** `sync_employee_client_assignments.py`, `portal_access_reconciliation.py`
- **Read:** `ds_sourcekey`, `ds_employeeid`, `ds_clientname`, `ds_jobtitle`, `ds_bamboojobinfoid`, `ds_bambooclientdetailrowid`, `ds_clientmanagername`, `ds_clientmanageremail`, `ds_clientmanagerphone`, `ds_workpattern`, `ds_publicholidaycalendar`, `ds_clientdetailssource`, `ds_clientdetailsmatched`, `ds_iscurrent`, `ds_assignmentstartdate`, `ds_assignmentenddate`
- **Write (create/upsert):** `ds_assignmentname`, `ds_employeeid`, `ds_workemail`, `ds_clientname`, `ds_department`, `ds_division`, `ds_location`, `ds_jobtitle`, `ds_iscurrent`, `ds_allocationpercentage`, `ds_bamboojobinfoid`, `ds_sourcesystem`, `ds_sourcekey`, `ds_rawjson`, `ds_assignmentstartdate`, `ds_EmployeeLookup@odata.bind`, `ds_ClientLookup@odata.bind`; optional schema-checked fields: `ds_clientmanagername`, `ds_clientmanageremail`, `ds_clientmanagerphone`, `ds_workpattern`, `ds_publicholidaycalendar`, `ds_clientdetailssource`, `ds_clientdetailsmatched`, `ds_bambooclientdetailrowid`
- **Write (close-out):** `ds_iscurrent=False`, `ds_assignmentenddate`
- **Read (client-manager assignments):** `ds_bambooemployeeclientassignmentid`, `ds_clientname`, `ds_clientmanagername`, `ds_clientmanageremail`, `_ds_employeelookup_value`, `_ds_clientlookup_value` (filter `ds_iscurrent eq true and statecode eq 0`)

### `ds_leavetimeofftypeses` (logical name `ds_leavetimeofftypes`)
- **Files:** `sync_leave_types.py`, `sync_leave_balances.py`, `sync_time_off_requests.py`
- **Read:** pk, `ds_bambooleavetypeid`, `ds_name`, `ds_units`
- **Write:** `ds_bambooleavetypeid`, `ds_name`, `ds_units`, `ds_color`, `ds_icon`, `ds_defaulthoursjson`, `ds_lastrefreshedon`, `ds_rawjson`, `ds_source`

### `ds_leavebalancesnapshots` (logical name `ds_leavebalancesnapshot`)
- **File:** `sync_leave_balances.py`
- **Read (dedupe lookup):** pk, `ds_snapshotname`, `ds_end`, `ds_typeid`, `_ds_employee_value`
- **Write:** `ds_snapshotname`, `ds_balance`, `ds_end`, `ds_policytype`, `ds_retrievedon`, `ds_typeid`, `ds_units`, `ds_usedyeartodate`, `ds_Employee@odata.bind`, `ds_Client@odata.bind`, `ds_LeaveType@odata.bind`

### `ds_leavetimeoffrequestses` (logical name `ds_leavetimeoffrequests`)
- **File:** `sync_time_off_requests.py`
- **Read:** pk, `ds_bamboorequestid`, `ds_start`
- **Write:** `ds_bamboorequestid`, `ds_bambooleavetypeid`, `ds_status`, `ds_start`, `ds_end`, `ds_leaverequestcreated`, `ds_lastchanged`, `ds_retrievedon`, `ds_amount`, `ds_amountunit`, `ds_actionsjson`, `ds_datesjson`, `ds_notesemployee`, `ds_Employee@odata.bind`, `ds_Type@odata.bind`, `ds_Client@odata.bind`

### `adx_externalidentities`
- **File:** `graph_identity_verification.py`
- **Read:** `adx_externalidentityid`, `adx_username` (Entra Object ID), `adx_identityprovidername` (issuer), `statecode`, `_adx_contactid_value`

### `contacts`
- **Files:** `graph_identity_verification.py`, `portal_preassignment.py` (indirectly via `portal_access_reconciliation.py`)
- **Read:** `ds_verifiedloginemail`, `ds_identityverificationstatus`, `ds_identitylastcheckedon`, `ds_identityverificationreason`, `contactid`, `fullname`, `emailaddress1`, `statecode`
- **Write:** `ds_identityverificationstatus`, `ds_identitylastcheckedon`, `ds_identityverificationreason`, `ds_verifiedloginemail`

### `ds_portaluserpreassignments`
- **Files:** `portal_preassignment.py`, `portal_access_reconciliation.py`, `portal_access_pipeline.py`
- **Read:** `ds_portaluserpreassignmentid`, `ds_name`, `ds_email`, `ds_emailnormalized`, `ds_accessgranted`, `ds_status`/`ds_preassignmentstatus`, `_ds_clientlookup_value`, `createdon`, `ds_portalrole`, `ds_expiryon`, `_ds_contactlookup_value`
- **Write (create/update):** `ds_email`, `ds_emailnormalized`, `ds_portalrole`, `ds_preassignmentstatus`, `ds_accessgranted`, `ds_notes`, `ds_ContactLookup@odata.bind`, `ds_ClientLookup@odata.bind`
- **Delete:** by id, in `_delete_preassignment_rows`

### `ds_clientuserassignments`
- **File:** `portal_preassignment.py`
- **Read:** `ds_clientuserassignmentid` (filter on `_ds_displayname_value`, `_ds_clientname_value`) in `_find_existing_assignment`
- **Write:** `ds_accessid`, `ds_accessgranted`, `ds_multipleclients`, `ds_assignmenttype` (default `100000000` — Client User), `ds_DisplayName@odata.bind`, `ds_ClientName@odata.bind`

### `ds_portalroleassignments`
- **File:** `portal_access_reconciliation.py`
- **Read:** `ds_portalroleassignmentid`, `ds_status`, `ds_sourcetype`, filtered on `_ds_contact_value`, `ds_portalrole`
- **Write (create):** `ds_name`, `ds_portalrole`, `ds_status`, `ds_sourcetype`, `ds_contact@odata.bind`
- **Write (update):** `ds_status`

### Dataverse entity set summary

| Logical name | Entity set | Files |
|---|---|---|
| `ds_bambooemployeedirectory` | `ds_bambooemployeedirectories` | sync_employees.py, sync_time_off_requests.py, sync_leave_balances.py, supervisor_eid_sync.py, portal_access_reconciliation.py |
| `ds_clientdirectory` | `ds_clientdirectories` | sync_employees.py, sync_clients.py, sync_leave_balances.py, sync_time_off_requests.py, portal_preassignment.py |
| `ds_bambooemployeeclientassignment` | `ds_bambooemployeeclientassignments` | sync_employee_client_assignments.py, portal_access_reconciliation.py |
| `ds_leavetimeofftypes` | `ds_leavetimeofftypeses` | sync_leave_types.py, sync_leave_balances.py, sync_time_off_requests.py |
| `ds_leavebalancesnapshot` | `ds_leavebalancesnapshots` | sync_leave_balances.py |
| `ds_leavetimeoffrequests` | `ds_leavetimeoffrequestses` | sync_time_off_requests.py |
| `adx_externalidentity` | `adx_externalidentities` | graph_identity_verification.py |
| `contact` | `contacts` | graph_identity_verification.py, portal_preassignment.py, portal_access_reconciliation.py |
| `ds_portaluserpreassignment` | `ds_portaluserpreassignments` | portal_preassignment.py, portal_access_reconciliation.py, portal_access_pipeline.py |
| `ds_clientuserassignment` | `ds_clientuserassignments` | portal_preassignment.py |
| `ds_portalroleassignment` | `ds_portalroleassignments` | portal_access_reconciliation.py |

---

## 3. Microsoft Graph API v1.0

Auth: `POST https://login.microsoftonline.com/{GRAPH_TENANT_ID}/oauth2/v2.0/token` (client_credentials, scope `https://graph.microsoft.com/.default`). Identity verification uses a separate `GRAPH_CLIENT_ID`/`GRAPH_CLIENT_SECRET` app registration; email sending reuses the sync app's `TENANT_ID`/`CLIENT_ID`/`CLIENT_SECRET` (via MSAL).

| Endpoint | Method | Used in | Fields |
|---|---|---|---|
| `/users/{object_id}` | GET | `app/graph_identity_verification.py :: _call_graph_get_user` | `$select=id,mail,userPrincipalName,userType,otherMails,accountEnabled`; extracted in `resolve_email_from_graph_body`: `id`, `accountEnabled`, `userType`, `mail`, `userPrincipalName`, `otherMails` |
| `/users/{SYNC_EMAIL_FROM}/sendMail` | POST | `app/email_notifier.py :: send_graph_email` | Sent: `message.subject`, `message.body.contentType`/`content` (HTML), `message.toRecipients`/`ccRecipients` (from `SYNC_EMAIL_TO`/`SYNC_EMAIL_CC`), `message.attachments` (`@odata.type=#microsoft.graph.fileAttachment`, `name`, `contentType`, `contentBytes` base64 of Excel report), `saveToSentItems` |

---

## Orchestration-only files (no direct external API calls)

These wire the modules above together and do not call BambooHR, Dataverse, or Graph directly:

- `app/orchestrator.py` — calls `sync_leave_types`, `sync_clients`, `sync_employees`, `sync_assignments`, `sync_leave_balances`, `sync_time_off_requests` in sequence
- `app/sync_runner.py` — lock-file wrapper around `orchestrator.main()`; calls `email_notifier` start/success/failure functions
- `app/portal_access_pipeline.py` — calls `supervisor_eid_sync.run_supervisor_eid_reconciliation`, `portal_access_reconciliation.run_candidate_derivation_dry_run/persist_candidates/convert_approved_candidate`
- `app/portal_access_runner.py` — lock-file wrapper around `portal_access_pipeline.run_pipeline`
- `app/main.py` — FastAPI app; routes call into the modules above, no direct HTTP calls of its own

---

## Follow-up (not yet classified)

Per `CLAUDE.md`'s synchronization-ownership requirement, each field above should eventually be classified as BambooHR-owned / backend-derived / Dataverse manually managed / portal-managed / operational metadata / unknown. That classification pass has not been done here — this document is the raw field inventory it would be built from.
