"""
Local data-sync fetch helper for HiredScore debug skills.

Replaces the old ``mongo_debug_helper`` (direct MongoDB Atlas connection via
``launch.json`` credentials). Instead of connecting to a live production /
preprod Atlas cluster, debug runs now operate against a **local ephemeral
MongoDB** that is seeded from data exported to S3 by the ``mongodb-data-sync``
Argo workflow (``mongo-subset-export-workflows``).

Flow
----
1. (agent, via Capybara MCP) trigger ``mongo-subset-export-workflows`` to export
   the account's data to ``s3://hs-mongo-data-sync-us/<dataset_name>/``.
2. (host) ``python datasync_fetch.py seed --dataset-name <name>`` downloads the
   export to ``/tmp/hs_debug_data/<name>/`` and restores it into a throwaway
   local ``mongo`` Docker container, then prints the ``LOCAL_MONGO_URI`` to use.
3. (container) the debug script imports this module; ``connect_mongo_db`` /
   ``connect_mongo_client`` return handles to the local seeded Mongo and
   ``patch_hs_mongo_to_local`` forces the in-container HS service code to use it
   as well. No production/preprod credentials are involved anywhere.

This module is intentionally a drop-in for the names the debug scripts used to
import from ``mongo_debug_helper`` (``resolve_credentials``,
``connect_mongo_client``, ``connect_mongo_db``, ``setup_base_env``,
``build_mongo_uri``) so the scripts need only swap the import.
"""

import json
import os
import re
import sys
from datetime import UTC, datetime

# Bucket the mongodb-data-sync export workflow writes to (US only).
S3_BUCKET = "hs-mongo-data-sync-us"

# Default host port for the local ephemeral mongo (avoids clashing with a
# developer's own mongod on 27017). Reachable from inside the service
# container via host.docker.internal.
DEFAULT_LOCAL_PORT = "47017"
DEFAULT_CONTAINER_NAME = "hs-debug-local-mongo"
LOCAL_DATA_ROOT = "/tmp/hs_debug_data"
SOURCE_NAME_PATTERN = re.compile(r"^[a-z0-9_]+$")

# Host-side reads of hs-mongo-data-sync-us must use the production-qa/tooling
# account profile (typically ``default``). Cell profiles such as preprod/production
# assume hiredscore-ml in dplane accounts and are denied by the bucket policy.
DATASYNC_S3_AWS_PROFILE_DEFAULT = "default"
DATASYNC_UNSUPPORTED_S3_AWS_PROFILES = frozenset(
    {
        "preprod",
        "production",
        "dev-dplane",
    }
)


def resolve_datasync_s3_aws_profile(explicit=None):
    """Return the AWS profile for host-side reads of ``hs-mongo-data-sync-us``."""
    if explicit:
        return explicit
    for env_key in ("HS_DATASYNC_AWS_PROFILE", "DATASYNC_AWS_PROFILE"):
        value = os.environ.get(env_key)
        if value:
            return value
    aws_profile = os.environ.get("AWS_PROFILE")
    if aws_profile and aws_profile not in DATASYNC_UNSUPPORTED_S3_AWS_PROFILES:
        return aws_profile
    if aws_profile in DATASYNC_UNSUPPORTED_S3_AWS_PROFILES:
        print(
            f"[WARN] AWS_PROFILE={aws_profile} cannot read s3://{S3_BUCKET} "
            f"(bucket is in the production-qa/tooling account). "
            f"Using {DATASYNC_S3_AWS_PROFILE_DEFAULT} for S3 download.",
            file=sys.stderr,
        )
    return DATASYNC_S3_AWS_PROFILE_DEFAULT


def make_s3_client(aws_profile=None):
    """Build a boto3 S3 client using the data-sync download profile."""
    import boto3

    profile = resolve_datasync_s3_aws_profile(aws_profile)
    region = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
    print(
        f"[INFO] Using AWS profile '{profile}' for S3 download from s3://{S3_BUCKET}/"
    )
    session = boto3.Session(profile_name=profile, region_name=region)
    return session.client("s3")


# ---------------------------------------------------------------------------
# Local-URI resolution (used inside the service container)
# ---------------------------------------------------------------------------


def get_local_uri():
    """Return the local seeded-Mongo URI.

    Read from ``LOCAL_MONGO_URI`` (set when the service container is launched).
    Falls back to ``host.docker.internal`` on the default port so the service
    container can reach a local mongo published on the host.
    """
    uri = os.environ.get("LOCAL_MONGO_URI")
    if uri:
        return uri
    port = os.environ.get("LOCAL_MONGO_PORT", DEFAULT_LOCAL_PORT)
    return f"mongodb://host.docker.internal:{port}/?directConnection=true"


# ---------------------------------------------------------------------------
# Drop-in shims for the old mongo_debug_helper API (Atlas args are ignored)
# ---------------------------------------------------------------------------


def build_mongo_uri(host=None, username=None, password=None):
    """Return the local seeded-Mongo URI (Atlas args ignored)."""
    return get_local_uri()


def resolve_credentials(
    environment, cell, password=None, username_override=None, host_override=None
):
    """Compatibility shim. No Atlas credentials are resolved anymore.

    Returns ``(host, username)`` placeholders so existing callers keep working;
    the actual connection target is the local seeded Mongo.
    """
    host = host_override or get_local_uri()
    username = username_override or os.environ.get("USER", "local")
    return host, username


def connect_mongo_client(host=None, username=None, password=None):
    """Return a pymongo MongoClient connected to the local seeded Mongo."""
    from pymongo import MongoClient

    uri = get_local_uri()
    print("[INFO] Connecting to LOCAL seeded MongoDB (data-sync)...")
    print(f"  URI: {uri}")
    client = MongoClient(uri)
    client.admin.command("ping")
    print("[OK] Connected to local seeded MongoDB")
    return client


def connect_mongo_db(host=None, username=None, password=None, db_name=None):
    """Return a pymongo Database handle on the local seeded Mongo."""
    client = connect_mongo_client(host, username, password)
    require_database(client, db_name)
    db = client[db_name]
    print(f"[OK] Using local database {db_name}")
    return db


def require_database(client, db_name, collection_name=None):
    """Fail with reseeding guidance when a logical source database is absent."""
    database_names = set(client.list_database_names())
    if db_name not in database_names:
        local_variant = next(
            (
                database
                for database in database_names
                if database.endswith("_local")
                and db_name.startswith(f"{database[: -len('_local')]}_")
            ),
            None,
        )
        detail = ""
        if local_variant:
            detail = (
                f" Found '{local_variant}', which means the export was seeded without "
                "source-environment remapping."
            )
        available = ", ".join(sorted(database_names)) or "(none)"
        raise RuntimeError(
            f"Required local database '{db_name}' is missing.{detail} "
            "Re-run datasync_fetch.py seed with --source-environment and --source-cell. "
            f"Available databases: {available}"
        )
    if (
        collection_name
        and collection_name not in client[db_name].list_collection_names()
    ):
        available = (
            ", ".join(sorted(client[db_name].list_collection_names())) or "(none)"
        )
        raise RuntimeError(
            f"Required collection '{db_name}.{collection_name}' is missing. "
            f"Available collections: {available}"
        )
    return client[db_name]


def setup_base_env(environment, cell, host=None, username=None, password=None):
    """Set HS env vars for a local-Mongo debug run.

    The ``SD_MONGODB_ATLAS_*`` vars are set to harmless local placeholders so
    HSConfiguration can build *a* connection string at import time; the actual
    client is forced to the local seeded Mongo by ``patch_hs_mongo_to_local``.
    """
    env_upper = environment.upper()
    local_uri = get_local_uri()
    os.environ["HIREDSCORE_CELL"] = cell
    os.environ["HIREDSCORE_ENVIRONMENT"] = environment
    os.environ["LOCAL_MONGO_URI"] = local_uri
    # Force boto3 to fall back to ~/.aws instead of empty HSConfiguration templates.
    os.environ["USE_IRSA_FOR_AWS_S3_ACCESS"] = "true"
    os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    if cell != "0000":
        os.environ.setdefault("AWS_PROFILE", environment)
    os.environ[
        f"SD_MONGODB_ATLAS_HIREDSCORE_APPLICATIVE_SECRET_ENABLED_{env_upper}_{cell}"
    ] = "True"
    os.environ[
        f"SD_MONGODB_ATLAS_HIREDSCORE_APPLICATIVE_SECRET_HOST_{env_upper}_{cell}"
    ] = "host.docker.internal"
    os.environ[
        f"SD_MONGODB_ATLAS_HIREDSCORE_APPLICATIVE_SECRET_USERNAME_{env_upper}_{cell}"
    ] = "local"
    os.environ[
        f"SD_MONGODB_ATLAS_HIREDSCORE_APPLICATIVE_SECRET_PASSWORD_{env_upper}_{cell}"
    ] = "local"


# ---------------------------------------------------------------------------
# Force the in-container HS service code onto the local seeded Mongo
# ---------------------------------------------------------------------------


def patch_hs_mongo_to_local(local_uri=None):
    """Monkeypatch the HS Mongo client factory to use the local seeded Mongo.

    ``hs_gimme.db_facade.mongo_utils.get_mongo_client`` is the single chokepoint
    that turns a connection string into a ``MongoClient`` (used by
    ``get_mongo_client_db`` and the db_facade factory). We replace it so every
    service-side DB access goes to the local seeded Mongo regardless of the
    Atlas connection string HSConfiguration would otherwise build. The local
    Mongo is restored with the original DB names (e.g. ``boston_production``),
    so ``client[db_name]`` lookups still resolve.
    """
    from pymongo import MongoClient

    uri = local_uri or get_local_uri()
    client = MongoClient(uri)

    def _get_local_client(connection_string, connect=False):  # noqa: ARG001
        return client

    patched = []
    try:
        from hs_gimme.db_facade import mongo_utils

        mongo_utils.get_mongo_client = _get_local_client
        patched.append("hs_gimme.db_facade.mongo_utils.get_mongo_client")
    except Exception as exc:  # pragma: no cover - defensive
        print(f"[WARN] Could not patch mongo_utils.get_mongo_client: {exc}")
    try:
        from hs_gimme.db_facade import db_facade_factory

        if hasattr(db_facade_factory, "get_mongo_client"):
            db_facade_factory.get_mongo_client = _get_local_client
            patched.append("hs_gimme.db_facade.db_facade_factory.get_mongo_client")
    except Exception:
        pass
    print(
        f"[OK] Patched HS Mongo client -> local seeded Mongo ({uri}); "
        f"targets: {', '.join(patched) or 'none'}"
    )
    return client


# ===========================================================================
# Host-side CLI: download the S3 export and seed a local ephemeral Mongo
# ===========================================================================


def download_dataset(dataset_name, dest=None, aws_profile=None):
    """Download ``s3://hs-mongo-data-sync-us/<dataset_name>/`` to a local dir."""
    from botocore.exceptions import ClientError

    dest = dest or os.path.join(LOCAL_DATA_ROOT, dataset_name)
    os.makedirs(dest, exist_ok=True)
    s3 = make_s3_client(aws_profile)
    prefix = f"{dataset_name.strip('/')}/"
    paginator = s3.get_paginator("list_objects_v2")
    count = 0
    try:
        for page in paginator.paginate(Bucket=S3_BUCKET, Prefix=prefix):
            for obj in page.get("Contents", []):
                key = obj["Key"]
                rel = key[len(prefix) :]
                if not rel:
                    continue
                target = os.path.join(dest, rel)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                s3.download_file(S3_BUCKET, key, target)
                count += 1
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code", "")
        if error_code in {"AccessDenied", "403", "AllAccessDisabled"}:
            profile = resolve_datasync_s3_aws_profile(aws_profile)
            print(
                f"[ERROR] S3 access denied for profile '{profile}' on s3://{S3_BUCKET}/. "
                "Host-side data-sync downloads must use the production-qa/tooling profile "
                f"({DATASYNC_S3_AWS_PROFILE_DEFAULT}), not the source-environment profile "
                "(preprod/production). Set HS_DATASYNC_AWS_PROFILE=default or pass "
                "--aws-profile default.",
                file=sys.stderr,
            )
            sys.exit(5)
        raise
    if count == 0:
        print(f"[ERROR] No objects under s3://{S3_BUCKET}/{prefix}", file=sys.stderr)
        sys.exit(2)
    print(f"[OK] Downloaded {count} object(s) to {dest}")
    return dest


def _run(cmd, **kwargs):
    import subprocess

    print(f"  $ {' '.join(cmd)}")
    return subprocess.run(cmd, check=True, **kwargs)


def start_local_mongo(container_name=DEFAULT_CONTAINER_NAME, port=DEFAULT_LOCAL_PORT):
    """Start a throwaway local mongo Docker container (mongodb tools bundled)."""
    import subprocess
    import time

    subprocess.run(
        ["docker", "rm", "-f", container_name], capture_output=True, check=False
    )
    # mongo:5.0 bundles mongorestore/mongodump; later images split the tools out.
    _run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            container_name,
            "-p",
            f"{port}:27017",
            "mongo:5.0",
        ]
    )
    for _ in range(30):
        res = subprocess.run(
            [
                "docker",
                "exec",
                container_name,
                "mongo",
                "--quiet",
                "--eval",
                "db.adminCommand('ping').ok",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and "1" in (res.stdout or ""):
            print(f"[OK] Local mongo ready on localhost:{port}")
            return container_name
        time.sleep(1)
    print("[ERROR] Local mongo did not become ready", file=sys.stderr)
    sys.exit(3)


def restore_dump(local_dir, container_name=DEFAULT_CONTAINER_NAME, rename_ns=None):
    """mongorestore the downloaded export into the local mongo container.

    Handles both a mongodump directory tree (``<db>/<coll>.bson[.gz]``) and a
    single mongodump ``--archive`` file, plus JSON collection arrays
    (``<db>/<coll>.json``).

    ``rename_ns`` is an optional list of ``"SRC_DB:DST_DB"`` strings; each adds a
    ``--nsFrom SRC_DB.* --nsTo DST_DB.*`` remap (e.g. to land a
    ``acme_production`` dump in ``acme_local``).
    """
    import glob

    container_dir = "/dump"
    _run(["docker", "cp", local_dir + "/.", f"{container_name}:{container_dir}"])

    ns_args = []
    for mapping in rename_ns or []:
        src, _, dst = mapping.partition(":")
        if src and dst:
            ns_args += ["--nsFrom", f"{src}.*", "--nsTo", f"{dst}.*"]

    archives = (
        glob.glob(os.path.join(local_dir, "*.archive"))
        + glob.glob(os.path.join(local_dir, "*.archive.gz"))
        + glob.glob(os.path.join(local_dir, "*.gz"))
    )
    bson_files = glob.glob(os.path.join(local_dir, "**", "*.bson*"), recursive=True)
    json_files = glob.glob(os.path.join(local_dir, "**", "*.json"), recursive=True)

    if bson_files:
        gz = any(f.endswith(".gz") for f in bson_files)
        cmd = [
            "docker",
            "exec",
            container_name,
            "mongorestore",
            "--drop",
            "--dir",
            container_dir,
        ]
        if gz:
            cmd.append("--gzip")
        cmd += ns_args
        _run(cmd)
    elif archives:
        archive = os.path.basename(sorted(archives)[0])
        cmd = [
            "docker",
            "exec",
            container_name,
            "mongorestore",
            "--drop",
            f"--archive={container_dir}/{archive}",
        ]
        if archive.endswith(".gz"):
            cmd.append("--gzip")
        cmd += ns_args
        _run(cmd)
    elif json_files:
        database_remaps = {}
        for mapping in rename_ns or []:
            source, _, destination = mapping.partition(":")
            if source and destination:
                database_remaps[source] = destination
        for json_file in sorted(json_files):
            relative_path = os.path.relpath(json_file, local_dir)
            database, filename = os.path.split(relative_path)
            if not database or os.path.dirname(database):
                print(
                    f"[ERROR] JSON export must use <database>/<collection>.json paths: "
                    f"{relative_path}",
                    file=sys.stderr,
                )
                sys.exit(4)
            collection, extension = os.path.splitext(filename)
            if extension != ".json" or not collection:
                continue
            target_database = database_remaps.get(database, database)
            _run(
                [
                    "docker",
                    "exec",
                    container_name,
                    "mongoimport",
                    "--drop",
                    "--db",
                    target_database,
                    "--collection",
                    collection,
                    "--file",
                    f"{container_dir}/{relative_path}",
                    "--jsonArray",
                ]
            )
    else:
        print(
            f"[ERROR] No .bson, .archive, or JSON collection files found in {local_dir}. "
            "Adjust restore_dump() for the actual export layout.",
            file=sys.stderr,
        )
        sys.exit(4)
    print("[OK] Restored export into local mongo")


def discover_export_databases(local_dir):
    """Return database directory names represented by JSON or BSON exports."""
    import glob

    database_names = set()
    for pattern in ("**/*.json", "**/*.bson", "**/*.bson.gz"):
        for file_path in glob.glob(os.path.join(local_dir, pattern), recursive=True):
            relative_path = os.path.relpath(file_path, local_dir)
            database = os.path.dirname(relative_path)
            if database and not os.path.dirname(database):
                database_names.add(database)
    return sorted(database_names)


def build_environment_namespace_remaps(local_dir, source_environment):
    """Map data-sync ``*_local`` namespaces to their logical source environment."""
    if not SOURCE_NAME_PATTERN.fullmatch(source_environment):
        raise ValueError(
            "source_environment must contain only lowercase letters, digits, and underscores"
        )
    if source_environment == "local":
        return []
    return [
        f"{database}:{database[: -len('_local')]}_{source_environment}"
        for database in discover_export_databases(local_dir)
        if database.endswith("_local")
    ]


def merge_namespace_remaps(automatic_remaps, explicit_remaps):
    """Merge namespace remaps while rejecting conflicting destinations."""
    mappings = {}
    for mapping in [*automatic_remaps, *(explicit_remaps or [])]:
        source, separator, destination = mapping.partition(":")
        if not separator or not source or not destination:
            raise ValueError(
                f"Invalid namespace remap '{mapping}'; expected SRC_DB:DST_DB"
            )
        previous = mappings.get(source)
        if previous and previous != destination:
            raise ValueError(
                f"Conflicting namespace remaps for '{source}': '{previous}' and '{destination}'"
            )
        mappings[source] = destination
    return [
        f"{source}:{destination}" for source, destination in sorted(mappings.items())
    ]


def write_seed_manifest(dataset_name, source_environment, source_cell, uri, remaps):
    """Write source identity and namespace mappings beside the downloaded dataset."""
    if not SOURCE_NAME_PATTERN.fullmatch(source_cell):
        raise ValueError(
            "source_cell must contain only lowercase letters, digits, and underscores"
        )
    manifest_path = os.path.join(LOCAL_DATA_ROOT, f"{dataset_name}.seed-manifest.json")
    manifest = {
        "dataset_name": dataset_name,
        "source_environment": source_environment,
        "source_cell": source_cell,
        "local_mongo_uri": uri,
        "namespace_remaps": remaps,
        "seeded_at": datetime.now(UTC).isoformat(),
    }
    with open(manifest_path, "w", encoding="utf-8") as manifest_file:
        json.dump(manifest, manifest_file, indent=2, sort_keys=True)
    print(f"[OK] Wrote seed manifest to {manifest_path}")
    return manifest_path


def read_seed_manifest_uri(dataset_name):
    """Return the local Mongo URI recorded for a seeded dataset."""
    manifest_path = os.path.join(LOCAL_DATA_ROOT, f"{dataset_name}.seed-manifest.json")
    try:
        with open(manifest_path, encoding="utf-8") as manifest_file:
            manifest = json.load(manifest_file)
    except FileNotFoundError as exc:
        raise RuntimeError(f"Seed manifest not found: {manifest_path}") from exc
    uri = manifest.get("local_mongo_uri")
    if not isinstance(uri, str) or not uri:
        raise RuntimeError(f"Seed manifest has no local_mongo_uri: {manifest_path}")
    return uri


def seed(
    dataset_name,
    port=DEFAULT_LOCAL_PORT,
    container_name=DEFAULT_CONTAINER_NAME,
    rename_ns=None,
    aws_profile=None,
    source_environment=None,
    source_cell=None,
):
    """End-to-end: download the S3 export and restore it into a local mongo."""
    if not source_environment or not source_cell:
        raise ValueError("source_environment and source_cell are required when seeding")
    local_dir = download_dataset(dataset_name, aws_profile=aws_profile)
    automatic_remaps = build_environment_namespace_remaps(local_dir, source_environment)
    remaps = merge_namespace_remaps(automatic_remaps, rename_ns)
    if not automatic_remaps and not rename_ns and source_environment != "local":
        raise RuntimeError(
            "No *_local database namespaces were found in the export. "
            "Use --rename-ns for archive exports or verify the dataset contents."
        )
    start_local_mongo(container_name, port)
    restore_dump(local_dir, container_name, rename_ns=remaps)
    uri = f"mongodb://host.docker.internal:{port}/?directConnection=true"
    write_seed_manifest(dataset_name, source_environment, source_cell, uri, remaps)
    print("\n" + "=" * 60)
    print("Local seeded MongoDB ready. Pass this to the debug container:")
    print(f"  -e LOCAL_MONGO_URI='{uri}'")
    print("=" * 60)
    return uri


def _main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_seed = sub.add_parser("seed", help="Download S3 export + seed local mongo")
    p_seed.add_argument(
        "--dataset-name",
        required=True,
        help="Export dataset_name used in mongo-subset-export-workflows",
    )
    p_seed.add_argument("--port", default=DEFAULT_LOCAL_PORT)
    p_seed.add_argument("--container-name", default=DEFAULT_CONTAINER_NAME)
    p_seed.add_argument(
        "--source-environment",
        required=True,
        help="Environment exported by data-sync, such as production or preprod",
    )
    p_seed.add_argument(
        "--source-cell",
        required=True,
        help="Cell exported by data-sync, such as 0000 or 0003",
    )
    p_seed.add_argument(
        "--rename-ns",
        action="append",
        default=[],
        metavar="SRC_DB:DST_DB",
        help="Remap DB namespace on restore (repeatable), "
        "e.g. acme_production:acme_local",
    )
    p_seed.add_argument(
        "--aws-profile",
        default=None,
        help="AWS profile for S3 download (default: HS_DATASYNC_AWS_PROFILE or default)",
    )

    p_dl = sub.add_parser("download", help="Download S3 export only")
    p_dl.add_argument("--dataset-name", required=True)
    p_dl.add_argument(
        "--aws-profile",
        default=None,
        help="AWS profile for S3 download (default: HS_DATASYNC_AWS_PROFILE or default)",
    )
    p_uri = sub.add_parser("uri", help="Print the local seeded MongoDB URI")
    p_uri.add_argument(
        "--dataset-name",
        help="Read the URI recorded in this dataset's seed manifest",
    )

    args = parser.parse_args()
    if args.command == "seed":
        seed(
            args.dataset_name,
            args.port,
            args.container_name,
            rename_ns=args.rename_ns,
            aws_profile=args.aws_profile,
            source_environment=args.source_environment,
            source_cell=args.source_cell,
        )
    elif args.command == "download":
        download_dataset(args.dataset_name, aws_profile=args.aws_profile)
    elif args.command == "uri":
        print(
            read_seed_manifest_uri(args.dataset_name)
            if args.dataset_name
            else get_local_uri()
        )


if __name__ == "__main__":
    _main()
