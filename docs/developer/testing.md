# Testing

## Suites

| Suite | Purpose | Command |
| --- | --- | --- |
| `smoke` | A small safety net, also run on GitHub | `python -m pytest -m smoke -q` |
| `ci_fast` | The regression suite that runs before a push | `python -m pytest -m ci_fast -q` |
| Full | Every test, run before a release | `python -m scripts.preflight release` |

While you work, run the test files for the code you change. Don't use `-m "not slow"` as
a fast suite. It selects almost everything.

Interface tests need no visible window. On Windows, set this first:

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
```

## Add a test

- Put it under `tests/`, in a file named `test_*.py`.
- Mark it `ci_fast` if it is quick and always gives the same result.
- Use the fixtures in `tests/conftest.py`, such as `qapp`, `db_service` and
  `init_theme_manager`.
- Skip a test only when the platform can't run it, and say why.

A check compares the tests with a reviewed list, so a test can't disappear unnoticed.
After you rename or remove one on purpose, run
`python -m scripts.check_test_policy --update` and review the difference.

## Measure speed

The performance tool creates large test worlds and writes a report to `tmp/performance`.
It never opens your own worlds.

```powershell
python -m src.performance.runner --quick --target source
```

## Common problems

- `MockQSettings._storage` is shared between tests. Clear the keys you use.
- Timers may fire while a test closes its widgets. Check `shiboken6.isValid(...)` first.
- A text editor's viewport can have the focus instead of the editor.
- Tests must use the database on the worker thread, as the app does.
