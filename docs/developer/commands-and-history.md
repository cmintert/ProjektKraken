# Commands and History

Every change that a user can undo is a command.

```python
class ExampleCommand(BaseCommand):
    def __init__(self, item_id: str, value: str) -> None:
        super().__init__()
        self.item_id = item_id
        self.value = value

    def execute(self, db_service: DatabaseService) -> CommandResult:
        ...

    def undo(self, db_service: DatabaseService) -> CommandResult | None:
        ...
```

The main thread creates a command and the database worker runs it. That is why the
constructor must not take a service.

## Rules

- Keep everything that undo needs.
- Return a `CommandResult`, also when the command fails.
- Store only plain data that can be saved as JSON. History survives a restart.
- Use `BaseCommand._assign_tags()` and `_sync_tags()` for tags.
- Use the managed asset stores to change files, so that a failure can restore them.

## What history guarantees

A change and its undo information are saved in one transaction. If either fails, neither
is kept. Undo and redo never run at the same time. Kraken doesn't skip a damaged history
entry to reach an older one.

Some actions can be undone only until the world is closed. They mark the point where
older history ends after a restart.
