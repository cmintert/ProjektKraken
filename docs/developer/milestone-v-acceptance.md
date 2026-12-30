# Milestone V live acceptance runbook

How to run KRT-312: live acceptance of controlled spatial authoring in the app
run from source. No packaged build is required (founder decision, 30 December
2026). **You** are the founder. **Agent** is a coding session started with
[prompt 5](milestone-v-prompts.md). The founder alone accepts the result.

## Before you start

| Who | Do |
| --- | --- |
| Agent | Confirm that KRT-311 passed and that the checkout is clean at the commit it recorded. |
| You | Close every other Kraken window. Start Kraken from that checkout with `start-kraken.cmd` and create a world named **Northwatch**. |
| You | In **Settings Center → Kraken → Integrations**, connect Codex, check that the destination starts the connector from this checkout, and restart the client. Connect ChatGPT desktop to the same connector. |
| You | Turn on **Let AI assistants use Kraken**. Select all reads and **Create records**, **Modify records**, **Import images** and **Change maps**. Choose **Apply changes directly**. |
| You | Choose an **Image folder** that contains only the test workspace. |
| Agent | Run one `codex exec` call in the test workspace that asks for the shared world. Stop unless it answers **Northwatch**. |

Permissions apply to every world and stay on after a restart. Turn AI access off
when you finish.

ChatGPT desktop support is unverified. A Codex command-line pass does not count
as a ChatGPT pass, so record the two clients separately.

## How the agent checks a result

After each authoring step, the agent reads the Northwatch database without
writing to it and compares it with what was asked. It does not take the
assistant's own report as evidence. It saves the prompt, the outcome and the
token count from the Codex session log.

## Steps

Run steps 1 to 3 once with **Apply changes directly** and once, on a second map,
with **Hold changes for my review**.

| Step | Agent | You | Passes when |
| --- | --- | --- | --- |
| 1. Map and layers | Has Codex create a map from a picture, add layers, rename one and reorder them | Look at the map and layer list. In review mode, check **Before** and **After** and apply | The image is unchanged, and names and order match |
| 2. Features | Has Codex add settlements, a route and a territory with a hole and a separate part | Look at the shapes on the map | Saved geometry matches, and it looks as described |
| 3. Treaty border | Has Codex link a border to a treaty Event with an offset, then move the Event | Move the playhead across both dates | The border changes at the new date plus the offset |
| 4. Correction, removal, undo | Has Codex correct an old dated shape, then remove one | Undo, restart Kraken, redo, restart, undo. Also create one new map through Codex and undo it | Each state returns exactly. One undo removes the whole assistant-made request |
| 5. Refusals | Tries an invalid shape, an out-of-date revision, a repeated request key and another world's ID | Clear **Change maps** when asked, then select it again | Each is refused with a reason, a repeat saves nothing twice, and the database is unchanged |
| 6. Pictures | Attaches one small and one nearly 32 MiB picture from the shared folder and records tokens | In ChatGPT desktop, ask it to generate a picture and attach it. Count your manual steps | Both files attach, cost is similar for both sizes and at most 2,000 tokens per transfer, and at most one manual step |
| 7. Edits by hand | Checks the database afterwards | Repeat steps 1 to 4 yourself on a new map | The same results are possible, and nothing is awkward enough to block you |
| 8. Detail map | Has Codex add a path and a region to a detail map | Attach that map to its parent with **Map settings > Manage Map Hierarchy…**, enable **Show connected map features** and view the parent | Shapes appear in the right place, with holes and parts intact |

The first use of a tool also reads its definition. Record that cost separately
from the cost per transfer.

## Record

The agent writes `docs/ux/evidence/krt312/README.md` with the commit, client
names and versions, and this table. Use **passed**, **failed** or
**not run**. Leave nothing blank.

| Step | Codex, direct | Codex, review | ChatGPT desktop | By hand | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | | | | | |
| 2 | | | | | |
| 3 | | | | | |
| 4 | | | | | |
| 5 | | | | | |
| 6 | | | | | |
| 7 | | | | | |
| 8 | | | | | |

Mark a column **not run** where the step does not use it.

## Close

1. Fix each failure and repeat the affected steps on a new candidate, or
   defer it with the founder's agreement and note the issue.
2. Turn AI access off and keep the Northwatch world as evidence.
3. When the founder accepts the result, close KRT-190 and the project.

Pushing, merging and releasing each need separate approval.
