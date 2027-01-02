# Database and Storage

## A world is a folder

```text
worlds/<World Name>/
├── world.json
├── <World Name>.kraken
└── assets/
```

The `.kraken` file is a SQLite database. Images and other files are in `assets/`. Copy
or move the whole folder, never the database alone.

A world can also link to a database outside its folder. The user must approve that on
each computer. See [Portability and recovery](../user/portability-and-recovery.md).

## Conventions

- IDs are `str(uuid.uuid4())`.
- Timestamps are floats.
- Dates in the world are stored as days, so `1.0` is one day.
- Stable fields have their own columns. Other fields are in a JSON `attributes` column.
- Models are dataclasses with `to_dict()` and `from_dict()`.

Only the database worker uses `DatabaseService`. Repositories hold the SQL for each
table. Put changes that belong together in one transaction.

## Schema

The [schema reference](../reference/database-schema.md) is generated from
`src/services/migrations/schema.py`. After a schema change, run:

```text
python docs/generate_schema_docs.py
```

## Upgrades

Each world records its schema version, which is independent of the app version. When
Kraken opens an older world, it:

1. checks that it recognizes the world,
2. writes a verified recovery bundle,
3. applies all missing upgrades in one transaction.

If a step fails, the world stays as it was and can't be edited. Kraken reports where the
bundle is. An older app refuses a world with a newer schema.

## Add an upgrade

1. Add a new numbered step under `src/services/migrations`. Never change or renumber a
   step that has shipped.
2. Update the schema for new worlds and the check for the new version.
3. Don't commit, roll back or delete files in a step. The runner does that.
4. Add a test with an old world, and one that fails halfway.
5. Regenerate the schema reference.
