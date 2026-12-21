"""
tests/test_v29_novel_lifecycle_edit_and_reset.py - Pruebas herméticas $0 COP de Wave 1 v2.9.0.
Cubre edición atómica de metadatos (slug inmutable, D1 sinopsis), D2 borrado de portada,
reinicio Zero-State {} en 2 niveles (editorial/total), seguridad (traversal, symlinks, confirmación),
concurrencia HTTP 409 en rutas paralelas, evicción LRU y D3 AST tuple check.
"""

from contextlib import contextmanager
import io
import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from core.novela_ciclo_vida import registrar_operacion_activa
from core.sanitizador_html_css import TEMAS_NOVELA_PERMITIDOS
from main import StudioEngine
from tests.test_final_hygiene_release import buscar_excepts_silenciosos_en_codigo
import ui.server as server_mod


def _crear_png_bytes(color: tuple[int, int, int] = (20, 40, 80)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 96), color=color)
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def estudio_aislado(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    bib_dir = tmp_path / "biblioteca_novelas"
    bib_dir.mkdir()
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"ia": {"provider": "offline", "descubrimiento_entidades_solo_offline": True}}), encoding="utf-8")
    monkeypatch.setenv("NOVELAVIVA_TESTING", "1")
    engine = StudioEngine(biblioteca_path=bib_dir, config_path=cfg_path, ejecutar_migraciones=False)
    monkeypatch.setattr(server_mod.app_state, "_engine", engine)
    client = TestClient(server_mod.create_app())
    yield client, engine, bib_dir


def _sembrar_novela_con_artefactos(client: TestClient, engine: StudioEngine, titulo: str) -> tuple[str, Path]:
    resp = client.post("/api/novelas", json={"titulo": titulo, "autor": "Autor Inicial", "genero": "Fantasía", "sinopsis": "Sinopsis inicial"})
    assert resp.status_code == 200
    slug = resp.json()["id"]
    ndir = engine.biblioteca_path / slug

    # Portada personalizada
    rp = client.post(f"/api/novelas/{slug}/portada", files={"archivo": ("cover.png", _crear_png_bytes(), "image/png")})
    assert rp.status_code == 200

    # Artefactos de capítulo, html, pdf, webp, ilustraciones, caché, auditoría y DBs
    (ndir / "capitulos_crudos" / "capitulo_1.txt").write_text("Hola mundo.", encoding="utf-8")
    (ndir / "capitulos_crudos" / "capitulo_2.txt").write_text("Segundo capítulo.", encoding="utf-8")
    (ndir / "capitulos_html" / "capitulo_1.html").write_text("<html>ok</html>", encoding="utf-8")
    (ndir / "capitulos_html" / "capitulo_1.pdf").write_bytes(b"%PDF-1.4")
    (ndir / "capitulos_html" / "capitulo_1_animado.webp").write_bytes(b"WEBP")
    pag_dir = ndir / "capitulos_html" / "capitulo_1_paginas"
    pag_dir.mkdir(parents=True)
    (pag_dir / "pagina_1.webp").write_bytes(b"P1")
    ilus_dir = ndir / "capitulos_html" / "ilustraciones" / "capitulo_1"
    ilus_dir.mkdir(parents=True)
    (ilus_dir / "manifest.json").write_text(json.dumps({"slots": [{"id": "s1"}]}), encoding="utf-8")
    (ilus_dir / "s1.webp").write_bytes(b"ILU")
    cache_dir = ndir / ".cache_traduccion"
    cache_dir.mkdir(parents=True)
    (cache_dir / "abc_gemini.json").write_text("{}", encoding="utf-8")
    aud_dir = ndir / ".auditoria" / "capitulo_1"
    aud_dir.mkdir(parents=True)
    (aud_dir / "trace.json").write_text("{}", encoding="utf-8")
    (aud_dir / "trace.md").write_text("# trace", encoding="utf-8")

    engine.repositorio.guardar_personajes(slug, {"elena": {"nombre_mostrar": "Elena", "alias": ["Elena"], "genero": "F"}})
    engine.repositorio.guardar_sitios_y_sistemas(slug, {"sitios": {"torre": {"nombres_clave": ["Torre"]}}, "cajas_especiales": {"sys": {}}})
    engine.repositorio.guardar_propuestas_entidades(slug, [{"id": "p1", "nombre_mostrar": "Propuesta"}])
    (ndir / "entidades_rechazadas.json").write_text(json.dumps(["descartado"]), encoding="utf-8")
    (ndir / "db_personajes.json.bak").write_text("{}", encoding="utf-8")
    (ndir / "scratch.tmp").write_text("tmp", encoding="utf-8")

    # Claves extra personalizadas en metadata.json que PATCH debe preservar
    meta = engine.repositorio.leer_metadata(slug)
    meta["campo_extra_custom"] = "valor_preservado"
    engine.repositorio.guardar_metadata(slug, meta)

    # Caché LRU en memoria del gestor IA
    engine.gestor_ia._cache_traduccion[f"{slug}:capitulo_1:hash1"] = "traducido"
    engine.gestor_ia._cache_schema_versions[f"{slug}:capitulo_1:hash1"] = "2.5"
    if not hasattr(engine.gestor_ia, "_cache_meta_lru"):
        engine.gestor_ia._cache_meta_lru = {}
    engine.gestor_ia._cache_meta_lru[f"{slug}:capitulo_1:hash1"] = ("gemini", "modelo-x")
    return slug, ndir


def test_01_patch_metadata_all_themes_sinopsis_and_immutable_slug(estudio_aislado) -> None:
    client, engine, _ = estudio_aislado
    slug, ndir = _sembrar_novela_con_artefactos(client, engine, "Crónica del Alba")

    # Intento de mutar slug / id -> HTTP 422
    assert client.patch(f"/api/novelas/{slug}", json={"slug": "otro_slug"}).status_code == 422
    assert client.patch(f"/api/novelas/{slug}", json={"id": "otro_id"}).status_code == 422
    assert client.patch(f"/api/novelas/{slug}", json={}).status_code == 422

    # Actualización parcial preserva claves no tocadas y campo_extra_custom
    r_part = client.patch(
        f"/api/novelas/{slug}",
        json={"sinopsis": "<b>Hola</b> <script>alert(1)</script>mundo\n\nnuevo"},
    )
    assert r_part.status_code == 200
    body = r_part.json()
    assert body["id"] == slug
    assert body["titulo"] == "Crónica del Alba"
    assert "<" not in body["sinopsis"] and ">" not in body["sinopsis"]
    assert "Hola" in body["sinopsis"] and "mundo nuevo" in body["sinopsis"]

    # Validar los 9 temas permitidos
    for tema in sorted(TEMAS_NOVELA_PERMITIDOS):
        rt = client.patch(f"/api/novelas/{slug}", json={"estilo_visual": tema})
        assert rt.status_code == 200, f"Fallo tema {tema}"
        assert rt.json()["estilo_visual"] == tema

    r_full = client.patch(
        f"/api/novelas/{slug}",
        json={
            "titulo": "Crónica Renovada",
            "autor": "Autor Final",
            "genero": "LitRPG, fantasía, LitRPG, Misterio",
            "tema_cajas": "expediente",
        },
    )
    assert r_full.status_code == 200
    meta_disk = engine.repositorio.leer_metadata(slug)
    assert meta_disk["id"] == slug
    assert meta_disk["titulo"] == "Crónica Renovada"
    assert meta_disk["autor"] == "Autor Final"
    assert meta_disk["genero"] == "LitRPG, fantasía, Misterio"
    assert meta_disk["tema_cajas"] == "expediente"
    assert meta_disk["campo_extra_custom"] == "valor_preservado"
    assert ndir.exists()

    # Tema inválido / sinopsis > 600 chars
    assert client.patch(f"/api/novelas/{slug}", json={"estilo_visual": "tema_inexistente"}).status_code == 422
    assert client.patch(f"/api/novelas/{slug}", json={"sinopsis": "x" * 601}).status_code == 422


def test_02_d2_cover_upload_and_delete_restores_svg(estudio_aislado) -> None:
    client, engine, _ = estudio_aislado
    slug, ndir = _sembrar_novela_con_artefactos(client, engine, "Portada Test")

    r_get_bin = client.get(f"/api/novelas/{slug}/portada")
    assert r_get_bin.status_code == 200
    assert r_get_bin.headers["content-type"].startswith("image/webp")

    r_del = client.delete(f"/api/novelas/{slug}/portada")
    assert r_del.status_code == 200
    assert r_del.json()["eliminada"] is True
    assert not (ndir / "portada.webp").exists()

    r_get_svg = client.get(f"/api/novelas/{slug}/portada")
    assert r_get_svg.status_code == 200
    assert r_get_svg.headers["content-type"].startswith("image/svg+xml")


def test_03_editorial_reset_preserves_raw_and_isolates_sibling(estudio_aislado) -> None:
    client, engine, _ = estudio_aislado
    slug_a, ndir_a = _sembrar_novela_con_artefactos(client, engine, "Novela Alfa")
    slug_b, ndir_b = _sembrar_novela_con_artefactos(client, engine, "Novela Beta")

    # Verificar conteos pre-reinicio en GET /api/novelas/{slug}
    det_pre = client.get(f"/api/novelas/{slug_a}").json()["conteos_artefactos"]
    assert det_pre["capitulos_crudos"] == 2
    assert det_pre["capitulos_html"] == 1
    assert det_pre["ilustraciones_archivos"] == 2
    assert det_pre["cache_archivos"] == 1
    assert det_pre["auditoria_archivos"] == 2
    assert det_pre["personajes"] == 1
    assert det_pre["sitios"] == 1
    assert det_pre["propuestas_entidades"] == 1
    assert det_pre["rechazados_entidades"] == 1
    assert det_pre["tiene_portada_personalizada"] == 1

    # Confirmación errónea -> HTTP 400 sin borrar nada
    r_bad = client.post(f"/api/novelas/{slug_a}/reiniciar", json={"modo": "editorial", "confirmacion_slug": slug_b})
    assert r_bad.status_code == 400
    assert (ndir_a / "capitulos_html" / "capitulo_1.html").exists()

    r_res = client.post(f"/api/novelas/{slug_a}/reiniciar", json={"modo": "editorial", "confirmacion_slug": slug_a})
    assert r_res.status_code == 200
    data = r_res.json()
    assert data["modo"] == "editorial"
    assert "capitulos_crudos" in data["preservados"]
    assert "portada" in data["preservados"]
    assert data["eliminados"]["cache_memoria_evictados"] == 1
    assert data["eliminados"]["capitulos_crudos"] == 0

    # Preservados en Alfa
    assert (ndir_a / "metadata.json").is_file()
    assert (ndir_a / "portada.webp").is_file()
    assert sorted(p.name for p in (ndir_a / "capitulos_crudos").glob("*.txt")) == ["capitulo_1.txt", "capitulo_2.txt"]

    # Limpiados/reiniciados en Alfa
    assert json.loads((ndir_a / "db_personajes.json").read_text(encoding="utf-8")) == {}
    assert json.loads((ndir_a / "db_sitios_y_sistemas.json").read_text(encoding="utf-8")) == {"sitios": {}, "cajas_especiales": {}}
    assert json.loads((ndir_a / "entidades_propuestas.json").read_text(encoding="utf-8")) == []
    assert not (ndir_a / "entidades_rechazadas.json").exists()
    assert not (ndir_a / "db_personajes.json.bak").exists()
    assert not (ndir_a / "scratch.tmp").exists()
    assert (ndir_a / "capitulos_html").is_dir() and list((ndir_a / "capitulos_html").iterdir()) == []
    assert list((ndir_a / ".cache_traduccion").iterdir()) == []
    assert list((ndir_a / ".auditoria").iterdir()) == []

    # LRU evictada solo para Alfa; Beta intacta
    assert not any(k.startswith(f"{slug_a}:") for k in engine.gestor_ia._cache_traduccion)
    assert any(k.startswith(f"{slug_b}:") for k in engine.gestor_ia._cache_traduccion)
    assert (ndir_b / "capitulos_html" / "capitulo_1.html").is_file()
    assert json.loads((ndir_b / "db_personajes.json").read_text(encoding="utf-8")).get("elena") is not None


def test_04_total_reset_wipes_raw_chapters_keeping_shell(estudio_aislado) -> None:
    client, engine, _ = estudio_aislado
    slug, ndir = _sembrar_novela_con_artefactos(client, engine, "Novela Total")

    r_res = client.post(f"/api/novelas/{slug}/reiniciar", json={"modo": "total", "confirmacion_slug": slug})
    assert r_res.status_code == 200
    assert r_res.json()["eliminados"]["capitulos_crudos"] == 2
    assert (ndir / "metadata.json").is_file()
    assert (ndir / "portada.webp").is_file()
    assert (ndir / "capitulos_crudos").is_dir() and list((ndir / "capitulos_crudos").iterdir()) == []
    assert (ndir / "capitulos_html").is_dir() and list((ndir / "capitulos_html").iterdir()) == []

    det_post = client.get(f"/api/novelas/{slug}").json()["conteos_artefactos"]
    assert det_post["capitulos_crudos"] == 0
    assert det_post["capitulos_html"] == 0
    assert det_post["personajes"] == 0
    assert det_post["sitios"] == 0


def test_05_security_traversal_symlink_and_409_guards(estudio_aislado, tmp_path: Path) -> None:
    client, engine, _ = estudio_aislado
    slug, ndir = _sembrar_novela_con_artefactos(client, engine, "Novela Segura")

    # Traversal (tanto en frontera ASGI/StaticFiles como directamente en el dominio)
    assert client.post("/api/novelas/..%2Fglobal_db/reiniciar", json={"modo": "total", "confirmacion_slug": "global_db"}).status_code in (400, 404, 405)
    assert client.post("/api/novelas/..%252Fglobal_db/reiniciar", json={"modo": "total", "confirmacion_slug": "global_db"}).status_code in (400, 404, 405)
    assert client.post("/api/novelas/.../reiniciar", json={"modo": "total", "confirmacion_slug": "..."}).status_code == 400
    from core.novela_ciclo_vida import reiniciar_novela_zero_state
    from core.seguridad_rutas import RutaInseguraError
    with pytest.raises(RutaInseguraError):
        reiniciar_novela_zero_state(engine, "../global_db", "total", "../global_db")

    # Bloqueo HTTP 409 en operaciones activas
    with registrar_operacion_activa(slug):
        assert client.post(f"/api/novelas/{slug}/reiniciar", json={"modo": "editorial", "confirmacion_slug": slug}).status_code == 409
        assert client.delete(f"/api/novelas/{slug}").status_code == 409
        assert client.delete(f"/api/novelas/{slug}/portada").status_code == 409
        rp = client.post(f"/api/novelas/{slug}/portada", files={"archivo": ("c.png", _crear_png_bytes(), "image/png")})
        assert rp.status_code == 409

    # Simulación de symlink apuntando fuera del directorio
    externo = tmp_path / "objetivo_externo.txt"
    externo.write_text("NO BORRAR", encoding="utf-8")
    falso_link = ndir / "capitulos_html" / "escape.html"
    falso_link.write_text("stub", encoding="utf-8")
    orig_is_symlink = Path.is_symlink

    def _fake_is_symlink(self: Path) -> bool:
        if self == falso_link:
            return True
        return orig_is_symlink(self)

    with patch.object(Path, "is_symlink", _fake_is_symlink):
        r_sym = client.post(f"/api/novelas/{slug}/reiniciar", json={"modo": "editorial", "confirmacion_slug": slug})
    assert r_sym.status_code == 400
    assert externo.exists() and externo.read_text(encoding="utf-8") == "NO BORRAR"
    falso_link.unlink()

    # Simulación de PermissionError Windows -> HTTP 409 explícito (sin except silencioso)
    with patch.object(Path, "unlink", side_effect=PermissionError("locked")), patch("core.novela_ciclo_vida_fs.time.sleep"):
        r_lock = client.delete(f"/api/novelas/{slug}/portada")
    assert r_lock.status_code == 409

    # Eliminación limpia evicta LRU en memoria
    r_del = client.delete(f"/api/novelas/{slug}")
    assert r_del.status_code == 200
    assert r_del.json()["cache_memoria_evictados"] == 1
    assert not ndir.exists()
    assert not any(k.startswith(f"{slug}:") for k in engine.gestor_ia._cache_traduccion)


def test_06_parallel_write_routes_and_d3_ast_tuple_gate() -> None:
    root = Path(__file__).resolve().parent.parent
    for rel in (
        "ui/orchestrator.py",
        "ui/api/compilacion.py",
        "ui/api/web_bridge.py",
        "core/ia_generador_imagenes.py",
        "ui/api/scraper_api.py",
    ):
        txt = (root / rel).read_text(encoding="utf-8")
        assert "registrar_operacion_activa" in txt, f"Falta guardia 409 en {rel}"

    # D3: core/auditoria_hooks.py sin silent excepts y detector sensible a tuplas
    aud_hooks_txt = (root / "core" / "auditoria_hooks.py").read_text(encoding="utf-8")
    assert buscar_excepts_silenciosos_en_codigo(aud_hooks_txt) == []
    assert buscar_excepts_silenciosos_en_codigo("try:\n pass\nexcept (OSError, ValueError):\n pass\n") == [3]
    assert buscar_excepts_silenciosos_en_codigo("try:\n pass\nexcept (KeyError, TypeError):\n ...\n") == [3]


@contextmanager
def _servidor_ui_efimero(bib_dir: Path, cfg_path: Path):
    import socket
    import threading
    import time
    import uvicorn

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = int(s.getsockname()[1])

    orig_engine = server_mod.app_state._engine
    engine = StudioEngine(biblioteca_path=bib_dir, config_path=cfg_path, ejecutar_migraciones=False)
    server_mod.app_state._engine = engine
    app = server_mod.create_app()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    hilo = threading.Thread(target=server.run, daemon=True)
    hilo.start()
    for _ in range(100):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                break
        except OSError:
            time.sleep(0.05)
    try:
        yield port, engine
    finally:
        server.should_exit = True
        hilo.join(timeout=5)
        server_mod.app_state._engine = orig_engine


def test_07_wave2_static_ui_hygiene_and_ceilings() -> None:
    import re
    import subprocess

    root = Path(__file__).resolve().parent.parent
    wave2_js = [
        "ui/web/js/dashboard/edit_novel_modal.js",
        "ui/web/js/dashboard/reset_novel_modal.js",
        "ui/web/js/dashboard/create_novel_modal.js",
        "ui/web/js/dashboard/novel_card.js",
        "ui/web/js/dashboard.js",
        "ui/web/js/app.js",
        "ui/web/js/editor.js",
        "ui/web/js/entity_manager.js",
    ]
    for rel in wave2_js:
        txt = (root / rel).read_text(encoding="utf-8")
        assert "innerHTML" not in txt, f"innerHTML prohibido en {rel}"
        assert ".style." not in txt, f".style. prohibido en {rel}"
        assert len(txt.splitlines()) <= 350, f"Excede 350 LOC: {rel}"

    assert len((root / "ui/web/js/editor.js").read_text(encoding="utf-8").splitlines()) <= 335
    partial_path = root / "ui/web/partials/modal_nueva_novela.html"
    partial_txt = partial_path.read_text(encoding="utf-8")
    assert re.search(r"\bstyle\s*=", partial_txt, re.IGNORECASE) is None
    assert re.search(r"\son[a-z]+\s*=", partial_txt, re.IGNORECASE) is None
    assert len(list((root / "ui/web/partials").glob("*.html"))) == 11
    assert len(list((root / "ui/web/css/parts").glob("*.css"))) == 8

    css_04 = (root / "ui/web/css/parts/04_dashboard.css").read_text(encoding="utf-8")
    diff_css = subprocess.run(["git", "diff", "--", "ui/web/css/parts/04_dashboard.css"], cwd=root, capture_output=True, text=True).stdout
    new_imp = [ln for ln in diff_css.splitlines() if ln.startswith("+") and not ln.startswith("+++") and "!important" in ln]
    assert new_imp == []
    assert len(css_04.splitlines()) <= 350

    for jf in sorted((root / "ui/web/js").rglob("*.js")):
        res = subprocess.run(["node", "--check", str(jf)], capture_output=True, text=True)
        assert res.returncode == 0, f"Error sintaxis ESM en {jf}: {res.stderr}"


def test_08_playwright_e2e_create_edit_cover_theme_and_xss(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from playwright.sync_api import sync_playwright

    bib_dir = tmp_path / "bib_e2e_edit"
    bib_dir.mkdir()
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"ia": {"provider": "offline", "descubrimiento_entidades_solo_offline": True}}), encoding="utf-8")
    monkeypatch.setenv("NOVELAVIVA_TESTING", "1")

    with _servidor_ui_efimero(bib_dir, cfg_path) as (port, engine), sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1366, "height": 900})
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")

            # Crear novela con sinopsis y payload XSS
            page.click("#btn-nueva-novela")
            page.fill("#input-nueva-titulo", "Saga Segura")
            page.fill("#input-nueva-autor", "Autor Prueba")
            page.fill("#input-nueva-sinopsis", 'Inicio <img src=x onerror="window.__xss=1"> seguro')
            page.click("#btn-confirmar-crear-novela")
            page.wait_for_selector("#view-workbench.is-view-active", timeout=8000)
            assert page.evaluate("() => window.__xss") is None

            # Escribir borrador sin guardar en el taller y volver al dashboard
            page.fill("#raw-textarea", "Borrador sin guardar que debe sobrevivir.")
            page.click("#btn-volver-dashboard")
            page.wait_for_selector(".novela-card[data-slug='saga_segura']", timeout=8000)
            assert page.evaluate("() => window.__xss") is None
            sin_text = page.locator(".novela-card[data-slug='saga_segura'] .novela-synopsis").inner_text()
            assert "Inicio" in sin_text and "<img" not in sin_text

            # Editar metadatos (slug readonly, 9º tema cyberpunk)
            page.click(".novela-card[data-slug='saga_segura'] .btn-editar-novela")
            page.wait_for_selector("#modal-editar-novela.active", timeout=5000)
            assert page.locator("#input-editar-slug").is_disabled()
            page.fill("#input-editar-titulo", "Saga Editada")
            page.fill("#input-editar-autor", "Nuevo Autor")
            page.fill("#input-editar-genero", "Cyberpunk, Misterio")
            page.fill("#input-editar-sinopsis", "Sinopsis actualizada")
            page.select_option("#select-editar-estilo", "cyberpunk")
            page.click("#btn-confirmar-editar-novela")
            page.wait_for_selector("#modal-editar-novela.active", state="hidden", timeout=5000)

            titulo_card = page.locator(".novela-card[data-slug='saga_segura'] .novela-title").inner_text()
            assert "Saga Editada" in titulo_card, f"Título esperado 'Saga Editada', obtenido: {titulo_card!r}"
            assert "Saga Editada" in page.locator("#workbench-novela-titulo").inner_text()
            assert page.input_value("#raw-textarea") == "Borrador sin guardar que debe sobrevivir."

            # Subir portada PNG y verificar que ciclar tema NO la sobreescribe con /portada.svg
            png_file = tmp_path / "cover_test.png"
            png_file.write_bytes(_crear_png_bytes((40, 120, 200)))
            page.locator(".novela-card[data-slug='saga_segura'] .input-portada-file").set_input_files(str(png_file))
            page.wait_for_timeout(500)
            assert (bib_dir / "saga_segura" / "portada.webp").is_file()

            page.click(".novela-card[data-slug='saga_segura'] .btn-ciclar-tema")
            page.wait_for_timeout(500)
            src_tras_tema = page.locator(".novela-card[data-slug='saga_segura'] .novela-cover-img").get_attribute("src") or ""
            assert "/portada?" in src_tras_tema and "portada.svg" not in src_tras_tema
            r_cov = page.request.get(f"http://127.0.0.1:{port}/api/novelas/saga_segura/portada")
            assert r_cov.headers["content-type"].startswith("image/webp")

            # Restaurar portada SVG desde el modal de edición
            page.click(".novela-card[data-slug='saga_segura'] .btn-editar-novela")
            page.wait_for_selector("#modal-editar-novela.active", timeout=5000)
            page.click("#btn-restaurar-portada-svg")
            page.wait_for_selector("#edit-novel-feedback.is-success", timeout=5000)
            r_svg = page.request.get(f"http://127.0.0.1:{port}/api/novelas/saga_segura/portada")
            assert r_svg.headers["content-type"].startswith("image/svg+xml")
            assert not (bib_dir / "saga_segura" / "portada.webp").exists()
            browser.close()
        finally:
            if browser.is_connected():
                browser.close()


def test_09_playwright_e2e_two_tier_reset_409_and_entity_sync(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from playwright.sync_api import sync_playwright

    bib_dir = tmp_path / "bib_e2e_reset"
    bib_dir.mkdir()
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"ia": {"provider": "offline", "descubrimiento_entidades_solo_offline": True}}), encoding="utf-8")
    monkeypatch.setenv("NOVELAVIVA_TESTING", "1")

    with _servidor_ui_efimero(bib_dir, cfg_path) as (port, engine), sync_playwright() as pw:
        slug = engine.crear_novela("Novela Reinicio E2E", "Fantasía", "Autor E2E")
        ndir = bib_dir / slug
        (ndir / "capitulos_crudos" / "capitulo_1.txt").write_text("Capítulo uno.", encoding="utf-8")
        (ndir / "capitulos_html" / "capitulo_1.html").write_text("<html>cap1</html>", encoding="utf-8")
        engine.repositorio.guardar_personajes(slug, {"elena": {"nombre_mostrar": "Elena", "alias": ["Elena"], "genero": "F"}})

        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1366, "height": 900})
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            page.wait_for_selector(f".novela-card[data-slug='{slug}']", timeout=8000)

            # Cargar EntityManager con la novela activa
            page.evaluate(f"async () => {{ await globalThis.entityManager.abrirModal('{slug}'); }}")
            page.wait_for_timeout(400)
            assert page.evaluate("() => Object.keys(globalThis.entityManager.datos.personajes || {}).length") == 1
            page.click("#btn-cerrar-gestor-entidades")

            # Abrir modal de reinicio y validar conteos + bloqueo de confirmación
            page.click(f".novela-card[data-slug='{slug}'] .btn-reset-novela")
            page.wait_for_selector("#modal-reiniciar-novela.active", timeout=5000)
            page.wait_for_selector("#reset-artefactos-resumen .reset-count-chip", timeout=5000)
            assert page.locator("#btn-confirmar-reiniciar-novela").is_disabled()
            page.fill("#input-reset-confirmacion-slug", "slug_incorrecto")
            assert page.locator("#btn-confirmar-reiniciar-novela").is_disabled()
            page.fill("#input-reset-confirmacion-slug", slug)
            assert not page.locator("#btn-confirmar-reiniciar-novela").is_disabled()

            # Simular HTTP 409 por operación activa
            with registrar_operacion_activa(slug):
                page.click("#btn-confirmar-reiniciar-novela")
                page.wait_for_selector("#reset-novel-feedback.is-warning", timeout=5000)
                assert "en curso" in page.locator("#reset-novel-feedback").inner_text().lower()

            # Ejecutar Reinicio Editorial
            page.click("#btn-confirmar-reiniciar-novela")
            page.wait_for_selector("#modal-reiniciar-novela.active", state="hidden", timeout=5000)
            assert (ndir / "capitulos_crudos" / "capitulo_1.txt").is_file()
            assert not (ndir / "capitulos_html" / "capitulo_1.html").exists()
            assert json.loads((ndir / "db_personajes.json").read_text(encoding="utf-8")) == {}
            assert page.evaluate("() => Object.keys(globalThis.entityManager.datos.personajes || {}).length") == 0

            # Ejecutar Reinicio Total
            page.click(f".novela-card[data-slug='{slug}'] .btn-reset-novela")
            page.wait_for_selector("#modal-reiniciar-novela.active", timeout=5000)
            page.click("#card-reset-total")
            page.fill("#input-reset-confirmacion-slug", slug)
            page.click("#btn-confirmar-reiniciar-novela")
            page.wait_for_selector("#modal-reiniciar-novela.active", state="hidden", timeout=5000)
            assert list((ndir / "capitulos_crudos").glob("*.txt")) == []
            assert page.locator(f".novela-card[data-slug='{slug}']").is_visible()
            browser.close()
        finally:
            if browser.is_connected():
                browser.close()
