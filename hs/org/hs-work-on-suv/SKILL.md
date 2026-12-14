---
name: hs-work-on-suv
description: Interactive task-focused helper for working with Workday SUVs (Single User Validation). Walks the user through five common tasks — (1) create an SUV (pooled vs custom, `appqa` vs `Cloudflare-aws`, FQDN), (2) SSH-connect end-to-end (register pubkey, install cloudflared, ssh-add, ~/.ssh/config), (3) view Galahad logs at debug level, (4) Docker tooling on the SUV (ps, restart, exec, inspect, custom Galahad image), (5) configure CPS Core (namespace, `suv` config, ServiceSNI, restart Galahad). Each section asks 1–3 focusing questions (instance ID, account type, target SNI) and emits copy-paste snippets. Use when the user wants to bring up, SSH into, debug, or configure an SUV — e.g. "how do I SSH to my SUV", "set debug logs in Galahad", "configure CPS on SUV", "restart Galahad", "create a Cloudflare SUV", "set up cloudflared". Fast helper — for architecture, Venice flows, tiers, ingress, troubleshooting, full Confluence index see the `suv-assistance` skill.
---

# hs-work-on-suv

Task-focused helper for working with Workday SUVs (Single User Validation). This skill **always asks first** which task you want, then collects the minimum context (SUV ID, account type, target SNI) and gives ready-to-paste commands.

For deep architecture (Venice flows, tier model, ingress over public internet, TLS troubleshooting, full Confluence index), defer to the `suv-assistance` skill.

---

## Step 0 — Ask the user which task

**Always start by asking the user what they want to do** via `AskQuestion` (or, if `AskQuestion` is unavailable, present this menu in chat):

| # | Task | Section |
|---|------|---------|
| 1 | Create / get an SUV | [Task 1](#task-1--create--get-an-suv) |
| 2 | SSH-connect to an SUV (first-time or recurring) | [Task 2](#task-2--ssh-connect-to-an-suv) |
| 3 | View Galahad logs (incl. debug level) | [Task 3](#task-3--galahad-logs--debug-level) |
| 4 | Docker tooling on the SUV (restart, exec, deploy custom image) | [Task 4](#task-4--docker-tooling-on-the-suv) |
| 5 | Configure CPS Core on the SUV | [Task 5](#task-5--configure-cps-core-on-the-suv) |

Multi-select is allowed — dispatch each chosen section in order. If the user names the task in free text (e.g. "I want debug logs"), skip the menu and jump straight to the section.

---

## Glossary (one-liner)

| Term | Meaning |
|------|---------|
| **SUV** | Single User Validation — ephemeral, per-engineer Workday instance (AWS/GCP). Tier 3 only. |
| **Galahad** | WD API gateway on the SUV. Docker container, port `11710`. |
| **CPS Core** | Configuration Propagation System. On SUV, config name is **always `suv`**, port `17060`. |
| **`appqa` SUV** | Classic SUV with public IP. DNS `<id>.workdaysuv.com`. Direct SSH. |
| **`Cloudflare-aws` SUV** | New SUV behind Cloudflare Tunnel. DNS `i-<id>.prd.workdaysuv.com`. SSH via `ssh-<id>...` + `cloudflared`. |
| **Default tenant** | `super` / user `superuser` |
| **Auth on SUV** | `authentication: ID 123` for local calls (no Alpaca JWT needed). |

---

## Task 1 — Create / get an SUV

**Ask the user, in this order:**

1. **Pooled or custom?**
   - **Pooled** = faster (~1 min), pre-built. Use when you just need an SUV ASAP.
   - **Custom** = launched fresh from the Launcher UI.
2. **Account type?**
   - `Cloudflare-aws (AWS)` — default, new. No public IP, traffic via Cloudflare Tunnel.
   - `appqa (AWS)` — classic, direct public IP. Use this to avoid installing `cloudflared`.
3. **Will you use any non-default launcher options?** For HiredScore integration testing, the recommended checkbox state is fixed — see the table in the custom-SUV snippet below (`Use Local IPs`, `Use Pdx Alpaca`, `Enable FQDN` ON; everything else OFF). Confirm with the user only if they want to deviate.

### Snippet — pooled SUV (recommended)

1. Open: <https://launcher.ark.gowday.com/app/#/pooled>
2. Click **Get SUV** → Confidence Level **Trunk Prod** → check **"Terminate instead of stop"** → set stop time (max 10h) → under **Add Services** select **CPS-Core**.
3. Note the instance ID (e.g. `i-0ba8d9e52c11dcd48`) and the password (Launcher → My SUVs → Password Key).

> Pooled SUVs are pre-baked and **may not have `Use Local IPs`, `Use Pdx Alpaca`, or `Enable FQDN` set**. If your test needs any of those (most HS flows do — especially in-SUV service discovery via local IPs and tenant-prefixed FQDN routing), launch a **custom SUV** instead and use the checkbox table below.

### Snippet — custom SUV

1. Open: <https://launcher.ark.gowday.com/app/#/>
2. Settings:
   - Account Name → user-chosen (`Cloudflare-aws (AWS)` or `appqa (AWS)`)
   - Confidence Level → **Trunk Prod**
   - Tenant → `super`
   - Add Services → **CPS-Core**
3. **Recommended checkbox state** (HiredScore integration testing):

   | Checkbox | State | Why |
   |---|---|---|
   | **Use Local IPs (instead of localhost)** | ✅ **checked** | Required — Galahad uses the SUV's internal IP for service discovery (not `localhost`). Without this, in-SUV service-to-service calls and many SSH-tunneled flows fail. |
   | **Use Pdx Alpaca** | ✅ **checked** | Required — points the SUV at the PDX Alpaca CA (matches our prod/preprod cert chain). |
   | **Enable FQDN** | ✅ **checked** | Activates `WD_FQDN_TENANT_URL_ENABLED=true` and tenant-prefixed DNS (`super.i-<id>.prd.workdaysuv.com`). Needed for TRP / tenant-aware URL flows we typically hit from HS. Requires a `Cloudflare-aws` account. |
   | **Use AppSolo** | ⬜ unchecked | Not used by HS flows. |
   | **Solo ORS SUV** | ⬜ unchecked | Not used by HS flows. |
   | **AOD-less SUV** | ⬜ unchecked | Leave AOD enabled. |
   | **Disable ESB Gateway** | ⬜ unchecked | Galahad must stay enabled — it is the gateway HS calls into. |
   | **Disable ESB Authentication** | ⬜ unchecked | Keep auth on. |
   | **Enable ML Data Extraction** | ⬜ unchecked | ⚠️ Warning in the launcher: don't turn on for snapshot — it won't work. |
   | **Enable Subtenant Support** | ⬜ unchecked | Not needed for standard `super` tenant testing. |

4. Click **Launch**.

### Prereqs (one-time)

- Join AD group **`SUV.AppQA.Users`** via [ServiceNow](https://workday.service-now.com/servicehub/?id=sc_cat_item&sys_id=f4bf6e0ddb24c010b89d7e88f496192f).
- Register SSH public key with Workday: [Getting SSH access to an SUV](https://confluence.workday.com/portal/epxen/suv/suv-guides/getting-ssh-access-to-an-suv).

### Key Confluence references

| Topic | URL |
|-------|-----|
| Setting up an SUV | <https://confluence.workday.com/pages/viewpage.action?pageId=1332544771> |
| SUV Cloudflare Tunnel & DNS | <https://confluence.workday.com/pages/viewpage.action?pageId=3947627011> |
| Guidelines for accessing Cloudflare SUV | <https://confluence.workday.com/pages/viewpage.action?pageId=4167012294> |
| FQDN SUVs user guidelines | <https://confluence.workday.com/pages/viewpage.action?pageId=4328377356> |
| SUV Support Charter | <https://confluence.workday.com/pages/viewpage.action?pageId=3963344506> |

---

## Task 2 — SSH-connect to an SUV

**Ask the user:**

1. **SUV instance ID?** (e.g. `i-0ba8d9e52c11dcd48`)
2. **Account type?** `Cloudflare-aws` or `appqa`?
3. **First time on a Cloudflare SUV?** (If yes, run the full 4-step first-time setup below.)

---

### Path A — `appqa` (classic, direct SSH)

```bash
ssh -A root@<instance-id>.workdaysuv.com

# With CPS Core tunnel (most common HS use case):
ssh -A -L 17060:localhost:17060 root@<instance-id>.workdaysuv.com
```

That's it. No `cloudflared` needed.

---

### Path B — `Cloudflare-aws` (Cloudflare Tunnel SUV)

Cloudflare WAF blocks raw TCP/22. You need `cloudflared` as a `ProxyCommand` **and** your SSH pubkey registered with Workday.

#### First-time setup (do once)

**Step 1 — Register your SSH public key with Workday**

Upload `~/.ssh/<id_rsa>.pub` via: [Getting SSH access to an SUV](https://confluence.workday.com/portal/epxen/suv/suv-guides/getting-ssh-access-to-an-suv)

Without this, the tunnel will connect but `sshd` will reject your key with `Permission denied (publickey)`.

**Step 2 — Install `cloudflared`**

```bash
brew install cloudflared   # macOS
# Linux / Windows: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/
```

**Step 3 — Load your private key into the SSH agent (Keychain-backed)**

```bash
ssh-add --apple-use-keychain ~/.ssh/<id_rsa>   # passphrase prompted once, cached in Keychain
ssh-add -l                                      # verify
```

> Skipping this with a passphrased key → SSH silently sends empty passphrase → `Permission denied`.

**Step 4 — Add a Cloudflare-SUV block to `~/.ssh/config`**

```sshconfig
Host ssh-*.prd.workdaysuv.com
  ProxyCommand /opt/homebrew/bin/cloudflared access ssh --hostname %h
  User root
  IdentityFile ~/.ssh/<id_rsa>
  IdentitiesOnly yes
  ForwardAgent yes
```

Notes:
- `IdentityFile` + `IdentitiesOnly yes` pin the exact key — prevents `MaxAuthTries` lockouts.
- Put this block **before** any broader `*.workdaysuv.com` block — first match wins.
- Intel macOS: `cloudflared` is at `/usr/local/bin/cloudflared`. Check with `which cloudflared`.

#### Connect (every time)

```bash
ssh ssh-<instance-id>.prd.workdaysuv.com

# With CPS Core tunnel:
ssh -L 17060:localhost:17060 ssh-<instance-id>.prd.workdaysuv.com

# Verify with verbose
ssh -vv ssh-<instance-id>.prd.workdaysuv.com
# Expect: "Executing proxy command: exec /opt/homebrew/bin/cloudflared access ssh ..."
# Then:   "Authenticated to ... using publickey"
```

---

### SSH troubleshooting

| Symptom | Fix |
|---------|-----|
| `Connection reset by peer` from `100.64.x.x` | Cloudflare SUV — you're trying direct SSH. Use `ssh-<id>.prd.workdaysuv.com` with `cloudflared`. |
| `Permission denied (publickey)` after tunnel connects | Public key not registered (Step 1), or key not in agent (`ssh-add -l`), or wrong key offered → pin with `IdentityFile` + `IdentitiesOnly yes`. |
| Tunnel disconnects after idle | Add `ServerAliveInterval 60` to `~/.ssh/config` host block. |
| Passphrase prompt skipped → instant denied | Key not loaded. Run `ssh-add --apple-use-keychain ~/.ssh/<id_rsa>`. |

---

## Task 3 — Galahad logs (& debug level)

**Ask the user:**

1. **Are you SSH'd into the SUV already?** (If not → run Task 2 first.)
2. **Do you want tail-and-follow, or static history?**
3. **Do you need DEBUG-level logs, or is INFO enough?**

### Snippet — view logs (default INFO)

```bash
# Last 200 lines + follow
docker logs galahad --tail 200 -f

# Static dump (no follow)
docker logs galahad --tail 1000

# Since a timestamp
docker logs galahad --since 10m

# CPS Core too (often correlated)
docker logs cps-core --tail 200 -f

# Find the actual container name if unsure
docker ps --format '{{.Names}}\t{{.Image}}' | grep -iE 'galahad|cps'
```

### Snippet — enable DEBUG logging in Galahad

Galahad reads `service.properties` from a mounted volume. To turn on DEBUG:

```bash
# 1. Find Galahad's config dir on the host
docker inspect galahad --format '{{ range .Mounts }}{{ .Source }} -> {{ .Destination }}{{ println }}{{ end }}'

# 2. Edit the service.properties on the host side
#    Add or change these lines:
#       logging.level.root=DEBUG
#       logging.level.com.workday.galahad=DEBUG
#       logging.level.org.springframework.web=DEBUG     # optional, very chatty
sudo vi <host-config-dir>/service.properties

# 3. Restart so Galahad picks them up
docker restart galahad

# 4. Watch
docker logs galahad --tail 200 -f | grep -iE 'debug|error|warn'
```

> **Always restart Galahad after changing `service.properties` or CPS** — Galahad caches CPS responses ~24h.

### Snippet — confirm Galahad is healthy

```bash
docker ps | grep galahad
docker logs galahad --tail 100 -f
# Look for: "Galahad Ready"
```

### Common log signals

| Log line | Meaning |
|----------|---------|
| `Galahad Ready` | Healthy startup complete |
| `CPS lookup ... name=suv` | Galahad querying CPS (good — confirms it sees the request) |
| `Venice SNI: ...` | Outbound routing target chosen |
| `404 NamespaceNotFound` from CPS | CPS not configured — run Task 5 |
| `Connection refused` to 17060 | CPS Core container not running |

---

## Task 4 — Docker tooling on the SUV

**Ask the user:**

1. **What do you want to do?** (list containers / restart Galahad / exec into Galahad / inspect mounts / deploy custom Galahad image)

### Cheatsheet

```bash
# List all containers (incl. stopped)
docker ps -a

# Show just names + state + uptime
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Image}}'

# Restart key containers
docker restart galahad
docker restart cps-core

# Exec a shell inside Galahad
docker exec -it galahad bash
# (some images only ship sh)
docker exec -it galahad sh

# Inspect ports + env + mounts
docker inspect galahad | jq '.[0] | {Name, State, Mounts, Config: {Env: .Config.Env, ExposedPorts: .Config.ExposedPorts}}'

# Tail logs with timestamps
docker logs -t -f --tail 200 galahad

# Get container IP (Galahad does service discovery via internal IP — see Non-local IP issue in suv-assistance)
docker inspect galahad --format '{{ .NetworkSettings.IPAddress }}{{ range .NetworkSettings.Networks }} {{ .IPAddress }}{{ end }}'

# Disk usage (SUVs can fill up)
docker system df

# Clean up stopped containers + dangling images (safe)
docker container prune -f
docker image prune -f
```

### Deploy a custom Galahad image (advanced)

If you've built a Galahad image with your own changes:

```bash
# 1. Save current container config (so you can rebuild if needed)
docker inspect galahad > /tmp/galahad-config-backup.json

# 2. Pull / load your custom image
docker pull <registry>/galahad:<your-tag>
# or
docker load -i ./galahad-custom.tar

# 3. Stop and remove the old container
docker stop galahad && docker rm galahad

# 4. Re-run with same env + mounts (extract from backup)
#    Pattern (placeholders — fill in from the inspect output):
docker run -d \
  --name galahad \
  -p 11710:11710 \
  -v <host-config-dir>:/etc/galahad \
  -e SOME_ENV=value \
  <registry>/galahad:<your-tag>

docker logs galahad --tail 200 -f
```

> Full guide: [SUV Deploying Galahad](https://confluence.workday.com/pages/viewpage.action?pageId=1357299704) and the `references/docker-operations.md` in the `suv-assistance` skill.

---

## Task 5 — Configure CPS Core on the SUV

**Ask the user:**

1. **Target HiredScore proxy SNI?** Common defaults:
   - Dev: `envoy-ingress-proxy-shared-network.dev.us-west-2.awswd`
2. **SSH tunnel for port 17060 already open?** If not, run:
   ```bash
   # appqa SUV
   ssh -A -L 17060:localhost:17060 root@<id>.workdaysuv.com
   # Cloudflare SUV
   ssh -L 17060:localhost:17060 ssh-<id>.prd.workdaysuv.com
   ```
3. **Do you want the bundled script (fast) or raw curl commands (manual)?**

### CPS facts to keep in mind

| Item | Value |
|------|-------|
| CPS Core port | `17060` |
| Auth on SUV | `authentication: ID 123` (no JWT) |
| Namespace | `HIREDSCORE-INGRESS` |
| Config name | **always `suv`** (no env/tenant hierarchy) |
| Schema type | `HiredscoreProxyTenantMappingConfiguration` |
| `ServiceSNI` on SUV | use `https://...` prefix (Galahad on SUV does NOT auto-prepend scheme). In prod/preprod, hostname-only is correct. |
| Swagger UI | <http://localhost:17060/swagger-ui.html> (after tunnel) |

### Quick path — bundled `init-cps-suv.sh`

The canonical script lives in the **`cps-configuration`** skill:
`skills/platform-cloud/cps-configuration/scripts/init-cps-suv.sh`

```bash
# From the hs-ai-knowledge repo root — copy script onto the SUV
SCRIPT=skills/platform-cloud/cps-configuration/scripts/init-cps-suv.sh
scp "$SCRIPT" ssh-<id>.prd.workdaysuv.com:/tmp/    # Cloudflare
# or
scp "$SCRIPT" root@<id>.workdaysuv.com:/tmp/        # appqa

# SSH in and run
ssh ssh-<id>.prd.workdaysuv.com           # or root@<id>.workdaysuv.com
chmod +x /tmp/init-cps-suv.sh
/tmp/init-cps-suv.sh
```

The script is idempotent:
1. Verifies CPS Core reachable at `localhost:17060`
2. Verifies `HiredscoreProxyTenantMappingConfiguration` schema is deployed
3. Creates `HIREDSCORE-INGRESS` namespace if missing
4. Creates (or prompts to overwrite) the `suv` config
5. Verifies write
6. Restarts Galahad

### Manual path — raw curl

#### 1. Ensure namespace exists

```bash
curl -s 'http://localhost:17060/v1/namespaces' \
  -H 'authentication: ID 123' \
  | jq '.[] | select(.name=="HIREDSCORE-INGRESS")'

# If missing, create:
curl -s -X POST 'http://localhost:17060/v1/namespaces' \
  -H 'Content-Type: application/json' \
  -H 'authentication: ID 123' \
  -d '{"name":"HIREDSCORE-INGRESS"}'
```

#### 2. Create the `suv` config (name must be exactly `suv`)

```bash
curl -s -X POST 'http://localhost:17060/v1/configs?namespace=HIREDSCORE-INGRESS' \
  -H 'Content-Type: application/json' \
  -H 'authentication: ID 123' \
  -d '[{
    "references": {},
    "name": "suv",
    "type": "HiredscoreProxyTenantMappingConfiguration",
    "namespace": "HIREDSCORE-INGRESS",
    "properties": {
      "ApplicationDisplayName": "HiredScore",
      "WdEnvironmentName": "suv",
      "ServiceSNI": "envoy-ingress-proxy-shared-network.dev.us-west-2.awswd"
    }
  }]'
```

#### 3. Verify

```bash
curl -s 'http://localhost:17060/v1/configs/HiredscoreProxyTenantMappingConfiguration/suv?namespace=HIREDSCORE-INGRESS' \
  -H 'authentication: ID 123' | jq

# Check schema is deployed:
curl -s 'http://localhost:17060/v1/types' \
  -H 'authentication: ID 123' \
  | grep HiredscoreProxyTenantMappingConfiguration
```

#### 4. Restart Galahad (CRITICAL — clears CPS cache)

```bash
docker restart galahad
docker logs galahad --tail 100 -f   # wait for "Galahad Ready"
```

#### 5. Delete (if you need to re-create)

```bash
curl -s -X DELETE \
  'http://localhost:17060/v1/configs/HiredscoreProxyTenantMappingConfiguration/suv?namespace=HIREDSCORE-INGRESS' \
  -H 'authentication: ID 123'
```

### End-to-end smoke test

After Galahad restart, from inside the SUV:

```bash
curl -D - \
  -H "Authorization: ID <token>" \
  -H "x-tenant: super" \
  -H "hs-servicename: service0" \
  http://localhost:11710/hiredscore/helloxxx
```

A `200` (or a meaningful service response) confirms CPS lookup + Venice route + HS Proxy round-trip works.

---

## Where to go next

| Need | Skill |
|------|-------|
| Full SUV architecture, Venice flows, tier model, ingress over public internet, TLS troubleshooting | `suv-assistance` |
| CPS schema, hierarchical queries, WMU, prod/preprod CPS | `cps-configuration` |
| Venice linkages, OPA policies, registering services to SUV | `venice-linkage` |
| Dovah Sidecar (Alpaca JWT, cert rotation) for HS-side calls | `dovah-sidecar` |

---

## Top Confluence references (curated)

| Topic | URL |
|-------|-----|
| Setting up an SUV | <https://confluence.workday.com/pages/viewpage.action?pageId=1332544771> |
| Getting SSH access to an SUV (register pubkey) | <https://confluence.workday.com/portal/epxen/suv/suv-guides/getting-ssh-access-to-an-suv> |
| Guidelines for accessing Cloudflare SUV | <https://confluence.workday.com/pages/viewpage.action?pageId=4167012294> |
| How to connect to Cloudflare SUVs via SSH | <https://confluence.workday.com/pages/viewpage.action?pageId=4388016531> |
| SUV Cloudflare Tunnel & DNS Management | <https://confluence.workday.com/pages/viewpage.action?pageId=3947627011> |
| FQDN SUVs user guidelines | <https://confluence.workday.com/pages/viewpage.action?pageId=4328377356> |
| Why Cloudflare WAF for SUV? | <https://confluence.workday.com/pages/viewpage.action?pageId=4216915584> |
| Deploying Galahad to SUV | <https://confluence.workday.com/pages/viewpage.action?pageId=1357299704> |
| Proxy Galahad with Local IPs | <https://confluence.workday.com/pages/viewpage.action?pageId=4292260446> |
| Venice connections to SUV | <https://confluence.workday.com/pages/viewpage.action?pageId=3640328964> |
| WD Egress to HiredScore | <https://confluence.workday.com/pages/viewpage.action?pageId=4216752871> |
| SUV Support Charter | <https://confluence.workday.com/pages/viewpage.action?pageId=3963344506> |
| SUV Venice JSM portal | <https://jira2.workday.com/servicedesk/customer/portal/25?q=venice> |
| `cloudflared` downloads (non-macOS) | <https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/> |
| SUV Launcher (pooled) | <https://launcher.ark.gowday.com/app/#/pooled> |
| SUV Launcher (custom) | <https://launcher.ark.gowday.com/app/#/> |
