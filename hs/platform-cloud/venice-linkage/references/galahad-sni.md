# Workday Environments — Venice SNI Reference

Source: [Galahad | Venice Resources](https://confluence.workday.com/display/INT/Galahad+%7C+Venice+Resources) · [Confluence SNI table (pageId 4259456655)](https://confluence.workday.com/pages/viewpage.action?pageId=4259456655) · local mirror `k8s_resources/infra-references/egress-proxy/wd_data_centers-details.md`

## Production Environments

| WD Environment | Region | Galahad SNI | AgentGW SNI |
|----------------|--------|-------------|-------------|
| WD1-PROD | Ashburn/PDX USA | `sirg-virtual.prod.wd1.wd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD2-PROD | Atlanta (logical env) | **`sirg-virtual.prod.wd1.wd`** (shared) | No dedicated prod Galahad; WD-2 prod co-hosted on WD-1. Pending virtual SNI: SI-9451 |
| WD3-PROD | Dublin/Amsterdam | `sirg-virtual.prod.wd3.wd` | `s0005-agent-https.s0005.eu-central-1.awswd` |
| WD5-PROD | Portland/Ashburn USA | `sirg-virtual.prod.wd5.wd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD10-PROD | AWS ca-central-1 | `sirg-virtual.prod.wd10.awswd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD12-PROD | AWS us-west-2 | `sirg-virtual.prod.wd12.awswd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD102-PROD | AWS ap-southeast-1 (Singapore) | `sirg-virtual.prod.wd102.awswd` | `s0032-agent-https.s0032.ap-southeast-1.awswd` |
| WD103-PROD | AWS eu-central-1 (Germany) | `sirg-virtual.prod.wd103.awswd` | `s0005-agent-https.s0005.eu-central-1.awswd` |
| WD104-PROD | AWS us-east-2 (Ohio) | `sirg-virtual.prod.wd104.awswd` | tbd |
| WD105-PROD | AWS ap-southeast-2 (Sydney) | `sirg-virtual.prod.wd105.awswd` | `s0032-agent-https.s0032.ap-southeast-1.awswd` |
| WD107-PROD | AWS eu-west-2 (London) | `sirg-virtual.prod.wd107.awswd` | `s0111-agent-https.s0111.eu-west-2.awswd` |
| WD108-PROD | AWS us-east-2 (Ohio) | `sirg-virtual.prod.wd108.awswd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD109-PROD | AWS ap-northeast-1 (Tokyo) | `sirg-virtual.prod.wd109.awswd` | `s0128-agent-https.s0128.ap-northeast-1.awswd` |
| WD114-PROD | AWS us-gov-east-1 | `sirg-virtual.prod.wd114.awswd` | tbd |
| WD115-PROD | AWS us-east-2 (Ohio) | `sirg-virtual.prod.wd115.awswd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD116-PROD | AWS eu-central-1 (Germany) | `sirg-virtual.prod.wd116.awswd` | `s0005-agent-https.s0005.eu-central-1.awswd` |
| WD117-PROD | AWS ap-south-1 (Mumbai) | `sirg-virtual.prod.wd117.awswd` | `s0135-agent-https.s0135.ap-south-1.awswd` |
| WD118-PROD | EU Sovereign (Germany) | tbd | tbd |
| WD501-PROD | GCP us-east1 (S. Carolina) | `sirg-virtual.prod.wd501.gcpwd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD502-PROD | GCP europe-west1 (Belgium) | `sirg-virtual.prod.wd502.gcpwd` | `s0005-agent-https.s0005.eu-central-1.awswd` |
| WD503-PROD | GCP us-east1 (S. Carolina) | `sirg-virtual.prod.wd503.gcpwd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD504-PROD | GCP us-west1 (Oregon) | `sirg-virtual.prod.wd504.gcpwd` | `s0017-agent-https.s0017.us-west-2.awswd` |

## Non-Production / IMPL Environments

| WD Environment | Region | Galahad SNI | AgentGW SNI |
|----------------|--------|-------------|-------------|
| WD2-IMPL | Atlanta USA | `sirg.wd2-impl.cust.atl.wd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD3-IMPL | Dublin | `sirg.wd3-impl.cust.dub.wd` | `s0005-agent-https.s0005.eu-central-1.awswd` |
| WD5-IMPL | Portland USA | `sirg.wd5-impl.cust.pdx.wd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD10-IMPL | AWS ca-central-1 | `sirg-virtual.impl.wd10.awswd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD12-IMPL | AWS us-west-2 | `sirg-virtual.impl.wd12.awswd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD102-IMPL | AWS ap-southeast-1 | `sirg-virtual.impl.wd102.awswd` | `s0032-agent-https.s0032.ap-southeast-1.awswd` |
| WD103-IMPL | AWS eu-central-1 | `sirg-virtual.impl.wd103.awswd` | `s0005-agent-https.s0005.eu-central-1.awswd` |
| WD104-IMPL | AWS us-west-2 | `sirg-virtual.impl.wd104.awswd` | tbd |
| WD105-IMPL | AWS ap-southeast-2 | `sirg-virtual.impl.wd105.awswd` | `s0032-agent-https.s0032.ap-southeast-1.awswd` |
| WD107-IMPL | AWS eu-west-2 | `sirg-virtual.impl.wd107.awswd` | `s0111-agent-https.s0111.eu-west-2.awswd` |
| WD108-IMPL | AWS us-east-2 | `sirg-virtual.impl.wd108.awswd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD109-IMPL | AWS ap-northeast-1 | `sirg-virtual.impl.wd109.awswd` | `s0128-agent-https.s0128.ap-northeast-1.awswd` |
| WD114-IMPL | AWS us-gov-east-1 | `sirg-virtual.impl.wd114.awswd` | tbd |
| WD115-IMPL | AWS us-east-2 | `sirg-virtual.impl.wd115.awswd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD116-IMPL | AWS eu-central-1 | `sirg-virtual.impl.wd116.awswd` | `s0005-agent-https.s0005.eu-central-1.awswd` |
| WD117-IMPL | AWS ap-south-1 | `sirg-virtual.impl.wd117.awswd` | `s0135-agent-https.s0135.ap-south-1.awswd` |
| WD501-IMPL | GCP us-west1 | `sirg-virtual.impl.wd501.gcpwd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD502-IMPL | GCP europe-west1 | `sirg-virtual.impl.wd502.gcpwd` | `s0005-agent-https.s0005.eu-central-1.awswd` |
| WD503-IMPL | GCP us-east1 | `sirg-virtual.impl.wd503.gcpwd` | `s0017-agent-https.s0017.us-west-2.awswd` |
| WD504-IMPL | GCP us-west1 | `sirg-virtual.impl.wd504.gcpwd` | `s0017-agent-https.s0017.us-west-2.awswd` |

## WCPDEV Environments

| WD Environment | Region | Galahad SNI |
|----------------|--------|-------------|
| WD101-WCPDEV | AWS us-west-2 | `sirg-virtual.wcpdev.wd101.awswd` |
| WD102-WCPDEV | AWS ap-southeast-1 | `sirg-virtual.wcpdev.wd102.awswd` |
| WD103-WCPDEV | AWS eu-central-1 | `sirg-virtual.wcpdev.wd103.awswd` |
| WD104-WCPDEV | AWS us-west-2 | `sirg-virtual.wcpdev.wd104.awswd` |
| WD107-WCPDEV | AWS eu-west-2 | `sirg-virtual.wcpdev.wd107.awswd` |
| WD109-WCPDEV | AWS ap-northeast-1 | `sirg-virtual.wcpdev.wd109.awswd` |
| WD117-WCPDEV | AWS ap-south-1 | `sirg-virtual.wcpdev.wd117.awswd` |

## PERF Environments

| WD Environment | Region | Galahad SNI |
|----------------|--------|-------------|
| WD2-PERF | Atlanta USA | `sirg.wd2-perf.cust.atl.wd` |
| WD3-PERF | Dublin | `sirg.wd3-perf.cust.dub.wd` |
| WD5-PERF | Portland USA | `sirg.wd5-perf.cust.pdx.wd` |
| WD10-PERF | AWS ca-central-1 | `sirg-virtual.perf.wd10.awswd` |
| WD12-PERF | AWS us-west-2 | `sirg-virtual.perf.wd12.awswd` |
| WD102-PERF | AWS ap-southeast-1 | `sirg-virtual.perf.wd102.awswd` |
| WD103-PERF | AWS eu-central-1 | `sirg-virtual.perf.wd103.awswd` |
| WD105-PERF | AWS ap-southeast-2 | `sirg-virtual.perf.wd105.awswd` |
| WD107-PERF | AWS eu-west-2 | `sirg-virtual.perf.wd107.awswd` |
| WD108-PERF | AWS us-east-2 | `sirg-virtual.perf.wd108.awswd` |
| WD501-PERF | GCP us-west1 | `sirg-virtual.perf.wd501.gcpwd` |

## Dev/Test Environments (Dev Mesh)

| WD Environment | Galahad SNI |
|----------------|-------------|
| WD5-SVT | `galahad.svt.eng.pdx.wd` |
| WD5-SVT2 | `galahad.svt2.eng.pdx.wd` |
| WD5-SVT-INT | `galahad.svt-int.eng.pdx.wd` |
| WD11-IMPL | `galahad-virtual.wd11.impl.awswd` |
| WD11-SVT | `galahad-virtual.wd11.svt.awswd` |
| WD11-SVT-TRUNK | `galahad-virtual.wd11.svt.trunk.awswd` |
| WD500-SVT | `galahad-virtual.gcp.svt.gcpwd` |
| WD500-SVT-TRUNK | `galahad-virtual.wd500.svt.trunk.gcpwd` |

## Sales / Staging Environments

| WD Environment | Galahad SNI |
|----------------|-------------|
| WD99-SALES100 | `sirg-virtual.sales100.wd99.awswd` |
| WD99-SALES200 | `sirg-virtual.sales200.wd99.awswd` |
| WD99-SALES300 | `sirg-virtual.sales300.wd99.awswd` |
| WD100-STGIMPL | `sirg-virtual.stgimpl.wd100.awswd` |
| WD500-STGIMPL | `sirg-virtual.stgimpl.wd500.gcpwd` |
| WD500-STGPROD | `sirg-virtual.stgprod.wd500.gcpwd` |

## Notes

- **WDC environments** (WD1, WD3, WD5 prod) use format `sirg-virtual.prod.wdX.wd`
- **AWS Scylla environments** use format `sirg-virtual.<tier>.wdXXX.awswd`
- **GCP Scylla environments** use format `sirg-virtual.<tier>.wdXXX.gcpwd`
- **Dev environments** use `galahad-virtual.*` or `galahad.*` prefix and are on the **Dev mesh**
- Prod/Impl/PERF/WCPDEV environments are on the **Cust/Prod mesh**
