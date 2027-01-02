---
name: bump-version
description: Bump and release ProjektKraken versions safely across application metadata, README labels, and CHANGELOG.md; build the executable; prepare the release commit; and optionally create the matching Git tag. Use when the user asks to bump, release, or tag a ProjektKraken semantic version such as 0.18.8.
---

# Bump Version

Prepare one coherent ProjektKraken release commit without disturbing unrelated
work. Treat version edits, changelog rollover, build verification, commit, and
tagging as one ordered workflow.

## 1. Inspect and validate

1. Read the repository instructions and inspect git status, staged and
   unstaged diffs, recent release commits, and existing tags.
2. Validate the requested version as MAJOR.MINOR.PATCH. Stop for confirmation
   if it is equal to or lower than the current version. A current X.Y.Z.devN
   counts as lower than X.Y.Z, and the release may be any version above the
   last published one.
3. Confirm that neither the plain release tag, a conflicting v-prefixed tag,
   nor the requested beta tag exists. ProjektKraken uses lightweight plain
   release tags such as `0.18.8` and beta package tags such as `0.19.5-beta1`.
4. Preserve unrelated user changes. Start from a clean tree unless the user has
   explicitly included existing changes in the release.
5. Run python scripts/check_release_status.py. On Windows, set PYTHONUTF8=1 if
   the console cannot encode the status emoji.

## 2. Update release surfaces

Update the current authoritative files:

- pyproject.toml: set the project version.
- src/core/version.py: set VERSION and RELEASE_DATE (for example
  `30 December 2026`); leave the derived WINDOW_TITLE expression in
  src/app/constants.py intact.
- README.md, Download section: update the bold vX.Y.Z Beta label, the tag name,
  the schema upgrade sentence and the release notes link.
- docs/user/getting-started.md: update both download file names and the schema
  upgrade sentence.
- docs/releases/X.Y.Z-betaN.md: write the release notes, using the previous file
  as the pattern. The publish job fails without this file.
- docs/index.md: list the new release notes first under Releases.
- CHANGELOG.md: roll the current unreleased changes into the new release.

Review the published documentation against the changes since the last release tag.
Use the changelog, git log and the matching files in docs/internal/.

1. Developer pages in docs/developer/: propose an update only where the overall
   picture changed: a layer, thread rule, storage format, command, test suite or
   contribution step. Ignore internal detail.
2. User manual in docs/user/: list each page whose steps, defaults, saving or
   recovery behavior changed, also when the labels stayed the same. Check the
   behavior in the code and propose the correction.
3. Put the updates in a separate commit in the release pull request. Show the user
   each changed passage with the reason, or say that no page needs a change.
4. Wait for the user's review. Never publish rewritten text without it.
5. Run python -m scripts.check_public_docs and python -m scripts.check_manual_names.

Take the schema version from CURRENT_VERSION in
src/services/migrations/steps.py, not from the changelog.

Do not recreate or edit Design.md; it no longer exists. Do not add invented
README frontmatter fields. Search for the old version outside archived material
and inspect scripts/check_release_status.py in case the authoritative surface
changes later.

For CHANGELOG.md:

1. Record today's date in Last Updated.
2. Record the current pre-commit short HEAD hash in Commit.
3. Keep a fresh Unreleased section at the top.
4. Add a dated Changed release entry under the fresh Unreleased section:

   ~~~markdown
   - *(YYYY-MM-DD)* **Release**: Bumped project and application metadata to
     version X.Y.Z.
   ~~~

5. Place the new X.Y.Z release heading immediately before the previous
   Unreleased content. This preserves every accumulated entry in the released
   section and matches prior ProjektKraken release commits.

## 3. Verify and build

1. Run git diff --check and inspect the complete release diff.
2. Rerun scripts/check_release_status.py. Before the commit, version and
   changelog checks must pass; Dirty (Uncommitted changes) is expected.
3. Run the project quality gates and the focused version test:

   ~~~powershell
   $env:QT_QPA_PLATFORM = "offscreen"
   python -m ruff check src/ tests/
   python -m mypy src/
   python -m pytest -m ci_fast -q
   python -m pytest tests/gui/dialogs/test_about_dialog.py -q
   python -m pytest tests/architecture -q
   python docs/generate_schema_docs.py --check
   python -m sphinx -n -W --keep-going -b html docs docs/_build/html
   ~~~

   ci_fast does not include the architecture size limits.

4. Build the executable as the final pre-commit verification. On Windows,
   prefer the project environment directly:

   ~~~powershell
   .venv/Scripts/python.exe -m PyInstaller ProjektKraken.spec --noconfirm
   ~~~

   Do not call pyinstaller.exe directly: it cannot import the project's
   scripts package.

   Allow several minutes. Never start a second build merely because the command
   wrapper timed out; first inspect whether the original PyInstaller process is
   still running. Treat missing optional hidden imports as warnings only when
   PyInstaller exits successfully and reports Build complete.

## 4. Commit and tag

1. Stage only the approved release files. Reinspect the staged diff and run
   git diff --staged --check.
2. Draft this conventional commit message:

   ~~~text
   chore(release): bump version to X.Y.Z
   ~~~

3. Present the exact message and staged scope for confirmation. Do not commit
   until the user approves, even if they requested the bump and tag earlier.
4. Follow the project commit skill: write the approved message to a temporary
   file outside the repository and commit with git commit -F.
5. Verify the new commit and clean working tree before tagging.
6. Before creating any tag, the candidate commit must be on GitHub. Pushing
   needs the user's permission. Then run both workflows and wait for green:

   ~~~powershell
   gh workflow run tests.yml --ref main -f full_regression=true
   gh workflow run windows-package.yml --ref main
   ~~~

   The first is the full regression and coverage run. Do not substitute
   `pytest -m "not slow"`; it is not a bounded release suite. The second is a
   trial build: it audits the pinned dependencies, builds and smoke tests the
   package, and publishes nothing without a tag. Fix any failure and repeat
   before tagging.
7. If tagging was requested, create the appropriate lightweight tag: `X.Y.Z`
   for a final release or `X.Y.Z-betaN` for a beta package release.
8. Verify that the tag resolves to the verified commit. Never move or delete an
   existing tag without the user's explicit approval, and never amend, bypass
   hooks, or push unless the user asks.
9. Rerun the release checker after commit and tag. It must report matching
   versions, the release changelog section, a clean tree, and the current tag.

## 5. Publish a beta

Pushing a `X.Y.Z-betaN` tag starts the Windows Beta Package and documentation
workflows. The local pre-push checks run first, so confirm the tag is on GitHub
with `git ls-remote --tags origin X.Y.Z-betaN`.

1. Wait until the publish job's run status is `waiting`, then give the user the
   run link and ask them to approve the `windows-beta` environment under
   **Review deployments**. Do not ask earlier, and do not approve it yourself.
2. After the run succeeds, verify with `gh release view X.Y.Z-betaN` that the
   prerelease has both the ZIP and its `.zip.sha256` file.

## 6. Open the next development version

Do this only after step 5 has verified the published release, so that later
commits cannot be mistaken for it.

1. Set the version in pyproject.toml and src/core/version.py to the next patch
   version with `.dev0`, for example `0.30.2.dev0` after `0.30.1`. It does not
   fix the next release number. Leave RELEASE_DATE, the download instructions
   and the release notes on the published release.
2. Add the change to Unreleased and commit it as
   `chore(release): open X.Y.Z development`, with the same approval and push
   rules as above. Never tag a `.dev0` version.

Report the commit hash, tag, build result, checks run, release link, and whether
anything was left uncommitted or unpushed.
