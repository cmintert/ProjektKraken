# KRT-296 managed upload evidence

**Superseded on 2026-12-28.** The direct upload described here was removed in
KRT-298, because the sandbox of the ChatGPT desktop app blocks connections to the
same computer. These results used the older Codex sandbox and are kept as a record.
The measurement script and package probe are in the Git history from `ee496158`. The
founder acceptance steps below no longer apply.

Recorded on 2026-12-27 for the changes on top of `54710fdc`. Founder acceptance and
independent review are **not yet recorded**.

## Uploads from real Codex sessions

**Passed.** Four `codex exec` sessions (Codex CLI 0.171.0, `gpt-6.1-terra`,
`workspace-write` sandbox) uploaded generated pictures through the packaged
`KrakenMCP.exe`. Kraken issued every upload token.

| Case | File bytes | Tokens per transfer | Result |
| --- | ---: | ---: | --- |
| Small gallery image | 43,393 | 1,209 | Staged |
| Large gallery image | 33,480,673 | 1,413 | Staged |
| Interrupted gallery image | 8,171,881 | 1,234 | Connection lost after 3,014,656 bytes, resumed at that byte, checksum matched |
| Map background | 7,684,212 | 1,348 | Staged, identical bytes |

No partial file was left. The large file is 771 times the size of the small one and
cost 204 more tokens. An earlier run with the source connector used 994, 1,244, 870
and 1,248 tokens, so the difference is within the variation between runs.

What the numbers mean:

- **Tokens per transfer** is the growth of the session's context from computing the
  checksum to the final answer, read from Codex's session log.
- Codex also reads the definition of `prepare_upload` once per session, about 775
  tokens. A session's first upload of the large file is therefore about 2,190 tokens
  if that is counted, which is above the 2,000 target.
- A whole session grew by 16,000 to 21,000 tokens. Most of that is Codex reading
  Kraken's existing tool catalogue, not the transfer.

Limits of this check:

- The connector was packaged. The sharing host was the application's own coordinator,
  database worker and server run from source, with access approved by the script.
  Uploading from Codex to the running packaged application is step 3 of the
  acceptance below.
- The interruption was simulated in the host, which dropped the connection once.

To repeat, close Kraken and run this with a python.org Python. Microsoft Store Python
can hide the session from the packaged connector.

```text
python -m docs.ux.evidence.krt296.codex_uploads --output <new folder> --executable <KrakenMCP.exe>
```

The script creates a disposable world and temporary connector profiles, and deletes
the profiles afterwards. The sessions stay in Codex's history.

## Packaged application

**Passed.** Built with `scripts/build_windows_package.ps1` from a clone of `54710fdc`
with these uncommitted changes, in a fresh environment from
`packaging/windows/requirements.lock` (PySide6 6.12.0, Python 3.13.16), with the
`pycparser` hook corrected as in the release workflow. The package checks and both
smoke launches passed.

In each launch `src/app/upload_package_probe.py` ran the real upload command against
the packaged server. It resumed a picture at byte 1,200,000 of 2,431,757, converted
it, and staged a map background with identical bytes. Expiry and revocation during a
transfer each removed the partial file and left nothing staged.

`scripts/verify_mcp_connector.py --authoring` also passed with the packaged connector.

The archive is `artifacts/krt296/ProjektKraken-0.22.0-beta1-windows-x64.zip`
(SHA-256 `e9c5b732ce73d021a824dd52a9781b85289cfb52442e48d2f647f12038c0fe2f`). It is a
local test build, not a release.

## Defects found and fixed during verification

- After an interruption Codex prepared the upload again and started from zero.
  Preparing the same file again now returns the same upload, and the command retries
  by itself.
- One refused connection could end the command early. It failed once in the test suite
  and once in 36 runs under load. The offset query is now repeated and the transfer
  has five attempts. Tests drop chosen connections, and 36 further runs under the same
  load passed.

Windows refuses local connections when its temporary ports run short, which heavy test
runs can cause. The same shortage explains one test error in which Python could not
start its event loop.

## Founder acceptance

**Use the packaged app and its new Default World only.**

1. Close Kraken. Unzip the archive into a new folder and start `ProjektKraken.exe`.
2. Start sharing, and point your Codex connector at the `KrakenMCP.exe` in that folder.

| Step | Do | Expected | Result |
| --- | --- | --- | --- |
| 3 | Ask Codex to upload a small picture and attach it to a new Entity. Approve media access and review the change | The picture appears in the Entity's gallery | |
| 4 | Repeat with a picture of nearly 32 MiB | Same result, without noticeably more tokens | |
| 5 | Ask Codex to upload a picture as a map background | Codex reports a staged image; the world does not change | |
| 6 | Revoke Codex's access and ask it to upload again | Codex cannot upload until you approve access again | |
| 7 | Stop sharing and ask it to upload again | Codex reports that Kraken is not available | |

## Independent review

Not yet done. The review of KRT-268 is also still open.
