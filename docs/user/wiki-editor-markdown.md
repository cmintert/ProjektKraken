# Wiki editor Markdown and links

Write an Event or Entity description, link it to existing entries and return
to your draft. Begin with the intended entry selected. For the difference
between a prose reference and an asserted connection, see
[attributes, relations and mentions](representations.md).

(help-inspect-markdown-additions)=
## Tasks, callouts and highlighting

In an Entity or Event description, choose **Insert → Task list item** to
turn a paragraph or list item into a task. Numbered items keep their numbers.
The command is unavailable on table rows, callout headers, headings, code
blocks, HTML blocks and horizontal rules. Click a task's checkbox or place the caret
in the task and choose **Format → Toggle task**. Undo restores the previous
state. Select plain text on one line and choose **Format → Highlight** to
add or remove highlighting.

(help-inspect-callout-options)=
### Insert or edit a callout

Choose **Insert → Callout…** to wrap the current line or selected lines.
Choose a type and optionally enter a title. Leave the title empty to use
the type name. To edit these options, repeat the command on the title line.
If the first line of your selection is a callout header, the dialog edits
that callout in either selection direction. Accepting unchanged options
preserves the original Markdown.

```markdown
> [!question]- Who owns the tower?
> - [ ] Check the ==original== deed.
```

Choose **Initially collapsed** (`-`) or **Initially expanded** (`+`) to
enable folding, or **Always open** for a fixed block. Click the arrow or use
**View → Toggle callout** inside the block. The arrow affects only this view.
Reopening and interactive publication use the saved default. Static exports
show the full text. Use Source for nested callouts.

Under **Settings → Kraken → Writing**, choose the application defaults
for new callouts, how highlighted text looks and whether to subdue completed
tasks. These preferences leave existing Markdown intact.

(help-writing-edit)=

## Write in Rich or Markdown Source view

Event and Entity descriptions are stored as Markdown. Use **Rich view** for ordinary
prose and supported formatting, or **Markdown source** to edit the exact stored text.

1. Select an Event or Entity and place the caret in its description.
2. Use **Headings**, **Bold**, **Italic**, or the **Format** menu to format your writing.
3. Open **View → Markdown source** when you want to edit Markdown directly.
4. Select **Rendered view** in the Source banner to return to formatted writing.
   You can also choose **View → Rendered view**. If the caret is on a hidden
   marker such as the **#** before a heading, it moves to nearby visible text.
5. Use **Save Changes**, or wait for the inspector's separate save status,
   then reopen the same entry to check the stored description.

In either view, select words and use **Format** to toggle bold, italic,
strikethrough, highlighting or inline code. Place the caret on a line to
toggle **Bulleted list**, **Numbered list** or **Blockquote**. Use **Toggle task**
on a task line. The editor keeps your current view. In Source, edit unsupported
structures such as fenced code directly.

Rich view supports paragraphs, headings from `#` through `###`, bold, italic,
wiki links, ordinary links, inline code, lists, quotations and GFM tables.

To leave a quotation or list, press **Enter** at the end of the last line,
then **Enter** again on the empty line. Start typing in the new paragraph.
If a table follows, the paragraph appears above it. For nested quotations,
each **Enter** on an empty line removes one level.

If you already typed a line inside a quotation, press **Home** to move to
the start of the line, then **Backspace** to remove one quotation level
and keep the words. Use **Undo** to restore it.

Choose **Format → Clear Formatting** to remove headings, bold, italic,
strikethrough and highlighting.
Select the complete formatted text or leave the selection empty to clean the
current paragraph. Links and paragraph breaks remain. Use **Undo** once to
restore the previous formatting.

Fenced code, nested tables and other structures that cannot be mapped safely
open in Source view. If Rich view declines an edit across formatting boundaries,
choose **View → Markdown source** to make the change directly.

**Example:** Write a character biography in Rich view, then insert a table of titles
and dates and edit its cells directly.

Pasting a supported Markdown table renders editable cells. Pasting a Markdown
list lets you continue the list in Rich view. For unsupported structures, such
as fenced code, you can edit the pasted Markdown in Source view. If the
clipboard provides HTML for those structures without recognizable Markdown,
Source view keeps the HTML markup, including table rows, cells and empty cells.
You can edit and save that source. Rich view becomes available when the description
uses only its supported formatting.

Use **Edit → Undo** to reverse a paste. Undo and Redo follow your edits across
Rich/Source view changes and may return to the view where an edit was made.
Pasted web links retain ordinary Markdown link syntax when saved.

Source shows each line at a uniform interval. In Rendered view, one blank
line between blocks gives normal paragraph spacing. Each additional blank
line gives an editable empty line, including immediately before a table.

An unedited description keeps its original Markdown spelling and blank-line
spacing through view changes and saving. Longform and document export use the
same reading rules for tables, strikethrough, URL recognition and existing
footnotes, definition lists and abbreviations. See the
[Markdown profile](markdown-reference.md) for the supported syntax and
destination behavior.

**Related:** {ref}`Wiki links <help-writing-links>` · {ref}`Focus writing
<help-writing-focus>` · {ref}`Add details <help-authoring-details>`

### Writing controls

To change the font for Entity and Event descriptions, open **Settings → Kraken
→ Writing**. Set **Description font** to **iA Writer Duospace** and click
**Apply**. The font applies in Rich and Source modes. Choose **App default**
to restore the usual typography. This preference is saved on your device.

The writing controls have three rows: **Edit / Insert / Format / View / Tools**,
compact formatting controls, and link/Focus writing actions. **Headings** offers
the existing heading styles. Bold, Italic and Clear Formatting have tooltips with
their existing shortcuts; full command names also appear in **Format**. The
previous **Body** command is named **Clear Formatting**. **View** contains
Markdown source/Rendered view and Table of contents;
**Tools** contains the Spell & grammar checking toggle. Narrow rows use labeled **More actions**.

### Indent source without using Tab

In Rendered view, **Format → Indent** and **Outdent** change the nesting of
a list item or adjust a paragraph by two spaces, up to three leading spaces.
Four spaces can turn a paragraph into code. Use Source for multiple lines.

**Tab / Shift+Tab** move to the next or previous control in the current panel;
they do not insert text. If wiki-link suggestions are open, Tab dismisses them
and moves focus. Use the arrow keys and **Enter** to accept a highlighted suggestion.

To edit indentation deliberately:

1. Open the writing **View → Markdown source** command.
2. Place the caret in a line, or select the lines you want to change.
3. Choose **Format → Indent** to add four leading spaces, or **Outdent** to remove
   one leading tab or up to four spaces from each affected line.

A selection ending at the start of the next line leaves that next line unchanged.
Use **Insert → Tab character** to insert a literal tab at the caret or replace
selected text. Literal tab insertion requires editable Source view.
Each command can be reversed with one Undo.
Save the description with its inspector's **Save Changes** action.

(help-inspect-writing-source-edit)=

**Source indentation and tab character** — In editable Markdown source, Indent
adds four spaces to the current or selected lines; Outdent removes one leading
tab or up to four spaces. Tab character inserts a literal tab or replaces the
selection. Each command is one text Undo step. In Source view, plain Tab moves focus.

(help-inspect-writing-tables)=

### Create and edit a table

1. In either editable view, place the caret outside an existing table.
2. Choose **Insert → Table → Insert table**. A table with two columns, a header
   row and two empty body rows appears. You can also paste a GFM Markdown table.
3. In Rendered view, click a cell and type. Use **Tab** or **Shift+Tab** to move between cells.
   At the last or first cell, these keys leave the table for the surrounding
   writing. **Enter** moves to the next row in the same column, leaving the table
   after its final row. These keys do not insert rows or paragraphs.
4. With the caret in a cell, open **Insert → Table** to insert or delete rows or
   columns, delete the table, or align the current column. The first row always
   supplies the column headings; deleting it promotes the next row.
5. Use **Bold**, **Italic**, **Format → Strikethrough** or **Link to entry…** for
   inline cell content. Headings are unavailable inside cells. Existing code spans
   and ordinary Markdown links retain their meaning.
6. Choose **Save Changes**, then reopen the entry to check the result.

Use **Edit → Undo** to reverse a table operation in one step. Table commands are
disabled in read-only descriptions. In Source, place the caret inside the cell
text to target a row or column. Editing a cell preserves the
other cells and column alignment. Kraken escapes literal pipes inside cells.
Merged cells and multiline
blocks remain outside GFM table authoring. Multiline plain-text paste into a cell
becomes inline text. Descriptions with other unsupported structures still use
Source view to preserve the complete draft.

(help-writing-links)=

## Link to an entry without losing your writing

Wiki links connect words in a description to an Event or Entity. Use them to reference
people, places and events while keeping your prose readable.

1. Select words within one paragraph.
2. Choose **Link to entry…**.
3. Find the entry, select it and choose **Link**.

The selected words become the link’s label. With no selection, the entry’s name is
inserted at the caret. Cancelling preserves your text and selection; Undo reverses the
accepted link insertion. Autosave can run while you choose. If the text itself changes
in the meantime, Kraken adds no link and asks you to select the place again.

Place the caret inside a link and choose **Peek link** to read its description without
leaving your writing. Choose **Open link** to visit its inspector. **Return to writing**
brings you back; navigation protects unfinished edits through **Save / Discard /
Cancel**.

You can also type `[[Name]]` before the entry exists. This preserves an unresolved
reference without requiring you to create anything.

A wiki link is a textual reference, not a specific relationship such as membership. If
**Auto-Create Relations from Wikilinks** is enabled, saving a resolved link also records
a `mentions` relation.

**Example:** Link “Ada’s coronation” to the coronation Event. Add a separate relation if
you also want to record Ada’s role in it.

**Related:** {ref}`Rich and Source writing <help-writing-edit>` · {ref}`Attributes,
relations and mentions <help-authoring-representations>` · {ref}`Create relations
<help-relations-create>`

### Navigation and exact source details

Place the caret inside a link to enable **Open link** or **Peek link**. Opening
an entry shows **Return to writing** in its inspector and writing controls.
Return restores your origin, selection, scroll, Rich/Source view and Focus
writing presentation. Both opening and returning protect unfinished edits with
**Save / Discard / Cancel**. Save waits for confirmation; Cancel keeps the draft;
Discard deliberately removes it. Return does not recover discarded writing.
Nested link visits return in order; choosing an unrelated entry ends this
temporary return trail. The trail is not retained between world sessions.

Selected text must fit within one paragraph and must not already contain links.
In Source, select words inside formatting rather than the Markdown marks.
Selections across unsupported source constructs are explained without changing
the text. Unsupported Markdown elsewhere in the description remains exact.
An entry rename keeps the link's identity and your authored label.

A WikiLink references an entry from prose; it does not assert membership or
another specific relationship. With **Auto-Create Relations from Wikilinks**
enabled, saving a resolved link also records a `mentions` relation. For the
distinction between values, explicit connections, and textual references, see
[Attributes, relations, and mentions](events-entities-relations.md#attributes-relations-and-mentions).

When a description contains a construct the Rich serializer cannot safely
round-trip, the editor opens **exact Markdown Source** instead. Fenced code,
raw HTML and deeper headings remain editable as literal source. Use
**View → Rendered view** once the full description can be rendered safely.

Type `[[Name]]` to keep an unresolved reference while writing. It saves without
requiring an object. Place the caret inside the link and choose **Open link**
or **Peek link** (use **More actions** when the writing controls are narrow).
**Ctrl+Click** also opens a missing target in the **Wiki Peek** pane;
**Alt+Click** peeks at it. A plain click places the caret without navigating.
Holding Alt over a wiki link shows an eye cursor for Peek; holding Ctrl shows
the hand cursor for Open. These cues work in Rich and Source views.
Choose **Create Entity** or **Create Event** in Wiki Peek to make the reference
an actual object. Creation is optional and undoable; it leaves the current
editor open. After creation, choose **Open / Edit** or follow the link again
to open the object deliberately. The link retains its
original spelling. A name link resolves once its name uniquely identifies an
object. Use completion to insert a stable `[[id:...|Name]]` link when identity
must survive renaming. Duplicate names appear as separate choices with object
kind and an ID prefix.

Use **Peek link**, **Alt+Click**, or **Peek link** in the context menu to read its
target in the side pane without changing the current selection. **Open / Edit**
deliberately navigates to that object and protects any unsaved draft. **Close
Peek** returns focus to the writing surface.

**Ctrl+Click** remains an accelerator for Open link. A plain name in prose is
not a link; linking it selects an existing entry and does not create a new
entry or an authored connection.

Peek shows a read-only text description. Unsupported Markdown stays intact in
Source view; use that view when the description cannot safely return to Rich.

(help-writing-spelling)=

## Configure spelling suggestions

Open **Settings → Kraken → Writing** to configure spelling. Choose the
language and optional checking service used for
suggestions. Reviewing or ignoring a suggestion does not rewrite the description;
accepting a replacement edits the text. Provider credentials are settings, not world
content.

## Interface control reference

These explanations describe the software operation. Inspecting a control does not run it or read your entered values.

(help-inspect-src-gui-widgets-toc-widget-tocwidget-init-self-list-widget)=

**Description headings** — Choose a heading to navigate within the current description.

(help-inspect-src-gui-widgets-wiki-link-authoring-entrylinkpicker-init-self-search)=

**Find link target** — Search existing Events and Entities to insert a link into the
current writing.

(help-inspect-src-gui-widgets-wiki-link-authoring-entrylinkpicker-init-self-results)=

**Link targets** — Select an existing entry as the link target. Creating a link does not
assert an authored relation such as membership.

(help-inspect-src-gui-widgets-wiki-link-authoring-entrylinkpicker-init-self-link-button)=

**Link** — Insert a link to the selected existing entry, retaining selected prose as its
label. This does not create an authored relationship such as membership.

(help-inspect-src-gui-widgets-wiki-link-authoring-entrylinkpicker-init-cancel)=

**Cancel** — Cancel this Entry Link Picker operation without accepting its pending
changes. This is separate from applying or saving them.

(help-inspect-src-gui-widgets-wiki-peek-panel-wikipeekpanel-init-self-description)=

**Peek description** — Read the linked entry's description without leaving the current
writing. This preview is read-only.

(help-inspect-src-gui-widgets-wiki-peek-panel-wikipeekpanel-init-self-choices)=

**Ambiguous link targets** — Choose among entries that match this reference before
opening a target.

(help-inspect-src-gui-widgets-wiki-peek-panel-wikipeekpanel-init-self-open-button)=

**Open or edit link target** — Deliberately navigate to the linked entry's inspector.
Existing unfinished-writing safeguards still apply.

(help-inspect-src-gui-widgets-wiki-peek-panel-wikipeekpanel-init-self-create-entity-button)=

**Create Entity** — Create an Entity for this unresolved reference without leaving the
current writing. Creation is optional; open the new entry deliberately afterwards.

(help-inspect-src-gui-widgets-wiki-peek-panel-wikipeekpanel-init-self-create-event-button)=

**Create Event** — Create an Event for this unresolved reference without leaving the
current writing. This is separate from opening its inspector.

(help-inspect-src-gui-widgets-wiki-peek-panel-wikipeekpanel-init-self-close-button)=

**Close Peek** — Close the linked-entry preview and continue the current writing.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitexteditview-setup-actions-self-action-bold)=

**Bold** — Select a complete passage to apply bold, or a complete bold span to
remove it. With no selection, start a bold word at the caret.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitexteditview-setup-actions-self-action-italic)=

**Italic** — Select a complete passage to apply italic, or a complete italic span
to remove it. With no selection, start an italic word at the caret.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitexteditview-setup-actions-self-action-h1)=

**H1** — Apply heading level 1 to the current writing paragraph. This changes
formatting, not the entry’s name.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitexteditview-setup-actions-self-action-h2)=

**H2** — Apply heading level 2 to the current writing paragraph. This changes
formatting, not the entry’s name.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitexteditview-setup-actions-self-action-h3)=

**H3** — Apply heading level 3 to the current writing paragraph. This changes
formatting, not the entry’s name.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitexteditview-setup-actions-self-action-body)=

**Clear Formatting** — In either view, remove headings, bold, italic,
strikethrough and highlighting from the selected passage or the current
paragraph when nothing is selected. Links and paragraph breaks remain.
One Undo restores the formatting.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitexteditview-contextmenuevent-menu)=

**Description menu** — Right-click in the text to link to an entry, open a link or use the
usual editing commands.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitexteditview-contextmenuevent-ignore-action)=

**Ignore spelling suggestion** — Ignore this spelling finding without replacing the
authored words.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitexteditview-add-link-menu-actions-action)=

**Link to entry…** — Choose an existing entry to link from the selected prose. With no
selection, its name is inserted at the caret; this does not assert membership or another
authored relationship.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitexteditview-add-link-menu-actions-addaction)=

**Open link** — Navigate to the link target through the normal link workflow and its
unfinished-writing safeguards.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitexteditview-add-link-menu-actions-addaction-2)=

**Peek link (Alt+Click)** — Read the link target in the side pane without navigating
away from the current writing.

(help-inspect-src-gui-widgets-wiki-text-edit-spellchecksettingsdialog-init-self-language-combo)=

**Spelling language** — Choose the language used by LanguageTool for spelling and
grammar checks.

(help-inspect-src-gui-widgets-wiki-text-edit-spellchecksettingsdialog-init-self-username-edit)=

**LanguageTool username** — Enter the username for the configured LanguageTool account.
This is separate from the world author's name.

(help-inspect-src-gui-widgets-wiki-text-edit-spellchecksettingsdialog-init-self-apikey-edit)=

**API Key:** — Enter the credentials required by the selected service. Help never reads
or displays the credential value. Saving settings is separate from making a request.

(help-inspect-src-gui-widgets-wiki-text-edit-spellchecksettingsdialog-init-cancel-btn)=

**Cancel** — Cancel this SpellCheckSettings operation without accepting its pending
changes. This is separate from applying or saving them.

(help-inspect-src-gui-widgets-wiki-text-edit-spellchecksettingsdialog-init-save-btn)=

**Save spelling settings** — Save the language and optional LanguageTool account
credentials.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitextedit-init-self-editor)=

**Description editor** — Edit the current description in Rich or Markdown Source mode.
Both presentations edit the same entry description.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitextedit-setup-link-controls-self-action-link-entry)=

**Link to entry…** — Choose an existing entry to link from the selected prose. With no
selection, its name is inserted at the caret; this does not assert membership or another
authored relationship.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitextedit-setup-link-controls-self-action-open-link)=

**Open link** — Navigate deliberately to the linked entry using the existing unfinished-
writing safeguards.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitextedit-setup-link-controls-self-action-peek-link)=

**Peek link** — Read the link target in the side pane without navigating away from the
current writing.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitextedit-setup-link-controls-self-action-return-writing)=

**Back to previous** — Return to the previous writing origin in the temporary link-
navigation trail. Draft safeguards still apply; discarded writing is not recovered.

(help-inspect-src-gui-widgets-wiki-text-edit-wikitextedit-setup-link-controls-self-return-button)=

**Back to writing** — Return to the previous writing origin in the temporary link-
navigation trail.

(help-inspect-src-gui-widgets-writing-toolbar-writingtoolbarpresentation-init-self-heading-button)=

**Heading style** — Choose body text or a heading level for the current paragraph.

(help-inspect-src-gui-widgets-writing-toolbar-writingtoolbarpresentation-view-actions-owner-action-toggle-mode)=

**Markdown source** — Show the exact Markdown. Choose **Rendered view** in the
Source banner or the View menu to return without changing the saved text.
If the description uses unsupported formatting, it stays in Source so you can
keep editing the original Markdown.

(help-inspect-src-gui-widgets-writing-toolbar-writingtoolbarpresentation-view-actions-owner-action-toggle-toc)=

**Table of contents** — Show the headings available in the current description and
navigate within that writing.

(help-inspect-src-gui-widgets-writing-toolbar-writingtoolbarpresentation-view-actions-owner-action-spell-check)=

**Spell & grammar checking** — Enable or disable checking immediately.
Configure language and the LanguageTool account under **Settings → Kraken
→ Writing**.

(help-inspect-src-gui-widgets-writing-toolbar-writingtoolbarpresentation-build-menus-button)=

**Writing menu** — Open the indicated writing menu and inspect a specific item for its
effect.
