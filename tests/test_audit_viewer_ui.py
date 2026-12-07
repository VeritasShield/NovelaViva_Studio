"""
tests/test_audit_viewer_ui.py - Pruebas herméticas Web Studio Audit Trace Viewer (Q1-B UI).
Verifica:
1. Ensamblado HTML, #audit-trigger-slot como hermano fuera de #xray-diagnostic-bar, CSS 08_audit_viewer.css y 0 inline handlers/styles.
2. Escaneo estático AST/regex de seguridad: 0 innerHTML/outerHTML/insertAdjacentHTML/eval/new Function y 0 catches silenciosos.
3. Suite conductual Node ESM: detectarCacheStale, N/A en tasas nulas, deduplicación system_instructions, filtros + paginación 200 filas + anti-XSS textContent, fallo explícito de clipboard sin catch silencioso y cancelación AbortController ante carreras.
4. Contrato E2E FastAPI TestClient con tmp_path: 0 trazas ([] sin mutar disco), traza sembrada redactada (200 JSON/MD), 404 y 503.
"""

from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
from typing import Any, Dict, List, Optional, Tuple

from filelock import Timeout
from fastapi.testclient import TestClient
import pytest

from core.auditoria_exportador import calcular_metricas_auditoria, persistir_auditoria_atomica
from core.auditoria_traza import (
    ColectorAuditoriaCapitulo,
    OrigenAtribucion,
    TrazaElementoNarrativo,
)
from core.repositorio_io import ConcurrenciaError
from core.studio_engine import StudioEngine
from ui.server import app_state, create_app


class _DomHierarchyTracker(HTMLParser):
    """Rastrea la pila de ancestros para verificar que #audit-trigger-slot es hermano de #xray-diagnostic-bar."""

    def __init__(self) -> None:
        super().__init__()
        self.stack: List[Tuple[str, str]] = []
        self.parent_by_id: Dict[str, Optional[Tuple[str, str]]] = {}
        self.siblings_in_order: Dict[Optional[Tuple[str, str]], List[str]] = {}

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attr_map = dict(attrs)
        node_id = attr_map.get("id") or ""
        parent = self.stack[-1] if self.stack else None
        if node_id:
            self.parent_by_id[node_id] = parent
            self.siblings_in_order.setdefault(parent, []).append(node_id)
        self.stack.append((tag, node_id))

    def handle_endtag(self, tag: str) -> None:
        for idx in range(len(self.stack) - 1, -1, -1):
            if self.stack[idx][0] == tag:
                del self.stack[idx:]
                break


def test_01_html_assembly_sibling_mount_css_and_zero_inline_handlers() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    web_dir = base_dir / "ui" / "web"
    partial_txt = (web_dir / "partials" / "modal_auditoria.html").read_text(encoding="utf-8")
    css_txt = (web_dir / "css" / "parts" / "08_audit_viewer.css").read_text(encoding="utf-8")

    # Cero handlers inline, cero style inline, cero URLs externas y cero @import
    assert re.search(r"\bon[a-z]+\s*=", partial_txt, re.IGNORECASE) is None
    assert re.search(r"\bstyle\s*=", partial_txt, re.IGNORECASE) is None
    assert re.search(r"https?://", partial_txt, re.IGNORECASE) is None
    assert "@import" not in css_txt.lower()
    assert re.search(r"https?://", css_txt, re.IGNORECASE) is None

    client = TestClient(create_app())
    for route in ("/", "/index.html"):
        resp = client.get(route)
        assert resp.status_code == 200
        html = resp.text
        assert 'href="/css/parts/08_audit_viewer.css"' in html
        assert 'id="modal-auditoria"' in html
        assert 'id="audit-trigger-slot"' in html

        tracker = _DomHierarchyTracker()
        tracker.feed(html)
        xray_parent = tracker.parent_by_id["xray-diagnostic-bar"]
        slot_parent = tracker.parent_by_id["audit-trigger-slot"]
        assert slot_parent == xray_parent
        assert slot_parent != ("div", "xray-diagnostic-bar")
        sibs = tracker.siblings_in_order[xray_parent]
        assert sibs.index("audit-trigger-slot") == sibs.index("xray-diagnostic-bar") + 1

    css_resp = client.get("/css/parts/08_audit_viewer.css")
    assert css_resp.status_code == 200
    assert "text/css" in css_resp.headers.get("content-type", "").lower()


def test_02_static_security_zero_innerhtml_and_zero_silent_catches() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    js_dir = base_dir / "ui" / "web" / "js"

    dom_utils_txt = (js_dir / "dom_utils.js").read_text(encoding="utf-8")
    helper_marker = "export function limpiarNodo"
    assert helper_marker in dom_utils_txt
    dom_helpers_slice = dom_utils_txt[dom_utils_txt.index(helper_marker):]

    compiler_txt = (js_dir / "editor" / "compiler_panel.js").read_text(encoding="utf-8")
    btn_marker = "renderizarBotonAuditoria()"
    assert btn_marker in compiler_txt
    btn_slice = compiler_txt[compiler_txt.index(btn_marker):compiler_txt.index("async compilar(")]

    muestras = {
        "editor/audit_viewer.js": (js_dir / "editor" / "audit_viewer.js").read_text(encoding="utf-8"),
        "editor/audit_viewer_renderers.js": (js_dir / "editor" / "audit_viewer_renderers.js").read_text(encoding="utf-8"),
        "editor/audit_viewer_elements.js": (js_dir / "editor" / "audit_viewer_elements.js").read_text(encoding="utf-8"),
        "dom_utils.js(helpers)": dom_helpers_slice,
        "editor/compiler_panel.js(audit_slot)": btn_slice,
    }
    forbidden_dom_re = re.compile(r"\b(?:innerHTML|outerHTML|insertAdjacentHTML|eval)\b|\bnew\s+Function\b")
    silent_catch_re = re.compile(
        r"catch\s*(?:\([^)]*\))?\s*\{\s*\}|\.catch\(\s*(?:\([^)]*\)|[a-zA-Z_$][\w$]*)\s*=>\s*(?:null|undefined|\{\s*\})\s*\)"
    )

    for nombre, codigo in muestras.items():
        assert forbidden_dom_re.search(codigo) is None, f"Uso DOM/eval prohibido en {nombre}"
        assert silent_catch_re.search(codigo) is None, f"Catch silencioso detectado en {nombre}"


def test_03_node_esm_behavioral_renderers_xss_clipboard_and_race_cancellation() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    node_script = r"""
import assert from 'node:assert/strict';

class FakeClassList {
  constructor(el) { this.el = el; this._set = new Set(); }
  _sync() { this.el._className = Array.from(this._set).join(' '); }
  add(...names) { names.filter(Boolean).forEach((n) => this._set.add(n)); this._sync(); }
  remove(...names) { names.filter(Boolean).forEach((n) => this._set.delete(n)); this._sync(); }
  toggle(name, force) {
    const on = force === undefined ? !this._set.has(name) : Boolean(force);
    if (on) this._set.add(name); else this._set.delete(name);
    this._sync();
    return on;
  }
  contains(name) { return this._set.has(name); }
  setFromString(val) {
    this._set = new Set(String(val || '').split(/\s+/).filter(Boolean));
    this._sync();
  }
}

class FakeNode {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase();
    this.children = [];
    this.attributes = {};
    this.dataset = {};
    this.listeners = {};
    this._textContent = '';
    this.classList = new FakeClassList(this);
    this._className = '';
    this.value = '';
    this.disabled = false;
    this.isConnected = true;
    this.focused = false;
    this._innerHTMLAssigned = false;
  }
  set innerHTML(_v) { this._innerHTMLAssigned = true; throw new Error('innerHTML prohibido'); }
  get innerHTML() { return ''; }
  set className(v) { this.classList.setFromString(v); }
  get className() { return this._className; }
  set textContent(v) { this._textContent = String(v ?? ''); this.children = []; }
  get textContent() {
    if (this.children.length === 0) return this._textContent;
    return this._textContent + this.children.map((c) => c.textContent).join('');
  }
  get firstChild() { return this.children[0] || null; }
  setAttribute(k, v) {
    this.attributes[k] = String(v);
    if (k === 'id') this.id = String(v);
  }
  appendChild(child) { this.children.push(child); return child; }
  removeChild(child) { this.children = this.children.filter((c) => c !== child); }
  replaceChildren(...nodes) { this.children = [...nodes]; this._textContent = ''; }
  addEventListener(evt, fn) { (this.listeners[evt] ||= []).push(fn); }
  dispatchEvent(evtObj) { (this.listeners[evtObj.type] || []).forEach((fn) => fn(evtObj)); }
  focus() { this.focused = true; }
  click() { this.dispatchEvent({ type: 'click', target: this, preventDefault() {} }); }
  remove() {}
  querySelectorAll(sel) {
    const res = [];
    const m = sel.match(/^\[([a-z0-9-]+)(?:="([^"]*)")?\]$/i);
    const walk = (node) => {
      for (const ch of node.children) {
        if (m) {
          const val = ch.attributes[m[1]];
          if (val !== undefined && (m[2] === undefined || val === m[2])) res.push(ch);
        }
        walk(ch);
      }
    };
    walk(this);
    return res;
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  closest(sel) {
    const m = sel.match(/^\[([a-z0-9-]+)\]$/i);
    return m && this.attributes[m[1]] !== undefined ? this : null;
  }
}

const byId = {};
const register = (id, tag = 'div') => {
  const el = new FakeNode(tag);
  el.setAttribute('id', id);
  byId[id] = el;
  return el;
};

register('modal-auditoria').classList.add('hidden');
register('audit-modal-chapter', 'span');
register('audit-run-select', 'select');
register('btn-audit-refresh', 'button');
register('btn-cerrar-modal-auditoria', 'button');
register('btn-audit-footer-close', 'button');
register('audit-banner-slot').classList.add('hidden');
const tabsBar = register('audit-tabs');
for (const tabId of ['summary', 'pipeline', 'validator', 'elements', 'raw']) {
  const t = new FakeNode('button');
  t.dataset.auditTab = tabId;
  t.setAttribute('data-audit-tab', tabId);
  tabsBar.appendChild(t);
}
const bodyEl = register('audit-body');
register('audit-footer-meta', 'span');

const openerBtn = new FakeNode('button');
globalThis.document = {
  activeElement: openerBtn,
  body: new FakeNode('body'),
  getElementById: (id) => byId[id] || null,
  createElement: (tag) => new FakeNode(tag),
  createTextNode: (txt) => {
    const tn = new FakeNode('#text');
    tn.textContent = String(txt ?? '');
    return tn;
  },
};
globalThis.window = new FakeNode('window');
globalThis.URL = {
  createObjectURL: () => 'blob:hermetic-test',
  revokeObjectURL: () => {},
};
globalThis.Blob = class FakeBlob { constructor(parts) { this.parts = parts; } };

const { detectarCacheStale, renderSummaryTab, renderPipelineTab, renderRawTab } = await import('./ui/web/js/editor/audit_viewer_renderers.js');
const { renderElementsTab } = await import('./ui/web/js/editor/audit_viewer_elements.js');
const { AuditViewerModal } = await import('./ui/web/js/editor/audit_viewer.js');

// 1. detectarCacheStale paths
assert.equal(detectarCacheStale(null), false);
assert.equal(detectarCacheStale({ metricas_calidad: { cache_schema_stale: true } }), true);
assert.equal(detectarCacheStale({ llamadas_ia: [{ cache_schema_stale: true }] }), true);
assert.equal(detectarCacheStale({ metricas_calidad: { cache_schema_stale: false }, llamadas_ia: [{ cache_schema_stale: false }] }), false);

// 2. renderSummaryTab null -> N/A
const sumHost = new FakeNode('div');
renderSummaryTab(sumHost, {
  trace_id: 'tr01',
  timestamp_utc: '2026-01-01T00:00:00Z',
  idioma_detectado: 'es',
  modo_validacion: 'monolingue',
  duracion_total_ms: 12.5,
  schema_version: '1.0',
  metricas_calidad: {
    tag_survival_rate: null,
    gemini_tag_discard_rate: null,
    blueprint_alignment_drift: 0,
    fallback_rate: 0,
    orphan_attribution_rate: 0,
    unattributed_dialogue_rate: 0,
    vocative_veto_rate: 0,
    dom_residual_tag_count: 0,
    pov_flip_density: 0,
    fx_anomaly_count: 0,
    cache_schema_stale: true,
    total_elementos: 2,
    total_dialogos: 1,
    total_parrafos: 1,
  },
  errores_y_advertencias: [],
});
assert.ok(sumHost.textContent.includes('N/A'));
assert.ok(sumHost.textContent.includes('SÍ (Legada)'));

// 3. renderPipelineTab resolves deduplicated system_instructions[ref]
const pipeHost = new FakeNode('div');
renderPipelineTab(pipeHost, {
  system_instructions: { sys_abc123: 'Directiva unica deduplicada' },
  etapas: [{ nombre: 'traduccion', inicio_ms: 0, duracion_ms: 5, delta_stats: { chars: 100 } }],
  llamadas_ia: [{
    operacion: 'traduccion_lote',
    lote_index: 0,
    lotes_total: 1,
    proveedor: 'gemini',
    modelo_efectivo: 'gemini-3-flash-preview',
    cache_hit: false,
    prompt_schema_version: '2.0',
    cache_schema_stale: false,
    latencia_ms: 4.2,
    system_instruction_ref: 'sys_abc123',
  }],
});
assert.ok(pipeHost.textContent.includes('Directiva unica deduplicada'));

// 4. renderElementsTab: 250 elements pagination + filter + XSS inert textContent
const elemHost = new FakeNode('div');
const elems = Array.from({ length: 250 }, (_, idx) => ({
  indice: idx,
  tipo_inicial: 'dialogo',
  tipo_final: idx % 2 === 0 ? 'dialogo' : 'parrafo',
  raw_excerpt: idx === 0 ? '<img src=x onerror=alert(1)> Texto seguro' : `Linea ${idx}`,
  personaje_id_final: idx % 2 === 0 ? 'aria' : null,
  origen_atribucion: idx % 2 === 0 ? 'acotacion_explicita' : 'sin_atribuir',
}));
renderElementsTab(elemHost, elems);
assert.ok(elemHost.textContent.includes('Mostrando 200 de 250'));
assert.ok(elemHost.textContent.includes('<img src=x onerror=alert(1)>'));
const findTag = (root, tag) => {
  const out = [];
  const walk = (n) => { for (const c of n.children) { if (c.tagName === tag) out.push(c); walk(c); } };
  walk(root);
  return out;
};
assert.equal(findTag(elemHost, 'IMG').length, 0);
const moreBtn = findTag(elemHost, 'BUTTON').find((b) => b.textContent.includes('Cargar más'));
assert.ok(moreBtn);
moreBtn.click();
assert.ok(elemHost.textContent.includes('Mostrando 250 de 250'));

// 5. Clipboard rejection visible UI feedback + console.error (zero silent catch)
const loggedErrors = [];
const origConsoleErr = console.error;
console.error = (...args) => loggedErrors.push(args.join(' '));
try {
  const modal = new AuditViewerModal({
    fetchImpl: async () => ({ ok: true, status: 200, json: async () => ({ trazas: [] }), text: async () => '' }),
    clipboardImpl: { writeText: async () => { throw new Error('Permiso denegado'); } },
  });
  const statusEl = new FakeNode('span');
  const copied = await modal._copiarTexto('hola', statusEl);
  assert.equal(copied, false);
  assert.ok(statusEl.className.includes('err'));
  assert.ok(statusEl.textContent.includes('No se pudo copiar al portapapeles'));
  assert.ok(loggedErrors.some((m) => m.includes('[AuditViewer]')));
} finally {
  console.error = origConsoleErr;
}

// 6. Race-condition cancellation (AbortController + out-of-order response discard)
const pendingSignals = [];
const resolvers = [];
const raceModal = new AuditViewerModal({
  fetchImpl: (url, init) => new Promise((resolve) => {
    pendingSignals.push({ url, signal: init.signal });
    resolvers.push(resolve);
  }),
});
const pFirst = raceModal.abrir({ slug: 'novela_a', capitulo: 'cap_1' });
const pSecond = raceModal.abrir({ slug: 'novela_b', capitulo: 'cap_2' });
assert.equal(pendingSignals.length, 2);
assert.equal(pendingSignals[0].signal.aborted, true);
assert.equal(pendingSignals[1].signal.aborted, false);
// Resuelve el request #2 valido y luego resuelve tarde el request #1 cancelado
resolvers[1]({ ok: true, status: 200, json: async () => ({ trazas: [] }) });
resolvers[0]({
  ok: true,
  status: 200,
  json: async () => ({ trazas: [{ trace_id: 'obsoleta', timestamp_utc: '2025', duracion_total_ms: 1 }] }),
});
await Promise.all([pFirst, pSecond]);
assert.equal(raceModal.slug, 'novela_b');
assert.equal(raceModal.capitulo, 'cap_2');
assert.equal(raceModal.selectedTraceId, null);
console.log('NODE_ESM_AUDIT_VIEWER_OK');
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", node_script],
        cwd=str(base_dir),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"Fallo prueba Node ESM:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "NODE_ESM_AUDIT_VIEWER_OK" in proc.stdout


def test_04_hermetic_audit_api_contract_zero_traces_seeded_redacted_and_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_path = tmp_path / "config_test.json"
    bib_path = tmp_path / "bib"
    cfg_path.write_text(json.dumps({"paths": {"global_db": "global_db", "biblioteca_novelas": str(bib_path)}}), encoding="utf-8")
    base_dir = Path(__file__).resolve().parent.parent
    engine = StudioEngine(base_dir=base_dir, biblioteca_path=bib_path, config_path=cfg_path, ejecutar_migraciones=False)
    slug = engine.crear_novela("Crónica Visor", "Fantasía")
    monkeypatch.setattr(app_state, "engine", engine)

    client = TestClient(create_app())

    # 1. Capitulo sin trazas -> [] sin crear .auditoria/ en disco
    resp_empty = client.get(f"/api/auditoria/{slug}/capitulo_1")
    assert resp_empty.status_code == 200
    assert resp_empty.json()["trazas"] == []
    assert not (bib_path / slug / ".auditoria").exists()

    # 2. Sembrar traza sintetica con token redactable y cache_schema_stale=True
    colector = ColectorAuditoriaCapitulo(slug, "capitulo_1", idioma_detectado="en", modo_validacion="bilingue")
    sys_ref = colector.registrar_system_instruction("Regla de sistema")
    fake_bearer = "Bearer " + "tok_" + "x" * 24
    fake_query_key = "demo_" + "z" * 20
    colector.registrar_llamada_ia(
        operacion="traduccion_lote",
        proveedor="gemini",
        modelo_efectivo="gemini-3-flash-preview",
        cache_hit=True,
        prompt_schema_version=None,
        cache_schema_stale=True,
        system_instruction_ref=sys_ref,
        prompt_usuario=f"Auth {fake_bearer} / https://example.invalid/v1?key={fake_query_key}",
        tags_detectados_raw={"H": 1, "P": 0},
    )
    colector.registrar_elemento(TrazaElementoNarrativo(
        indice=0,
        tipo_inicial="dialogo",
        tipo_final="dialogo",
        raw_excerpt="—Avancemos —dijo Aria.",
        gemini_tag_raw="⟦H:aria⟧",
        gemini_tag_resuelto="aria",
        personaje_id_final="aria",
        origen_atribucion=OrigenAtribucion.GEMINI_TAG,
    ))
    reg_base = colector.construir_registro()
    metricas = calcular_metricas_auditoria(reg_base)
    reg_final = colector.construir_registro(metricas_calidad=metricas)
    persistir_auditoria_atomica(bib_path, slug, "capitulo_1", reg_final)

    resp_list = client.get(f"/api/auditoria/{slug}/capitulo_1")
    assert resp_list.status_code == 200
    trazas = resp_list.json()["trazas"]
    assert len(trazas) == 1
    assert trazas[0]["metricas_calidad"]["cache_schema_stale"] is True

    trace_id = reg_final.trace_id
    resp_json = client.get(f"/api/auditoria/{slug}/capitulo_1/{trace_id}?formato=json")
    assert resp_json.status_code == 200
    payload = resp_json.json()
    assert payload["metricas_calidad"]["cache_schema_stale"] is True
    assert fake_bearer not in json.dumps(payload)
    assert fake_query_key not in json.dumps(payload)

    resp_md = client.get(f"/api/auditoria/{slug}/capitulo_1/{trace_id}?formato=md")
    assert resp_md.status_code == 200
    assert "text/markdown" in resp_md.headers.get("content-type", "").lower()
    assert trace_id in resp_md.text

    # 3. 404 y 503
    assert client.get(f"/api/auditoria/{slug}/capitulo_1/deadbeef12345678?formato=json").status_code == 404

    class _FakeBusyLock:
        def __init__(self, *_: Any, **__: Any) -> None:
            pass

        def __enter__(self) -> None:
            raise Timeout("mock.lock")

        def __exit__(self, *_: object) -> None:
            return None

    monkeypatch.setattr("ui.api.auditoria.FileLock", _FakeBusyLock)
    assert client.get(f"/api/auditoria/{slug}/capitulo_1").status_code == 503
