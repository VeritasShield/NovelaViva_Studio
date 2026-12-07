"""
WebSocket Telemetry Hub & Bounded Per-Job History Buffer.
Thread-safe connection tracking, per-job subscription routing, and validated client frames.
"""

from collections import OrderedDict
import logging
import threading
from typing import Any, Dict, List, Set
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

logger = logging.getLogger("NovelaViva.Telemetry")

router = APIRouter(tags=["telemetry"])


class TelemetryManager:
    """Administrador centralizado de WebSockets con buffer histórico LRU y enrutamiento por job_id."""

    def __init__(self, max_history_jobs: int = 50) -> None:
        self.active_connections: Set[WebSocket] = set()
        self.subscriptions: Dict[WebSocket, Set[str]] = {}
        self.job_history: OrderedDict[str, List[Dict[str, Any]]] = OrderedDict()
        self.max_history_jobs = max_history_jobs
        self._lock = threading.RLock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        with self._lock:
            self.active_connections.add(websocket)
            self.subscriptions[websocket] = set()
            total = len(self.active_connections)
        logger.debug(f"Cliente WebSocket conectado. Total: {total}")

    def disconnect(self, websocket: WebSocket) -> None:
        with self._lock:
            self.active_connections.discard(websocket)
            self.subscriptions.pop(websocket, None)
            total = len(self.active_connections)
        logger.debug(f"Cliente WebSocket desconectado. Total: {total}")

    def subscribe(self, websocket: WebSocket, job_id: str) -> List[Dict[str, Any]]:
        """Registra la suscripción del WebSocket a `job_id` y devuelve su historial snapshot."""
        clean_id = str(job_id).strip()
        with self._lock:
            if websocket in self.active_connections:
                self.subscriptions.setdefault(websocket, set()).add(clean_id)
            return list(self.job_history.get(clean_id, []))

    def get_history(self, job_id: str) -> List[Dict[str, Any]]:
        """Obtiene de forma thread-safe los eventos ya emitidos para este job."""
        with self._lock:
            return list(self.job_history.get(job_id, []))

    async def broadcast(self, job_id: str, payload: Dict[str, Any]) -> None:
        """Almacena el evento en historial LRU y lo enruta a suscriptores elegibles."""
        es_sistema = (not job_id) or job_id == "SISTEMA"
        with self._lock:
            if not es_sistema:
                if job_id not in self.job_history:
                    if len(self.job_history) >= self.max_history_jobs:
                        self.job_history.popitem(last=False)
                    self.job_history[job_id] = []
                else:
                    self.job_history.move_to_end(job_id)
                self.job_history[job_id].append(payload)

            destinatarios: List[WebSocket] = []
            for ws in self.active_connections:
                subs = self.subscriptions.get(ws)
                if es_sistema or not subs or "*" in subs or job_id in subs:
                    destinatarios.append(ws)

        desconectados: List[WebSocket] = []
        for connection in destinatarios:
            try:
                await connection.send_json(payload)
            except Exception as err:
                logger.warning(f"Error enviando mensaje WebSocket: {err}")
                desconectados.append(connection)

        for dead_ws in desconectados:
            self.disconnect(dead_ws)


# Instancia global única (SSOT)
telemetry_manager = TelemetryManager()


@router.websocket("/ws/telemetry")
async def websocket_telemetry_endpoint(websocket: WebSocket) -> None:
    """Endpoint WebSocket global persistente con validación de frames y replay histórico."""
    await telemetry_manager.connect(websocket)
    try:
        await websocket.send_json({
            "tipo": "SISTEMA",
            "mensaje": "Conexión a Telemetría de NovelaViva Studio establecida."
        })

        while True:
            datos = await websocket.receive_json()
            if not isinstance(datos, dict):
                logger.debug("Frame WebSocket descartado por no ser objeto JSON.")
                continue

            accion = datos.get("action")
            job_id = datos.get("job_id")

            if accion == "subscribe" and isinstance(job_id, str) and job_id.strip():
                historial = telemetry_manager.subscribe(websocket, job_id)
                for evento in historial:
                    await websocket.send_json(evento)
            elif accion == "ping":
                await websocket.send_json({"tipo": "PONG"})
    except WebSocketDisconnect:
        telemetry_manager.disconnect(websocket)
    except Exception as err:
        logger.debug(f"Cierre de conexión WebSocket: {err}")
        telemetry_manager.disconnect(websocket)
