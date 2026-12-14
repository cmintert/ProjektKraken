# Immersive Focus writing

[KRT-211](https://linear.app/projektkraken/issue/KRT-211) extends the Event
and Entity description editor. The working tree based on `a2368967` was
reviewed on 2026-12-14.

## Authoring and Help review

Contracts 1, 2, 5, 6, 7, 8, 9 and 11 apply. F11 moves the live field over
the workspace. Typing hides the floating tools. The top edge and F10 reveal
them, with keyboard focus moving only for F10. Exit focus stays visible.
F6 resumes region navigation. Help, popups and completion keep their own
input. Save failures remain visible while writing.

The canvas uses `app_bg`, with `text_main` and `text_dim` for identification
and status, `error` for failures and shared control focus and disabled styles.
Removing the pane tint retires its literal color and local darkening exceptions.

The {ref}`description how-to <help-writing-focus>`
and [shortcut reference](../../../user/keyboard-shortcuts.md) cover entry,
reveal, returning to the inspector and applying the optional fullscreen
preference. Existing `writing.focus` inspection destinations remain in place.
The inspection checker, offline Help build, schema check and strict Sphinx
build passed. Generated HTML, Help excerpts and the search index contain the
updated instructions.

## Verification

The Focus writing and navigation tests exercise the live document, undo,
caret, scroll, workspace coverage, narrow controls, keyboard routes and
save feedback. Settings tests check the default and Apply. Qt offscreen
tests cover Help ownership and wiki-link navigation.

Native Windows Qt tests used a temporary main window with synthetic records.
Window state checks covered normal, maximized and already-fullscreen entry.
Qt window pointer events exercised top-edge reveal at scale factors 1,
1.25 and 1.5. Dark and light captures at requested widths of 360, 1366,
1920 and 3440 logical pixels stay local under `artifacts/krt211-*`.
The 360-pixel review exposed a collision between Writing options and Exit
focus. The title row now reserves the exit button height.

Physical multi-monitor transitions, taskbar inspection, native human review,
live Help approval and independent reader sessions remain pending.
