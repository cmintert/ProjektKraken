"""Renderer-side gestures, stable layout, and saved-result highlights."""

import logging

from PySide6 import QtWebChannel  # noqa: F401 - registers the bridge script
from PySide6.QtCore import QFile, QIODevice

logger = logging.getLogger(__name__)


def load_web_channel_js() -> str:
    """Read Qt's bridge script so the page does not request it by URL.

    Qt 6.12 refuses ``qrc:`` scripts from the ``data:`` page that ``setHtml``
    creates, which leaves ``QWebChannel`` undefined.
    """
    resource = QFile(":/qtwebchannel/qwebchannel.js")
    if not resource.open(QIODevice.OpenModeFlag.ReadOnly):
        logger.error("Qt WebChannel script is unavailable")
        return ""
    return bytes(resource.readAll().data()).decode("utf-8")


GRAPH_INTERACTION = """
document.addEventListener("DOMContentLoaded", () => {
    new QWebChannel(qt.webChannelTransport, channel => {
        const bridge = channel.objects.bridge;
        const generation = window.__krakenGraphGeneration;
        const graph = document.getElementById("mynetwork");
        if (!graph || typeof network === "undefined") return;

        const positions = Object.assign(Object.create(null), %POSITIONS%);
        let focusId = %FOCUS_ID%;
        let viewState = %VIEW_STATE%;
        let hovered = null;
        let gesture = null;
        let highlighted = [];
        let layoutRevision = 0;
        const handle = document.createElement("button");
        handle.className = "graph-connect-handle";
        handle.textContent = "+";
        handle.title = "Click or drag to connect";
        handle.setAttribute("aria-label", "Start a connection");
        handle.tabIndex = -1;
        handle.hidden = true;
        graph.appendChild(handle);
        const empty = document.createElement("div");
        empty.className = "message";
        empty.hidden = true;
        const emptyCaption = document.createElement("h2");
        emptyCaption.textContent = "No items match the current graph view.";
        empty.appendChild(emptyCaption);
        graph.appendChild(empty);
        const nodeData = () => network.body.data.nodes;
        const edgeData = () => network.body.data.edges;

        function reportView() {
            Object.assign(positions, network.getPositions());
            bridge.viewStateChanged({
                generation, positions: network.getPositions(),
                scale: network.getScale(), position: network.getViewPosition()
            });
        }

        function placeHandle() {
            const id = gesture?.source ?? hovered ?? network.getSelectedNodes()[0];
            const node = id == null ? null : nodeData().get(id);
            handle.hidden = !node;
            if (!node) return;
            handle.dataset.source = String(id);
            const center = network.canvasToDOM(network.getPosition(id));
            // The Vis bounding box includes labels. Anchor to the node's
            // configured size and keep the gap in screen pixels at any zoom.
            const offset = node.size * network.getScale() + 4;
            const width = handle.offsetWidth;
            const right = center.x + offset;
            const left = right + width <= graph.clientWidth
                ? right : center.x - offset - width;
            handle.style.left = left + "px";
            handle.style.top = center.y + "px";
        }

        function pointer(event) {
            const bounds = graph.getBoundingClientRect();
            return {x: event.clientX - bounds.left, y: event.clientY - bounds.top};
        }
        function setPointerGesture(event) {
            if (event.button !== 0 || handle.hidden) return;
            event.stopPropagation();
            event.preventDefault();
            const source = handle.dataset.source;
            const node = nodeData().get(source);
            if (!node) return;
            handle.focus({preventScroll: true});
            handle.setPointerCapture(event.pointerId);
            gesture = {source, sourceKind: node.object_type,
                       start: pointer(event), end: pointer(event), dragged: false};
        }
        function updatePointerGesture(event) {
            if (!gesture) return;
            event.stopPropagation();
            gesture.end = pointer(event);
            gesture.dragged ||= Math.hypot(
                gesture.end.x - gesture.start.x, gesture.end.y - gesture.start.y
            ) >= 4;
            network.redraw();
        }
        function cancelPointerGesture() {
            gesture = null;
            network.redraw();
        }
        function finishPointerGesture(event) {
            if (!gesture || !handle.hasPointerCapture(event.pointerId)) return;
            event.stopPropagation();
            const drop = pointer(event);
            const {source, sourceKind, start, dragged} = gesture;
            cancelPointerGesture();
            if (Math.hypot(drop.x - start.x, drop.y - start.y) < 4) {
                if (!dragged) {
                    bridge.connectionRequested({
                        generation, source, source_kind: sourceKind
                    });
                }
                return;
            }
            const target = network.getNodeAt(drop);
            if (String(target) === source) return;
            bridge.connectionRequested({
                generation, source, source_kind: sourceKind,
                target: target == null ? "" : String(target),
                position: network.DOMtoCanvas(drop)
            });
        }
        handle.addEventListener("pointerdown", setPointerGesture);
        handle.addEventListener("pointermove", updatePointerGesture);
        handle.addEventListener("pointerup", finishPointerGesture);
        handle.addEventListener("lostpointercapture", cancelPointerGesture);
        handle.addEventListener("click", event => {
            event.stopPropagation();
            // Pointer activation is handled on release to distinguish a drag.
            if (event.detail !== 0) return;
            const source = handle.dataset.source;
            const node = handle.hidden ? null : nodeData().get(source);
            if (node) {
                bridge.connectionRequested({
                    generation, source, source_kind: node.object_type
                });
            }
        });
        graph.addEventListener("keydown", event => {
            if (event.key === "Escape" && gesture) {
                event.stopPropagation();
                event.preventDefault();
                cancelPointerGesture();
            }
        });
        network.on("hoverNode", event => {
            hovered = event.node;
            placeHandle();
        });
        network.on("click", event => {
            const node = event.nodes.length ? nodeData().get(event.nodes[0]) : null;
            if (node) bridge.nodeClicked(node.object_type, String(node.id));
            else bridge.backgroundClicked(generation);
        });
        graph.addEventListener("pointermove", event => {
            if (gesture || event.target === handle) return;
            const node = network.getNodeAt(pointer(event));
            if (node == null && !handle.hidden) {
                const bounds = handle.getBoundingClientRect();
                const near = event.clientX >= bounds.left - 14 &&
                    event.clientX <= bounds.right + 14 &&
                    event.clientY >= bounds.top - 14 &&
                    event.clientY <= bounds.bottom + 14;
                if (near) return;
            }
            hovered = node;
            placeHandle();
        });
        graph.addEventListener("pointerleave", () => {
            hovered = null;
            placeHandle();
        });
        network.on("afterDrawing", context => {
            placeHandle();
            if (gesture) {
                const start = network.DOMtoCanvas(gesture.start);
                const end = network.DOMtoCanvas(gesture.end);
                context.save();
                context.beginPath();
                context.strokeStyle = getComputedStyle(graph)
                    .getPropertyValue("--graph-focus");
                context.lineWidth = 2 / network.getScale();
                context.moveTo(start.x, start.y);
                context.lineTo(end.x, end.y);
                context.stroke();
                context.restore();
            }
        });

        function freezeLayout() {
            network.stopSimulation();
            network.setOptions({physics: {enabled: false}});
            reportView();
        }
        function settleLayout(onSettled) {
            const revision = ++layoutRevision;
            const finish = () => {
                if (revision !== layoutRevision) return;
                ++layoutRevision;
                freezeLayout();
                if (onSettled) onSettled();
            };
            network.once("stabilized", finish);
            setTimeout(finish, 1500);
        }

        window.relayoutGraph = () => {
            network.setOptions({physics: {enabled: true}});
            settleLayout();
            network.stabilize();
        };
        window.highlightGraphRelations = ids => {
            highlighted = ids;
            network.setSelection({
                nodes: network.getSelectedNodes(),
                edges: ids.filter(id => edgeData().get(id))
            }, {highlightEdges: false});
        };
        window.updateGraph = (newNodes, newEdges, newFocusId) => {
            ++layoutRevision;
            freezeLayout();
            const selected = network.getSelectedNodes();
            const center = positions[newFocusId] ?? network.getViewPosition();
            const nodeIds = new Set(newNodes.map(node => node.id));
            empty.hidden = nodeIds.size > 0;
            const edgeIds = new Set(newEdges.map(edge => edge.id));
            edgeData().remove(edgeData().getIds().filter(id => !edgeIds.has(id)));
            nodeData().remove(nodeData().getIds().filter(id => !nodeIds.has(id)));
            let added = 0;
            nodeData().update(newNodes.map(node => {
                const position = positions[node.id] ??
                    (Number.isFinite(node.x) && Number.isFinite(node.y)
                        ? {x: node.x, y: node.y}
                        : {x: center.x + 48 + 28 * (added % 5),
                           y: center.y + 48 + 28 * Math.floor(added++ / 5)});
                return Object.assign({}, node, position);
            }));
            edgeData().update(newEdges);
            if (newFocusId !== focusId && nodeIds.has(newFocusId)) {
                network.selectNodes([newFocusId]);
            } else {
                network.selectNodes(selected.filter(id => nodeIds.has(id)));
            }
            focusId = newFocusId;
            window.highlightGraphRelations(highlighted);
            reportView();
        };

        network.on("dragEnd", reportView);
        let cameraUpdate;
        network.on("zoom", () => {
            clearTimeout(cameraUpdate);
            cameraUpdate = setTimeout(reportView, 160);
        });
        network.on("animationFinished", reportView);
        if (viewState) {
            network.moveTo({
                position: viewState.position, scale: viewState.scale, animation: false
            });
        }
        settleLayout(() => {
            if (focusId && nodeData().get(focusId)) {
                network.selectNodes([focusId]);
                if (!viewState) network.focus(focusId, {scale: 1, animation: false});
            }
            reportView();
        });
        bridge.rendererReady(generation);
    });
});
"""
