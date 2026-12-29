"""Command Registry Module.

Provides a centralized registry of command types for serialization and
deserialization by the HistoryService. This satisfies the Open/Closed
Principle: new commands are registered here without modifying the
WorkerManager initialization logic.

Usage:
    from src.commands.registry import get_command_types

    for name, cls in get_command_types().items():
        history_service.register_command_type(name, cls)
"""

import logging
from typing import Dict, Type

logger = logging.getLogger(__name__)

_COMMAND_TYPES: Dict[str, Type] = {}
_initialized: bool = False


def _init_registry() -> None:
    """Lazily imports and registers all known command types.

    Uses lazy imports to avoid circular dependencies at module load time.
    """
    global _initialized
    if _initialized:
        return

    from src.commands.analysis_commands import (
        AnalyzeTemporalCommand,
        RunIntelligenceAnalysisCommand,
        ValidateWorldCommand,
    )
    from src.commands.attach_media import AttachMediaCommand
    from src.commands.batch_metadata_command import BatchMetadataCommand
    from src.commands.calendar_commands import (
        CreateCalendarConfigCommand,
        SetActiveCalendarCommand,
        UpdateCalendarConfigCommand,
    )
    from src.commands.chronology_commands import ApplyChronologyCommand
    from src.commands.composite_command import CompositeCommand
    from src.commands.entity_commands import (
        CreateEntityCommand,
        DeleteEntityCommand,
        UpdateEntityCommand,
    )
    from src.commands.event_commands import (
        CreateEventCommand,
        DeleteEventCommand,
        UpdateEventCommand,
    )
    from src.commands.event_timing_commands import ApplyEventTimingPlanCommand
    from src.commands.feature_geometry_commands import (
        ReplaceFeatureGeometryStatesCommand,
        UpdateFeatureBaseGeometryCommand,
    )
    from src.commands.graph_connection_command import GraphConnectionCommand
    from src.commands.icon_library_commands import IconLibraryCommand
    from src.commands.image_commands import (
        AddImagesCommand,
        RemoveImageCommand,
        ReorderImagesCommand,
        UpdateImageCaptionCommand,
    )
    from src.commands.inject_commands import InjectTemplateCommand
    from src.commands.layer_commands import (
        DeleteLayerSubtreeCommand,
        MoveLayerCommand,
        RenameLayerCommand,
        SaveLayerTreeCommand,
        SetLayerOpacityCommand,
        SetLayerVisibilityCommand,
        SyncFeatureLayersCommand,
        UpdateLayerPropertiesCommand,
        UpdateLayerTreeCommand,
    )
    from src.commands.lifecycle_command import (
        ChangeLifecycleAssociationCommand,
        CreateLifecycleEventCommand,
    )
    from src.commands.longform_commands import (
        AddLongformEntryCommand,
        DemoteLongformEntryCommand,
        MoveLongformEntryCommand,
        PromoteLongformEntryCommand,
        RemoveLongformEntryCommand,
    )
    from src.commands.map_commands import (
        CreateMapCommand,
        DeleteMapCommand,
        RegisterDetailMapCommand,
        SetMasterMapCommand,
        UpdateMapCommand,
    )
    from src.commands.map_hierarchy_commands import ChangeMapParentCommand
    from src.commands.map_reparent_commands import PreserveMapPlacementCommand
    from src.commands.marker_commands import (
        ApplyMarkerAppearanceCommand,
        CreateMarkerCommand,
        DeleteMarkerCommand,
        UpdateMarkerAttributeCommand,
        UpdateMarkerColorCommand,
        UpdateMarkerCommand,
    )
    from src.commands.mcp_changes import McpChangesCommand, StrictChanges
    from src.commands.neighbor_region_command import CreateNeighborRegionCommand
    from src.commands.raster_commands import (
        CreateRasterLayerCommand,
        DeleteRasterLayerCommand,
        RemoveRasterSnapshotCommand,
        SetRasterBlendModeCommand,
        SetRasterMappingCommand,
        SetRasterNotesCommand,
        SetRasterSnapshotCommand,
        StrokeRasterCommand,
    )
    from src.commands.relation_commands import (
        AddRelationCommand,
        RemoveRelationCommand,
        UpdateRelationCommand,
    )
    from src.commands.relation_dictionary_command import EditRelationDefinitionCommand
    from src.commands.relation_preset_command import ImportRelationPresetCommand
    from src.commands.remove_relation_definition_command import (
        RemoveRelationDefinitionCommand,
    )
    from src.commands.settings_commands import ApplyWorldSettingsCommand
    from src.commands.temporal_entity_edit_command import TemporalEntityEditCommand
    from src.commands.timeline_grouping_commands import (
        ClearTimelineGroupingCommand,
        SetTimelineGroupingCommand,
        UpdateTagColorCommand,
    )
    from src.commands.timeline_move_command import TimelineMoveCommand
    from src.commands.trajectory_commands import UpdateTrajectoryCommand
    from src.commands.transfer_commands import ApplyTransferCommand
    from src.commands.wiki_commands import ProcessWikiLinksCommand

    _COMMAND_TYPES.update(
        {
            "BatchMetadataCommand": BatchMetadataCommand,
            "IconLibraryCommand": IconLibraryCommand,
            "ApplyChronologyCommand": ApplyChronologyCommand,
            "ApplyEventTimingPlanCommand": ApplyEventTimingPlanCommand,
            "CreateLifecycleEventCommand": CreateLifecycleEventCommand,
            "GraphConnectionCommand": GraphConnectionCommand,
            "ChangeLifecycleAssociationCommand": ChangeLifecycleAssociationCommand,
            "CreateEventCommand": CreateEventCommand,
            "CreateNeighborRegionCommand": CreateNeighborRegionCommand,
            "UpdateEventCommand": UpdateEventCommand,
            "DeleteEventCommand": DeleteEventCommand,
            "AddRelationCommand": AddRelationCommand,
            "UpdateRelationCommand": UpdateRelationCommand,
            "RemoveRelationCommand": RemoveRelationCommand,
            "CompositeCommand": CompositeCommand,
            "McpChangesCommand": McpChangesCommand,
            "StrictChanges": StrictChanges,
            "AttachMediaCommand": AttachMediaCommand,
            "ProcessWikiLinksCommand": ProcessWikiLinksCommand,
            "CreateEntityCommand": CreateEntityCommand,
            "UpdateEntityCommand": UpdateEntityCommand,
            "TemporalEntityEditCommand": TemporalEntityEditCommand,
            "DeleteEntityCommand": DeleteEntityCommand,
            "CreateMapCommand": CreateMapCommand,
            "UpdateMapCommand": UpdateMapCommand,
            "DeleteMapCommand": DeleteMapCommand,
            "SetMasterMapCommand": SetMasterMapCommand,
            "RegisterDetailMapCommand": RegisterDetailMapCommand,
            "ChangeMapParentCommand": ChangeMapParentCommand,
            "PreserveMapPlacementCommand": PreserveMapPlacementCommand,
            "UpdateCalendarConfigCommand": UpdateCalendarConfigCommand,
            "ApplyWorldSettingsCommand": ApplyWorldSettingsCommand,
            "EditRelationDefinitionCommand": EditRelationDefinitionCommand,
            "ImportRelationPresetCommand": ImportRelationPresetCommand,
            "RemoveRelationDefinitionCommand": RemoveRelationDefinitionCommand,
            "TimelineMoveCommand": TimelineMoveCommand,
            "CreateCalendarConfigCommand": CreateCalendarConfigCommand,
            "SetActiveCalendarCommand": SetActiveCalendarCommand,
            "SetTimelineGroupingCommand": SetTimelineGroupingCommand,
            "ClearTimelineGroupingCommand": ClearTimelineGroupingCommand,
            "UpdateTagColorCommand": UpdateTagColorCommand,
            "InjectTemplateCommand": InjectTemplateCommand,
            "ApplyTransferCommand": ApplyTransferCommand,
            "MoveLongformEntryCommand": MoveLongformEntryCommand,
            "AddLongformEntryCommand": AddLongformEntryCommand,
            "RemoveLongformEntryCommand": RemoveLongformEntryCommand,
            "PromoteLongformEntryCommand": PromoteLongformEntryCommand,
            "DemoteLongformEntryCommand": DemoteLongformEntryCommand,
            "AddImagesCommand": AddImagesCommand,
            "RemoveImageCommand": RemoveImageCommand,
            "ReorderImagesCommand": ReorderImagesCommand,
            "UpdateImageCaptionCommand": UpdateImageCaptionCommand,
            # Marker commands
            "ApplyMarkerAppearanceCommand": ApplyMarkerAppearanceCommand,
            "CreateMarkerCommand": CreateMarkerCommand,
            "UpdateMarkerCommand": UpdateMarkerCommand,
            "DeleteMarkerCommand": DeleteMarkerCommand,
            "UpdateMarkerColorCommand": UpdateMarkerColorCommand,
            "UpdateMarkerAttributeCommand": UpdateMarkerAttributeCommand,
            "UpdateTrajectoryCommand": UpdateTrajectoryCommand,
            "UpdateFeatureBaseGeometryCommand": UpdateFeatureBaseGeometryCommand,
            "ReplaceFeatureGeometryStatesCommand": (
                ReplaceFeatureGeometryStatesCommand
            ),
            # Layer commands
            "SetLayerVisibilityCommand": SetLayerVisibilityCommand,
            "MoveLayerCommand": MoveLayerCommand,
            "SaveLayerTreeCommand": SaveLayerTreeCommand,
            "SyncFeatureLayersCommand": SyncFeatureLayersCommand,
            "UpdateLayerTreeCommand": UpdateLayerTreeCommand,
            "DeleteLayerSubtreeCommand": DeleteLayerSubtreeCommand,
            "SetLayerOpacityCommand": SetLayerOpacityCommand,
            "UpdateLayerPropertiesCommand": UpdateLayerPropertiesCommand,
            "RenameLayerCommand": RenameLayerCommand,
            # Raster commands
            "CreateRasterLayerCommand": CreateRasterLayerCommand,
            "DeleteRasterLayerCommand": DeleteRasterLayerCommand,
            "SetRasterMappingCommand": SetRasterMappingCommand,
            "SetRasterBlendModeCommand": SetRasterBlendModeCommand,
            "SetRasterSnapshotCommand": SetRasterSnapshotCommand,
            "RemoveRasterSnapshotCommand": RemoveRasterSnapshotCommand,
            "SetRasterNotesCommand": SetRasterNotesCommand,
            "StrokeRasterCommand": StrokeRasterCommand,
            # Analysis commands
            "ValidateWorldCommand": ValidateWorldCommand,
            "AnalyzeTemporalCommand": AnalyzeTemporalCommand,
            "RunIntelligenceAnalysisCommand": RunIntelligenceAnalysisCommand,
        }
    )

    _initialized = True
    logger.debug(f"Command registry initialized with {len(_COMMAND_TYPES)} types")


def get_command_types() -> Dict[str, Type]:
    """Returns the registry mapping command names to their classes.

    Returns:
        Dict[str, Type]: A copy of the command type registry.

    """
    _init_registry()
    return dict(_COMMAND_TYPES)


def register_command_type(name: str, cls: Type) -> None:
    """Register an additional command type at runtime.

    Allows plugins or extensions to add command types without modifying
    the static registry.

    Args:
        name: The string key for the command (typically the class name).
        cls: The command class to register.

    """
    _init_registry()
    _COMMAND_TYPES[name] = cls
    logger.debug(f"Registered additional command type: {name}")
