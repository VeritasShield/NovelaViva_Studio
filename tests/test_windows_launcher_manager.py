"""
tests/test_windows_launcher_manager.py - Pruebas unitarias herméticas ($0 COP) para:
- scripts/studio_process_manager.py (ciclo de vida Uvicorn, ring buffer, Mutex, taskkill /T, detección externa)
- scripts/lanzar_studio_windows.py (candado instancia única, apertura única de navegador, streams None en pythonw.exe)
- scripts/crear_acceso_directo_windows.ps1, scripts/instalar_acceso_directo.cmd, .gitignore y README.md.
"""

import ast
import io
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Dict, List

import pytest

from scripts.lanzar_studio_windows import _escribir_stderr_seguro, manejar_instancia_unica_o_abrir
from scripts.studio_process_manager import (
    CandadoInstanciaUnica,
    EstadoServidor,
    MAX_LOG_LINEAS,
    StudioProcessManager,
    construir_flags_creacion_windows,
)

BASE_DIR = Path(__file__).resolve().parent.parent


class _FakePipe:
    def __init__(self, lines: List[str]) -> None:
        self._buf = io.StringIO("".join(lines))
        self.closed = False

    def readline(self) -> str:
        return self._buf.readline()

    def close(self) -> None:
        self.closed = True


class _FakeProc:
    def __init__(self, pid: int = 43210, lines: List[str] | None = None, *, hang_on_terminate: bool = False) -> None:
        self.pid = pid
        self.stdout = _FakePipe(lines or [])
        self._hang = hang_on_terminate
        self._rc: int | None = None
        self.terminated = False
        self.killed = False
        self.wait_calls = 0

    def poll(self) -> int | None:
        return self._rc

    def terminate(self) -> None:
        self.terminated = True
        if not self._hang:
            self._rc = 0

    def kill(self) -> None:
        self.killed = True
        self._rc = -9

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls += 1
        if self._hang and self.wait_calls == 1:
            raise subprocess.TimeoutExpired(cmd="python", timeout=timeout or 1.0)
        self._rc = 0
        return 0


def _preparar_repo_falso(tmp_path: Path, *, con_venv: bool = True) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "main.py").write_text("# main\n", encoding="utf-8")
    if con_venv:
        sc = repo / ".venv" / "Scripts"
        sc.mkdir(parents=True, exist_ok=True)
        (sc / "python.exe").write_text("", encoding="utf-8")
        (sc / "pythonw.exe").write_text("", encoding="utf-8")
    return repo


def test_01_process_manager_start_flags_restart_and_clean_stop(tmp_path: Path) -> None:
    repo = _preparar_repo_falso(tmp_path, con_venv=True)
    spawned: List[Dict[str, Any]] = []
    taskkill_calls: List[List[str]] = []
    port_open = {"active": False}

    def fake_popen(cmd: List[str], **kwargs: Any) -> _FakeProc:
        hang = len(spawned) == 1
        proc = _FakeProc(pid=5000 + len(spawned), lines=["Uvicorn running\n"], hang_on_terminate=hang)
        spawned.append({"cmd": cmd, "kwargs": kwargs, "proc": proc})
        return proc

    def fake_run(cmd: List[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        taskkill_calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    mgr = StudioProcessManager(
        repo_root=repo,
        popen_factory=fake_popen,
        run_factory=fake_run,
        port_checker=lambda _h, _p: port_open["active"],
        is_windows=True,
        registrar_atexit=False,
    )

    ok, _ = mgr.iniciar_asincrono()
    assert ok and mgr.estado == EstadoServidor.INICIANDO
    assert mgr.gestionado_por_nosotros is True
    assert len(spawned) == 1
    cmd = spawned[0]["cmd"]
    assert cmd[0].endswith(".venv\\Scripts\\python.exe") or cmd[0].endswith(".venv/Scripts/python.exe")
    assert cmd[2:] == ["--ui", "--host", "127.0.0.1", "--port", "8000"]

    flags = spawned[0]["kwargs"]["creationflags"]
    expected_no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    expected_grp = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    expected_det = getattr(subprocess, "DETACHED_PROCESS", 0)
    if expected_no_win:
        assert flags & expected_no_win
    if expected_grp:
        assert flags & expected_grp
    if expected_det:
        assert not (flags & expected_det)

    port_open["active"] = True
    assert mgr.sincronizar_estado() == EstadoServidor.ACTIVO

    port_open["active"] = False
    ok_re, _ = mgr.reiniciar(pausa_puerto_seg=0.2)
    assert ok_re and len(spawned) == 2
    assert spawned[0]["proc"].terminated is True

    # Segundo proceso simula colgarse en terminate() -> fuerza taskkill /F /T /PID
    assert mgr.detener(timeout_seg=0.1) is True
    assert mgr.estado == EstadoServidor.DETENIDO
    assert taskkill_calls == [["taskkill", "/F", "/T", "/PID", "5001"]]


def test_02_external_port_detected_and_never_killed(tmp_path: Path) -> None:
    repo = _preparar_repo_falso(tmp_path, con_venv=True)
    spawned: List[Any] = []
    mgr = StudioProcessManager(
        repo_root=repo,
        popen_factory=lambda *a, **kw: spawned.append(a),
        port_checker=lambda _h, _p: True,
        is_windows=True,
        registrar_atexit=False,
    )

    ok, _ = mgr.iniciar_asincrono()
    assert ok is True
    assert spawned == []
    assert mgr.estado == EstadoServidor.EXTERNO
    assert mgr.gestionado_por_nosotros is False
    assert mgr.detener() is False

    ok_re, msg_re = mgr.reiniciar()
    assert ok_re is False
    assert "externo" in msg_re.lower()


def test_03_missing_venv_returns_actionable_spanish_error(tmp_path: Path) -> None:
    repo = _preparar_repo_falso(tmp_path, con_venv=False)
    spawned: List[List[str]] = []

    def fake_popen(cmd: List[str], **_kwargs: Any) -> _FakeProc:
        spawned.append(cmd)
        return _FakeProc(pid=5999)

    mgr = StudioProcessManager(
        repo_root=repo,
        popen_factory=fake_popen,
        port_checker=lambda _h, _p: False,
        is_windows=True,
        registrar_atexit=False,
        permitir_python_sistema=False,
    )
    ok, msg = mgr.iniciar_asincrono()
    assert ok is False
    assert mgr.estado == EstadoServidor.ERROR
    assert ".venv" in msg and "requirements.txt" in msg
    assert spawned == []

    mgr_sys = StudioProcessManager(
        repo_root=repo,
        popen_factory=fake_popen,
        port_checker=lambda _h, _p: False,
        is_windows=True,
        registrar_atexit=False,
        permitir_python_sistema=True,
    )
    ok_sys, _ = mgr_sys.iniciar_asincrono()
    assert ok_sys is True
    assert mgr_sys.estado == EstadoServidor.INICIANDO
    assert len(spawned) == 1
    mgr_sys.detener()


def test_04_log_ring_buffer_caps_at_200_lines(tmp_path: Path) -> None:
    repo = _preparar_repo_falso(tmp_path, con_venv=True)
    lineas = [f"line-{i:03d}\n" for i in range(MAX_LOG_LINEAS + 60)]
    mgr = StudioProcessManager(
        repo_root=repo,
        popen_factory=lambda *a, **kw: _FakeProc(pid=6100, lines=lineas),
        port_checker=lambda _h, _p: False,
        is_windows=False,
        registrar_atexit=False,
    )
    ok, _ = mgr.iniciar_asincrono()
    assert ok is True
    assert mgr._reader_thread is not None
    mgr._reader_thread.join(timeout=2.0)

    logs = mgr.obtener_logs()
    assert len(logs) == MAX_LOG_LINEAS + 1 or len(logs) == MAX_LOG_LINEAS
    assert len(logs) <= MAX_LOG_LINEAS
    assert logs[-1] == f"line-{MAX_LOG_LINEAS + 59:03d}"
    mgr.detener()


def test_05_single_instance_mutex_and_friendly_double_click_open() -> None:
    class _FakeKernel32:
        def __init__(self) -> None:
            self.held = False
            self.last_err = 0
            self.released = 0
            self.closed = 0

        def CreateMutexW(self, _sa: Any, _init: bool, _name: str) -> int:
            if self.held:
                self.last_err = 183
                return 202
            self.held = True
            self.last_err = 0
            return 101

        def GetLastError(self) -> int:
            return self.last_err

        def ReleaseMutex(self, _h: int) -> int:
            self.released += 1
            self.held = False
            return 1

        def CloseHandle(self, _h: int) -> int:
            self.closed += 1
            return 1

    k32 = _FakeKernel32()
    opened: List[tuple[str, int]] = []

    c1 = CandadoInstanciaUnica("Local\\TestMutex", kernel32=k32, is_windows=True)
    assert manejar_instancia_unica_o_abrir(c1, "http://127.0.0.1:8000", browser_opener=lambda u, new=2: opened.append((u, new))) is True
    assert opened == []

    c2 = CandadoInstanciaUnica("Local\\TestMutex", kernel32=k32, is_windows=True)
    assert manejar_instancia_unica_o_abrir(c2, "http://127.0.0.1:8000", abrir_navegador=False, browser_opener=lambda u, new=2: opened.append((u, new))) is False
    assert opened == []

    c3 = CandadoInstanciaUnica("Local\\TestMutex", kernel32=k32, is_windows=True)
    assert manejar_instancia_unica_o_abrir(c3, "http://127.0.0.1:8000", abrir_navegador=True, browser_opener=lambda u, new=2: opened.append((u, new))) is False
    assert opened == [("http://127.0.0.1:8000", 2)]

    c1.liberar()
    assert k32.released == 1
    assert k32.closed == 3


def test_06_pythonw_none_streams_scripts_loc_hygiene_and_gitignore(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.setattr(sys, "stdout", None)
    _escribir_stderr_seguro("aviso seguro sin consola")

    flags = construir_flags_creacion_windows()
    if sys.platform.startswith("win"):
        assert not (flags & getattr(subprocess, "DETACHED_PROCESS", 0))

    for mod_name in ("studio_process_manager.py", "studio_launcher_runtime.py"):
        mgr_src = (BASE_DIR / "scripts" / mod_name).read_text(encoding="utf-8")
        tree_mgr = ast.parse(mgr_src)
        for node in ast.walk(tree_mgr):
            if isinstance(node, ast.Import):
                assert all(not a.name.startswith("tkinter") for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("tkinter")

    scripts_dir = BASE_DIR / "scripts"
    for p in sorted(scripts_dir.rglob("*")):
        if p.is_file() and p.suffix in (".py", ".ps1", ".cmd"):
            txt = p.read_text(encoding="utf-8")
            assert len(txt.splitlines()) <= 350, f"{p.name} supera 350 LOC"
            assert not re.search(r'(?i)[a-z]:\\Users\\[^\\"\'\s]+', txt), f"Ruta hardcodeada en {p.name}"
            if p.suffix == ".py":
                tree = ast.parse(txt)
                for n in ast.walk(tree):
                    if isinstance(n, ast.ExceptHandler) and n.type is None:
                        assert not (len(n.body) == 1 and isinstance(n.body[0], ast.Pass)), f"except silencioso en {p.name}"

    assert (scripts_dir / "instalar_acceso_directo.cmd").is_file()
    gitignore = (BASE_DIR / ".gitignore").read_text(encoding="utf-8")
    assert "*.lnk" in gitignore.splitlines()
    readme = (BASE_DIR / "README.md").read_text(encoding="utf-8")
    assert "instalar_acceso_directo.cmd" in readme
    assert "lanzar_studio_windows.py" in readme
