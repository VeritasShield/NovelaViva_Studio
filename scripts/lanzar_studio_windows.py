"""
scripts/lanzar_studio_windows.py - Panel de Control GUI en Windows para NovelaViva Studio (<= 350 LOC).
Tema oscuro Obsidian con tkinter nativo: soporte HiDPI, autoajuste, estado en vivo, URL clicable,
visor de registro en memoria, candado Mutex de instancia única y seguridad ante pythonw.exe.
"""

import argparse
from pathlib import Path
import sys
from typing import Any, Callable, Optional
import webbrowser

_RAIZ_REPO = Path(__file__).resolve().parent.parent
if str(_RAIZ_REPO) not in sys.path:
    sys.path.insert(0, str(_RAIZ_REPO))

from scripts.studio_process_manager import (
    CandadoInstanciaUnica,
    EstadoServidor,
    HOST_DEFECTO,
    PUERTO_DEFECTO,
    StudioProcessManager,
    obtener_raiz_repo,
    puerto_activo,
    resolver_python_venv,
)

_PALETA = {
    "bg_base": "#070709",
    "bg_surface": "#0e0e13",
    "bg_card": "#14141d",
    "border": "#262637",
    "text_main": "#f8fafc",
    "text_muted": "#94a3b8",
    "text_disabled": "#64748b",
    "cyan": "#38bdf8",
    "emerald": "#10b981",
    "amber": "#f59e0b",
    "crimson": "#ef4444",
    "btn_primary": "#0284c7",
    "btn_bg": "#1e293b",
    "btn_hover": "#334155",
    "btn_danger": "#991b1b",
}


def _activar_hidpi_windows() -> None:
    """Activa conciencia HiDPI en Windows para renderizar fuentes nítidas en Tkinter."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def _escribir_stderr_seguro(mensaje: str) -> None:
    """Escribe en stderr solo si el descriptor existe (evita fallos bajo pythonw.exe)."""
    stream = sys.stderr
    if stream is not None:
        stream.write(f"[NovelaViva Studio] {mensaje}\n")


def resolver_python_silencioso(repo_root: Optional[Path] = None) -> Optional[Path]:
    """Compatibilidad: resuelve Python del entorno virtual local (.venv/venv)."""
    raiz = Path(repo_root) if repo_root is not None else obtener_raiz_repo()
    return resolver_python_venv(raiz, preferir_gui=False)


def manejar_instancia_unica_o_abrir(
    candado: CandadoInstanciaUnica, url: str, *,
    abrir_navegador: bool = True, browser_opener: Optional[Callable[..., Any]] = None,
) -> bool:
    """Adquiere el Mutex de instancia única; si ya está ocupado, abre la app en el navegador y retorna False."""
    if candado.adquirir():
        return True
    if abrir_navegador:
        (browser_opener or webbrowser.open)(url, new=2)
    return False


class PanelControlStudio:
    """Ventana de control en tema oscuro Obsidian con soporte HiDPI para administrar Web Studio."""

    def __init__(
        self, manager: StudioProcessManager, candado: CandadoInstanciaUnica, *, abrir_navegador: bool = True,
    ) -> None:
        import tkinter as tk
        from tkinter import messagebox, scrolledtext

        _activar_hidpi_windows()
        self.tk, self.messagebox, self.scrolledtext = tk, messagebox, scrolledtext
        self.manager, self.candado = manager, candado
        self.abrir_navegador = abrir_navegador
        self._navegador_abierto = False
        self._logs_visibles = False
        self._puede_abrir = False
        self._total_logs_renderizados = 0
        self._after_id: Optional[str] = None
        self._cerrando = False

        self.root = tk.Tk()
        self._escala = max(1.0, float(self.root.winfo_fpixels("1i")) / 96.0)
        self.root.title("NovelaViva Studio — Panel de Control")
        self.root.configure(bg=_PALETA["bg_base"])
        self.root.minsize(self._px(540), self._px(275))
        self.root.resizable(True, True)
        self.root.protocol("WM_DELETE_WINDOW", self._detener_y_salir)

        self._construir_ui()
        self._ajustar_tamano(centrar=True)

    def _px(self, valor: int) -> int:
        return max(1, int(round(valor * self._escala)))

    def _texto_entorno(self) -> str:
        venv_py = resolver_python_venv(self.manager.repo_root, preferir_gui=False)
        return f"Entorno: {venv_py.parent.parent.name}" if venv_py is not None else "Entorno: Python del sistema"

    def _ajustar_tamano(self, *, centrar: bool = False) -> None:
        self.root.update_idletasks()
        ancho_min = self._px(660 if self._logs_visibles else 540)
        alto_min = self._px(500 if self._logs_visibles else 275)
        ancho = max(ancho_min, self.root.winfo_reqwidth())
        alto = max(alto_min, self.root.winfo_reqheight())
        if centrar:
            x = max(0, (self.root.winfo_screenwidth() - ancho) // 2)
            y = max(0, (self.root.winfo_screenheight() - alto) // 2)
            self.root.geometry(f"{ancho}x{alto}+{x}+{y}")
        else:
            self.root.geometry(f"{ancho}x{alto}")

    def _crear_boton(
        self, parent: Any, texto: str, cmd: Callable[[], None], bg: str, fg: str = _PALETA["text_main"],
    ) -> Any:
        return self.tk.Button(
            parent, text=texto, command=cmd, bg=bg, fg=fg,
            activebackground=_PALETA["btn_hover"], activeforeground=_PALETA["text_main"],
            disabledforeground=_PALETA["text_disabled"], relief="flat", bd=0,
            padx=self._px(14), pady=self._px(8), font=("Segoe UI", 10, "bold"), cursor="hand2",
        )

    def _construir_ui(self) -> None:
        tk = self.tk
        card = tk.Frame(
            self.root, bg=_PALETA["bg_surface"], highlightbackground=_PALETA["border"],
            highlightthickness=1, padx=self._px(18), pady=self._px(16),
        )
        card.pack(fill="both", expand=True, padx=self._px(14), pady=self._px(14))

        top = tk.Frame(card, bg=_PALETA["bg_surface"])
        top.pack(fill="x")
        tk.Label(
            top, text="NovelaViva Studio", bg=_PALETA["bg_surface"],
            fg=_PALETA["text_main"], font=("Segoe UI", 14, "bold"),
        ).pack(side="left")

        self.lbl_estado = tk.Label(
            top, text="● INICIANDO", bg=_PALETA["bg_card"], fg=_PALETA["amber"],
            padx=self._px(10), pady=self._px(4), font=("Segoe UI", 9, "bold"),
        )
        self.lbl_estado.pack(side="right")

        meta = tk.Frame(card, bg=_PALETA["bg_surface"])
        meta.pack(fill="x", pady=(self._px(8), self._px(4)))
        self.lbl_url = tk.Label(
            meta, text=self.manager.url, bg=_PALETA["bg_surface"], fg=_PALETA["cyan"],
            font=("Consolas", 11, "bold"), anchor="w", cursor="hand2",
        )
        self.lbl_url.pack(side="left")
        self.lbl_url.bind("<Button-1>", self._click_url)

        self.lbl_entorno = tk.Label(
            meta, text=self._texto_entorno(), bg=_PALETA["bg_card"], fg=_PALETA["text_muted"],
            padx=self._px(8), pady=self._px(2), font=("Segoe UI", 8),
        )
        self.lbl_entorno.pack(side="right")

        self.lbl_detalle = tk.Label(
            card, text="Preparando entorno Web Studio...", bg=_PALETA["bg_surface"],
            fg=_PALETA["text_muted"], font=("Segoe UI", 10), anchor="w", justify="left",
            wraplength=self._px(470),
        )
        self.lbl_detalle.pack(fill="x", pady=(self._px(4), self._px(14)))

        acciones = tk.Frame(card, bg=_PALETA["bg_surface"])
        acciones.pack(fill="x")
        self.btn_abrir = self._crear_boton(acciones, "🌐 Abrir Estudio", self._abrir_estudio, _PALETA["btn_primary"])
        self.btn_abrir.pack(side="left", padx=(0, self._px(8)))
        self.btn_reiniciar = self._crear_boton(acciones, "🔄 Reiniciar", self._reiniciar_servidor, _PALETA["btn_bg"])
        self.btn_reiniciar.pack(side="left", padx=(0, self._px(8)))
        self.btn_detener = self._crear_boton(acciones, "⏹ Detener y Salir", self._detener_y_salir, _PALETA["btn_danger"])
        self.btn_detener.pack(side="right")

        fila_log = tk.Frame(card, bg=_PALETA["bg_surface"])
        fila_log.pack(fill="x", pady=(self._px(12), 0))
        self.btn_logs = self._crear_boton(
            fila_log, "📋 Ver registro", self._alternar_logs, _PALETA["bg_card"], _PALETA["text_muted"],
        )
        self.btn_logs.pack(side="left")

        self.frame_logs = tk.Frame(
            card, bg=_PALETA["bg_base"], highlightbackground=_PALETA["border"], highlightthickness=1,
        )
        self.txt_logs = self.scrolledtext.ScrolledText(
            self.frame_logs, height=10, bg=_PALETA["bg_base"], fg=_PALETA["text_muted"],
            font=("Consolas", 9), relief="flat", state="disabled", wrap="word",
        )
        self.txt_logs.pack(fill="both", expand=True, padx=self._px(6), pady=self._px(6))

    def _alternar_logs(self) -> None:
        self._logs_visibles = not self._logs_visibles
        if self._logs_visibles:
            self.frame_logs.pack(fill="both", expand=True, pady=(self._px(10), 0))
            self.btn_logs.configure(text="📋 Ocultar registro")
            self._refrescar_logs(forzar=True)
        else:
            self.frame_logs.pack_forget()
            self.btn_logs.configure(text="📋 Ver registro")
        self._ajustar_tamano(centrar=False)

    def _refrescar_logs(self, *, forzar: bool = False) -> None:
        if not self._logs_visibles:
            return
        lineas = self.manager.obtener_logs()
        if not forzar and len(lineas) == self._total_logs_renderizados:
            return
        self._total_logs_renderizados = len(lineas)
        self.txt_logs.configure(state="normal")
        self.txt_logs.delete("1.0", "end")
        if lineas:
            self.txt_logs.insert("end", "\n".join(lineas) + "\n")
            self.txt_logs.see("end")
        self.txt_logs.configure(state="disabled")

    def _abrir_estudio(self) -> None:
        webbrowser.open(self.manager.url, new=2)

    def _click_url(self, _evento: Any = None) -> None:
        if self._puede_abrir:
            self._abrir_estudio()

    def _reiniciar_servidor(self) -> None:
        self.lbl_detalle.configure(text="Reiniciando servidor Web Studio...")
        ok, msg = self.manager.reiniciar()
        if not ok:
            self.messagebox.showwarning("NovelaViva Studio", msg, parent=self.root)
        self._refrescar_logs(forzar=True)

    def _detener_y_salir(self) -> None:
        if self._cerrando:
            return
        self._cerrando = True
        if self._after_id is not None:
            self.root.after_cancel(self._after_id)
            self._after_id = None
        self.manager.detener()
        self.candado.liberar()
        self.root.destroy()

    def _aplicar_ui_estado(self, st: EstadoServidor) -> None:
        mapa = {
            EstadoServidor.INICIANDO: ("● INICIANDO", _PALETA["amber"], "Arrancando Uvicorn sin consola en segundo plano..."),
            EstadoServidor.ACTIVO: ("● ACTIVO", _PALETA["emerald"], "Servidor operativo y listo para trabajar."),
            EstadoServidor.EXTERNO: ("● EXTERNO ACTIVO", _PALETA["cyan"], f"Puerto {self.manager.port} en uso por instancia externa (no administrada aquí)."),
            EstadoServidor.DETENIDO: ("● DETENIDO", _PALETA["text_muted"], "Servidor detenido correctamente."),
            EstadoServidor.ERROR: ("● ERROR", _PALETA["crimson"], self.manager.ultimo_error or "Error al iniciar Web Studio."),
        }
        etiqueta, color, detalle = mapa[st]
        self.lbl_estado.configure(text=etiqueta, fg=color)
        self.lbl_detalle.configure(text=detalle)
        self.lbl_entorno.configure(text="Entorno: externo" if st == EstadoServidor.EXTERNO else self._texto_entorno())
        self._puede_abrir = st in (EstadoServidor.ACTIVO, EstadoServidor.EXTERNO)
        self.lbl_url.configure(
            fg=_PALETA["cyan"] if self._puede_abrir else _PALETA["text_disabled"],
            cursor="hand2" if self._puede_abrir else "arrow",
        )
        self.btn_abrir.configure(
            state="normal" if self._puede_abrir else "disabled",
            bg=_PALETA["btn_primary"] if self._puede_abrir else _PALETA["bg_card"],
        )
        self.btn_reiniciar.configure(
            state="normal" if st != EstadoServidor.EXTERNO else "disabled",
            bg=_PALETA["btn_bg"] if st != EstadoServidor.EXTERNO else _PALETA["bg_card"],
        )
        self.btn_detener.configure(text="Cerrar Panel" if st == EstadoServidor.EXTERNO else "⏹ Detener y Salir")
        if not self._logs_visibles:
            self.root.update_idletasks()
            if self.root.winfo_reqheight() > self.root.winfo_height():
                self._ajustar_tamano(centrar=False)

    def _tick_estado(self) -> None:
        if self._cerrando:
            return
        st = self.manager.sincronizar_estado()
        self._aplicar_ui_estado(st)
        self._refrescar_logs()
        if self._puede_abrir and self.abrir_navegador and not self._navegador_abierto:
            self._navegador_abierto = True
            self._abrir_estudio()
        self._after_id = self.root.after(400, self._tick_estado)

    def ejecutar(self) -> int:
        ok, msg = self.manager.iniciar_asincrono()
        if not ok:
            self._aplicar_ui_estado(EstadoServidor.ERROR)
            self.messagebox.showerror("NovelaViva Studio - Error de inicio", msg, parent=self.root)
            self._detener_y_salir()
            return 1
        self._tick_estado()
        self.root.mainloop()
        return 0


def lanzar_studio(host: str = HOST_DEFECTO, port: int = PUERTO_DEFECTO, *, abrir_navegador: bool = True) -> int:
    """Inicia la ventana de control Obsidian y administra el servidor en el puerto indicado."""
    candado = CandadoInstanciaUnica()
    url = f"http://{host}:{int(port)}"
    if not manejar_instancia_unica_o_abrir(candado, url, abrir_navegador=abrir_navegador):
        return 0

    manager = StudioProcessManager(host=host, port=port)
    try:
        panel = PanelControlStudio(manager, candado, abrir_navegador=abrir_navegador)
        return panel.ejecutar()
    except Exception as err:
        _escribir_stderr_seguro(f"Error iniciando Panel de Control: {err}")
        manager.detener()
        candado.liberar()
        return 1


def main() -> int:
    """Punto de entrada CLI del lanzador Windows de NovelaViva Studio."""
    parser = argparse.ArgumentParser(description="Lanzador GUI de NovelaViva Studio Web UI.")
    parser.add_argument("--host", default=HOST_DEFECTO, help="Host de escucha (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=PUERTO_DEFECTO, help="Puerto de escucha (default: 8000)")
    parser.add_argument("--no-browser", action="store_true", help="No abrir pestaña del navegador")
    parser.add_argument("--check-only", action="store_true", help="Solo comprobar si el puerto ya está activo")
    args = parser.parse_args()

    if args.check_only:
        activo = puerto_activo(args.host, args.port)
        if sys.stdout is not None:
            print(f"PUERTO_ACTIVO:{args.host}:{args.port}={activo}")
        return 0

    return lanzar_studio(host=args.host, port=args.port, abrir_navegador=not args.no_browser)


if __name__ == "__main__":
    raise SystemExit(main())