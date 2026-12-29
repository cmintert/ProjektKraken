# Milestone V session prompts

How to run KRT-308 to KRT-312 (Controlled Spatial Authoring, integrated
acceptance) with AI coding sessions. Start a new session for each prompt and
paste the block unchanged. Linear stays authoritative for scope and status. If an
issue differs from its prompt, follow the issue and say so.

Run the prompts in order. Prompt 4 needs the results of 1 to 3 committed. Prompt
5 follows the [live acceptance runbook](milestone-v-acceptance.md).

## 1. Close open items (KRT-308, Sonnet 5.6)

```text
Implement Linear issue KRT-308. Read AGENTS.md first. You may edit the named
Linear project and issues, edit repository documentation and commit locally. Do
not push, merge or release.

1. Record the four decisions from the issue's table in the Controlled Spatial
   Authoring project overview and on KRT-296, including KRT-296's replacement
   criteria. Add to the overview; do not rewrite approved text.
2. Create the backlog issue for registered detail map data in assistant map
   reads and writes, after searching for an existing one.
3. Move KRT-296's unfinished checks into milestone "V - Integrated acceptance".
4. State in docs/user/local-ai-access.md that assistants use normalized
   coordinates only. Check this against the code before writing it.
5. Find which checks ran on commit 6dbf5ce5. If there is no record, run the MCP
   tests, Ruff, mypy, the complexity and visual policy checks and the connector
   script on it, and record the results on KRT-308.

Leave KRT-298 open: it closes after the package check in KRT-311. Report each
acceptance criterion as met or not met, with the evidence.
```

## 2. Measure workloads (KRT-309, Sonnet 5.6)

```text
Implement Linear issue KRT-309. Read AGENTS.md and
docs/developer/performance-measurement.md first. You may write code and commit
locally. Do not push or release. Use disposable worlds only.

Stop once before measuring: propose the pass marks, the sizes and the
measurement method, and wait for my agreement. Start from: saves finish within
the 10 second request deadline, and no interface freeze is longer than 200 ms.

After I agree:
- Extend src/performance/fixture.py to vary vertices, parts, holes, features and
  states one at a time, up to 10,000 vertices, 2,000 features and 50,000 states.
- Measure validation, saving, interface responsiveness, rendering, memory,
  history and date resolution, transfer, undo and recovery.
- Try to reproduce the KRT-166 crash (dragging the timeline with layer filtering)
  and capture a stack if it happens. Record either outcome.
- Record the commands and results under docs/ux/evidence/krt309/ and document the
  supported sizes in the user guide.
- For shapes too large to write (a request is capped at 128 KiB), give me the
  options of documenting the limit or building staged geometry. I decide.

Report what you did not measure, and why.
```

## 3. Independent review (KRT-310, Opus 5.6, new session)

```text
Review for Linear issue KRT-310. Read AGENTS.md first. You did not write this
code: judge it from the code and tests, not from commit messages or issue
comments that say it passed.

Scope: where the Controlled Spatial Authoring milestones meet (undo after
restart, permissions, map image rollback, timing changes across maps), the
changes without a second review (062de3fb, ea2884ce, 6dbf5ce5), and any code
changed for KRT-308 and KRT-309.

First report the findings, ordered by severity, each with a concrete failing
case, and record them on KRT-310. Change no code yet. After I say which to fix
and which to defer, fix them with tests and commit locally. Do not push. Then
tell me which fixes need a second review, which another session does.
```

## 4. Freeze and check the package (KRT-311, Sonnet 5.6)

```text
Implement Linear issue KRT-311. Read AGENTS.md,
docs/developer/release-regression.md and docs/ux/evidence/krt296/README.md first.
Do not push or release. Work only on disposable copies of worlds.

1. Confirm the checkout is clean and record the commit.
2. The release regression rejects Microsoft Store Python. If no other Python
   3.13 exists, tell me what you would install and where, and wait.
3. Run: python -m scripts.preflight release
4. Build the Windows package with scripts/build_windows_package.ps1 in a fresh
   environment from packaging/windows/requirements.lock. KRT-296's evidence
   describes a pycparser hook correction used in the release workflow.
5. Run: python -m scripts.verify_mcp_connector --authoring --executable
   <packaged KrakenMCP.exe> --report <new folder>/report.json
6. On a copy of an old world: upgrade it with the new package, check that an
   older build refuses it, then check export and restore. Ask me before using
   any world of mine or downloading an older build.

If a step fails, stop and report it. A fix changes the candidate, so the steps
start again from 1. Record the commit, the package path, its SHA-256 and each
result on KRT-311.
```

## 5. Live acceptance (KRT-312, Sonnet 5.6)

```text
Assist me with Linear issue KRT-312 by following
docs/developer/milestone-v-acceptance.md. Read AGENTS.md first. Do the steps
marked "Agent", one step at a time, and wait after telling me what to do in the
steps marked "You". Never change AI access permissions, never approve a review
proposal for me, and never open or change a world other than the disposable one.
Record a result as passed only when you have checked it. If I did the check, say
so in the record. Do not fix defects during the run: record them and ask.
```
