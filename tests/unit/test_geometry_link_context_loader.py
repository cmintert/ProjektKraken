"""The timing editor's Event dates come from the database thread."""

import pytest
from PySide6.QtCore import QObject, QThread

from src.app.coordinators.geometry_link_context import GeometryLinkContextLoader
from src.core.events import Event
from src.gui.dialogs.geometry_timing_dialog import LinkContext
from src.services.db_service import DatabaseService

pytestmark = pytest.mark.ci_fast


def test_only_the_latest_request_receives_the_events(qtbot, tmp_path):
    path = str(tmp_path / "world.kraken")
    seed = DatabaseService(path)
    seed.connect()
    seed.insert_event(Event(id="treaty", name="Treaty", lore_date=10.0))
    seed.close()
    owned: list[DatabaseService] = []

    def database() -> DatabaseService:
        # Opened on first use, so that the worker thread owns the connection.
        if not owned:
            owned.append(DatabaseService(path))
            owned[0].connect()
        return owned[0]

    owner, thread = QObject(), QThread()
    thread.start()
    try:
        loader = GeometryLinkContextLoader(owner, thread, database, lambda: path)
        stale, answers = [], []

        loader.load(lambda context, error: stale.append(context))
        loader.load(lambda context, error: answers.append((context, error)))
        qtbot.waitUntil(lambda: bool(answers))
    finally:
        thread.quit()
        thread.wait()

    context, error = answers[0]
    assert not stale and not error
    assert LinkContext.from_dict(context).name("treaty") == "Treaty"
