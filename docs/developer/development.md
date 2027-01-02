# Development Setup

Kraken is a PySide6 desktop app that stores its data in SQLite. It needs Python 3.13
or newer.

## Install and run

On Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python launcher.py --check
.\start-kraken.cmd
```

On other systems, install the same requirements and run:

```text
python -m src.app.main
```

Only the Windows package is published. Running from source is the only way to use
Kraken elsewhere.

## Install the Git hooks

Do this once in each clone, with the environment active:

```powershell
python -m pip install "pre-commit>=4,<5"
python -m scripts.install_hooks
```

Commits then check and format the Python files you changed. A push runs the full
local checks and stops if one fails.

## Check your work

While you work, run only what you need:

```powershell
python -m pytest -m smoke -q
python -m ruff check
python -m mypy src
```

Run everything that a push runs:

```powershell
python -m scripts.preflight push
```

See [Testing](testing.md) for the test suites.

## Change a dependency

`pyproject.toml` lists the direct dependencies. The files under `requirements/` and
`requirements.txt` are generated from it. Don't edit those. After a change, run:

```text
python -m scripts.check_dependencies --write
python -m scripts.check_dependencies
```

## Find your way around

| Folder | Contents |
| --- | --- |
| `src/app` | Startup, and coordinators that connect the features |
| `src/gui` | Windows, panels and dialogs |
| `src/commands` | Changes that can be undone |
| `src/services` | Storage, background work, import, export, analysis and AI |
| `src/core` | Data models, rules and shared basics such as dates and themes |
| `tests` | Unit, integration, interface and regression tests |
| `docs` | This documentation |

## Build the documentation

```text
python -m pip install -r requirements/docs.txt
python -m scripts.build_help
python -m sphinx -n -W --keep-going -b html docs docs/_build/html
```

The first build command creates the Help inside the app. The second creates the
website. The website is published from the newest beta release.
