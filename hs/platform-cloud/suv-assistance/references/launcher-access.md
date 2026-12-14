# SUV Launcher, Access, and Lifecycle

## Access Prerequisites

### 1. Join AD Group

Request access to **`SUV.AppQA.Users`** via ServiceNow:
- URL: https://workday.service-now.com/servicehub/?id=sc_cat_item&sys_id=f4bf6e0ddb24c010b89d7e88f496192f
- Without this, you cannot create or access SUVs.

### 2. Upload SSH Public Key to LDAP

Required for SSH access and for using Alpaca from local / Elastic Beanstalk environments:
- URL: https://workday.service-now.com/servicehub/?id=sc_cat_item&sys_id=8dc810ea133d4b40eedf56022244b0e4
- Path in ServiceNow: Business Technology → Software: Downloads, Licensing & SaaS Access → Access → Upload Public SSH Key to LDAP

### 3. SUV Manager Chrome Extension (Optional but Recommended)

Install from the Workday Chrome Extension Store:
- Name: **SUV Manager Extension**
- ID: `hklcdfgpgcldenjehnbkjmfhjhkhgjop`

---

## SUV Launcher URLs

| URL | Purpose |
|-----|---------|
| https://launcher.ark.gowday.com/app/#/ | Launch a custom SUV |
| https://launcher.ark.gowday.com/app/#/pooled | Get a pre-built pooled SUV (recommended) |

---

## Option A: Get a Pooled SUV (Recommended)

Pooled SUVs are pre-built and ready instantly. For HiredScore testing, **Trunk Prod** is sufficient.

**Steps:**
1. Go to https://launcher.ark.gowday.com/app/#/pooled
2. Click **Get SUV**
3. Select **Trunk Prod** confidence level
4. Check **"Terminate instead of stop"** (recommended for clean lifecycle)
5. Set stop time to end of your day (max 10 hours)
6. Under **Add Services**, select **CPS-Core** (required for HiredScore routing)
7. Click **Launch** / **Get SUV**

---

## Option B: Launch a Custom SUV

1. Go to https://launcher.ark.gowday.com/app/#/
2. Configure:
   - **Account Name:** see below
   - **Confidence Level:** Trunk Prod
   - **Tenant:** `super`
   - **Add Services:** `CPS-Core`
   - **Enable FQDN:** see below (leave unchecked for standard HS testing)
3. Click **Launch**
4. Wait several minutes for provisioning

### Account Name: Cloudflare-aws vs appqa

The **Account Name** dropdown controls which AWS account and connectivity model the SUV uses:

| Account Name | DNS format | SSH method | Public IP? |
|-------------|-----------|-----------|-----------|
| **`Cloudflare-aws (AWS)`** *(default)* | `i-<id>.prd.workdaysuv.com` | requires `cloudflared` | No — Cloudflare Tunnel only |
| **`appqa (AWS)`** | `i-<id>.workdaysuv.com` | direct `ssh root@<hostname>` | Yes |

- **`Cloudflare-aws`** is the new Workday standard. SUVs have no public IP; all traffic goes through Cloudflare Tunnel. SSH requires the `cloudflared` CLI (see "SSH into a Cloudflare SUV" below).
- **`appqa`** is the classic format. SSH works directly without any additional tooling.

For HiredScore integration testing, either works. Use `appqa` if you want simple direct SSH without installing `cloudflared`.

### Enable FQDN checkbox

**Enable FQDN** turns on _Fully Qualified Domain Name_ tenant routing. When checked, the SUV creation payload includes `WD_FQDN_TENANT_URL_ENABLED=true`, which triggers a Lambda to register additional tenant-prefixed Cloudflare DNS records:

```
super2.i-<id>.prd.workdaysuv.com           # TRP tenant
super2.identity.i-<id>.prd.workdaysuv.com  # TRP identity
superalias2.i-<id>.prd.workdaysuv.com      # TRP alias
super2.i-<id>.prd.workdaysuvcareers.com    # Careers
super2.i-<id>.prd.workdaysuvsite.com       # Site
```

**When to check Enable FQDN:**
- Testing Workday's Tenant Routing Program (TRP) or multi-tenant FQDN URL features
- You need `<tenant>.<instance>.prd.workdaysuv.com` style hostnames

**Leave unchecked** for standard HiredScore CPS/Galahad integration testing — the base `i-<id>.prd.workdaysuv.com` hostname is sufficient.

> Enable FQDN requires a Cloudflare-account SUV. It has no effect on `appqa` SUVs.

---

## SSH into a Cloudflare SUV

Cloudflare SUVs (`Cloudflare-aws` account) have **no public IP**. Direct SSH fails with `Connection reset by peer`. You must use the `cloudflared` CLI as a proxy.

### 1. Install cloudflared

```bash
brew install cloudflared
```

For other operating systems: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/

### 2. Configure ~/.ssh/config

```
Host ssh-*.prd.workdaysuv.com
  ProxyCommand /opt/homebrew/bin/cloudflared access ssh --hostname %h
  StrictHostKeyChecking no
  User root
  ForwardAgent yes
```

Find your actual path with `which cloudflared` if it differs.

### 3. SSH normally

```bash
# SSH (Cloudflare SUV)
ssh ssh-i-<instance-id>.prd.workdaysuv.com

# SSH with CPS tunnel (Cloudflare SUV)
ssh -L 17060:localhost:17060 ssh-i-<instance-id>.prd.workdaysuv.com
```

The `ssh-` prefix before the instance ID is the dedicated Cloudflare SSH hostname (separate from the HTTPS endpoint `i-<id>.prd.workdaysuv.com`).

> **Why this is required:** Cloudflare WAF blocks raw TCP port 22 at the edge. The `cloudflared` daemon establishes an outbound tunnel from the SUV to Cloudflare's network; your laptop's `cloudflared` connects through it. This is the Workday-documented and security-approved approach. See [Guidelines in Accessing Cloudflare SUV](https://confluence.workday.com/pages/viewpage.action?pageId=4167012294).

---

## Signing In

| Field | Value |
|-------|-------|
| Username | `superuser` |
| Password | From SUV Launcher → My SUVs → **Password Key** action |
| SSH user | `root` |
| SSH hostname (appqa / classic) | `<instance-id>.workdaysuv.com` |
| SSH hostname (Cloudflare-aws) | `ssh-<instance-id>.prd.workdaysuv.com` (requires `cloudflared`) |

Example SSH — classic SUV (appqa):
```bash
ssh root@i-0ba8d9e52c11dcd48.workdaysuv.com
```

Example SSH — Cloudflare SUV (requires `~/.ssh/config` with `cloudflared` ProxyCommand):
```bash
ssh ssh-i-0ba8d9e52c11dcd48.prd.workdaysuv.com
```

---

## SUV Lifecycle Management

### Disposition Time
- SUVs run for up to **10 hours** before automatically stopping
- Data (tenant) persists for **10 days of inactivity** before being deleted
- Extend at any time: click the **clock icon** in the "Disposition Time" column

### Reusing Your SUV

When finished for the day, schedule a restart for the next morning:
1. In My SUVs, click **Restart**
2. Set restart time **at least 1 hour before** you need the SUV
3. The SUV will restart with all tenant data intact

### Long-Running SUV (> 10 hours)

If you need an SUV for more than 10 hours, you must go through an approval process:

1. Start a new SUV (10 hrs max)
2. Create a Jira ticket:
   - **Priority:** BLOCKER (must be approved within 10 hrs or instance stops)
   - **Project:** PIPELINE
   - **Type:** TASK
   - **Component:** `Architecture - SUV` (required — don't miss this)
   - **Description:** Include why you need it, the SUV instance ID, and the desired end date
3. Post in Slack **#suvchat** with the ticket link and ask for approval
4. The longer the period, the harder approval is to get

---

## Services Available to Add on SUV

When launching or creating a SUV, you can add pre-configured services. For HiredScore:

| Service | Required | Notes |
|---------|----------|-------|
| **CPS-Core** | Yes | Required for Galahad to resolve HiredScore Proxy SNI |

CPS Core exposes:
- Port `17060` (HTTP REST + Swagger)
- Tunnel classic: `ssh -A -L 17060:localhost:17060 root@<instance>.workdaysuv.com`
- Tunnel Cloudflare: `ssh -L 17060:localhost:17060 ssh-<instance>.prd.workdaysuv.com`

---

## Proteus SUV Pools

Proteus manages pools of pre-warmed SUVs. Teams reserve pools for their service. For HiredScore:
- The general pool (`Trunk Prod`) is sufficient for integration testing
- No dedicated HS pool exists at this time
- Check #suvchat if pool availability is low

---

## Finding Your SUV Instance ID

The instance ID is the first part of the hostname:

```
i-0ba8d9e52c11dcd48.workdaysuv.com
```
→ Instance ID: `i-0ba8d9e52c11dcd48`

This is used in:
- SSH commands
- Venice connection requests (ENGENV tickets)
- Jira long-running SUV tickets

---

## Checking What's Running on the SUV

```bash
# SSH in as root
ssh root@<instance-id>.workdaysuv.com

# List all Docker containers
docker ps -a --format "table {{.Names}}\t{{.Status}}\t{{.Image}}"

# Key containers to look for
docker ps | grep -E 'galahad|cps|robot'
```

---

## References

- [SUV Support Charter](https://confluence.workday.com/pages/viewpage.action?pageId=3963344506)
- [Setting up a Workday SUV (SCOUTDATA)](https://confluence.workday.com/pages/viewpage.action?pageId=1332544771)
- [Guidelines in Accessing Cloudflare SUV](https://confluence.workday.com/pages/viewpage.action?pageId=4167012294)
- [SUV Cloudflare Tunnel and DNS Management](https://confluence.workday.com/pages/viewpage.action?pageId=3947627011)
- [FQDN SUVs User Guidelines](https://confluence.workday.com/pages/viewpage.action?pageId=4328377356)
- [How to connect to Cloudflare SUVs via SSH](https://confluence.workday.com/pages/viewpage.action?pageId=4388016531)
- [cloudflared downloads (non-macOS)](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)
- [Slack: #suvchat](https://workday-dev.slack.com/archives/suvchat) — for pool issues, long-running approvals
- [Slack: #suv-cloudflare-rollout](https://workday-dev.slack.com/archives/suv-cloudflare-rollout) — for Cloudflare SUV issues
