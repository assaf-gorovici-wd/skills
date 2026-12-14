# FMA Questionnaire — Resilience Failure Mode Analysis

Present each section to the developer. For every question, try Groundcover MCP first, then ask the developer for gaps.

---

## I. System Overview

### 1. Service Description

- What is the primary function of your service?
- What type of requests does it handle?
- Who are the main users or clients (internal or external)?

### 2. Architecture Components

**Frontend:**
- What load balancers or gateway services are used?
- Are they public-facing or internal?

**Application Layer:**
- What programming language and framework is used?
- How are instances managed (e.g., Kubernetes, EC2)?

**Data Layer:**
- What database or data storage systems are used?
- Describe the data architecture (e.g., master-slave, cluster).

**Network:**
- Describe the network infrastructure (e.g., VPC, subnets, security groups).
- Are there any network restrictions or configurations?

**Other Components:**
- Are there any other significant components or dependencies (e.g., message queues, caching services, workflow engines)?

### 3. Critical Workflows

- Describe the key workflows or user interactions critical to the service's functionality.
- Provide step-by-step flows (e.g., "User Request Flow", "Data Ingestion Flow").

---

## II. Failure Mode Analysis

### 4. Dependencies and Potential Failures

For each component from section 2:
- List its dependencies
- Describe potential failure modes
- What is the potential impact on the service?
- Assign severity (1-4): 1 = Critical (outage), 2 = Major degradation, 3 = Partial degradation, 4 = Minimal impact

### 5. Detailed Failure Mode Analysis

For each significant failure mode:

| Field | Description |
|-------|-------------|
| **Failure Mode** | e.g., "Application Server Crash" |
| **Potential Causes** | e.g., "Memory leaks, unhandled exceptions, resource exhaustion" |
| **Detection Method** | e.g., "Health checks, application logs, monitoring metrics" |
| **Current Mitigations** | e.g., "Redundancy, auto-scaling, circuit breakers" |
| **Recovery Steps** | e.g., "Automated restart, failover to standby, manual intervention" |
| **Prevention Recommendations** | e.g., "Code reviews, performance testing, capacity planning" |
| **MTTD (Mean Time to Detect)** | Target time |
| **MTTR (Mean Time to Recover)** | Target time |

---

## III. Resilience Improvement Plan

### 6. High-Priority Mitigations

For each mitigation:
- Which failure mode does it address?
- What is the mitigation?
- Implementation complexity (Low / Medium / High)
- Expected impact (Low / Medium / High)
- Timeline (e.g., "Next Sprint", "Q3 2026")

### 7. Operational Recommendations

For each component:
- What metrics should be monitored?
- What are the alert thresholds?
- What should the alert priority be?
