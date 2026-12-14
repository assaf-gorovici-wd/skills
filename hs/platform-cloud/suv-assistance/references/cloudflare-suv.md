# Cloudflare SUV — DNS Format, SSH Access, and FQDN

Cloudflare SUVs are a new SUV type where all traffic routes through Cloudflare Tunnel instead of a direct public IP. SUVs created with the `Cloudflare-aws (AWS)` account in the Launcher use this model.

---

## DNS Hostnames

| Purpose | Hostname format |
|---------|----------------|
| HTTPS / Galahad (port 11710) | `i-<id>.prd.workdaysuv.com` |
| SSH | `ssh-i-<id>.prd.workdaysuv.com` |
| Classic SUV (appqa account) | `i-<id>.workdaysuv.com` |

The `prd` subdomain corresponds to the appqa prod Cloudflare zone. The `ssh-` prefix is a separate DNS record specifically routed for SSH — the HTTPS endpoint does not forward port 22.

**Other Cloudflare zones by environment:**

| Zone | Pool | Capacity |
|------|------|----------|
| `prd.workdaysuv.com` | appqa prod | ~25K SUVs |
| `stg.workdaysuv.com` | staging | ~10K |
| `int.workdaysuv.com` | integration | ~10K |
| `dev.workdaysuv.com` | dev | ~5K |

DNS records are created by a Lambda (AWS) / Cloud Function (GCP) triggered on SUV start, and deleted on termination. The records are tracked in DynamoDB (`suv_cloudflare_tunnel_attributes`).

---

## Why cloudflared Is Required for SSH

Direct `ssh root@ssh-i-<id>.prd.workdaysuv.com` fails with `Connection reset by peer` from `100.64.x.x` (Cloudflare's CGNAT range) because Cloudflare WAF blocks raw TCP port 22. Traffic must go through `cloudflared`, which establishes a secure tunnel to Cloudflare's edge.

**Security rationale:** Cloudflare Tunnel eliminates public IP exposure, adds WAF/DDoS protection, and enables Intrusion Detection — the security improvement that motivated the migration from `appqa` direct-IP SUVs.

---

## Installing cloudflared

### macOS
```bash
brew install cloudflared
```

### Other OS
Download from: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/

---

## Configuring ~/.ssh/config

Find your cloudflared path:
```bash
which cloudflared
# typically /opt/homebrew/bin/cloudflared on macOS Apple Silicon
```

Add to `~/.ssh/config`:
```
Host ssh-*.prd.workdaysuv.com
  ProxyCommand /opt/homebrew/bin/cloudflared access ssh --hostname %h
  StrictHostKeyChecking no
  User root
  ForwardAgent yes
```

Once this entry is in place, use `ssh` normally — `cloudflared` acts as the `ProxyCommand` transparently.

---

## SSH Examples

```bash
# Basic shell
ssh ssh-i-0c50e281d8fd6d246.prd.workdaysuv.com

# With CPS Core tunnel (port 17060)
ssh -L 17060:localhost:17060 ssh-i-0c50e281d8fd6d246.prd.workdaysuv.com

# With CPS Core + Galahad reverse tunnel
ssh -L 17060:localhost:17060 -R 11710:127.0.0.1:11710 ssh-i-0c50e281d8fd6d246.prd.workdaysuv.com
```

---

## Enable FQDN

**Enable FQDN** is a Launcher checkbox that activates tenant-level Fully Qualified Domain Name routing. When checked, the SUV creation payload includes `WD_FQDN_TENANT_URL_ENABLED=true`, which triggers the Lambda to register additional tenant-prefixed DNS records:

```
super2.i-<id>.prd.workdaysuv.com          # TRP tenant default
super2.identity.i-<id>.prd.workdaysuv.com # TRP tenant identity
superalias2.i-<id>.prd.workdaysuv.com     # TRP tenant alias
super2.i-<id>.prd.workdaysuvcareers.com   # Careers
super2.i-<id>.prd.workdaysuvsite.com      # Site
```

**Payload properties:**

| Property | Sample Value | Description |
|----------|-------------|-------------|
| `WD_FQDN_TENANT_URL_ENABLED` | `true` | Enables FQDN feature set |
| `WD_CUSTOM_FQDN_TRP_TENANT` | `super2` | TRP category tenant |
| `WD_CUSTOM_FQDN_CUSTOM_TENANT` | `super3` | Custom domain tenant |
| `WD_CUSTOM_FQDN_STANDARD_TENANT` | `super` | Standard tenant |

**When to use:** Testing Workday's Tenant Routing Program (TRP) or multi-tenant FQDN URL features. Not needed for standard HiredScore CPS/Galahad integration testing.

> Enable FQDN requires a Cloudflare-account SUV (`Cloudflare-aws` or `Cloudflare-gcp`). It has no effect on classic `appqa` SUVs.

---

## Account Name: Cloudflare-aws vs appqa

| Account Name | DNS format | SSH | Public IP? |
|-------------|-----------|-----|-----------|
| `Cloudflare-aws (AWS)` *(default)* | `i-<id>.prd.workdaysuv.com` | `ssh-i-<id>.prd.workdaysuv.com` + cloudflared | No |
| `appqa (AWS)` | `i-<id>.workdaysuv.com` | direct ssh | Yes |

For HiredScore integration testing either works. Use `appqa` to avoid installing `cloudflared`.

---

## References

- [Guidelines in Accessing Cloudflare SUV](https://confluence.workday.com/pages/viewpage.action?pageId=4167012294)
- [SUV Cloudflare Tunnel and DNS Management](https://confluence.workday.com/pages/viewpage.action?pageId=3947627011)
- [FQDN SUVs User Guidelines](https://confluence.workday.com/pages/viewpage.action?pageId=4328377356)
- [How to connect to Cloudflare SUVs via SSH](https://confluence.workday.com/pages/viewpage.action?pageId=4388016531)
- [Why Cloudflare WAF for SUV?](https://confluence.workday.com/pages/viewpage.action?pageId=4216915584)
- [cloudflared downloads](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)
