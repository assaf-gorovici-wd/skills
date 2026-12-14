# Galahad & CPS Docker Operations on SUV

All operations require SSHing to the SUV as `root`:

```bash
ssh root@<instance-id>.workdaysuv.com
```

---

## Discover Running Containers

```bash
# List all relevant containers
docker ps | grep -E 'galahad|cps'

# Full list with status
docker ps -a --format "table {{.Names}}\t{{.Status}}\t{{.Image}}"
```

Typical container names:
- `galahad` — the Galahad API gateway
- `cps-core` — Configuration Propagation System

---

## View Logs

Galahad produces several categories of logs. All log files are stored on the **SUV host filesystem** and bind-mounted into the container at the same paths, so you can access them from either inside or outside the container.

### 1. Container stdout (quickest)

```bash
# Stream container stdout — good for startup events, warnings, errors
docker logs galahad --tail 200 -f

# CPS Core container stdout
docker logs cps-core --tail 200 -f

# One-shot (no follow)
docker logs galahad --tail 500

# Filter for HiredScore-related events
docker logs galahad 2>&1 | grep "HIREDSCORE-INGRESS"

# Filter for errors only
docker logs galahad 2>&1 | grep -E "ERROR|WARN"
```

### 2. Application Log (text log — warnings, errors, cache events)

The application log is the primary **developer debugging log**. It contains:
- Cache load events (ORS whitelist, tenant config, etc.)
- Warnings and errors for individual requests
- Zookeeper endpoint lookup failures
- Every entry is tagged with `[GID|<uuid>]` (Galahad request ID) so you can correlate a log entry back to a specific request

> This is the first place to look when a request fails with a 4xx/5xx response.

```bash
# Exec into the Galahad container
docker exec -it galahad bash

# Tail from inside
tail -f /usr/local/workday-galahad/logs/message.log

# Or tail directly without exec-ing in
docker exec galahad tail -n 200 -f /usr/local/workday-galahad/logs/message.log

# Also accessible on the host filesystem (bind-mounted)
tail -f /usr/local/workday-galahad/logs/message.log
```

Sample entries:
```
2022-08-11 23:30:11.930+0000 WARN [galahad-HttpService-...] - Failed to process request from gmh_build: Zookeeper returned no endpoints of type 'ors/unspecified' for tenant 'gmh_build' [GID|34353f42-...] [GAL|7ffc4cbe-...]
2022-08-11 23:31:49.359+0000 INFO [galahad-HttpService-...] - OMS routing multi-whitelist cache loaded 76876 entries for ConfidenceVersionKey(Preview,2022.32). [GAL|6d473a79-...]
```

### 3. Structured Logs (SWH stats — per-request detail)

Galahad writes three structured CSV/stats logs for almost every request. These live under `logs/swh/` and are the **most detailed per-request source**:

| Log | Path | Description |
|-----|------|-------------|
| `galahad_access_log` | `.../logs/swh/galahad_access_log/38010/galahad_access_log.log` | **Primary structured log.** Captured after Galahad finishes processing. Contains: tenant, transport type, backend URL, all durations, response codes, `commonRequestId`, Galahad UUID. Most useful for debugging. |
| `galahad_request_log` | `.../logs/swh/galahad_request_log/38010/galahad_request_log.log` | Captured at request arrival (before processing). Use when you need the exact time the request hit Galahad (e.g. under heavy load where processing delay matters). |
| `galahad_response_log` | `.../logs/swh/galahad_response_log/38010/galahad_response_log.log` | Captured after the response is fully transferred to the client. Contains `client_read_successful`. |

Base path on both host and container: `/usr/local/workday-galahad/logs/swh/`

```bash
# From outside the container
docker exec galahad tail -f /usr/local/workday-galahad/logs/swh/galahad_access_log/38010/galahad_access_log.log
docker exec galahad tail -f /usr/local/workday-galahad/logs/swh/galahad_request_log/38010/galahad_request_log.log
docker exec galahad tail -f /usr/local/workday-galahad/logs/swh/galahad_response_log/38010/galahad_response_log.log

# Or exec in once and tail multiple
docker exec -it galahad bash
tail -f /usr/local/workday-galahad/logs/swh/galahad_access_log/38010/galahad_access_log.log

# List all available SWH log categories
docker exec galahad ls /usr/local/workday-galahad/logs/swh/

# Also on the host filesystem (bind-mounted — useful if container is crashed)
ls /usr/local/workday-galahad/logs/swh/
```

Key fields in `galahad_access_log` (CSV format):
- `time` — when Galahad finished processing the request
- `start_time` — when Galahad started processing (use `time` from request_log for arrival time)
- `commonRequestId` — WD-wide request correlation ID (`F5S|...` or `GID|...`)
- `uuid` — Galahad-assigned UUID (unique even when commonRequestId repeats across integration runs)
- `request_url` — sanitized URL (PII removed)
- `transport` — `soap`, `rest`, `mcp`, etc.
- `service_url` — backend host the request was forwarded to (final attempt)
- `service_duration` — how long the backend took (final attempt)
- `service_response_code` — HTTP code from the backend
- `duration` — total Galahad processing time
- `response_code` — HTTP code returned to the client (may differ — SOAP normalizes non-200 to 500)

> **Note:** `galahad_access_log` does **not** log 404 responses (request never matched a route). Use `galahad_request_log` or the application log for those.

### 4. Message Log (full request/response payloads)

The message log records **complete HTTP request and response payloads** for every inbound request and every call to a backend service. This is invaluable for deep debugging but is **disabled by default** because it can log sensitive data.

> **Never enable in customer (CUST) environments.** Safe to use on SUV.

**Log format** (backend calls listed before the inbound request):
```
HTTP Request Made to Backend Service 1  (for Request 1)
----
HTTP Response from Backend Service 1   (for Request 1)
HTTP Request Made to Backend Service 2  (for Request 1)
----
HTTP Response from Backend Service 2   (for Request 1)
...
HTTP Request 1  (the original inbound request)
----
HTTP Response 1
```

#### Enable message logging on SUV

```bash
# SSH into the SUV
ssh root@<instance-id>.workdaysuv.com

# Enable DEBUG message logging in shell.properties
sed -i 's/GALAHAD_MESSAGE_LOG_LEVEL=".*"/GALAHAD_MESSAGE_LOG_LEVEL="DEBUG"/g' \
  /usr/local/workday-galahad/shell.properties

# Verify the change took effect
grep GALAHAD_MESSAGE_LOG_LEVEL /usr/local/workday-galahad/shell.properties

# Restart Galahad to pick up the change
docker restart galahad

# Wait for Galahad to be ready, then tail the message log
docker logs galahad --tail 50 -f   # wait for "Galahad Ready"
tail -f /usr/local/workday-galahad/logs/message.log
```

#### Disable message logging (restore default)

```bash
sed -i 's/GALAHAD_MESSAGE_LOG_LEVEL=".*"/GALAHAD_MESSAGE_LOG_LEVEL="OFF"/g' \
  /usr/local/workday-galahad/shell.properties
docker restart galahad
```

### Log directory overview

```
/usr/local/workday-galahad/
└── logs/
    ├── message.log                          # Application log (warnings, errors, cache events); also full HTTP payloads when MESSAGE_LOG_LEVEL=DEBUG
    └── swh/
        ├── galahad_access_log/
        │   └── 38010/
        │       └── galahad_access_log.log   # Per-request structured log (primary)
        ├── galahad_request_log/
        │   └── 38010/
        │       └── galahad_request_log.log  # Request arrival log
        └── galahad_response_log/
            └── 38010/
                └── galahad_response_log.log # Response transfer log
```

> All paths are identical inside the container and on the host filesystem (bind-mounted via `-v`).

### Scylla/Kubernetes equivalent

If you are on Scylla instead of SUV:

```bash
# List Galahad pods
kubectl get pods -n sir | grep sir

# Exec into a pod
kubectl exec -ti <galahad-pod-name> -n sir -c galahad -- bash

# Then tail as above (same paths)
tail -f /usr/local/workday-galahad/logs/message.log

# Enable message logging on Scylla (edit the configmap, then roll pods)
kubectl edit cm sir-properties -n sir
# Set: GALAHAD_MESSAGE_LOG_LEVEL="DEBUG"
# Save, then delete pods one by one to roll them
kubectl delete pod <pod-name> -n sir
```

---

## Restart Galahad

**Always restart Galahad after changing CPS configs** (cache TTL is ~24h).

```bash
docker restart galahad
```

Wait for "Galahad Ready" in logs:

```bash
docker logs galahad --tail 50 -f
# Look for: "Galahad Ready" or similar startup message
```

---

## Restart CPS Core

If CPS Core becomes unresponsive:

```bash
docker restart cps-core

# Verify it's back
curl -s 'http://localhost:17060/v1/namespaces' -H 'authentication: ID 123' | jq
```

---

## Stop / Start Containers

```bash
# Stop
docker stop galahad
docker stop cps-core

# Start
docker start galahad
docker start cps-core

# Check status
docker ps -a | grep -E 'galahad|cps'
```

---

## Deploy a Custom Galahad Image on SUV

Use when you need to test a specific Galahad branch on the SUV.

### Method 1: Pull from Artifactory (AWS SUV)

```bash
# SSH to SUV as root
ssh root@<instance-id>.workdaysuv.com

# Login to dev Artifactory (use your LDAP username + encrypted password from artifactory.workday.com)
docker login docker-dev-artifactory.workday.com

# Pull the image
docker pull docker-dev-artifactory.workday.com/sir/galahad:<tag>

# Get current Galahad container ID
docker ps | grep galahad

# Stop existing Galahad
docker stop galahad

# Rename existing to keep as rollback
docker rename galahad galahad-original

# Get the new image ID
docker images | grep galahad

# Start the new image
docker run -td --name galahad --net host --memory=1.5g \
  -e SUV_FQDN=$INSTANCE_ID \
  --expose 11710 \
  -v "/usr/local/workday-galahad/servicemetadata:/usr/local/servicemetadata" \
  -v "/usr/local/workday-galahad/logs:/usr/local/workday-galahad/logs" \
  -v "/usr/local/workday-galahad/certs:/usr/local/workday-galahad/certs" \
  -v "/usr/local/workday-galahad/shell.properties:/usr/local/workday-galahad/shell.properties" \
  -v "/usr/local/workday-galahad/service.properties:/usr/local/workday-galahad/service.properties" \
  <image-id>
```

> **Note for GCP SUV:** Use `suv-dev.docker-images-dev.wdpipeline.com/sir/galahad:<tag>` and unencrypted password.

### Method 2: Upload via scp (No Artifactory)

Works for all SUV flavors and avoids Artifactory auth issues:

```bash
# 1. On your local machine — save image as tar
docker save <image-id> > /tmp/galahad.tar

# 2. Upload to SUV
scp /tmp/galahad.tar root@<instance-id>.workdaysuv.com:/tmp

# 3. SSH to SUV and load
ssh root@<instance-id>.workdaysuv.com
docker load < /tmp/galahad.tar

# 4. Continue from "Stop existing Galahad" above
```

### Rollback to Original Galahad

```bash
docker stop galahad
docker rename galahad galahad-new
docker rename galahad-original galahad
docker start galahad
```

---

## Edit Galahad service.properties

Galahad's configuration is in `/usr/local/workday-galahad/service.properties` on the SUV host.

```bash
# SSH to SUV
ssh root@<instance-id>.workdaysuv.com

# Edit properties
vi /usr/local/workday-galahad/service.properties

# Restart Galahad to apply changes
docker restart galahad
```

Key properties to check:
- CPS endpoint configuration
- WD environment name
- Venice transport settings

---

## Edit Apache Configs (Proxy Routing)

Galahad sits behind Apache on the SUV. If you need to add custom routing:

```bash
# Edit SSL config
vi /etc/httpd/conf.d/ssl.conf

# Add routes under the galahad routing section:
# ProxyPass /auth/ http://localhost:11710/auth/
# ProxyPassReverse /auth/ http://localhost:11710/auth/

# Restart Apache
systemctl restart httpd
```

---

## Check Galahad Version

```bash
# Look for the version in the startup log
docker logs galahad 2>&1 | grep -i "version\|ready\|start"

# Or check the image tag
docker inspect galahad | jq '.[0].Config.Image'
```

---

## Troubleshooting Container Issues

| Issue | Command |
|-------|---------|
| Container keeps restarting | `docker logs galahad --tail 100` — look for startup errors |
| `ImagePullBackOff` | Check Artifactory login; verify tag exists in artifactory |
| Port 11710 not reachable | `docker ps | grep galahad` — ensure container is running and port is exposed |
| `docker login` fails | Use **encrypted** password from Artifactory UI (not AD password) |
| Old image still running | `docker images | grep galahad` — verify new image pulled |

---

## References

- [Deploying Galahad/Robot to Testing Environments (Confluence)](https://confluence.workday.com/pages/viewpage.action?pageId=1357299704)
- [Workday Artifactory](https://artifactory.workday.com) — encrypted password
- [Galahad On Call Playbook](https://confluence.workday.com/pages/viewpage.action?pageId=1114146198)
