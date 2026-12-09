"""Wiki Commands Module.

Commands for processing WikiLinks and updating relations.
"""

import logging
from collections import defaultdict
from typing import Any, Dict, List

from src.commands.base_command import BaseCommand, CommandResult
from src.core.wikilink_resolution import WikiLinkLookup, WikiLinkStatus
from src.services.db_service import DatabaseService
from src.services.text_parser import WikiLinkParser

logger = logging.getLogger(__name__)


class ProcessWikiLinksCommand(BaseCommand):
    """Reconcile derived ``mentions`` relations with the current wikilink text.

    This command:
    - Parses WikiLinks from text content
    - Resolves names to entities (case-insensitive, including aliases)
    - Stores one relation per source-target with occurrence metadata
    - Skips ambiguous matches (multiple entities with same name/alias)
    - Creates, updates, and deletes derived relations to match the current field
    """

    def __init__(
        self, source_id: str, text_content: str, field: str = "description"
    ) -> None:
        """Initializes the command.

        Args:
            source_id: The ID of the source entity or event.
            text_content: The text content to parse for WikiLinks.
            field: The field name where the text is stored (default: "description").

        """
        super().__init__()
        self.source_id = source_id
        self.text_content = text_content
        self.field = field
        self._before_relations: List[Dict[str, Any]] = []
        self._after_relations: List[Dict[str, Any]] = []
        self._has_reconciled_state = False
        self._is_executed: bool = False

    def execute(self, db_service: DatabaseService) -> CommandResult:
        """Resolve the current text and atomically reconcile its mentions."""
        try:
            logger.info(f"Processing WikiLinks for source {self.source_id}")

            if self._has_reconciled_state and not self._is_executed:
                db_service.restore_mentions(self.source_id, self._after_relations)
                self._is_executed = True
                return CommandResult(
                    success=True,
                    message="Restored reconciled wikilink relations.",
                    command_name="ProcessWikiLinksCommand",
                    data={
                        "valid_count": len(self._after_relations),
                        "occurrence_count": sum(
                            len(relation.get("attributes", {}).get("occurrences", []))
                            for relation in self._after_relations
                        ),
                        "created_count": 0,
                        "updated_count": 0,
                        "deleted_count": 0,
                        "ambiguous_count": 0,
                        "broken_count": 0,
                        "valid_links": [],
                    },
                )

            candidates = WikiLinkParser.extract_semantic_links(self.text_content)
            lookup = WikiLinkLookup(
                db_service.get_all_entities(), db_service.get_all_events()
            )
            occurrences_by_target: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
            ambiguous_count = 0
            broken_count = 0
            valid_links_by_target: Dict[str, str] = {}

            for candidate in candidates:
                resolution = lookup.resolve(
                    name=candidate.name, target_id=candidate.target_id
                )
                if resolution.status == WikiLinkStatus.AMBIGUOUS:
                    ambiguous_count += 1
                    logger.warning(
                        "Ambiguous link '%s': matches %d items",
                        candidate.name,
                        resolution.match_count,
                    )
                    continue
                target = resolution.target
                if target is None:
                    broken_count += 1
                    if candidate.target_id is not None:
                        logger.warning("Broken ID-based link: %s", candidate.target_id)
                    else:
                        logger.debug("No target found for link: %s", candidate.name)
                    continue
                if target.id == self.source_id:
                    continue

                occurrences_by_target[target.id].append(
                    {
                        "field": self.field,
                        "start_offset": candidate.span[0],
                        "end_offset": candidate.span[1],
                        "snippet": WikiLinkParser.extract_snippet(
                            self.text_content, candidate.span[0], candidate.span[1]
                        ),
                    }
                )
                valid_links_by_target[target.id] = f"{target.name} ({target.kind})"

            reconciliation = db_service.reconcile_mentions(
                self.source_id,
                self.field,
                dict(occurrences_by_target),
            )
            self._before_relations = reconciliation["before"]
            self._after_relations = reconciliation["after"]
            self._has_reconciled_state = True
            self._is_executed = True

            occurrence_count = sum(map(len, occurrences_by_target.values()))
            target_count = len(occurrences_by_target)
            message_parts = [
                f"Processed {len(candidates)} candidates and reconciled "
                f"{target_count} mention relation(s)."
            ]
            if ambiguous_count:
                message_parts.append(f"Found {ambiguous_count} ambiguous link(s).")
            if broken_count:
                message_parts.append(f"Found {broken_count} broken link(s).")

            return CommandResult(
                success=True,
                message=" ".join(message_parts),
                command_name="ProcessWikiLinksCommand",
                data={
                    "valid_count": target_count,
                    "occurrence_count": occurrence_count,
                    "created_count": reconciliation["created_count"],
                    "updated_count": reconciliation["updated_count"],
                    "deleted_count": reconciliation["deleted_count"],
                    "ambiguous_count": ambiguous_count,
                    "broken_count": broken_count,
                    "valid_links": list(valid_links_by_target.values()),
                },
            )

        except Exception as e:
            logger.error(f"Failed to process wiki links: {e}")
            return CommandResult(
                success=False,
                message=f"Error processing links: {e}",
                command_name="ProcessWikiLinksCommand",
            )

    def undo(self, db_service: DatabaseService) -> None:
        """Restore the exact mentions snapshot that preceded reconciliation."""
        if not self._is_executed:
            return

        db_service.restore_mentions(self.source_id, self._before_relations)
        self._is_executed = False

    def get_description(self) -> str:
        """Get a human-readable description of this command.

        Returns:
            str: Description like "Process WikiLinks for Entity 'SourceID'".
        """
        return f"Process WikiLinks for source '{self.source_id}'"

    def to_dict(self) -> dict:
        """Serialize command to dictionary.

        Returns:
            dict: Command data for persistence
        """
        return {
            "source_id": self.source_id,
            "text_content": self.text_content,
            "field": self.field,
            "before_relations": self._before_relations,
            "after_relations": self._after_relations,
            "has_reconciled_state": self._has_reconciled_state,
            "is_executed": self._is_executed,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ProcessWikiLinksCommand":
        """Deserialize command from dictionary.

        Args:
            data: Command data from database

        Returns:
            ProcessWikiLinksCommand: Reconstructed command
        """
        cmd = cls(
            source_id=data["source_id"],
            text_content=data["text_content"],
            field=data.get("field", "description"),
        )
        cmd._before_relations = data.get("before_relations", [])
        cmd._after_relations = data.get("after_relations", [])
        cmd._has_reconciled_state = data.get("has_reconciled_state", False)
        cmd._is_executed = data.get("is_executed", False)
        return cmd
