# Reference Example: Filled Postmortem

Source: [Postmortem: 2026-04-27 - RabbitMQ High Memory Usage (Production-DE-BG)](https://confluence.workday.com/pages/viewpage.action?pageId=4388018234) (Confluence pageId `4388018234`, space `HSDEV`).

Use this as a worked example of how a real incident maps into the template. **Do not** copy values verbatim — they are placeholders for shape only.

---

**[Getting Ready For a Postmortem Session Pointers]**
- Review AWS CloudWatch memory limits for all RabbitMQ clusters.
- Confirm if single-instance clusters (BG) should be migrated to high-availability clusters.

### KPIs

| Metric | Value |
| --- | --- |
| **Time to detect** | 0 minutes (Alert fired at 6:25 PM) |
| **Time to root cause** | ~2 hours 40 minutes |
| **Time to resolution** | 3 hours 8 minutes |
| **Impact on SLA** | None (No downtime or data loss) |
| **Repeat issues** | Yes (Cluster under-provisioned) |
| **Outstanding issues** | Instance resizing for other regional BG clusters |
| **Unmonitored processes** | CloudWatch alarm thresholds for instance limits |

### Incident Overview

**Summary:** The RabbitMQ `production-de-bg` cluster triggered a critical memory alarm reaching 93% of its 3GB limit. The root cause was an under-provisioned instance size that could not handle a backlog of 4.5 million messages.

**Impact:** Potential for a publisher block which would have stalled all Celery workers. Resolved before impact occurred.

**Detection:** `DataHighMemoryUsage` alert fired at 6:25 PM.

### Technical Deep Dive

**Root Causes:** The `bg` cluster was running on an instance with a 3GB memory limit. A heavy load spike from the integration team led to a 4.5M message backlog, which exceeded the safe memory buffer for this instance size.

**Trigger:** High volume of messages published to the `production-de-bg` cluster.

**Resolution:** Resized the instance to provide 6GB of memory. It was `large` and bumped it to `xlarge`; this required a reboot, performed at 9:21 PM.

### Action Items

| Action Item | Type | Commit Date | Owner | JIRA |
| --- | --- | --- | --- | --- |
|   |   |   |   |   |

### Timeline

| Time | Description |
| --- | --- |
| 6:25 PM | **DataHighMemoryUsage** alert fires on `rabbitmq_production_de_bg`. |
| 6:39 PM | Analysis shows used memory at 2.9GB vs 3.0GB limit. |
| 8:08 PM | Decision made to upgrade the instance size. |
| 8:52 PM | Verified 4.4M+ messages pending in management UI. |
| 9:21 PM | Reboot / Upgrade initiated. |
| 9:33 PM | **Resolved:** Instance back with 6GB memory. |

### Lessons Learned

- **What went well:** The alert provided enough lead time to perform a manual upgrade before a crash.
- **What went wrong:** Lack of clarity on why the limit was only 3GB slowed down the initial decision to scale.
- **Where we got lucky:** The brief downtime during the reboot did not cause cascading failures in the publisher services.
