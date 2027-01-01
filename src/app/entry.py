"""Application Entry Point.

This module contains the main() function and cleanup logic for the application.
Separated from MainWindow to allow for easier testing and future refactoring.
"""

import os
import sys
from typing import TYPE_CHECKING

import shiboken6
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Imports after load_dotenv() to allow modules to access environment variables
# CRITICAL: Set OpenGL context sharing BEFORE any other Qt imports.
# This is required for QWebEngineView + QQuickWidget compatibility.
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

# Force QQuickWidget to use OpenGL to match QWebEngineView
QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.OpenGLRhi)
QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)

# Now safe to import other modules that may use Qt widgets
# Now safe to import other modules that may use Qt widgets
from src.app.constants import (  # noqa: E402
    VERSION,
    WINDOW_SETTINGS_APP,
    WINDOW_SETTINGS_KEY,
)
from src.app.relaunch import relaunch, relaunch_requested  # noqa: E402
from src.core.logging_config import (  # noqa: E402
    get_logger,
    setup_logging,
    shutdown_logging,
)
from src.core.operation_trace import (  # noqa: E402
    SESSION_ID,
)
from src.core.operation_trace import (  # noqa: E402
    configure as configure_operation_trace,
)
from src.core.paths import get_resource_path  # noqa: E402
from src.core.runtime_diagnostics import (  # noqa: E402
    install_qt_message_handler,
    install_runtime_diagnostics,
    record_startup_exception,
    shutdown_runtime_diagnostics,
)
from src.core.theme_manager import ThemeManager  # noqa: E402

if TYPE_CHECKING:
    from src.app.main_window import MainWindow
    from src.performance.probe import PerformanceProbeOptions

install_qt_message_handler()

# Initialize Logging
# setup_logging(debug_mode=True)  # Removed module-level side-effect
logger = get_logger(__name__)


def main() -> None:
    """Application entry point."""
    install_runtime_diagnostics()
    install_qt_message_handler()

    from src.app.help_package_probe import run_help_probe

    help_probe_result = run_help_probe(sys.argv)
    if help_probe_result is not None:
        raise SystemExit(help_probe_result)

    # Defer MainWindow import to ensure AA_ShareOpenGLContexts is already set
    from src.app.main_window import MainWindow
    from src.app.package_smoke import (
        PackageSmokeController,
        configure_package_smoke,
        parse_package_smoke_options,
    )
    from src.performance.probe import (
        PerformanceProbeController,
        configure_performance_probe,
        parse_performance_probe_options,
    )

    package_smoke_options = parse_package_smoke_options(sys.argv)
    performance_probe_options = parse_performance_probe_options(sys.argv)

    diagnostic_mode = "--diagnostics" in sys.argv
    setup_logging(debug_mode=diagnostic_mode)
    configure_operation_trace(VERSION)
    from datetime import datetime, timezone

    # CLI Command Routing
    if len(sys.argv) > 1 and sys.argv[1] == "import":
        from src.cli.importer import run_import_cli

        # Pass arguments after 'import'
        exit_code = run_import_cli(sys.argv[2:])
        cleanup_app()
        sys.exit(exit_code)

    logger.info(
        "Project Kraken v%s Session Started at %s session=%s build=%s mode=%s",
        VERSION,
        datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        SESSION_ID,
        "packaged" if getattr(sys, "frozen", False) else "source",
        "diagnostics" if diagnostic_mode else "normal",
    )

    app = None
    try:
        logger.info("Starting Application...")

        # 1. High DPI Scaling
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )

        internal_mode = (
            package_smoke_options is not None or performance_probe_options is not None
        )
        qt_argv = (
            [sys.argv[0]]
            if internal_mode
            else [arg for arg in sys.argv if arg != "--diagnostics"]
        )
        app = QApplication(qt_argv)
        if internal_mode:
            app.setQuitOnLastWindowClosed(False)
        app.setOrganizationName(WINDOW_SETTINGS_KEY)
        app.setApplicationName(WINDOW_SETTINGS_APP)
        if package_smoke_options is not None:
            configure_package_smoke(package_smoke_options)
        elif performance_probe_options is not None:
            configure_performance_probe(performance_probe_options)

        # 1.5 Custom Tooltip Timing
        from src.gui.utils.style_helper import TooltipEventFilter, TooltipProxyStyle

        app.setStyle(TooltipProxyStyle())
        tooltip_filter = TooltipEventFilter(app)
        app.installEventFilter(tooltip_filter)

        # Set App Icon
        icon_path = get_resource_path(
            os.path.join(
                "default_assets", "icons", "app_icons", "Projekt_Kraken_Icon_32x32.png"
            )
        )
        if os.path.exists(icon_path):
            app.setWindowIcon(QIcon(icon_path))
        else:
            logger.warning(f"App icon not found at: {icon_path}")

        # 2. Apply Theme
        tm = ThemeManager()
        from src.gui.utils.theme_presentation import install_theme_presentation

        install_theme_presentation(app)
        try:
            qss_path = get_resource_path(os.path.join("src", "resources", "main.qss"))
            with open(qss_path, "r") as f:
                qss_template = f.read()
                tm.apply_theme(app, qss_template)
        except FileNotFoundError:
            logger.warning("main.qss not found, skipping styling.")

        from src.gui.utils.window_utils import install_modal_window_theme_filter

        modal_theme_filter = install_modal_window_theme_filter(app, tm)
        setattr(app, "_modal_window_theme_filter", modal_theme_filter)

        presentation = None
        if not internal_mode:
            from src.app.coordinators.startup_presentation import (
                StartupPresentationCoordinator,
            )
            from src.gui.splash_screen import SplashScreen

            splash = SplashScreen()
            presentation = StartupPresentationCoordinator(app, splash)
            modal_theme_filter.modal_shown.connect(presentation.yield_to_prompt)
            app.processEvents()
            splash.set_status("Preparing workspace…")
            splash.repaint()

        # Check for reset settings flag
        if "--reset-settings" in sys.argv:
            logger.info("Resetting Application Settings...")
            from src.services.local_settings import LocalSettingsAdapter

            LocalSettingsAdapter().reset_preferences()
            logger.info("Settings cleared. Starting in default state.")

        from src.services.local_settings import LocalSettingsAdapter

        LocalSettingsAdapter().apply_pending_workspace_reset()
        window = MainWindow()
        _configure_editor_click_trace(window, performance_probe_options)
        if presentation is not None:
            presentation.attach(window)
        else:
            window.show()

        if package_smoke_options is not None:
            package_smoke_controller = PackageSmokeController(
                window,
                package_smoke_options,
            )
            # Keep the smoke controller alive for the QApplication lifetime.
            setattr(app, "_package_smoke_controller", package_smoke_controller)
            package_smoke_controller.start()

        if performance_probe_options is not None:
            performance_probe_controller = PerformanceProbeController(
                window,
                performance_probe_options,
            )
            setattr(app, "_performance_probe_controller", performance_probe_controller)
            performance_probe_controller.start()

        logger.info("Entering Event Loop...")
        exit_code = app.exec()
        _end_session(app)
        sys.exit(exit_code)
    except Exception as exc:
        record_startup_exception(exc)
        logger.exception("CRITICAL: Unhandled exception in main application loop")
        from src.app.startup_check import report_unhandled_startup_exception

        try:
            report_unhandled_startup_exception(exc)
        except Exception:
            pass
        finally:
            cleanup_app(app)
        sys.exit(1)


def _configure_editor_click_trace(
    window: "MainWindow", options: "PerformanceProbeOptions | None"
) -> None:
    enabled_for_probe = options is not None and options.editor_clicks is not None
    if not enabled_for_probe and os.environ.get("KRAKEN_TRACE_EDITOR_CLICKS") != "1":
        return
    from src.app.coordinators.editor_click_trace import EditorClickTrace
    from src.core.paths import get_log_directory

    if enabled_for_probe:
        from src.performance.editor_clicks import PROBE_WAIT_MS

        window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    trace_path = (
        options.report_path.with_name("editor-clicks.jsonl")
        if options is not None
        else get_log_directory() / "editor-clicks.jsonl"
    )
    window.navigation_coordinator.click_trace = (
        EditorClickTrace(window, trace_path, timeout_ms=PROBE_WAIT_MS)
        if enabled_for_probe
        else EditorClickTrace(window, trace_path)
    )


def _end_session(app: QApplication) -> None:
    """Release this process's resources before a requested restart."""
    cleanup_app(app, restart=relaunch_requested(app))


def cleanup_app(app: QApplication | None = None, *, restart: bool = False) -> None:
    """Performs global cleanup operations before exit."""
    # QApplication owns native widgets, including closed windows still held by
    # Python. Destroy them while logging and Qt diagnostics can capture teardown.
    if app is not None and shiboken6.isValid(app):
        shiboken6.delete(app)
    try:
        # Logs are separate for each process, so record the restart in this one.
        if restart:
            relaunch()
        logger.info("Shimmying down the drain pipe...Shutting down logging.")
        shutdown_logging()
    finally:
        shutdown_runtime_diagnostics()
