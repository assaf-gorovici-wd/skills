# Venice API — Detailed Examples

Extended examples for querying and managing Venice resources.

## Create an Ingress

```bash
curl -X POST -s \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $BEARER_TOKEN" \
  https://dev.api.venice.inday.io/v1/ingresses \
  -d '{
    "name": "hiredscore-dev-us-east-2-ingress-1",
    "datacenter": "use2-vnc-0",
    "provider": "AWS",
    "provider_id": {"region": "us-east-2", "account_id": "535002875351"}
  }' | jq
```

**Response:**
```json
{
  "id": "85b9c96a05a3464b94777a39dc00ff9d",
  "status": "ready",
  "msg": "Provisioned",
  "name": "hiredscore-dev-us-east-2-ingress-1-85b9c96a05a3464b94777a39dc00ff9d",
  "nlb": "ingre20251022...-28e9a8c11f373c73.elb.us-east-2.amazonaws.com",
  "vpce": "com.amazonaws.vpce.us-east-2.vpce-svc-0b96fab403c756ce6",
  "provider": "AWS",
  "provider_id": {"region": "us-east-2", "account_id": "535002875351"},
  "datacenter": "use2-vnc-0",
  "self": "https://dev.api.venice.inday.io/v1/ingresses/85b9c96a05a3464b94777a39dc00ff9d"
}
```

> The `vpce` value goes into Kubernetes/Jetstream YAML `endpoints.service`. The full `name` (with ID suffix) is used as `source` in linkage creation.

## Create a Linkage (CUST)

```bash
curl -X POST -s \
  -H "Authorization: Bearer $CUST_BEARER_TOKEN" \
  -H "Content-Type: application/json" \
  https://cust.api.venice.inday.io/v1/linkages \
  -d '{
    "name": "hiredscore-prod-to-prod-ark-helloworld",
    "source": "ingress-hiredscore-metrics-prod-17a51e1e372d4264bbaa6bba6a045d53",
    "destination": "prod-ark-helloworld-vs-bd46c1d4d39c46bfbef0f7700bc8e33f"
  }' | jq
```

**Success:**
```json
{
  "id": "43f2446c4b4d4cc7ba3152867db786ff",
  "status": "ready",
  "msg": "Provisioned",
  "name": "hiredscore-prod-to-prod-ark-helloworld",
  "destination": "prod-ark-helloworld-vs-bd46c1d4d39c46bfbef0f7700bc8e33f",
  "source": "ingress-hiredscore-metrics-prod-17a51e1e372d4264bbaa6bba6a045d53",
  "self": "https://cust.api.venice.inday.io/v1/linkages/43f2446c4b4d4cc7ba3152867db786ff"
}
```

## Query Linkages by Source (HS ingresses)

```bash
# IAHub dev
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/linkages?source=iahub-dev-ingress-4a376fa1bafa42948fa5504aefef857b" \
  | jq > dev_iahub_linkages.out

# IAM dev
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/linkages?source=iam-dev-ingress-5a868906ff1f4b2592d0146436d8af2b" \
  | jq > dev_iam_linkages.out

# Cloud Directory dev
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/linkages?source=clouddir-dev-ingress-ff5d68966c124072befdd4fd8321899a" \
  | jq > dev_clouddir_linkages.out
```

## Extract Linkage Names and IDs from File

```bash
# Get linkage name + ID for a specific source ingress (useful before deletion)
awk '
  /"id":/ {id_value = $2}
  /"name":/ {name_value = $2}
  /"source": "iahub-dev-ingress-4a376fa1bafa42948fa5504aefef857b"/ {
    print "ID: " id_value
    print "Name: " name_value
  }
' FS=': ' RS=',|\n' dev_iahub_linkages.out | tr -d '",'
```

## Generate Terraform from Tag-Filtered Services

This Python script generates properly indented Terraform entries for all services matching a given tag:

```python
# create_terraform.py — change input_file, prefix, and tag as needed
input_file = "dev_services.out"
prefix = "hiredscore-dev"  # linkage name prefix
tag = "GCP"  # filter: GCP, AWS, IPC

with open(input_file, "r") as file:
    sni_value = ""
    name_value = ""
    for line in file:
        line = line.strip()
        if line.startswith('"sni":'):
            sni_value = line.split(":")[1].strip().strip('",')
        elif line.startswith('"name":'):
            name_value = line.split(":")[1].strip().strip('",')
        elif f'"venice:service_provider": "{tag}"' in line:
            linkage_name = f"{prefix}-{sni_value.replace('.', '-')}-linkage"
            print(f'  - name:         "{name_value}"')
            print(f'    destination:  "{name_value}"')
            print(f'    sni:          "{sni_value}"')
            print(f'    linkage_name: "{linkage_name}"')
```

```bash
python3 create_terraform.py
```

**Sample output:**
```yaml
  - name:         "monitoring-us-central1-485f46375746492d9c9ddfe42bfc7060"
    destination:  "monitoring-us-central1-485f46375746492d9c9ddfe42bfc7060"
    sni:          "monitoring.us-central1.gcpwd"
    linkage_name: "hiredscore-dev-monitoring-us-central1-gcpwd-linkage"
```

## Bulk Validate Linkages

```bash
# Build URL list from service SNIs
input_file="dev_services.out"
awk '
  /"sni":/ {sni=$2}
  /"venice:service_provider": "GCP"/ {print sni}
' FS=': ' RS='\n' "$input_file" | tr -d '",' | while read -r sni; do
  echo "https://$sni"
done > sni_urls.txt

# Test each linkage
while read url; do
  echo -n "Testing $url ... "
  result=$(curl -vk "$url" 2>&1)
  if echo "$result" | grep -q 'Connected to'; then
    echo "$result" | grep 'Connected to'
  elif echo "$result" | grep -q 'Could not resolve host'; then
    echo "FAILED: $(echo "$result" | grep 'Could not resolve host')"
  else
    echo "UNEXPECTED"
  fi
done < sni_urls.txt
```

## Remove Terraform State Entry

When Venice deletes a service externally, remove the stale state entry before applying:

```bash
terraform state rm "module.venice[0].venice_service.service[\"cdir-docdb-cust-cluster\"]"
```

## Terraform Workspaces Reference

```bash
terraform workspace list
# dev, stage, eng, cust, jetstream-dev, jetstream-cust, etc.

terraform workspace select iahub-dev
terraform workspace show
```

## ~/.terraformrc Configuration

Required for Workday's Artifactory-hosted Venice provider:

```hcl
provider_installation {
  filesystem_mirror {
    path    = "/Users/<you>/.terraform.d/plugins/"
    include = ["e2e/workday/venice"]
  }

  network_mirror {
    url     = "https://artifactory.workday.com/artifactory/api/terraform/terraform-virtual-release/providers/"
    include = ["workday/venice", "localhost/workday/venice"]
  }

  direct {
    exclude = ["e2e/workday/venice", "localhost/workday/venice", "artifactory.workday.com/*/*"]
  }
}
```

## Virtual Service Terraform (DR / CP1→CP2 Migration)

```hcl
# resources/services/prod/vsvc-robot-wd10.tf
resource "venice_virtual_service" "robot_wd10" {
  name = "vsvc-robot-wd10-prod"
  sni  = "vsvc-robot-wd10.aws.wd"

  provider_services = [
    "svc-robot-wd10-cp1-S0040",  # CP1 is active
    "svc-robot-wd10-cp2-S0041"   # CP2 will be active after migration
  ]

  provider_active_service = "svc-robot-wd10-cp1-S0040"

  lifecycle {
    # Venice API manages switchover; Terraform must not revert it
    ignore_changes = [provider_active_service]
  }
}
```

Apply from `resources/services/prod/` (not under `linkages/`), then commit state.
