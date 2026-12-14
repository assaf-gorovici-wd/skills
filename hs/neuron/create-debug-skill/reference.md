# Common Patches Catalog

Copy-paste code for monkey-patches used across HiredScore debug skills. Each patch disables or stubs infrastructure that is unavailable when running inside a local Docker container.

## How to Decide Which Patches to Include

Search the target service for imports from these modules. If found, include the corresponding patch.

| Import pattern | Patch needed |
|---------------|--------------|
| `from hs_gimme.env_config import get_models_path` | `patch_env_config` (always include) |
| `from hs_gimme.s3 import s3_handler` | `patch_s3_retry` (always include) |
| `import config_loader` or `from config_loader` | `patch_config_loader` |
| `from hs_gimme.db_facade.db_facade_factory import get_redis_connection` | `patch_redis` |
| `from hs_gimme.hs_reporter.reporter_factory import REPORTER` | `patch_reporter` |
| `from hs_gimme.profiling.profiling import profile` | `patch_profiling` |
| `from hs_models.utils.sagemaker_model_utils import SageMakerUtils` | `patch_sagemaker_endpoint_names` |
| `from hs_gimme.constants import clients` | `patch_client_settings` |
| `education_data_injector.create_education_details` | `patch_education_brain_resources` |

---

## patch_env_config

**Always include.** Patches `get_models_path` since HSConfiguration Jinja templates don't resolve outside deployed environments.

**Used by:** all three debug skills

```python
def patch_env_config():
    import hs_gimme.env_config as env_config

    env_config.get_models_path = lambda manager=True, service_name=None: (
        "/tmp/model_manager"
    )
    print("[OK] Patched get_models_path -> /tmp/model_manager")
```

---

## patch_s3_retry

**Always include.** Retries S3 downloads that fail under Rosetta emulation on Apple Silicon.

**Used by:** all three debug skills

```python
def patch_s3_retry():
    try:
        from hs_gimme.s3 import s3_handler
    except ImportError:
        print("  [WARN] Could not import s3_handler for retry patch")
        return

    original_get = s3_handler.get_file_from_bucket
    MAX_RETRIES = 3

    def _get_with_retry(*args, **kwargs):
        label = (
            kwargs.get("unique_key")
            or kwargs.get("file_name")
            or (args[0] if args else "?")
        )
        last_err = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                return original_get(*args, **kwargs)
            except Exception as e:
                last_err = e
                err_name = type(e).__name__
                if (
                    "Incomplete" in str(e)
                    or "ResponseStreaming" in err_name
                    or "ProtocolError" in str(e)
                ):
                    wait = 2**attempt
                    print(
                        f"  [RETRY] S3 download {label} failed ({err_name}), "
                        f"attempt {attempt}/{MAX_RETRIES}, waiting {wait}s..."
                    )
                    import time

                    time.sleep(wait)
                else:
                    raise
        raise last_err

    s3_handler.get_file_from_bucket = _get_with_retry
    print("[OK] Patched s3_handler with retry logic (max 3 retries)")
```

---

## patch_config_loader

**Include when:** the service imports `config_loader` at module level (common in services using `hs_gimme` logging or config).

**Used by:** debug-application-service

Two variants depending on how much config the service needs:

### Variant A: Try YAML, fall back to minimal (application_service pattern)

```python
def patch_config_loader():
    os.environ.setdefault("HS_CONFIGURATION_FOLDER", "/opt/HSConfiguration")
    try:
        import config_loader

        if config_loader.HS_CONFIG is None:
            try:
                config_loader.load_all_yamls()
                print("[OK] Loaded HSConfiguration YAML files")
            except Exception as e:
                config_loader.HS_CONFIG = {"default": {}}
                print(f"[WARN] Could not load YAMLs ({type(e).__name__}: {e})")
                print("[OK] Set minimal config_loader.HS_CONFIG")
        else:
            print("[OK] config_loader.HS_CONFIG already initialised")
    except Exception as e:
        print(f"[WARN] Could not import config_loader: {e}")
```

### Variant B: Preseed minimal config (candidate_parsing pattern)

```python
def preseed_hs_config():
    try:
        sys.path.insert(0, "/opt/HSConfiguration")
        import config_loader

        env = os.environ.get("HIREDSCORE_ENVIRONMENT", "production")
        minimal = {
            "log_level": "INFO",
            "here_api_endpoint_v7": "https://geocode.search.hereapi.com/v1/geocode",
        }
        config_loader.HS_CONFIG = {
            "default": dict(minimal),
            env: dict(minimal),
        }
        print(f"[OK] Pre-seeded HS_CONFIG for env={env}")
    except Exception as e:
        print(f"[WARN] Could not pre-seed HS_CONFIG: {e}")
```

---

## patch_redis

**Include when:** the service uses Redis for profiling or caching (check for `get_redis_connection` imports).

**Used by:** debug-application-service

```python
def patch_redis():
    import hs_gimme.db_facade.db_facade_factory as db_factory

    db_factory.get_redis_connection = lambda **kwargs: None
    print("[OK] Patched get_redis_connection -> None (profiling disabled)")
```

---

## patch_reporter

**Include when:** the service uses `hs_gimme.hs_reporter.reporter_factory.REPORTER` for DataDog metrics.

**Used by:** debug-application-service

```python
def patch_reporter():
    try:
        import hs_gimme.hs_reporter.reporter_factory as rf

        class NoOpReporter:
            def duration(self, **kwargs):
                def decorator(func):
                    return func

                return decorator

            def timing_with_start_time(self, *a, **kw):
                pass

            def increment(self, *a, **kw):
                pass

            def gauge(self, *a, **kw):
                pass

            def __getattr__(self, name):
                return lambda *a, **kw: None

        rf.REPORTER = NoOpReporter()
        print("[OK] Patched REPORTER -> no-op")
    except Exception as e:
        print(f"[WARN] Could not patch REPORTER: {e}")
```

---

## patch_profiling

**Include when:** the service uses the `@profile` decorator from `hs_gimme.profiling`.

**Used by:** debug-application-service

```python
def patch_profiling():
    try:
        import hs_gimme.profiling.profiling as prof_mod

        def noop_profile(**kwargs):
            def decorator(func):
                return func

            return decorator

        prof_mod.profile = noop_profile
        print("[OK] Patched @profile -> pass-through")
    except Exception as e:
        print(f"[WARN] Could not patch profiling: {e}")
```

---

## patch_sagemaker_endpoint_names

**Include when:** the service uses SageMaker for ML model inference.

Every generated debug skill includes `scripts/aws_context.py`. Import its patch:

```python
from aws_context import patch_sagemaker_endpoint_names
```

Call `patch_sagemaker_endpoint_names(args.environment, args.cell)` before importing the service pipeline. It omits cell `0000` from endpoint names and includes every non-legacy cell.

---

## patch_client_settings

**Include when:** the service imports `hs_gimme.constants.clients` (AccountSettingsService/Redis not reachable locally).

**Used by:** debug-req-parser

```python
def patch_client_settings():
    try:
        import hs_gimme.constants.clients
    except (AttributeError, Exception):
        mod = sys.modules.get("hs_gimme.constants.clients")
        if mod is not None:
            if not isinstance(getattr(mod, "CLIENT_SETTINGS", None), dict):
                mod.CLIENT_SETTINGS = {}
            print("[OK] Patched CLIENT_SETTINGS (AccountSettingsService unreachable)")
        else:
            import types

            fake = types.ModuleType("hs_gimme.constants.clients")
            fake.CLIENT_SETTINGS = {}
            fake.get_client_settings = lambda: {}
            sys.modules["hs_gimme.constants.clients"] = fake
            print("[OK] Injected stub hs_gimme.constants.clients module")
```

---

## patch_education_brain_resources

**Include when:** the service uses `education_data_injector.create_education_details` or `create_education_disambiguation` (currently only application_service).

**Used by:** debug-application-service

```python
def patch_education_brain_resources():
    from collections import defaultdict

    try:
        from hs_application_processor.enrichers.internal.samurai_json import (
            education_data_injector,
        )
        from hs_application_processor.enrichers.internal.samurai_json.education.education_details import (
            EducationDetails,
        )
        from hs_application_processor.enrichers.internal.samurai_json.education.education_disambiguation import (
            EducationDisambiguation,
        )
    except ImportError as e:
        print(f"[WARN] Could not patch education brain resources: {e}")
        return

    _stub_education_details_data = {}
    _stub_education_disambiguation_data = {
        "index": defaultdict(list),
        "alias_to_name": {},
    }

    def _stub_create_education_details():
        return EducationDetails(institution_details_data=_stub_education_details_data)

    def _stub_create_education_disambiguation(translate_api=None):
        return EducationDisambiguation(
            _stub_education_disambiguation_data,
            translate_api=translate_api,
        )

    education_data_injector.create_education_details = _stub_create_education_details
    education_data_injector.create_education_disambiguation = (
        _stub_create_education_disambiguation
    )
    print("[OK] Patched education brain resources -> stub (S3 bypassed)")
```

---

## Debug Logging Hook Pattern

When wrapping pipeline classes for debug logging, follow this pattern:

```python
def patch_debug_logging(logger):
    """Monkey-patch pipeline classes to log intermediate results."""
    _patch_some_class(logger)
    _patch_another_class(logger)
    print("[OK] Patched pipeline classes for debug logging")


def _patch_some_class(logger):
    try:
        from some_module import SomeClass
    except ImportError:
        print("  [WARN] Could not import SomeClass for debug logging")
        return

    original_method = SomeClass.process
    # Unwrap functools decorators if present
    if hasattr(original_method, "__wrapped__"):
        original_method = original_method.__wrapped__

    def patched_process(self, *args, **kwargs):
        logger.log_step(
            "some_class_input",
            {
                "input_summary": "...",
            },
        )
        t0 = time.time()
        result = original_method(self, *args, **kwargs)
        elapsed = time.time() - t0
        logger.log_step(
            "some_class_result",
            {
                "elapsed_seconds": round(elapsed, 3),
                "result_summary": "...",
            },
        )
        return result

    SomeClass.process = patched_process
    print("  [PATCHED] SomeClass.process")
```

Key points:
- Always wrap in try/except ImportError so the script doesn't break if the class moves
- Use `hasattr(original, "__wrapped__")` to unwrap `@functools.wraps` decorators
- Log both input metadata and output + timing
- Use `logger.log_raw_output("name", text)` for large text outputs (LLM responses, etc.)
- Return the original result — never swallow it

---

## Common Environment Variable Patterns

```python
# Base (always via setup_base_env):
# HIREDSCORE_CELL, HIREDSCORE_ENVIRONMENT, USE_IRSA_FOR_AWS_S3_ACCESS
# SD_MONGODB_ATLAS_HIREDSCORE_APPLICATIVE_SECRET_{ENABLED,HOST,USERNAME,PASSWORD}_{ENV}_{CELL}

# Service discovery (set with setdefault so user env-file can override):
os.environ.setdefault("SERVICES_ENVIRONMENT", environment)
os.environ.setdefault("MODELS_ENVIRONMENT", environment)
os.environ.setdefault("MONGO_ENVIRONMENT", environment)
os.environ.setdefault("MONGO_READ_ENVIRONMENT", environment)
os.environ.setdefault("MONGO_WRITE_ENVIRONMENT", environment)

# Disable caches not available locally:
os.environ["HS_ENRICHER_CACHE_MGR_ENABLED"] = "0"  # DynamoDB enricher cache
os.environ["DISABLE_MODELS_CACHE"] = "1"  # model download cache

# Service-specific model endpoints:
os.environ.setdefault("MODELS_LLM_REQ_PARSER_MODEL_ENVIRONMENT", environment)
os.environ.setdefault("MODELS_LLM_RESUME_PARSER_MODEL_ENVIRONMENT", environment)
os.environ.setdefault("SERVICES_PROFESSIONS_SERVICE_ENVIRONMENT", environment)
os.environ.setdefault("SERVICES_SKILLS_SERVICE_ENVIRONMENT", environment)
```
