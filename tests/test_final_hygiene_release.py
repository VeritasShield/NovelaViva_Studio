"""
tests/test_final_hygiene_release.py - Pruebas herméticas de higiene final y release v2.0.0 ($0 COP).
Valida:
1. Incisos narrativos con doble raya (—...—) no reciben raya inicial ni clasificación como diálogo.
2. core/sanitizador_comillas.py consume SSOT global_db/verbos_dialogo.json sin lista hardcoded local.
3. validador_doble_check registra inicio_ms y duracion_ms reales via audit.elapsed_ms().
4. README.md y pytest.ini presentes, precisos y libres de secretos o seeding manual.
"""

from pathlib import Path
import re
import time

from core.auditoria_traza import ColectorAuditoriaCapitulo
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.sanitizador_comillas import _obtener_regex_verbos_habla_ssot, convertir_comillas_a_rayas
from core.validador_blueprint import SegmentoOrigen
from core.validador_doble_check import ValidadorDobleCheck
from tests.fixtures_golden_cases import crear_parser_golden


def test_01_emdash_parenthetical_stays_narrative_while_real_dialogue_preserved() -> None:
    parser = crear_parser_golden()
    narr = (
        "La cazadora percibió que su alma recientemente transformada —esa enorme e informe alma "
        "flotando a su alrededor como un pulpo— era incapaz de alejarse de sus inmediaciones por el momento."
    )
    elems_narr = parser.parsear_capitulo(narr, es_tier_gemini=True)
    assert len(elems_narr) == 1
    assert elems_narr[0].tipo == "parrafo"
    assert not elems_narr[0].contenido_raw.startswith("—")

    dialogo_doc = (
        "Hola —dijo Elena.\n\n"
        "«Sí» —asintió Marco.\n\n"
        "¡Espera! —gritó Marco—. No te vayas."
    )
    elems_dial = parser.parsear_capitulo(dialogo_doc, es_tier_gemini=True)
    assert [e.tipo for e in elems_dial] == ["dialogo", "dialogo", "dialogo"]


def test_02_sanitizador_comillas_uses_ssot_verbos_dialogo() -> None:
    src = (Path(__file__).resolve().parent.parent / "core" / "sanitizador_comillas.py").read_text(encoding="utf-8")
    assert "_obtener_regex_verbos_habla_ssot" in src
    patron = _obtener_regex_verbos_habla_ssot()
    for verbo in ("asintió", "agregó", "aseguró", "bromeó", "whispered", "chuckled", "yelled"):
        assert patron.search(f"{verbo} con calma"), f"Falta verbo SSOT: {verbo}"

    assert convertir_comillas_a_rayas('"Wait here," whispered Elena.') == "—Wait here —whispered Elena."
    assert convertir_comillas_a_rayas("«Todo listo», aseguró Marco.") == "—Todo listo —aseguró Marco."


def test_03_validador_doble_check_records_real_elapsed_timing() -> None:
    aud = ColectorAuditoriaCapitulo("hygiene_timing", "cap_1", "en", "bilingue")
    time.sleep(0.01)
    bp = [SegmentoOrigen(0, 'Elena said, "Ready."', "elena", False)]
    db = {"elena": {"nombre_mostrar": "Elena", "alias": ["Elena"], "genero": "F"}}
    ValidadorDobleCheck.alinear_y_corregir_traduccion("⟦H:elena⟧ —Listo.", bp, db, audit=aud)
    reg = aud.construir_registro()
    etapa = next(e for e in reg.etapas if e.nombre == "validador_doble_check")
    assert etapa.inicio_ms > 0.0
    assert etapa.duracion_ms >= 0.0


def test_04_readme_and_pytest_ini_exist_without_manual_seeding() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    readme = base_dir / "README.md"
    pytest_ini = base_dir / "pytest.ini"
    assert readme.is_file()
    assert pytest_ini.is_file()

    txt = readme.read_text(encoding="utf-8")
    for token in ("python main.py --ui", "http://127.0.0.1:8000", "config.example.json", "python -m pytest -q"):
        assert token in txt
    assert re.search(r"Prompt Schema\s+`?v?\d+\.\d+`?", txt) is not None

    seeding_re = re.compile(
        r"\b(?:lin_jie|gongja|klein|roselle|kim_gongja|lord\s+of\s+the\s+mysteries|sss[- ]class|demon\s+god's\s+lackey|ji_zhixiu|haywood|ruen)\b",
        re.IGNORECASE,
    )
    secret_re = re.compile(r"AIza[0-9A-Za-z_-]{35}|AQ\.[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9]{20,}")
    assert seeding_re.search(txt) is None
    assert secret_re.search(txt) is None


def test_05_p_tag_thought_badge_not_incapacitated_and_em_echo_deduped() -> None:
    parser = crear_parser_golden()
    doc = (
        "Elena observó la sala.\n\n"
        "⟦P:elena|¡El sello se disipó!⟧ <em>¡El sello se disipó!</em> "
        "En ese momento los tentáculos estaban constriñendo el alma de Marco.\n\n"
        "⟦P:elena|¡Es admirable!⟧ <em>¡Es admirable!</em>"
    )
    elems = parser.parsear_capitulo(doc, es_tier_gemini=True)
    assert "elena" not in parser.personajes_incapacitados_escena
    html = "".join(e.contenido_html for e in elems)
    assert html.count("¡El sello se disipó!") == 1
    assert html.count("¡Es admirable!") == 1
    assert "[ 💭 Elena ]" in html


def test_06_acotacion_explicita_no_sobrescrita_por_personaje_obsoleto() -> None:
    parser = crear_parser_golden()
    parrafos_relleno = "\n\n".join(f"Marco ordenó el estante número {i}." for i in range(1, 13))
    doc_obsoleto = (
        "Sora miró la puerta y sonrió.\n\n"
        f"{parrafos_relleno}\n\n"
        "—¿Eres el dueño de esta librería? —preguntó Valeria."
    )
    elems_obsoleto = parser.parsear_capitulo(doc_obsoleto, es_tier_gemini=True)
    dial_valeria = next(e for e in elems_obsoleto if e.tipo == "dialogo")
    assert "Valeria" in dial_valeria.contenido_html
    assert "Sora" not in dial_valeria.contenido_html

    doc_reciente = (
        "Sora miró la puerta y entró en la sala.\n\n"
        "Marco sonrió y miró a su visitante.\n\n"
        "—Bienvenido —dijo Marco.\n\n"
        "—¿Cómo está todo? —preguntó Valeria."
    )
    elems_reciente = parser.parsear_capitulo(doc_reciente, es_tier_gemini=True)
    dial_rec = [e for e in elems_reciente if e.tipo == "dialogo"]
    assert "Sora" in dial_rec[-1].contenido_html


def buscar_excepts_silenciosos_en_codigo(codigo: str) -> list[int]:
    """Detecta cualquier ExceptHandler (simple, bare o tupla) cuyo cuerpo sea solo `pass` o `...`."""
    import ast

    tree = ast.parse(codigo)
    lineas: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler):
            continue
        if len(node.body) == 1:
            stmt = node.body[0]
            es_pass = isinstance(stmt, ast.Pass)
            es_ellipsis = (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and stmt.value.value is Ellipsis
            )
            if es_pass or es_ellipsis:
                lineas.append(node.lineno)
    return sorted(lineas)


def test_07_zero_silent_except_handlers_including_tuples() -> None:
    assert buscar_excepts_silenciosos_en_codigo("try:\n pass\nexcept (OSError, ValueError):\n pass\n") == [3]
    assert buscar_excepts_silenciosos_en_codigo("try:\n pass\nexcept (KeyError, TypeError):\n ...\n") == [3]
    assert buscar_excepts_silenciosos_en_codigo("try:\n pass\nexcept:\n pass\n") == [3]

    base_dir = Path(__file__).resolve().parent.parent
    hallazgos: list[str] = []
    archivos = [base_dir / "main.py"]
    for sub in ("core", "ui", "scripts"):
        carpeta = base_dir / sub
        if carpeta.exists():
            archivos.extend(sorted(p for p in carpeta.rglob("*.py") if "__pycache__" not in p.parts))
    for archivo in archivos:
        lineas = buscar_excepts_silenciosos_en_codigo(archivo.read_text(encoding="utf-8"))
        for ln in lineas:
            hallazgos.append(f"{archivo.relative_to(base_dir).as_posix()}:{ln}")
    assert hallazgos == [], f"Bloques except silenciosos detectados: {hallazgos}"


