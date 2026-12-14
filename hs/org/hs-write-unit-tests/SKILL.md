---
name: hs-write-unit-tests
description: Apply Python unit testing standards for test structure, parametrization, mocking, fixtures, and realistic exception coverage. Use when writing, reviewing, or refactoring unit tests, especially pytest-based tests.
---

# Unit Testing Guidelines

Apply this skill when writing, reviewing, or refactoring Python unit tests, especially pytest-based tests.

## Test File Organization

- Test files MUST be named with a `test_` prefix to the name of the file they are testing (for example, `test_github_api.py` for `github_api.py`)
- Review existing tests in the same file before adding new tests to avoid duplicates
- AVOID writing tests for methods whose behavior is already tested implicitly by other tests
- If methodA() is called by methodB(), and methodB()'s tests would fail if methodA() didn't work, a dedicated test for methodA() may be unnecessary
- PREFER testing observable behavior over internal state (for example, test that `get_connection()` raises an error, not that `_failed_connections` contains a value)
- All imports MUST be at the file level (no imports inside test functions)

## Test Pyramid and Coverage

- Follow the Platform Test Pyramid guidelines: `https://confluence.workday.com/display/HSINFRA/%5BWIP%5D+Platform+Test+Pyramid`
- MAINTAIN test coverage when refactoring. Combining tests should not reduce coverage
- FOLLOW existing patterns in the codebase for consistency

## Mocking and Dependencies

- NEVER use `sys.modules` mocking for installed dependencies. If a dependency is installed, import it directly
- ALWAYS prefer `@patch` decorators over `with patch()` inside test functions. Exception: `with patch.object()` is acceptable for instance attributes created during `__init__`
- PREFER `@patch` over `monkeypatch` for mocking dependencies
- Use `@patch.dict` for environment variable mocking, or `monkeypatch` if needed for complex scenarios
- When patching, ALWAYS use assertions: `assert_called_with()`, `assert_not_called()`, `assert_called_once()`, or `assert_called()` when possible
- Prefer real objects or minimal mocks over `MagicMock` when possible

## Fixtures

- Use fixtures for shared setup, external dependencies, mocks, and complex dependency wiring
- Use factory helper functions for creating object variations within a single test
- For hard-coded or static values, use module-level constants instead of fixtures
- Keep fixtures focused, explicit, and shallow. Avoid deep dependency chains and hidden side effects

## Test Organization and Parametrization

- ALWAYS combine related tests using `@pytest.mark.parametrize` when tests check the same functionality but validate different fields or values
- SEPARATE success cases and error cases into different parametrized tests. Do not mix success and error scenarios in one parametrize
- ONLY parametrize values that actually vary between test cases. Do not parametrize constants
- USE descriptive parameter names in `@pytest.mark.parametrize` decorators
- AVOID conditional assertions in parametrized tests that test unrelated behavior, for example `if special_flag: assert ...`
- If a parametrized flag triggers assertions for a separate concern, split into a dedicated test
- Acceptable: conditional assertions that validate the parametrized behavior itself, for example empty input verifying absence
- When testing combinations of states across multiple items, prefer multiple `@pytest.mark.parametrize` decorators over dict-based flags

## Constants and Values

- INLINE single-use constants directly into test functions. Keep module-level constants only if used multiple times

## Test Structure

- ALWAYS use flat module-level test functions, NOT test classes
- Test function names should be descriptive and follow the pattern `test_<function_name>_<scenario>` (for example, `test_validate_jwt_with_missing_credentials_raises_jwt_validation_error`)
- Group related tests by proximity in the file, not by wrapping them in classes
- ALWAYS structure tests using AAA pattern (Arrange, Act, Assert). Organize code into three clear sections without comments marking each phase:
  - Arrange: set up test data, mocks, and objects needed for the test
  - Act: execute the code under test with a single method call or operation
  - Assert: verify the results and expected behavior
- USE descriptive test names that clearly describe what is being tested and the scenario (for example, `test_method_handles_none_input`, `test_method_raises_error_when_empty`)
- Group related assertions together in a single test when they validate the same functionality
- Use `pytest.raises()` for exception testing
- AVOID redundant assertions that are logically implied by preceding assertions
- When verifying collection contents, prefer set equality (`assert set(expected) == set(actual)`) over membership loops

## Parametrized Tests

Bad:

```python
def test_method_with_status_200():
    # test with 200

def test_method_with_status_403():
    # test with 403
```

Good:

```python
@pytest.mark.parametrize("status_code", [200, 201, 202])
def test_method_with_success_status_codes(status_code):
    # test with status_code
```

Good:

```python
@pytest.mark.parametrize("status_code", [400, 403, 404, 500])
def test_method_raises_error_with_status_codes(status_code):
    # test error handling
```

## Conditional Assertions in Parametrized Tests

Bad:

```python
@pytest.mark.parametrize(
    "input,expected,check_special",
    [
        ("a", "result_a", False),
        ("b", "result_b", False),
        ("special", "result_special", True),
    ],
)
def test_process_input(input, expected, check_special):
    result = process(input)
    assert result == expected
    if check_special:
        assert some_side_effect_occurred
```

Good:

```python
@pytest.mark.parametrize(
    "input,expected",
    [
        ("a", "result_a"),
        ("b", "result_b"),
    ],
)
def test_process_input(input, expected):
    assert process(input) == expected


def test_process_special_input_triggers_side_effect():
    result = process("special")
    assert result == "result_special"
    assert some_side_effect_occurred
```

## Patch Decorators

Bad:

```python
def test_something():
    with patch('module.function') as mock_func:
        # test code
```

Good:

```python
@patch("module.function")
def test_something(mock_func):
    # test code
    mock_func.assert_called_once_with(expected_args)
```

## AAA Pattern

Good:

```python
@patch("module.function")
def test_method_does_something(mock_function):
    mock_function.return_value = "result"
    obj = _create_my_object()
    test_data = {"key": "value"}

    result = obj.method_under_test(test_data)

    assert result == "expected"
    mock_function.assert_called_once_with(test_data)
```

Bad:

```python
@patch("module.function")
def test_method_does_something(mock_function):
    mock_function.return_value = "result"
    obj = _create_my_object()
    result = obj.method_under_test({"key": "value"})
    assert result == "expected"
    mock_function.assert_called_once()
    test_data = {"key": "value"}
```

## Testing `__init__` Methods

- DO NOT test `__init__` methods that only assign parameters to attributes or set defaults
- DO write tests for `__init__` when it contains:
  - Complex initialization logic or conditional setup
  - Input validation or error handling
  - Dependency loading, for example from environment variables
  - Defensive programming, for example copying mutable inputs
  - Side effects or external calls

Bad:

```python
def test_init_stores_attribute():
    obj = MyClass(param)
    assert obj._param == param
```

Good:

```python
@patch("module.load_from_env")
def test_init_loads_from_env_when_none(mock_load):
    mock_load.return_value = ["value1", "value2"]
    obj = MyClass(items=None)
    mock_load.assert_called_once()
    assert obj._items == ["value1", "value2"]
```

Good:

```python
def test_init_copies_mutable_input():
    original_list = [1, 2, 3]
    obj = MyClass(original_list)
    original_list.append(4)
    assert obj._list == [1, 2, 3]
```

## Mock Assertions

- PREFER `assert_called_once_with()` over manual `call_args` inspection when exact arguments can be specified
- AVOID manual `call_args[0]` or `call_args[1]` inspection when `assert_called_once_with()` can be used
- EXCEPTION: for logger calls or complex string matching, manual inspection may be more readable

Bad:

```python
mock_func.assert_called_once()
call_args = mock_func.call_args
assert call_args[1]["key"] == expected_key
assert call_args[1]["value"] == expected_value
```

Good:

```python
mock_func.assert_called_once_with(
    key=expected_key, value=expected_value, tags={"status": "ok"}
)
```

## Testing Exception Scenarios

- ONLY test exceptions that functions can actually raise
- VERIFY exception behavior before mocking. Ask: "Can this function actually raise this exception?"
- DO NOT mock functions to raise exceptions they cannot raise
- WHEN IN DOUBT, check the function's implementation or documentation to see what exceptions it can raise

Bad:

```python
@patch("module.safe_function")
def test_safe_function_raises_key_error(mock_func):
    mock_func.side_effect = KeyError("error")
```

Good:

```python
@patch("module.risky_function")
def test_risky_function_handles_value_error(mock_func):
    mock_func.side_effect = ValueError("invalid input")
```
