# SUV Operations: CPS & Galahad

Operational reference for managing CPS Core and Galahad on a Workday SUV.

---

## Initialization Script

Use `scripts/init-cps-suv.sh` to fully initialize CPS on a fresh SUV in one step.

The script runs **on the SUV** (it needs `docker` for the Galahad restart). No SSH tunnel needed — CPS Core is already on `localhost:17060` inside the SUV.

### How to run

```bash
# 1. Copy the script to the SUV
scp scripts/init-cps-suv.sh root@<suv-instance-id>.workdaysuv.com:/root/init-cps-suv.sh

# 2. SSH into the SUV
ssh -A root@<suv-instance-id>.workdaysuv.com

# 3. Run it
chmod +x /root/init-cps-suv.sh
./init-cps-suv.sh
```

### What the script does

| Step | Action | Interactive? |
|------|--------|--------------|
| 0 | Checks CPS Core is reachable at `localhost:17060` | No |
| 1 | Verifies `HiredscoreProxyTenantMappingConfiguration` schema is deployed | No |
| 2 | Creates `HIREDSCORE-INGRESS` namespace if missing | No |
| 3 | Checks if `suv` config already exists | Prompts before overwriting |
| 4 | Creates the `suv` config with `ServiceSNI` | No |
| 5 | Verifies the config was written correctly | No |
| 6 | Restarts Galahad to clear CPS cache (~24h TTL) | Prompts for confirmation |

> **ServiceSNI on SUV:** Use the **full URI** with `https://` prefix (e.g. `https://envoy-ingress-proxy-shared-network.dev.us-west-2.awswd`). On a SUV, Galahad does not prepend the scheme automatically — hostname-only values cause `Cannot determine request scheme` errors. In prod/preprod (Venice mesh), hostname-only is correct.

---

## Discovering Container Names

```bash
# SSH to SUV first, then:
docker ps | grep -E 'galahad|cps'

# Or list all containers
docker ps -a --format '{{.Names}}' | grep -iE 'galahad|cps'
```

Typical names (vary by SUV setup): `galahad`, `sir-galahad`, `cps-core`, `cps-core-*`, etc.

---

## Viewing Logs

### docker logs (startup / JVM only)

`docker logs` shows only JVM startup output and BouncyCastle SSL messages. It does **not** contain application-level logs (CPS queries, HiredScore transport, routing errors).

```bash
# Galahad startup logs
docker logs galahad --tail 200

# CPS Core startup logs
docker logs cps-core --tail 200
```

### Galahad Application Logs (galahad.log)

The real application logs — CPS lookups, HiredScore transport, routing decisions, errors — are written to **files inside the container**, not to stdout.

**Log file location:** `/usr/local/workday-galahad/logs/galahad.log`

```bash
# List available log files
docker exec galahad ls -lt /usr/local/workday-galahad/logs/*.log | head -10

# Search for CPS / HiredScore activity
docker exec galahad sh -c 'tail -500 /usr/local/workday-galahad/logs/galahad.log | grep -iE "cps|hiredscore|hired-score|INGRESS|SNI|ServiceSNI|endpoint.selection|egress.*delegate"'

# Search for errors related to CPS or HiredScore
docker exec galahad sh -c 'tail -500 /usr/local/workday-galahad/logs/galahad.log | grep -iE "error|warn|fail|exception" | grep -iE "cps|hired|egress|config|URI|scheme"'

# Tail the last 200 lines unfiltered
docker exec galahad sh -c 'tail -200 /usr/local/workday-galahad/logs/galahad.log'

# Follow live (useful during request testing)
docker exec galahad sh -c 'tail -f /usr/local/workday-galahad/logs/galahad.log' 
```

### What to look for in galahad.log

| Log pattern | Meaning |
|-------------|---------|
| `Selected endpoint: http://localhost:17060/v1/configs/...` | Galahad is querying CPS — check the config name and namespace |
| `Selected endpoint: /envoy-ingress-proxy-...` (relative path) | **Bug:** ServiceSNI treated as path, not hostname — needs `https://` prefix on SUV |
| `Selected endpoint: https://envoy-ingress-proxy-...` | Galahad resolved SNI correctly with absolute URI |
| `Cannot determine request scheme and target endpoint` | ServiceSNI missing scheme — see [SUV ServiceSNI Absolute URI](api-reference.md#suv-servicesni-absolute-uri) |
| `Builder overrides for HiredScore Client` | Galahad is initializing the HiredScore transport |
| `Super pool for Cps Client` | CPS client connection pool initialized |
| `ServiceUnavailableException` | Galahad couldn't route to the target — check SNI format and Venice connectivity |
| No CPS lines at all | CPS queries are lazy — only triggered when a request comes in; send a test request first |

### Galahad CPS Configuration (service.properties)

```bash
# Verify Galahad's CPS endpoint configuration
docker exec galahad cat /usr/local/workday-galahad/service.properties 2>/dev/null | grep -iE 'cps|hiredscore|transport.*hired'
```

Expected properties:
```
galahad.transport.cps.primaryendpoint=http://localhost:17060
galahad.transport.cps.failoverendpoint=http://localhost:17060
galahad.transport.cps.virtual.endpoint=http://localhost:17060
```

---

## Restarting Galahad After CPS Changes

Galahad caches CPS responses with a typical TTL of 24h. After any CPS config change, restart Galahad to pick up the new config immediately.

```bash
docker restart <galahad-container>

# With typical name
docker restart galahad
```

**Workflow:** Update CPS via REST API → restart Galahad → verify routing.
