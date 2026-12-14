# Non-Local IP Issue on SUV

## The Problem

Galahad on the SUV uses the **internal SUV IP** (e.g. `10.201.70.29`) for service discovery and Zookeeper, not `localhost`. When you create a basic SSH tunnel:

```bash
# Basic tunnel — may cause issues
ssh -L 11710:localhost:11710 root@<suv>.workdaysuv.com
```

Traffic that Galahad internally redirects to its private IP (`10.201.70.29`) won't reach your local machine, causing connection failures for some services.

## Symptoms

- Galahad connectivity works for some requests but not others
- Service discovery fails silently
- Zookeeper / RabbitMQ / Redis connections time out

---

## Solution 1: SSH Tunnel with Both Directions

Use a reverse tunnel so that Galahad can forward to your local machine, and also forward ports from the SUV's internal IP:

```bash
# Find the SUV's internal IP first
ssh root@<suv>.workdaysuv.com hostname -I
# e.g. 10.201.70.29

# Full tunnel (replace IP with your SUV's internal IP)
ssh -o UserKnownHostsFile=/dev/null -o StrictHostKeyChecking=no -tt -A \
  -L 17060:localhost:17060 \   # CPS Core
  -L 2181:10.201.70.29:2181 \  # Zookeeper
  -L 9092:10.201.70.29:9092 \  # Kafka
  -L 12090:10.201.70.29:12090 \
  -L 11020:10.201.70.29:11020 \
  -L 5672:10.201.70.29:5672 \   # RabbitMQ
  -L 15672:10.201.70.29:15672 \ # RabbitMQ management
  -L 11050:10.201.70.29:11050 \
  -L 11250:10.201.70.29:11250 \
  -L 6380:10.201.70.29:6380 \   # Redis
  -L 6390:10.201.70.29:6390 \
  -L 6391:10.201.70.29:6391 \
  -L 6392:10.201.70.29:6392 \
  -L 17510:10.201.70.29:17510 \
  -L 8988:10.201.70.29:8988 \
  -L 14310:10.201.70.29:14310 \
  -L 17400:10.201.70.29:17400 \
  -R 12345:127.0.0.1:12345 \    # Reverse: SUV can call your local port 12345
  -R 11710:127.0.0.1:11710 \    # Reverse: SUV can call your local Galahad listener
  root@<suv>.workdaysuv.com
```

---

## Solution 2: macOS Packet Filter (pfctl) Redirect

If the IPv4 address approach doesn't work (especially if the SUV reports an IPv6 address), use macOS packet filtering to redirect traffic destined for the SUV's internal IP to `localhost`.

### Step 1: Find SUV Internal IP

```bash
ssh root@<suv>.workdaysuv.com hostname -I
# Example: 10.201.70.29
```

### Step 2: Create pf Rule File

Create a file (e.g. `~/com.local.redirect`) with this content, replacing the IP:

```
rdr pass on lo0 inet proto tcp from any to 10.201.70.29 port {2181, 9092, 12090, 11020, 5672, 15672, 11050, 11250, 6380, 6390, 6391, 6392, 17510, 8988, 14310, 17400, 12345, 11710} -> 127.0.0.1
pass out route-to lo0 proto tcp from any to 10.201.70.29 port {2181, 9092, 12090, 11020, 5672, 15672, 11050, 11250, 6380, 6390, 6391, 6392, 17510, 8988, 14310, 17400, 12345, 11710}
```

### Step 3: Enable Packet Filtering

```bash
# Enable pf (if not already enabled)
sudo pfctl -e

# Check syntax before applying
sudo pfctl -vnf ~/com.local.redirect

# Apply the rule (does NOT persist after reboot)
sudo pfctl -ef ~/com.local.redirect

# Verify rule is active
sudo pfctl -s nat

# Optional: check if packets are hitting the rule (look for packets > 0)
sudo pfctl -v -s rules
```

> **Note:** Rules applied with `-ef` do not persist after a computer restart. For persistence, you would need to add the rule to a system LaunchDaemon.

> **Note:** This may have issues if your computer uses IPv6.

### Step 4: Stop the Galahad Container (if Running Galahad Locally)

```bash
# SSH to SUV and stop Galahad so port 11710 is free for reverse tunnel
ssh root@<suv>.workdaysuv.com
docker stop galahad
```

Leave the SSH tunnel terminal running. Your local Galahad (or test tool) can now receive SUV-originated traffic on port 11710 via the reverse tunnel.

---

## Understanding Why This Happens

The root cause: Galahad performs service discovery / Zookeeper lookups and its reported endpoints use the **private IP** of the SUV host (`hostname -I`), not `localhost`. Services on your Mac can't reach that IP directly — only through the SSH tunnel.

The pfctl redirect transparently re-routes any traffic destined for `10.201.70.29` on the specified ports back to `127.0.0.1` (which is bound by the SSH tunnel).

---

## SSH Config for Stability

Add to `~/.ssh/config` to prevent tunnel disconnects:

```
Host *.workdaysuv.com
    ServerAliveInterval 60
    ServerAliveCountMax 3
    StrictHostKeyChecking no
    UserKnownHostsFile /dev/null
```

---

## Minimum Tunnel for CPS Only

If you only need CPS access (most common HiredScore use case), a simple tunnel is sufficient:

```bash
# CPS Core only — no service discovery needed
ssh -A -L 17060:localhost:17060 root@<instance-id>.workdaysuv.com
```

Then access CPS at `http://localhost:17060`.

The non-local IP issue mainly affects scenarios where you're running Galahad locally and connecting it to the SUV's other services (Zookeeper, Kafka, Redis, etc.).

---

## References

- [How To: Proxy Galahad on an SUV using Local IPs (Confluence)](https://confluence.workday.com/pages/viewpage.action?pageId=4292260446)
- [Slack thread on IPv6/IP issues](https://workday-dev.slack.com/archives/G1T7LH3B2/p1770401035206929)
