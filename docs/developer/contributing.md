# Contributing

Bug reports, ideas and pull requests are welcome. For a larger change, please
[open an issue](https://github.com/cmintert/ProjektKraken/issues) first, so that you
don't spend time on something that doesn't fit.

## Make a change

1. Set up the project as described in [Development setup](development.md).
2. Make one change at a time. Leave unrelated cleanup for another pull request.
3. Update the tests and the manual when the behavior changes.
4. Add a dated line under **Unreleased** in `CHANGELOG.md`.
5. Push. The local checks run first.
6. Open a pull request and describe what the user will notice.

Start commit messages with a type: `feat`, `fix`, `docs`, `refactor`, `test` or `chore`.

## Code rules

- Follow the layers and thread rules in [Architecture](architecture.md).
- Add type annotations. `python -m mypy src` must pass without errors.
- Ruff checks style, import order and line length (88 characters).
- Use `logging`, never `print()`.
- Keep functions simple. Ruff allows a complexity of 15. Some older functions exceed it
  and must get simpler when you change them.

## Interface rules

- Use the shared controls and theme colours.
- Write complete labels that stay readable in a narrow window.
- Keep the author's selection, unsaved text and viewed date when something else changes.
- Make every action reachable with the keyboard.

The full interface contracts are in the repository under
[`docs/ux`](https://github.com/cmintert/ProjektKraken/tree/main/docs/ux).
