#!/usr/bin/env python3
"""Compare Workday data centers in HSAccountSettings vs Terragrunt wd_data_center_metadata.

Routing rule (HS shared-network proxy) — only two HS proxy homes:
  - us-east-1 metadata   → US + GCP-US DCs only
  - eu-central-1 metadata → Rest of the World: Europe, Canada, Asia Pacific, GCP-EU, …
    (Canada / wd10 is ROW → eu-central-1, per the HSDEV-45632 topology.)

Authoritative canonical region per DC is the catalog's `hsProxySni`
(aws/<env>/_shared/wd_data_centers.hcl). The geography heuristic below encodes the
same rule for DCs missing from the catalog, and a CATALOG DRIFT check flags any DC
whose catalog hsProxySni disagrees with its geography.

Network misalignment is decided per HS account: a tenant is misaligned when its
HiredScore home region (the `region:` field in the account's config.yml — NOT the
folder it lives in) differs from its WD DC's canonical proxy region. Both directions
are reported:
  - US table  ← HS us-east-1 tenant on an EU/ROW DC (WD not US)
  - EU table  ← HS eu-central-1 (EU/ROW) tenant on a US DC (WD US)

Canonical copy: hs-ai-knowledge/skills/platform-cloud/venice-linkage/scripts/compare_wd_data_centers.py
A thin redirect wrapper lives at terragrunt/scripts/compare_wd_data_centers.py so
`python3 scripts/compare_wd_data_centers.py` keeps working from the terragrunt repo.

This script reads three sibling repos (terragrunt, HSAccountSettings, k8s_resources).
By default it resolves them as siblings under $HSCODE (default ~/hiredscore/git); override
with TERRAGRUNT_ROOT / HS_ACCOUNT_SETTINGS_ROOT / K8S_RESOURCES_ROOT (or DC_CATALOG_PATH).

Uses DC geography from k8s_resources/infra-references/egress-proxy/wd_data_centers-details.md
(supplemented by region.hcl entries and manual overrides).

Usage:
  # From the skill copy (hs-ai-knowledge), with terragrunt checked out as a sibling repo:
  python3 skills/platform-cloud/venice-linkage/scripts/compare_wd_data_centers.py
  # From the terragrunt repo (via the redirect wrapper):
  python3 scripts/compare_wd_data_centers.py --env production --region us-east-1
  TERRAGRUNT_ROOT=... HS_ACCOUNT_SETTINGS_ROOT=... K8S_RESOURCES_ROOT=... python3 compare_wd_data_centers.py
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent


def resolve_terragrunt_root() -> Path:
    """Locate the terragrunt repo whether run from terragrunt/scripts or the skill copy."""
    if root := os.environ.get("TERRAGRUNT_ROOT"):
        return Path(root)
    # terragrunt/scripts/compare_wd_data_centers.py (or a redirect wrapper living there)
    if SCRIPT_DIR.name == "scripts" and (SCRIPT_DIR.parent / "aws").is_dir():
        return SCRIPT_DIR.parent
    # hs-ai-knowledge skill copy — sibling terragrunt under HSCODE / ~/hiredscore/git
    hscode = Path(os.environ.get("HSCODE", Path.home() / "hiredscore/git"))
    candidate = hscode / "terragrunt"
    if candidate.is_dir():
        return candidate
    return SCRIPT_DIR.parent.parent.parent.parent / "terragrunt"


def resolve_hs_root(tg_root: Path) -> Path:
    if root := os.environ.get("HS_ACCOUNT_SETTINGS_ROOT"):
        return Path(root)
    return tg_root.parent / "HSAccountSettings"


def resolve_dc_catalog(tg_root: Path) -> Path:
    if root := os.environ.get("K8S_RESOURCES_ROOT"):
        return Path(root) / "infra-references/egress-proxy/wd_data_centers-details.md"
    if root := os.environ.get("DC_CATALOG_PATH"):
        return Path(root)
    return (
        tg_root.parent
        / "k8s_resources/infra-references/egress-proxy/wd_data_centers-details.md"
    )


TERRAGRUNT_ROOT = resolve_terragrunt_root()
DEFAULT_HS_ROOT = resolve_hs_root(TERRAGRUNT_ROOT)
DEFAULT_DC_CATALOG = resolve_dc_catalog(TERRAGRUNT_ROOT)

REGION_FILES: dict[tuple[str, str], Path] = {
    ("production", "us-east-1"): TERRAGRUNT_ROOT
    / "aws/production/dplane/us-east-1/region.hcl",
    ("production", "eu-central-1"): TERRAGRUNT_ROOT
    / "aws/production/dplane/eu-central-1/region.hcl",
    ("preprod", "us-east-1"): TERRAGRUNT_ROOT
    / "aws/preprod/dplane/us-east-1/region.hcl",
    ("preprod", "eu-central-1"): TERRAGRUNT_ROOT
    / "aws/preprod/dplane/eu-central-1/region.hcl",
}

# Per-env canonical catalogs (two-layer model): map wdDataCenterId -> { privateUrl, region }.
# See .cursor/rules/wd-dc-network-alignment.mdc "Catalog vs membership".
CATALOG_FILES: dict[str, Path] = {
    "production": TERRAGRUNT_ROOT / "aws/production/_shared/wd_data_centers.hcl",
    "preprod": TERRAGRUNT_ROOT / "aws/preprod/_shared/wd_data_centers.hcl",
}

# Per (env, region) wd-network-missaligned-tenants items YAML (per-tenant override list).
MISALIGNED_FILES: dict[tuple[str, str], Path] = {
    (env, region): TERRAGRUNT_ROOT
    / f"aws/{env}/dplane/{region}/cells/shared-network/tenant-mapping/dynamodb"
    / "tables/wd-network-missaligned-tenants/wd-network-missaligned-tenants-items.yaml"
    for (env, region) in REGION_FILES
}

HS_ACCOUNT_FOLDERS = ("production", "preprod", "production_de")

# Catalog entry: "wd1-prod" = { privateUrl = "...", region = "..." }
TG_CATALOG_PATTERN = re.compile(
    r'"(?P<id>[^"]+)"\s*=\s*\{\s*privateUrl\s*=\s*"[^"]+"\s*,\s*region\s*=\s*"(?P<location>[^"]+)"',
    re.MULTILINE,
)
# Catalog hsProxySni (authoritative canonical region): ... hsProxySni = local.hsProxySniEuCentral1 }
TG_CATALOG_SNI_PATTERN = re.compile(
    r'"(?P<id>wd[^"]+)"\s*=\s*\{[^}]*?hsProxySni\s*=\s*local\.(?P<sni>hsProxySni\w+)',
    re.DOTALL,
)
# Membership: routed_dcs = { "wd1-prod" = {}, "wd2-prod" = { statelessCellId = "1003" }, ... }
# Body may span many lines; match keys only (avoid catching string values inside override objects).
TG_ROUTED_DCS_PATTERN = re.compile(
    r"routed_dcs\s*=\s*\{(?P<body>.*?)\n\s*\}",
    re.MULTILINE | re.DOTALL,
)
TG_ROUTED_DCS_ID_PATTERN = re.compile(r'"([^"]+)"\s*=\s*\{')
HS_DC_PATTERN = re.compile(r"^workday_data_center_name:\s*(\S+)", re.MULTILINE)
# Authoritative HS home region (`region:`) and the WD tenant ids the account owns.
HS_REGION_PATTERN = re.compile(r"^region:[ \t]*['\"]?([A-Za-z0-9-]+)", re.MULTILINE)
HS_WD_TENANTS_BLOCK = re.compile(
    r"^wd_tenants:[ \t]*\n((?:[ \t]*-[ \t]*\S+[ \t]*\n?)+)", re.MULTILINE
)
HS_WD_TENANT_ITEM = re.compile(r"-[ \t]*['\"]?([A-Za-z0-9_-]+)")
# wd_tenant_id rows inside the misaligned-tenants items YAML.
MISALIGNED_ID_PATTERN = re.compile(r'wd_tenant_id:\s*"([^"]+)"')

# Virtual SNI tables: | WD105-PROD | Asia Pacific | ap-southeast-2 | ...
MD_VIRTUAL_ROW = re.compile(
    r"^\|\s*WD([\w\d]+)-(PROD|IMPL)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|",
    re.IGNORECASE | re.MULTILINE,
)
# Complete reference: | WD103-PROD | Production | Europe | eu-central-1 | ...
MD_COMPLETE_ROW = re.compile(
    r"^\|\s*WD([\w\d]+)-(PROD|IMPL)\s*\|\s*(?:Production|Implementation)\s*\|\s*([^|]+?)\s*\|",
    re.IGNORECASE | re.MULTILINE,
)
# Legacy silo: | WD1-PROD | United States (Ashburn, VA) | ...
MD_LEGACY_ROW = re.compile(
    r"^\|\s*WD([\w\d]+)-(PROD|IMPL)\s*\|\s*(United States|Europe|Canada|Asia Pacific)[^|]*\|",
    re.IGNORECASE | re.MULTILINE,
)

# US markers → us-east-1. Canada (canada / ca-central) is intentionally NOT here:
# it is Rest-of-World and routes to eu-central-1 (see classify_proxy_region).
US_LOCATION_MARKERS = (
    "united states",
    "us-atlanta",
    "us-ashburn",
    "us-east",
    "us-west",
    "us-gov",
    "gcp-us",
    "portland",
    "ashburn",
    "atlanta",
    "columbus",
    "oregon",
    "ohio",
    "fedramp",
    "us federal",
)

# Canada markers → eu-central-1 (Rest of the World).
CANADA_LOCATION_MARKERS = ("canada", "ca-central", "ca-")

MANUAL_DC_GEO: dict[str, tuple[str, str]] = {
    "wd2-prod": ("United States", "us-atlanta-1 (legacy silo)"),
    "wd2-impl": ("United States", "us-atlanta-1 (legacy silo)"),
    "wd118-impl": ("Unknown", "not in DC catalog — verify manually"),
    "wd99": ("United States", "sales/demo (wd99-sales*)"),
}


@dataclass(frozen=True)
class DcInfo:
    dc_id: str
    tier: str  # production | preprod | other
    geography: str
    wd_location: str
    proxy_region: str  # us-east-1 | eu-central-1 | unknown


@dataclass(frozen=True)
class Account:
    folder: str  # production | preprod | production_de
    name: str  # account_settings/<folder>/<name>
    hs_region: str  # from `region:` (authoritative HS home); folder fallback
    wd_dc: str  # workday_data_center_name
    wd_tenants: tuple[str, ...]


def normalize_dc_id(raw: str) -> str:
    return raw.strip().lower()


def tier_from_suffix(dc_id: str) -> str:
    if dc_id.endswith("-prod") or dc_id.endswith("-stgprod"):
        return "production"
    if dc_id.endswith("-impl") or dc_id.endswith("-stgimpl"):
        return "preprod"
    return "other"


def classify_proxy_region(geography: str, wd_location: str) -> str:
    geo = geography.lower().strip()
    loc = wd_location.lower().strip()
    if geo in {"unknown", "tbd"} or "verify manually" in loc:
        return "unknown"
    # Canada is Rest of the World → eu-central-1 (checked before US markers).
    if (
        any(m in geo for m in CANADA_LOCATION_MARKERS)
        or loc.startswith("ca-")
        or "ca-central" in loc
    ):
        return "eu-central-1"
    if any(m in geo or m in loc for m in US_LOCATION_MARKERS):
        return "us-east-1"
    # Substring match: markdown geographies are verbose (e.g. "Europe (Dublin, Ireland)").
    if "europe" in geo or "asia pacific" in geo or "dublin" in geo or "ireland" in geo:
        return "eu-central-1"
    if (
        loc.startswith("gcp-eu")
        or loc.startswith("eu-")
        or "dublin" in loc
        or "ireland" in loc
    ):
        return "eu-central-1"
    if loc.startswith("ap-"):
        return "eu-central-1"
    if loc.startswith("gcp-us") or loc.startswith("us-"):
        return "us-east-1"
    return "unknown"


def _add_catalog_entry(
    catalog: dict[str, tuple[str, str]],
    dc_id: str,
    geography: str,
    wd_location: str,
    *,
    overwrite: bool = False,
) -> None:
    geo = geography.strip()
    loc = wd_location.strip() or geo
    if geo.lower() in {"production", "implementation", "performance", "tbd", ""}:
        return
    if dc_id in catalog and not overwrite:
        return
    catalog[dc_id] = (geo, loc)


def parse_dc_catalog(
    catalog_path: Path, region_files: dict[tuple[str, str], Path]
) -> dict[str, DcInfo]:
    catalog: dict[str, tuple[str, str]] = {}

    if catalog_path.exists():
        text = catalog_path.read_text()
        # Prefer virtual SNI tables (first ~60 lines) — geography is column 2
        for match in MD_VIRTUAL_ROW.finditer(text):
            num, suffix, geography, aws_region = match.groups()
            dc_id = normalize_dc_id(f"wd{num}-{suffix.lower()}")
            _add_catalog_entry(catalog, dc_id, geography, aws_region.strip())

        for match in MD_COMPLETE_ROW.finditer(text):
            num, suffix, geography = match.groups()
            dc_id = normalize_dc_id(f"wd{num}-{suffix.lower()}")
            # Fill gaps only — virtual SNI table has better aws_region column
            _add_catalog_entry(
                catalog, dc_id, geography, geography.strip(), overwrite=False
            )

        for match in MD_LEGACY_ROW.finditer(text):
            num, suffix, geography = match.groups()
            dc_id = normalize_dc_id(f"wd{num}-{suffix.lower()}")
            _add_catalog_entry(catalog, dc_id, geography, geography.strip())

    for dc_id, (geo, loc) in MANUAL_DC_GEO.items():
        catalog[normalize_dc_id(dc_id)] = (geo, loc)

    # Fill gaps from the per-env Terragrunt catalogs (two-layer model). Same intent
    # as the legacy per-item parse — supplements DCs missing from the markdown catalog.
    for tg_catalog_path in CATALOG_FILES.values():
        if not tg_catalog_path.exists():
            continue
        for match in TG_CATALOG_PATTERN.finditer(tg_catalog_path.read_text()):
            dc_id = normalize_dc_id(match.group("id"))
            wd_location = match.group("location").strip()
            if dc_id in catalog:
                continue
            geo = "United States"
            if wd_location.startswith("ca-") or "ca-central" in wd_location:
                geo = "Canada"
            elif classify_proxy_region("", wd_location) == "eu-central-1":
                geo = "Europe"
                if wd_location.startswith("ap-"):
                    geo = "Asia Pacific"
            catalog[dc_id] = (geo, wd_location)

    result: dict[str, DcInfo] = {}
    for dc_id, (geography, wd_location) in catalog.items():
        result[dc_id] = DcInfo(
            dc_id=dc_id,
            tier=tier_from_suffix(dc_id),
            geography=geography,
            wd_location=wd_location,
            proxy_region=classify_proxy_region(geography, wd_location),
        )
    return result


def sni_local_to_region(name: str) -> str:
    if name.endswith("EuCentral1"):
        return "eu-central-1"
    if name.endswith("UsEast1"):
        return "us-east-1"
    return "unknown"


def parse_catalog_hs_proxy_sni() -> dict[str, str]:
    """Map dc_id -> canonical HS proxy region from each catalog's hsProxySni (source of truth)."""
    out: dict[str, str] = {}
    for path in CATALOG_FILES.values():
        if not path.exists():
            continue
        for match in TG_CATALOG_SNI_PATTERN.finditer(path.read_text()):
            out[normalize_dc_id(match.group("id"))] = sni_local_to_region(
                match.group("sni")
            )
    return out


def parse_terragrunt_by_env_region(
    region_files: dict[tuple[str, str], Path],
) -> dict[tuple[str, str], set[str]]:
    out: dict[tuple[str, str], set[str]] = {}
    for key, path in region_files.items():
        if not path.exists():
            out[key] = set()
            continue
        text = path.read_text()
        configured: set[str] = set()
        # Two-layer model: routed_dcs = [ "wd1-prod", ... ]
        for block in TG_ROUTED_DCS_PATTERN.finditer(text):
            for dc_id in TG_ROUTED_DCS_ID_PATTERN.findall(block.group("body")):
                configured.add(normalize_dc_id(dc_id))
        # Backwards-compat: pick up legacy wdDataCenterId = "..." entries if any remain.
        for dc_id in re.findall(r'wdDataCenterId\s*=\s*"([^"]+)"', text):
            configured.add(normalize_dc_id(dc_id))
        out[key] = configured
    return out


def parse_all_hs_usage(hs_root: Path) -> dict[str, list[str]]:
    usage: dict[str, list[str]] = defaultdict(list)
    base = hs_root / "account_settings"
    for folder in HS_ACCOUNT_FOLDERS:
        folder_path = base / folder
        if not folder_path.exists():
            continue
        for config in sorted(folder_path.glob("*/config.yml")):
            match = HS_DC_PATTERN.search(config.read_text())
            if match:
                usage[normalize_dc_id(match.group(1))].append(
                    f"{folder}/{config.parent.name}"
                )
    return dict(usage)


def hs_home_region(folder: str) -> str:
    return "us-east-1" if folder in {"production", "preprod"} else "eu-central-1"


def parse_hs_accounts(hs_root: Path) -> list[Account]:
    """Parse each HSAccountSettings config: HS home `region:`, WD DC, and wd_tenants."""
    accounts: list[Account] = []
    base = hs_root / "account_settings"
    for folder in HS_ACCOUNT_FOLDERS:
        folder_path = base / folder
        if not folder_path.exists():
            continue
        for config in sorted(folder_path.glob("*/config.yml")):
            text = config.read_text()
            dc_match = HS_DC_PATTERN.search(text)
            if not dc_match:
                continue
            region_match = HS_REGION_PATTERN.search(text)
            # region: is authoritative; fall back to folder only when absent.
            hs_region = (
                region_match.group(1).strip()
                if region_match
                else hs_home_region(folder)
            )
            block = HS_WD_TENANTS_BLOCK.search(text)
            tenants = tuple(HS_WD_TENANT_ITEM.findall(block.group(1))) if block else ()
            accounts.append(
                Account(
                    folder=folder,
                    name=config.parent.name,
                    hs_region=hs_region,
                    wd_dc=normalize_dc_id(dc_match.group(1)),
                    wd_tenants=tenants,
                )
            )
    return accounts


def parse_misaligned_yaml(path: Path) -> set[str]:
    if not path.exists():
        return set()
    return set(MISALIGNED_ID_PATTERN.findall(path.read_text()))


def dc_proxy_region(
    dc_id: str, catalog: dict[str, DcInfo], catalog_sni: dict[str, str]
) -> str:
    """Authoritative DC proxy region: catalog `hsProxySni` wins; geography is the fallback."""
    sni = catalog_sni.get(dc_id)
    if sni and sni != "unknown":
        return sni
    info = catalog.get(dc_id)
    return info.proxy_region if info else "unknown"


def compute_misaligned(
    accounts: list[Account], catalog: dict[str, DcInfo], catalog_sni: dict[str, str]
) -> tuple[
    dict[tuple[str, str], list[tuple[str, str, str]]], list[tuple[Account, str]]
]:
    """Authoritative misalignment: HS `region:` != DC canonical proxy region.

    A misaligned tenant is overridden to its HS home region, so it belongs in the
    (DC tier, HS home region) table.
    """
    out: dict[tuple[str, str], list[tuple[str, str, str]]] = defaultdict(list)
    issues: list[tuple[Account, str]] = []
    for acc in accounts:
        env = tier_from_suffix(acc.wd_dc)
        if env not in {"production", "preprod"}:
            continue
        proxy = dc_proxy_region(acc.wd_dc, catalog, catalog_sni)
        if proxy == "unknown":
            issues.append((acc, f"DC {acc.wd_dc} not in catalog / proxy unknown"))
            continue
        if acc.hs_region not in {"us-east-1", "eu-central-1"}:
            issues.append((acc, f"unrecognized region: {acc.hs_region!r}"))
            continue
        if acc.hs_region != proxy:
            # Table is keyed by the WD tenant id (wd_tenants:), NOT the HS folder
            # code — they diverge in preprod (e.g. lendlease -> lendlease1). Never
            # guess the WD id from the folder name; flag if it is missing.
            if not acc.wd_tenants:
                issues.append(
                    (
                        acc,
                        "misaligned but no wd_tenants: in config — cannot resolve WD id",
                    )
                )
                continue
            for tid in acc.wd_tenants:
                out[(env, acc.hs_region)].append((tid, acc.name, acc.wd_dc))
    return out, issues


def report_misaligned(
    accounts: list[Account], catalog: dict[str, DcInfo], catalog_sni: dict[str, str]
) -> bool:
    """Print, per (env, region) table, the authoritative misaligned set vs the YAML."""
    authoritative, issues = compute_misaligned(accounts, catalog, catalog_sni)
    action = False
    print("\n" + "=" * 80)
    print("NETWORK-MISALIGNED TENANTS (authoritative: HS `region:` vs DC proxy tier)")
    print("  US table = HS us-east-1 tenant on EU/ROW DC (WD not US)")
    print("  EU table = HS eu-central-1 (EU/ROW) tenant on US DC (WD US)")
    print("=" * 80)
    for (env, region), path in sorted(MISALIGNED_FILES.items()):
        rows = authoritative.get((env, region), [])
        details = {tid: (nm, dc) for (tid, nm, dc) in rows}
        auth_ids = set(details)
        yaml_ids = parse_misaligned_yaml(path)
        stale = sorted(yaml_ids - auth_ids)
        missing = sorted(auth_ids - yaml_ids)
        print(f"\n── {env} / {region} ──  ({path.relative_to(TERRAGRUNT_ROOT)})")
        print(
            f"  authoritative misaligned: {len(auth_ids)} | currently in YAML: {len(yaml_ids)}"
        )
        if stale:
            action = True
            print(
                f"  STALE — in YAML but NOT misaligned by region: ({len(stale)}) → remove:"
            )
            for tid in stale:
                print(f"    - {tid}")
        if missing:
            action = True
            print(
                f"  MISSING — misaligned by region: but absent from YAML ({len(missing)}) → add:"
            )
            for tid in missing:
                nm, dc = details.get(tid, ("?", "?"))
                print(f"    - {tid}  ({nm} on {dc})")
        if not stale and not missing:
            print("  OK — YAML matches authoritative set")
    if issues:
        print(f"\n  NOTE — {len(issues)} account(s) could not be classified (review):")
        for acc, why in sorted(issues, key=lambda x: (x[0].folder, x[0].name))[:60]:
            print(f"    • {acc.folder}/{acc.name} — {why}")
    print("=" * 80)
    return action


def fmt_info(info: DcInfo | None) -> str:
    if not info:
        return "unknown location"
    return f"{info.geography} / {info.wd_location} → {info.proxy_region}"


def analyze(
    hs_root: Path,
    catalog_path: Path,
    tg_env: str | None = None,
    aws_region: str | None = None,
    show_unused: bool = True,
) -> int:
    catalog = parse_dc_catalog(catalog_path, REGION_FILES)
    configured = parse_terragrunt_by_env_region(REGION_FILES)
    hs_accounts = parse_hs_accounts(hs_root)
    hs_usage_dd: dict[str, list[str]] = defaultdict(list)
    account_region: dict[str, str] = {}
    for acc in hs_accounts:
        key = f"{acc.folder}/{acc.name}"
        hs_usage_dd[acc.wd_dc].append(key)
        account_region[key] = acc.hs_region
    hs_usage = dict(hs_usage_dd)
    catalog_sni = parse_catalog_hs_proxy_sni()

    targets = [
        (env, region)
        for (env, region) in REGION_FILES
        if (tg_env is None or env == tg_env)
        and (aws_region is None or region == aws_region)
    ]
    if not targets:
        print("No matching env/region combinations.", file=sys.stderr)
        return 2

    has_action_items = False
    print("WD DATA CENTER GAP ANALYSIS (location-aware)")
    print(
        "Rule: US / GCP-US DCs → us-east-1 metadata | ROW (EU, Canada, APAC, GCP-EU) → eu-central-1"
    )
    print(f"HSAccountSettings: {hs_root}")
    print(f"DC catalog: {catalog_path}")
    print("=" * 80)

    # Catalog drift: catalog hsProxySni (source of truth in the repo) vs geography rule.
    drift = []
    for dc_id, sni_region in sorted(catalog_sni.items()):
        info = catalog.get(dc_id)
        if not info or info.proxy_region == "unknown" or sni_region == "unknown":
            continue
        if info.proxy_region != sni_region:
            drift.append((dc_id, sni_region, info.proxy_region))
    if drift:
        has_action_items = True
        print(
            f"\nCATALOG DRIFT — hsProxySni disagrees with DC geography ({len(drift)}):"
        )
        print(
            "  (fix hsProxySni in aws/<env>/_shared/wd_data_centers.hcl, e.g. Canada/wd10 → hsProxySniEuCentral1)"
        )
        for dc_id, sni_region, geo_region in drift:
            print(
                f"    • {dc_id}: catalog hsProxySni → {sni_region}, but geography → {geo_region}"
            )
        print("=" * 80)

    for env, proxy_region in sorted(targets):
        configured_here = configured.get((env, proxy_region), set())

        # HS-used DCs that geography says belong in THIS proxy region + tier
        used_should_be_here: dict[str, list[str]] = defaultdict(list)
        for dc_id, accounts in hs_usage.items():
            info = catalog.get(dc_id)
            if not info or info.tier != env or info.proxy_region != proxy_region:
                continue
            used_should_be_here[dc_id].extend(accounts)

        missing = sorted(set(used_should_be_here) - configured_here)

        wrong_region = []
        for dc_id in sorted(configured_here):
            info = catalog.get(dc_id)
            if info and info.proxy_region not in {proxy_region, "unknown"}:
                wrong_region.append((dc_id, info))

        # US-folder accounts using ROW DCs (correctly in eu-central-1, not us-east-1)
        us_accounts_on_row_dcs: dict[str, list[str]] = defaultdict(list)
        if proxy_region == "eu-central-1":
            for dc_id, accounts in hs_usage.items():
                info = catalog.get(dc_id)
                if not info or info.tier != env or info.proxy_region != "eu-central-1":
                    continue
                for account in accounts:
                    if account_region.get(account) == "us-east-1":
                        us_accounts_on_row_dcs[dc_id].append(account)

        unknown_used = sorted(
            dc_id
            for dc_id in hs_usage
            if dc_id not in catalog
            and (
                (env == "production" and dc_id.endswith("-prod"))
                or (env == "preprod" and dc_id.endswith("-impl"))
            )
        )

        unused = sorted(configured_here - set(used_should_be_here))

        print(f"\n{'─' * 80}")
        print(f"ENV: {env.upper()}  |  PROXY REGION: {proxy_region}")
        print(
            f"Terragrunt: {REGION_FILES[(env, proxy_region)].relative_to(TERRAGRUNT_ROOT)}"
        )
        print(
            f"Configured ({len(configured_here)}): {', '.join(sorted(configured_here))}"
        )

        if missing:
            has_action_items = True
            print(f"\n  SHOULD ADD to {proxy_region} metadata ({len(missing)}):")
            for dc_id in missing:
                info = catalog[dc_id]
                accounts = used_should_be_here[dc_id]
                preview = ", ".join(accounts[:6])
                suffix = "..." if len(accounts) > 6 else ""
                print(
                    f"    • {dc_id}  [{fmt_info(info)}]  ({len(accounts)} HS: {preview}{suffix})"
                )
        else:
            print(f"\n  OK — all HS-used {env} DCs for {proxy_region} are configured")

        if wrong_region:
            has_action_items = True
            print(
                f"\n  WRONG REGION — remove from {proxy_region} or fix geography ({len(wrong_region)}):"
            )
            for dc_id, info in wrong_region:
                print(f"    • {dc_id}  [{fmt_info(info)}]")

        if us_accounts_on_row_dcs:
            print(
                "\n  US HS accounts on ROW DCs (eu-central-1 metadata is correct; "
                "may need wd-network-missaligned-tenants for US cells):"
            )
            for dc_id in sorted(us_accounts_on_row_dcs):
                info = catalog.get(dc_id)
                accounts = us_accounts_on_row_dcs[dc_id]
                print(
                    f"    • {dc_id} [{info.geography if info else '?'}] — {len(accounts)} US account(s)"
                )

        if unknown_used:
            has_action_items = True
            print(
                f"\n  UNKNOWN DC — add to catalog / verify geography ({len(unknown_used)}):"
            )
            for dc_id in unknown_used:
                accounts = hs_usage[dc_id]
                print(f"    • {dc_id}  ({len(accounts)} HS: {', '.join(accounts[:4])})")

        if show_unused and unused:
            print(f"\n  Configured but unused by HS at this tier ({len(unused)}):")
            for dc_id in unused:
                info = catalog.get(dc_id)
                print(f"    • {dc_id}  [{info.geography if info else '?'}]")

    misaligned_action = report_misaligned(hs_accounts, catalog, catalog_sni)

    return 1 if (has_action_items or misaligned_action) else 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--hs-root", type=Path, default=DEFAULT_HS_ROOT)
    parser.add_argument("--dc-catalog", type=Path, default=DEFAULT_DC_CATALOG)
    parser.add_argument("--env", choices=["production", "preprod"])
    parser.add_argument("--region", choices=["us-east-1", "eu-central-1"])
    parser.add_argument("--hide-unused", action="store_true")
    args = parser.parse_args()

    if not args.hs_root.exists():
        print(f"HSAccountSettings not found at {args.hs_root}", file=sys.stderr)
        sys.exit(2)

    sys.exit(
        analyze(
            args.hs_root,
            args.dc_catalog,
            tg_env=args.env,
            aws_region=args.region,
            show_unused=not args.hide_unused,
        )
    )


if __name__ == "__main__":
    main()
