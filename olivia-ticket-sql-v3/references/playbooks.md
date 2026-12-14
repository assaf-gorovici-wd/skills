# Olivia Support Investigation Playbooks

All queries are **read-only MySQL 8** and explicitly labeled **`[applydb]`** or **`[highio]`**. Never join across the two databases: resolve IDs on one DB, then plug them into the next query.

---

## 0. Resolve Core IDs (always run first)

### Resolve company `[applydb]`
```sql
-- DB: applydb (read replica)
SELECT id, uuid, name, account_name, company_alias, status, tz_str, ats_on, workflow_on
FROM ai_companies
WHERE name LIKE '%<COMPANY_NAME>%' OR account_name LIKE '%<COMPANY_NAME>%'
LIMIT 20;
```

### Resolve candidate `[applydb]`
```sql
-- DB: applydb (read replica)
SELECT l.id AS lead_id, l.uuid, l.company_id, l.name, l.email, l.phone_number,
       l.status, l.source, l.job_loc_id, l.conversation_id, l.candidate_profile_id,
       l.unsubscribed, l.unsubscribed_email, l.is_valid, l.completed,
       l.created_at, l.updated_at, l.removed_at,
       le.job_req_id, le.job_title, le.application_id, le.ex_status,
       le.journey_stage_id, le.journey_status_id, le.journey_candidate_status
FROM ai_leads l
LEFT JOIN ai_lead_extra_data le ON le.lead_id = l.id
-- ai_leads.uuid is char(32) with no hyphens; paste the UUID as given and let REPLACE strip them
WHERE l.uuid = REPLACE('<CANDIDATE_UUID>', '-', '');
```
Always resolve `lead_id` from the candidate UUID the user pastes (e.g. `REPLACE('1d6eab5c-eae9-4a65-9dc0-b325666876f0', '-', '')`) — never compare the hyphenated UUID directly, it matches nothing. Only if no UUID is available, fall back to `company_id` + email / phone / name.
Look for: `status = 10` (REMOVED), `is_valid = 0`, `unsubscribed = 1`.

### Resolve user / recruiter `[applydb]`
```sql
-- DB: applydb (read replica)
SELECT u.id AS user_id, u.email, u.name, u.is_active,
       cu.id AS company_user_id, cu.status, cu.role, cu.tz_str, cu.calendar_vendor, cu.deactivated_at
FROM authtools_user u
JOIN ai_company_users cu ON cu.user_id = u.id
WHERE cu.company_id = <COMPANY_ID>
  AND (u.email = '<USER_EMAIL>' OR u.name LIKE '%<USER_NAME>%');
```

---

## 1. Messages Not Sent / Not Delivered / Missing

1. **Transcript & channel status `[highio]`** (uses `<LEAD_ID>` from Step 0):
```sql
-- DB: highio (read replica)
SELECT m.id AS message_id, m.created_at, m.delivery_type, m.status, m.msg_type,
       m.from_who, m.use_ai, m.sid,
       LEFT(m.qtext, 200) AS qtext_preview, LEFT(m.answer_text, 200) AS answer_preview,
       me.sms_delivery_status, me.whatsapp_delivery_status, me.email_delivery_status,
       me.facebook_delivery_status, me.wechat_delivery_status, me.response_delivery_type
FROM ai_messages m
LEFT JOIN ai_message_extra_data me ON me.message_id = m.id
WHERE m.lead_id = <LEAD_ID>
  AND m.created_at BETWEEN '<START_UTC>' AND '<END_UTC>'
ORDER BY m.created_at DESC
LIMIT 50;
```
Decode `status` (and every `*_delivery_status`): `0`=QUEUED, `1`=SENT, `2`=DELIVERED, `3`=UNDELIVERED, `4`=FAILED, `5`=REJECTED, `6`=READ, `7`=PENDING, `8`=OPENED. `delivery_type`: `1`=SMS, `2`=WEB, `4`=WHATSAPP, `5`=EMAIL, `101`=MULTIPLE_CHANNELS.
**Multi-channel trap:** when `delivery_type = 101`, `m.status` is always `2` (DELIVERED) — judge delivery only from the `*_delivery_status` columns (`NULL` = not sent on that channel).

2. **Delivery errors `[applydb]`** (uses `<MESSAGE_IDS>` from Query 1):
```sql
-- DB: applydb (read replica)
SELECT message_id, delivery_type, error_type, sender_service_type, error_code, created_at
FROM ai_message_delivery_errors
WHERE message_id IN (<MESSAGE_IDS>)
ORDER BY created_at DESC;
```
Decode `error_type`: `0`=UNKNOWN, `1`=TECHNICAL, `2`=UNSUBSCRIBED, `3`=INVALID_PHONE, `4`=BLACKLIST, `5`=NO_REGION_PERM, `6`=OUTGOING_DISABLED, `7`=INVALID_EMAIL, `8`=EMAIL_BLOCKED_BY_RECIPIENT, `9`=EMAIL_PREVIOUSLY_SUPPRESSED, `10`=EMAIL_UNABLE_TO_SEND, `11`=EMAIL_UNSUBSCRIBED. `sender_service_type`: `1`=TWILIO, `2`=SENDGRID.

3. **Raw SMS/WhatsApp provider log `[highio]`** (optional, when `sid` is present or SMS never reached `ai_messages`):
```sql
-- DB: highio (read replica)
SELECT message_sid, direction, phone_app_type, from_number, to_number, num_segments, to_country, created_at
FROM ai_phone_app_message_logs
WHERE company_id = <COMPANY_ID>
  AND (to_number LIKE '%<LAST_10_DIGITS>%' OR from_number LIKE '%<LAST_10_DIGITS>%')
  AND created_at BETWEEN '<START_UTC>' AND '<END_UTC>'
ORDER BY created_at DESC
LIMIT 50;
```
Decode `direction`: `1`=INBOUND, `2`=OUTBOUND, `3`=SMART_ENCODED_OUTBOUND. `phone_app_type`: `1`=SMS, `2`=WHATSAPP.

---

## 2. Opt-Out / Unsubscribe / Consent

All opt-out tables live on **`[applydb]`**:
```sql
-- DB: applydb (read replica) — candidate opt-out preferences
SELECT candidate_id, contact_channel, contact_info, candidate_unsubscribed_at, unsubscribed_by
FROM ai_candidate_unsubscribed_preferences
WHERE company_id = <COMPANY_ID> AND candidate_id = <LEAD_ID>;

-- DB: applydb (read replica) — phone-level & global email unsubscribes
SELECT candidate_number, recruiter_number
FROM ai_phone_unsubscribtions
WHERE candidate_number LIKE '%<LAST_10_DIGITS>%';

SELECT email, created_at
FROM ai_email_unsubscribed
WHERE email = '<EMAIL>';

-- DB: applydb (read replica) — communication preference change history
SELECT lead_id, action_type, target, data_changed, created_at
FROM ai_tracking_candidate_comm_pref_action
WHERE lead_id = <LEAD_ID>
ORDER BY created_at DESC
LIMIT 20;
```
Decode `unsubscribed_by` bitmask: `2`=CANDIDATE_CHAT, `4`=RECRUITER, `8`=PREF_LINK, `16`=REPEATED_SMS_FAILURE.
Decode `contact_channel`: `1`=EMAIL, `2`=PHONE (SMS), `5`=WHATSAPP, `6`=FACEBOOK, `7`=WECHAT — **not** the `delivery_type` numbering.
Decode comm-pref `action_type`: `3`=UNSUBSCRIBE, `4`=RESUBSCRIBE (others are preference edits); `target`: `1`=SMS, `2`=EMAIL, `3`=WHATSAPP.
Also check `ai_leads.unsubscribed` / `unsubscribed_email` from Step 0. `ai_leads.opt_in_status` uses `OptInStatus` (e.g. `9`=SCHED_REQUEST_SMS_REFUSED, `14`=WHATSAPP_REFUSED), not the shortcode 0–4 enum.

---

## 3. Interview Scheduling / Reminders / Events

1. **Interview records `[applydb]`**:
```sql
-- DB: applydb (read replica) — modern interview history
SELECT i.id AS itv_id, i.itv_name, i.itv_status, i.itv_kind, i.scheduled_by_bot, i.created_at,
       d.id AS detail_id, d.itv_order, d.itv_detail_status, d.start_at, d.end_at,
       d.canceled_at, d.canceled_by, d.expired_at, d.interview_type, d.interview_duration
FROM ai_itv i
LEFT JOIN ai_itv_detail d ON d.itv_id = i.id
WHERE i.lead_id = <LEAD_ID>
ORDER BY i.created_at DESC, d.itv_order ASC
LIMIT 30;

-- DB: applydb (read replica) — flat interview rows & reminders
SELECT id, user_id, scheduled_at, interview_duration, interview_type, status, sub_itv_id, created_at
FROM ai_interviews
WHERE company_id = <COMPANY_ID> AND candidate_id = <LEAD_ID>
ORDER BY created_at DESC
LIMIT 20;

SELECT id, type, user_id, send_at, event_id, sub_itv_id, meta
FROM ai_reminders
WHERE company_id = <COMPANY_ID> AND candidate_id = <LEAD_ID>
ORDER BY send_at DESC
LIMIT 20;
```
Decode `itv_status` / `itv_detail_status`: `1`=PENDING, `2`=CANCELLED, `3`=EXPIRED, `4`=SCHEDULED, `5`=IN_PROGRESS, `6`=COMPLETED, `7`=CANCELLED_BY_RESCHEDULE, `8`–`10`=*_HAS_FEEDBACK. `ai_interviews.status`: `1`=ACTIVE, `2`=PAST, `3`=CANCELED, `4`=RESCHEDULED, `5`=UPDATED, `6`=PENDING_RESCHEDULE. Reminder `type`: `1`=REMINDER_INTERVIEW, `3`=PICK_TIME, `4`=USER_UNRESPONSIVE, `10`=EVENT, `15`=EVENT_RSVP.

2. **Scheduling action log `[highio]`**:
```sql
-- DB: highio (read replica)
SELECT id, created_at, module, action, done_by, user_id, interview_id, scheduled_at, stage_status_id, event_id
FROM ai_logging_schedule
WHERE company_id = <COMPANY_ID> AND candidate_id = <LEAD_ID>
ORDER BY created_at DESC
LIMIT 50;
```

3. **Event registrations `[applydb]`** (if hiring event):
```sql
-- DB: applydb (read replica)
SELECT ec.event_id, e.name, e.status AS event_status, e.start_dt, e.end_dt, e.tz_str,
       ec.status AS reg_status, ec.is_latest, ec.source
FROM ai_event_candidates ec
JOIN ai_events e ON e.id = ec.event_id
WHERE ec.lead_id = <LEAD_ID>
ORDER BY ec.id DESC
LIMIT 20;
```
Decode `event_status`: `0`=ACTIVATE, `1`=CANCELLED. `reg_status`: `0`=SCHEDULED, `1`=PENDING, `3`=CANCELED, `4`=REQUEST_CANCELED, `5`=CANCEL_CONFIRM, `6`=PAST, `7`=EXPIRED. `source`: `1`=EVENT, `2`=JOB, `3`=CARE.

---

## 4. Candidate Status / Journey Not Moving or Wrong

1. **Status history `[highio]`** (note the column name `candidate_id_id`):
```sql
-- DB: highio (read replica)
SELECT id, created_at, journey_id, stage_status_id, status_text,
       old_status_id, old_status_name, user_id, move_by_action_id, reason_type, metadata
FROM ai_lead_journey_progresses
WHERE candidate_id_id = <LEAD_ID>
ORDER BY created_at DESC
LIMIT 50;
```
`user_id = 0` means automatic transition; `user_id > 0` means manual (resolve in `authtools_user` on `applydb`).

2. **Journey stages & statuses `[applydb]`** (uses `<JOURNEY_ID>` from Query 1):
```sql
-- DB: applydb (read replica)
SELECT j.id AS journey_id, j.name AS journey_name, j.status AS journey_status,
       js.id AS stage_id, js.stage_name, js.order_number,
       ss.id AS stage_status_id, ss.name AS status_name, ss.order_number AS status_order,
       ss.allow_manual, ss.platform_status_key
FROM ai_candidate_journeys j
JOIN ai_journey_stages js ON js.journey_id = j.id
JOIN ai_stage_statuses ss ON ss.stage_id = js.id
WHERE j.id = <JOURNEY_ID>
ORDER BY js.order_number, ss.order_number;
```
Decode `journey_status`: `0`=DRAFT, `1`=PUBLISHED, `2`=UNPUBLISHED_CHANGE, `5`=DELETED.

3. **General activity log `[highio]`** (`module` is a string: `'JOURNEY'`, `'SCHEDULE'`, `'CANDIDATE'`, `'ATS'`, `'JOB'` — add `AND module = '<MODULE>'` to narrow):
```sql
-- DB: highio (read replica)
SELECT id, created_at, module, action, user_id, done_by, job_id, job_req_id, meta
FROM ai_logging
WHERE company_id = <COMPANY_ID> AND candidate_id = <LEAD_ID>
  AND created_at BETWEEN '<START_UTC>' AND '<END_UTC>'
ORDER BY created_at DESC
LIMIT 50;
```

---

## 5. Workflow Did Not Fire / Fired Wrongly

1. **Workflow execution log `[highio]`**:
```sql
-- DB: highio (read replica)
SELECT id, created_at, updated_at, workflow_id, task_id, instruction_set,
       action_id, action_type, execute_order, status, status_message, is_scheduled, job_req_id
FROM ai_workflow_instructions
WHERE candidate_id = <LEAD_ID>
ORDER BY created_at DESC
LIMIT 50;
```
Decode `status`: `0`=WAITING, `1`=RUNNING, `2`=SUCCESS, `3`=ABORT, `4`=ERROR, `5`=DB_ERROR, `6`=WAITING_IN_QUEUE, `7`=LOGGING_DATA, `8`=ABORT_DUE_TO_DEACTIVATE, `9`=WAITING_IN_WORKFLOW_QUEUE, `10`=WAITING_OPT_IN, `11`=ABORT_SAME_TASK, `12`=LOG_OPT_IN, `13`=EVENT_WAITING, `14`=JOB_WAITING, `15`=HAVE_NOT_EXECUTED, `16`=SPLIT_QUEUE. Read `status_message` for the abort/error reason.

2. **Workflow definitions & queue `[applydb]`** (uses `<WORKFLOW_IDS>` / `<INSTRUCTION_SETS>` from Query 1):
```sql
-- DB: applydb (read replica)
SELECT id, name, status, workflow_type, candidate_journey_id, base_id, publish_at
FROM ai_workflows
WHERE company_id = <COMPANY_ID> AND id IN (<WORKFLOW_IDS>);

SELECT instruction_set, status, next_run_at
FROM ai_sys_queue_workflows
WHERE instruction_set IN (<INSTRUCTION_SETS>);
```
Decode workflow `status`: `0`=INACTIVE/draft, `1`=ACTIVE, `2`=UNPUBLISH_CHANGE, `5`=DELETED, `6`=ARCHIVED; `base_id IS NULL` = base row, `base_id > 0` = published copy. Queue `status`: `1`=PENDING, `2`=EXECUTING, `3`=LP_PENDING, `9`=ERROR.

---

## 6. Job / Location Not Showing or Wrong

1. **Job, live job, and location `[applydb]`**:
```sql
-- DB: applydb (read replica)
SELECT id, name, job_req_id, requisition_id, status, base_id, publish_at, updated_at
FROM ai_jobs
WHERE company_id = <COMPANY_ID>
  AND (job_req_id = '<JOB_REQ_ID>' OR requisition_id = '<REQ_ID>' OR name LIKE '%<JOB_TITLE>%')
ORDER BY base_id DESC, updated_at DESC
LIMIT 20;

SELECT lj.id, lj.job_id, lj.job_loc_id, lj.job_req_id, lj.status, lj.is_enabled,
       lj.opened_at, lj.closed_at, lj.sync_status,
       jl.name AS loc_name, jl.job_loc_code, jl.status AS loc_status, jl.is_active, jl.is_deleted
FROM ai_live_jobs lj
LEFT JOIN ai_job_locs jl ON jl.id = lj.job_loc_id
WHERE lj.company_id = <COMPANY_ID> AND lj.job_req_id = '<JOB_REQ_ID>'
LIMIT 50;
```
2. **Candidate's applied jobs `[applydb]`**:
```sql
-- DB: applydb (read replica)
SELECT id, job_id, job_req_id, requisition_id, job_loc_id, job_title, is_valid, created_at
FROM ai_applied_jobs
WHERE company_id = <COMPANY_ID> AND lead_id = <LEAD_ID>
ORDER BY created_at DESC;
```
3. **Job action history `[highio]`**:
```sql
-- DB: highio (read replica)
SELECT id, created_at, module, action, done_by, user_id, job_id, job_req_id, job_loc_id, job_status, meta
FROM ai_job_actions
WHERE company_id = <COMPANY_ID> AND job_req_id = '<JOB_REQ_ID>'
ORDER BY created_at DESC
LIMIT 50;
```
Note: `module` / `action` / `done_by` here are smallint codes (unlike `ai_logging`) — don't filter by string.
Decode `ai_live_jobs.status`: `1`=ENABLED, `2`=DISABLED, `3`=LOCATION_DELETED, `4`=PENDING_POST_JOB; `sync_status`: `1`=PENDING_UPDATE, `2`=UPDATED. `ai_jobs.status`: `0`=DRAFT, `1`=PUBLISHED, `2`=UNPUBLISH_CHANGE, `4`=ARCHIVED, `5`=DELETED, `6`=PUBLISHED_NEEDS_REVIEW.

---

## 7. ATS Integration Not Syncing

All four queries run on **`[applydb]`**:
```sql
-- DB: applydb (read replica) — company ATS config
SELECT id, ats_system, is_active, send_type, ats_post_type, is_disable_auto_post_ats, created_at
FROM ai_ats_integrations
WHERE company_id = <COMPANY_ID>;

-- DB: applydb (read replica) — internal <-> external ID mapping (id_type: 0=CANDIDATE, 1=USER, 2=LOCATION)
SELECT oid, id_type, ex_id_1, ex_id_2, ex_id_3, ex_source, integration_type
FROM ai_external_map_ids
WHERE company_id = <COMPANY_ID> AND oid = <LEAD_ID> AND id_type = 0;

-- DB: applydb (read replica) — outbound API / error logs
SELECT id, created_at, api_type, request_time, LEFT(error_string, 500) AS error_preview, LEFT(input_data, 300) AS input_preview
FROM ai_external_requests
WHERE company_id = <COMPANY_ID> AND lead_id = <LEAD_ID>
ORDER BY created_at DESC
LIMIT 30;

-- DB: applydb (read replica) — external status history
SELECT lead_id, ex_status_id, ex_status_text, created_at, updated_at
FROM ai_candidate_external_status_history
WHERE lead_id = <LEAD_ID>
ORDER BY updated_at DESC
LIMIT 20;
```
Decode `send_type`: `0`=NONE, `1`=ALL_CANDIDATES, `2`=NEW_CANDIDATES; `ats_post_type`: `0`=INCOMPLETE, `1`=COMPLETE; `ats_system`: `6`=ICIMS, `10`=SMARTRECRUITERS, `13`=SUCCESSFACTORS, `22`=WORKDAY, `33`=LEVER, `72`=UKG. `api_type` in `ai_external_requests` is a **different** enum (`RequestLogApiTypes`), not `ats_system`.

---

## 8. "Who Changed This?" (Audit)

1. **Resolve Django content type `[applydb]`**:
```sql
-- DB: applydb (read replica)
SELECT id AS content_type_id, app_label, model
FROM django_content_type
WHERE model LIKE '%<MODEL_NAME>%';
```
2. **CRUD audit events `[highio]`** (uses `<CONTENT_TYPE_ID>` from Query 1):
```sql
-- DB: highio (read replica)
SELECT id, created_at, user_id, impersonator_id, event_type, object_id, object_repr, updated_fields
FROM ai_audit_crud
WHERE company_id = <COMPANY_ID>
  AND content_type_id = <CONTENT_TYPE_ID>
  AND object_id = '<OBJECT_ID>'
ORDER BY created_at DESC
LIMIT 50;
```
Decode `event_type`: `1`=CREATE, `2`=UPDATE, `3`=DELETE, `4`=M2M_CHANGE, `5`=M2M_CHANGE_REV, `6`=MANUAL_AUDIT (bulk update, one row for many objects). Resolve `user_id`/`impersonator_id` via `authtools_user` on **`[applydb]`**.
