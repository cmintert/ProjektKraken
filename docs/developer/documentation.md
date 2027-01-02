# Documentation

The manual in `docs/user` is also the Help inside the app. F1 opens the page for a task,
and Shift+F1 explains one control.

## Write for the reader

- Start with the steps. Put limits, exceptions and recovery after them.
- Name a control by its text on screen, never by a variable.
- Use everyday words, and explain a term before you use it.
- Introductory pages start from an empty world that the reader creates.
- Add a picture when the reader needs to recognize something. Store it under
  `docs/user/images`.
- Describe only what the app does today.

## Keep the Help links

Lines such as `(help-map-features)=` connect the app to the text below them. You can move
or rewrite that text, but keep the line with it. New controls need a short explanation
and an entry in `docs/help-inspection.json`.

## Keep the developer pages short

These pages are a summary. Each has at most 1,000 words and no issue numbers. Put full
technical detail in `docs/internal`, which is not published. Change a page here only when
the overall picture changes.

## Check your changes

```text
python -m scripts.check_manual_names
python -m scripts.check_public_docs
python -m scripts.check_help_inspection
python -m scripts.build_help
python -m sphinx -n -W --keep-going -b html docs docs/_build/html
```

The checks find wrong names, broken links and pages that grow too long. They can't tell
whether a text is true or easy to follow, so somebody has to read it before it is
published.
