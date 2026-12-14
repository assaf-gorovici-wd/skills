# Olivia-core SQL Schema Reference

MySQL 8 (InnoDB, utf8mb4). Verified against `olivia-core/test_rc.sql` and `olivia-core/src/`.

## 1. Database Routing: `applydb` vs `highio`

Defined in `olivia-core/src/aicore/db_router/aurora_router.py` (`HighIORouter.apply_tables`). **Cross-DB joins are impossible** — resolve IDs on one DB, then query the other with `IN (...)` or `= <ID>`.

### Tables on `highio` (exact list of 18)

| Domain | Tables |
|--------|--------|
| Messages | `ai_messages`, `ai_message_extra_data`, `ai_message_note`, `ai_message_translate`, `ai_message_source_identifiers`, `ai_message_source_identifier_translates`, `ai_message_device_types`, `ai_candidate_message_reactions`, `ai_phone_app_message_logs` |
| Journey & workflow | `ai_lead_journey_progresses`, `ai_workflow_instructions` |
| Audit & logs | `ai_audit_crud`, `ai_logging`, `ai_logging_schedule`, `ai_job_actions`, `ai_user_report`, `ai_genai_requests`, `ai_candidate_timezone_detection_histories` |

Note: `ai_lead_journey_progresses`, `ai_workflow_instructions`, `ai_message_source_identifiers`, and `ai_candidate_message_reactions` are read from the `highio` writer in app code to avoid ~50ms replica lag; for support investigations the `highio` read replica is fine unless checking an event from seconds ago.

### Tables on `applydb`

**Everything else** — including `ai_companies`, `ai_leads`, `ai_lead_extra_data`, `ai_jobs`, `ai_live_jobs`, `ai_applied_jobs`, `ai_job_locs`, `ai_company_areas`, `ai_company_users`, `authtools_user`, `ai_interviews`, `ai_itv`, `ai_itv_detail`, `ai_events`, `ai_event_candidates`, `ai_message_delivery_errors`, `ai_candidate_unsubscribed_preferences`, `ai_phone_unsubscribtions`, `ai_email_unsubscribed`, `ai_ats_integrations`, `ai_external_map_ids`, `ai_external_requests`, `ai_workflows`, `ai_candidate_journeys`, `ai_journey_stages`, `ai_stage_statuses`, `django_content_type`.

---

## 2. Multi-Tenancy (`applydb`)

- **`ai_companies`**: `id`, `uuid` (char 32, no dashes), `name`, `account_name`, `brand_name`, `company_alias`, `tz_str`, `parent_organization`, `created_at`, `updated_at`, feature flags (`ats_on`, `workflow_on`, `gdpr_on`, `whatsapp_on`, `event_on`, `campaign_on`, `candidate_journey_on`).
  - `status`: `1`=ACTIVE, `2`=PENDING, `3`=INACTIVE, `4`=DELETED.
- **`ai_job_locs`** (stores / sites): `id`, `uuid`, `company_id`, `name`, `job_loc_code` (store #), `addr_1`, `zip_code`, `time_zone`, `status` (`0`=DEACTIVATED, `1`=ACTIVE, `2`=DELETED), `is_active`, `is_deleted`, `deleted_at`, `is_remote`, `unassigned`.
- **`ai_company_areas`** (regions → locations): `id`, `company_id`, `job_loc_id`, `name`, `type` (`0`=AREA, `1`=REMOTE, `2`=LOCATION, `3`=UNASSIGNED), `parent_id`, `external_area_id`, `` `order` ``.
- **`ai_company_groups`**: `id`, `company_id`, `name`, `external_id`, `journey_id`, `delete_flag`.
- **`company_id`** scopes ~512 tables (`int unsigned`, usually no DB FK, defaults to `0`).

---

## 3. Core Tables by Domain

### Candidates (`applydb`)

- **`ai_leads`**:
  - Identity: `id`, `uuid`, `company_id`, `name`, `email`, `phone_number`, `phone_country_cd`, `candidate_profile_id`.
  - Links: `job_loc_id`, `group_id`, `conversation_id`, `interview_jobloc_id`, `matched_jobloc_id`.
  - `status`: `1`=APPROVED, `2`=PENDING, `3`=ARCHIVED, `4`=DRAFT, `5`=SPAM, `6`=UNREAD, `7`=UNKNOWN, `8`=SCHEDULED, `9`=CONFIRMED, **`10`=REMOVED** (soft delete; also `removed_at`).
  - `source` / `latest_source`: `1`=SMS, `2`=WIDGET, `3`=RECRUITER_PAGE, `4`=COMPANY_PAGE, `5`=EMBEDDED_WIDGET, `7`=SCHEDULER_PAGE, `9`=ADD_MANUALLY, `10`=FACEBOOK, `12`=PUBLIC_API, `13`=OUTBOUND, `15`=CAMPAIGN, `16`=WHATSAPP, `17`=ATS_TOOL, `20`=WF_TRIGGER, `23`=LANDING_SITE, `24`=DASHBOARD.
  - Opt-out / consent: `unsubscribed` (SMS 0/1), `unsubscribed_email` (0/1), `opt_in_status`, `shortcode_opt_in_status` (`0`=NONE, `1`=ASK, `2`=CONFIRM, `3`=ACCEPTED, `4`=DENIED), `outbound_accepted`, `is_gdpr`, `gdpr_accepted_at`.
  - Scheduling snapshot: `scheduled_at`, `past_interview_at`, `itv_requested_at`, `interview_type`, `interview_duration`, `interviewer_ids` (CSV), `calendar_tz`, `tz_str`.
  - Conversation state: `completed`, `is_valid`, `responsed` (spelled this way), `last_question_id`, `next_question_id`, `conversation_step`.
  - External: `external_source_id`, `ex_source`, `recent_ai_phone_number`, `recent_fr_phone_number`, `MessageUUID`.
  - Timestamps: `created_at`, `updated_at`, `removed_at` (UTC `datetime(6)`), plus `created_at_timestamp`/`updated_at_timestamp`/`last_contacted_at_timestamp` (epoch ms).
- **`ai_lead_extra_data`** (1:1 on `lead_id`): `job_req_id`, `job_title`, `application_id`, `ex_status`, `hired_date`, `journey_stage_id`, `journey_status_id`, `journey_candidate_status`, `workflow_instruction_id`, `company_user_id`, `reschedule_times_count`, `interview_state`, `external_info` (JSON text).
- **`ai_candidate_profiles`**: `id`, `company_id`, `public_id`, `name`, `phone_number`, `email`, `status`.
- **`ai_candidate_attributes`**: `company_id`, `candidate_id` (→ `ai_leads.id`), `attribute_key_id` (→ `ai_candidate_attribute_keys.id`), `default_collect_field`, `value`, `updated_at`.
- **`ai_candidate_attribute_keys`**: `id`, `company_id`, `key_name`, `label`, `status`, `attribute_data_type`, `is_standard`.

### Jobs & Applications (`applydb`)

- **`ai_jobs`**: `id`, `uuid`, `company_id`, `name`, `internal_name`, `code`, `job_req_id` (unique), `requisition_id`, `job_external_id`, `base_id` (`0`=editable draft/base, `>0`=published copy pointing to base), `status` (`0`=DRAFT, `1`=PUBLISHED, `2`=UNPUBLISH_CHANGE, `4`=ARCHIVED, `5`=DELETED, `6`=PUBLISHED_NEEDS_REVIEW), `publish_at`, `created_at`, `updated_at`.
- **`ai_live_jobs`**: `id`, `company_id`, `job_id`, `job_loc_id`, `area_id`, `job_req_id`, `public_requisition_id`, `status`, `is_enabled`, `opened_at`, `closed_at`, `sync_status`.
- **`ai_applied_jobs`**: `id`, `company_id`, `lead_id`, `job_id` (composite `<job_req_id>_<job_loc_id>`), `job_req_id`, `requisition_id`, `job_loc_id`, `job_title`, `is_valid`, `extra_data` (JSON text), `created_at`.
- **`ai_job_applications`**: application **form templates** (`id`, `company_id`, `name`, `status`, `base_id`, `publish_version`).
- **`ai_candidate_forms`**: `candidate_id`, `form_id`, `form_type` (`1`=JOB_APPLICATION, `2`=RECRUITER_UPLOAD), `is_submitted`, `submit_at`, `is_exported`, `stage_id`, `status_id`.

### Users & Recruiters (`applydb`)

- **`authtools_user`**: `id`, `uuid`, `email`, `name`, `is_active`, `last_login`, `date_joined`.
- **`ai_company_users`**: `id`, `user_id`, `company_id`, `status` (`0`=DEACTIVATED, `1`=ACTIVE, `2`=PENDING, `3`=WARNING_PASSWORD_EXPIRED), `role` (`2`=COMPANY_ADMIN, `4`=STORE_MANAGER, `5`=FULL_USER, `7`=RECRUITER, `9`=HIRING_MANAGER, `10`=PARADOX_STAFF), `acl_role_id`, `employee_id`, `recruiter_number`, `tz_str`, `calendar_vendor`, `deactivated_at`.

### Messages, Delivery & Opt-Out (`highio` + `applydb`)

- **`ai_messages`** **`[highio]`**: `id`, `lead_id` (**no `company_id`**), `question_id`, `qtext`, `answer_text`, `from_who` (recruiter user id, 0=not recruiter), `use_ai`, `from_admin`, `to_user_id`, `status` (`0`=QUEUED, `1`=SENT, `2`=DELIVERED, `3`=UNDELIVERED, `4`=FAILED, `5`=REJECTED, `6`=READ, `7`=PENDING, `8`=OPENED), `delivery_type` (`0`=UNKNOWN, `1`=SMS, `2`=WEB, `3`=FACEBOOK, `4`=WHATSAPP, `5`=EMAIL, `6`=WECHAT, `7`=OLIVIA_ASSIST, `101`=MULTIPLE_CHANNELS), `msg_type`, `sid` (Twilio SID), `` `read` ``, `data` (JSON text), `created_at`, `updated_at`.
- **`ai_message_extra_data`** **`[highio]`** (1:1 on `message_id`): `sms_delivery_status`, `whatsapp_delivery_status`, `email_delivery_status`, `facebook_delivery_status`, `whatsapp_message_sid`, `response_delivery_type`.
- **`ai_phone_app_message_logs`** **`[highio]`**: `message_sid`, `company_id`, `direction`, `phone_app_type`, `body`, `to_number`, `from_number`, `num_segments`, `to_country`, `created_at`.
- **`ai_message_delivery_errors`** **`[applydb]`**: `id`, `message_id` (from `highio` `ai_messages.id`), `delivery_type`, `error_type` (`0`=UNKNOWN, `1`=TECHNICAL_ERROR, `2`=UNSUBSCRIBED_ERROR, `3`=INVALID_PHONE_NUMBER_ERROR, `4`=IS_IN_BLACKLIST, `5`=DO_NOT_HAVE_PERMISSION_TO_REGION, `6`=OUTGOING_COMMUNICATION_DISABLED, `7`=EMAIL_INVALID_ADDRESS), `sender_service_type`, `error_code`, `created_at`.
- **`ai_candidate_unsubscribed_preferences`** **`[applydb]`**: `company_id`, `candidate_id`, `contact_channel`, `contact_info`, `candidate_unsubscribed_at`, `unsubscribed_by` (bitmask: `2`=CANDIDATE_CHAT, `4`=RECRUITER, `8`=PREF_LINK, `16`=REPEATED_SMS_FAILURE).
- **`ai_phone_unsubscribtions`** **`[applydb]`** (exact spelling, no `company_id`): `candidate_number`, `recruiter_number`.
- **`ai_email_unsubscribed`** **`[applydb]`** (global, no `company_id`): `email`, `created_at`.
- **`ai_tracking_candidate_comm_pref_action`** **`[applydb]`**: `lead_id`, `action_type`, `target`, `data_changed`, `created_at`.

### Interviews, Scheduling & Events (`applydb` + `highio`)

- **`ai_interviews`** **`[applydb]`**: `id`, `company_id`, `candidate_id`, `user_id` (interviewer), `scheduled_at`, `interview_duration`, `interview_type`, `interview_jobloc_id`, `status` (`1`=ACTIVE, `2`=PAST, `3`=CANCELED, `4`=RESCHEDULED, `5`=UPDATED, `6`=PENDING_RESCHEDULE), `cal_event_id`, `created_at`.
- **`ai_itv`** **`[applydb]`**: `id`, `lead_id`, `itv_name`, `itv_status` (`0`=NONE, `1`=PENDING, `2`=CANCELLED, `3`=EXPIRED, `4`=SCHEDULED, `5`=IN_PROGRESS, `6`=COMPLETED, `7`=CANCELLED_BY_RESCHEDULE), `itv_kind` (`1`=single, `2`=sequential, `3`=recorded, `4`=event), `scheduler_id`, `scheduled_by_bot`, `created_at`.
- **`ai_itv_detail`** **`[applydb]`**: `id`, `itv_id`, `itv_order`, `itv_detail_status`, `start_at`, `end_at`, `canceled_at`, `canceled_by`, `expired_at`, `interview_type`, `interview_duration`.
- **`ai_reminders`** **`[applydb]`**: `company_id`, `candidate_id`, `user_id`, `type`, `send_at`, `event_id`, `meta`.
- **`ai_events`** / **`ai_event_candidates`** **`[applydb]`**: `event_id`, `lead_id`, `status` (`0`=SCHEDULED, `1`=PENDING, `3`=CANCELED, `4`=REQUEST_CANCELED, `5`=CANCEL_CONFIRM, `6`=PAST, `7`=EXPIRED), `is_latest`.
- **`ai_logging_schedule`** **`[highio]`**: `company_id`, `candidate_id`, `user_id`, `module`, `action`, `done_by`, `interview_id`, `scheduled_at`, `slots`, `journey_progresses_id`, `stage_status_id`, `event_id`, `created_at`.

### Journeys & Workflows (`applydb` + `highio`)

- **`ai_candidate_journeys`** / **`ai_journey_stages`** / **`ai_stage_statuses`** **`[applydb]`**: journey definition (`id`, `company_id`/`journey_id`, `stage_name`/`name`, `platform_status_key`).
- **`ai_lead_journey_progresses`** **`[highio]`**: **candidate status history.**
  - `id`, **`candidate_id_id`** (exact column name → `ai_leads.id`; **no `company_id`**), `journey_id`, `stage_status_id`, `status_text`, `original_status_text`, `old_status_id`, `old_status_name`, `user_id` (`0`=automatic), `move_by_action_id`, `reason_type`, `metadata` (JSON), `created_at`.
- **`ai_workflows`** **`[applydb]`**: `id`, `company_id`, `name`, `status`, `workflow_type`, `candidate_journey_id`, `base_id`, `publish_at`.
- **`ai_workflow_instructions`** **`[highio]`**: `id`, `workflow_id`, `task_id`, `instruction_set`, `candidate_id`, `job_req_id`, `action_id`, `action_type`, `execute_order`, `status` (`0`=WAITING, `1`=RUNNING, `2`=SUCCESS, `3`=ABORT, `4`=ERROR, `5`=DB_ERROR, `6`=WAITING_IN_QUEUE, `8`=ABORT_DEACTIVATE, `10`=WAITING_OPT_IN, `11`=ABORT_SAME_TASK, `15`=HAVE_NOT_EXECUTED), `status_message`, `is_scheduled`, `created_at`, `updated_at`.
- **`ai_sys_queue_workflows`** **`[applydb]`**: `instruction_set`, `status`, `next_run_at`.

### ATS Integrations (`applydb`)

- **`ai_ats_integrations`**: `id`, `company_id`, `ats_system` (`6`=ICIMS, `8`=AVATURE, `10`=SMARTRECRUITERS, `11`=PUBLIC_API, `13`=SUCCESSFACTORS, `14`=KENEXA, `18`=PHENOM, etc.), `is_active`, `is_disable_auto_post_ats`, `meta` (JSON text).
- **`ai_external_map_ids`**: `oid` (internal id), `id_type` (`0`=CANDIDATE, `1`=USER, `2`=LOCATION, `3`=CONVO_TEMPLATE, `4`=PEL), `ex_id_1`, `ex_id_2`, `ex_id_3`, `ex_source`, `company_id`.
- **`ai_external_requests`**: `id`, `company_id`, `lead_id`, `api_type`, `input_data`, `error_string`, `request_time`, `created_at`.
- **`ai_candidate_external_status_history`**: `lead_id`, `ex_status_id`, `ex_status_text`, `ex_status_history`, `created_at`, `updated_at`.

### Audit & Activity Logs (`highio` + `applydb`)

- **`ai_audit_crud`** **`[highio]`**: `id`, `created_at`, `company_id`, `user_id`, `impersonator_id`, `event_type` (`1`=CREATE, `2`=UPDATE, `3`=DELETE, `4`=M2M_CHANGE, `6`=MANUAL_AUDIT), `object_id`, `content_type_id` (resolve via `django_content_type` on `applydb`), `object_repr`, `object_json_repr`, `updated_fields`.
- **`ai_logging`** **`[highio]`**: `id`, `created_at`, `module`, `action`, `company_id`, `user_id`, `candidate_id`, `job_id`, `job_loc_id`, `job_req_id`, `done_by`, `meta` (JSON text).
- **`ai_job_actions`** **`[highio]`**: `company_id`, `module`, `action`, `done_by`, `user_id`, `candidate_id`, `job_id`, `job_req_id`, `job_loc_id`, `job_status`, `meta`, `created_at`.
- **`ai_user_actions`** **`[applydb]`**: `user_id`, `candidate_id`, `company_id`, `action_type`, `data_type`, `item_id`, `answer_text`, `new_answer_text`, `created_at`.
- **`ai_admin_activities`** **`[applydb]`**: `company_id`, `user_id`, `admin_id`, `candidate_id`, `action`, `created_at`.
- **`ai_job_history_audits`** **`[applydb]`**: `company_id`, `job_id`, `event_type`, `object_type`, `object_id`, `updated_fields`, `updated_by`, `updated_at`.

---

## 4. Gotchas

- **No cross-DB joins** between `applydb` and `highio`.
- **Exact quirky names**: `ai_phone_unsubscribtions`, `ai_leads.responsed`, `ai_lead_journey_progresses.candidate_id_id`, `ai_leads.MessageUUID`.
- **Candidate ID column varies by table**: `lead_id`, `candidate_id`, or `candidate_id_id` — always `ai_leads.id`.
- **Zero instead of NULL**: many FK-like int columns default to `0` (`col > 0`, not `IS NOT NULL`).
- **Timestamps**: UTC `datetime(6)`, except int Unix epochs on `ai_emails.*_at`, `ai_lead_actions.created_at`, `ai_leads.last_viewed_at`, and epoch-ms on `ai_leads.*_timestamp`.
- **Versioned templates**: `base_id = 0` is editable base; `base_id > 0` is a published snapshot (`ai_jobs`, `ai_conversations`, `ai_workflows`, `ai_job_applications`, `ai_candidate_journeys`).
- **Reserved words**: backtick `` `read` `` and `` `order` ``.
- **Not sure about a column?** Verify in `olivia-core/test_rc.sql` before writing it.
