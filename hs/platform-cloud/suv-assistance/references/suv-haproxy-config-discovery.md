# Finding HAProxy configuration on SUV (suv-ml-proxy)

On many SUV / ML lab hosts, **HAProxy** fronts ML inference paths (e.g. `syman.haproxy`, Venice backends like `s0010_venice`). The binary is often **`/app/bin/haproxy`** with **`-f /app/config/haproxy.cfg -C /app`**.

The important detail: **`/app/config/haproxy.cfg` exists inside the container filesystem**, not necessarily on the **host** path you see in `ps`. A shell on the host may show `ls` failure for `/app/config/haproxy.cfg` even though HAProxy is running.

---

## 1. Confirm the process and config path

```bash
ps auxww | grep -E '[h]aproxy'
```

Note **`-f`** (config file) and **`-C`** (working directory / chroot context). Example:

```text
/app/bin/haproxy -f /app/config/haproxy.cfg -C /app
```

Capture **PID** (e.g. `456947`).

---

## 2. Host path vs process root — use `stat`

If this fails on the host:

```bash
stat /app/config/haproxy.cfg
# No such file or directory
```

but HAProxy is running, compare with the **process root** (container root):

```bash
PID=<haproxy-pid>
stat "/proc/$PID/root/app/config/haproxy.cfg"
```

When the second succeeds, HAProxy is using a **different mount namespace** than your host shell (almost always **Docker**): same path string, **different filesystem tree**.

Read or copy the live file without `docker exec`:

```bash
sudo cat "/proc/$PID/root/app/config/haproxy.cfg"
sudo cp "/proc/$PID/root/app/config/haproxy.cfg" /tmp/haproxy.cfg.from-container
```

---

## 3. Map PID → Docker container (cgroup v2)

Unified cgroup (cgroup v2) often looks like:

```text
0::/system.slice/docker-<64-char-container-id>.scope
```

The **64-character hex string** is the **full Docker container ID**.

```bash
PID=<haproxy-pid>
cat /proc/$PID/cgroup
```

Extract the ID and inspect:

```bash
CID=<64-char-id>
docker ps --no-trunc --filter id="$CID" \
  --format 'table {{.ID}}\t{{.Names}}\t{{.Image}}\t{{.Status}}'
docker inspect "$CID" --format '{{.Name}} {{.Config.Image}}'
```

The container **name may not contain `haproxy`**. On ML proxy hosts the image is often similar to:

- **`docker-images-dev.wdpipeline.com/ml/suv-ml-proxy:<tag>`** (example)

Resolve name when you only have PID:

```bash
for id in $(docker ps -q); do
  p=$(docker inspect -f '{{.State.Pid}}' "$id" 2>/dev/null)
  [ "$p" = "$PID" ] && docker inspect -f '{{.Name}} id={{.Id}} image={{.Config.Image}}' "$id"
done
```

---

## 4. Inspect mounts and exec into the container

See whether `/app/config` is bind-mounted (changes persist to host) or image-only:

```bash
docker inspect "$CID" --format '{{json .Mounts}}' | jq .
```

Edit or view inside the container:

```bash
docker exec -it "$CID" sh -c 'ls -la /app/config/ && sed -n "1,120p" /app/config/haproxy.cfg'
```

**Persistence:** If there is **no** bind mount for `/app/config`, editing only inside the container is **lost on recreate**; source of truth is the image build / config management that produces `suv-ml-proxy`.

---

## 5. Optional: systemd and other runtimes

- **systemd** (bare metal): `systemctl cat haproxy` may show `-f /etc/haproxy/haproxy.cfg`.
- **Kubernetes** (on nodes): use `crictl` / `ctr` and pod cgroup paths instead of `docker-....scope`.

---

## 6. Context: host comment in config

Configs may carry a comment such as `# this file from <hostname>` to identify where they were generated or last synced; that is metadata only — the **runtime path** is still `/app/config/haproxy.cfg` **inside** the `suv-ml-proxy` (or equivalent) container view.
