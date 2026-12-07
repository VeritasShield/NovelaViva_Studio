"""
tests/test_multi_novel_hardening.py - Pruebas de regresión para hardening multi-novela (<= 350 LOC).
Valida:
1. Fusión de títulos multilínea (# Chapter 1 \\n Lee Hyun.)
2. Lookahead de acotaciones post-diálogo (estilo coreano/xianxia)
3. Comillas de obras asiáticas 《...》 y separadores literales ...
4. Pensamientos con comillas simples ASCII, contracciones y paréntesis
5. Desacoplamiento de atribución alucinada en respuestas efímeras líquidas
6. Absorción de adverbios cognitivos (internamente, mentalmente) en PATRON_CIERRE_PENSO_DUAL
7. Purga de 'calmó' de verbos dicendi
8. Detección de roles genéricos (One boy, An outer disciple)
9. Filtrado de entidades relacionales (master_de_wilde) y objetos (gargola)
"""

import re
import pytest

from core.parser_pre_sanitizador import sanitizar_rayas_espurias_y_asteriscos
from core.sanitizador_literario import SanitizadorLiterario
from core.parser_modelos import (
    PATRON_CIERRE_PENSO_DUAL,
    PATRON_CONTEXTO_OBRA_LIBRO,
    ElementoTexto
)
from core.nlp_lexico_dialogo import PATRON_SUJETO_ROL_GENERICO, VERBOS_BASE_FALLBACK
from core.ia_descubrimiento_offline import DescubridorOffline
from core.parser_texto import ParserTexto


def test_fusion_titulos_multilinea():
    """Valida la fusión limpia de títulos de capítulo divididos en dos líneas."""
    raw_1 = "Chapter 1 \nLee Hyun.\n\nLee Hyun had rarely thought of himself as unhappy."
    res_1 = sanitizar_rayas_espurias_y_asteriscos(raw_1)
    assert "# Capítulo 1: Lee Hyun\n\n" in res_1

    raw_2 = "# Chapter 3\n\nser cultivador."
    res_2 = sanitizar_rayas_espurias_y_asteriscos(raw_2)
    assert "# Capítulo 3: ser cultivador\n\n" in res_2

    # Título que no debe fusionarse porque la segunda línea es narrativa larga con verbo conjugado
    raw_narrativa = "# Chapter 5\nEra una noche oscura y tormentosa en el valle."
    res_narrativa = sanitizar_rayas_espurias_y_asteriscos(raw_narrativa)
    assert "# Capítulo 5: Era una noche" not in res_narrativa


def test_acotacion_post_dialogo_lookahead():
    """Valida que un diálogo seguido de acotación en el párrafo posterior se enlace con raya."""
    texto = "—No podemos retroceder.\n\nWang Jin respondió con voz tranquila."
    limpio = sanitizar_rayas_espurias_y_asteriscos(texto)
    assert limpio == "—No podemos retroceder —respondió Wang Jin con voz tranquila."


def test_comillas_asiaticas_y_contexto_obras():
    """Valida la normalización de 《...》 a «...» y su detección bajo PATRON_CONTEXTO_OBRA_LIBRO."""
    texto_raw = "Estudiaba el manual 《Qinghe Valley Outer Gate Code》 antes del amanecer."
    limpio = sanitizar_rayas_espurias_y_asteriscos(texto_raw)
    assert "«Qinghe Valley Outer Gate Code»" in limpio
    assert PATRON_CONTEXTO_OBRA_LIBRO.search(limpio) is not None


def test_separador_escena_puntos_suspensivos():
    """Valida que una línea con '...' literal sea reconocida como separador de escena."""
    parser = ParserTexto({}, {}, {})
    texto = "# Capítulo 1: Inicio\n\nTexto previo.\n\n...\n\nTexto posterior."
    elementos = parser.parsear_capitulo(texto)
    tipos = [getattr(e, "tipo", None) if hasattr(e, "tipo") else e.get("tipo") for e in elementos]
    assert "separador" in tipos


def test_pensamientos_comillas_simples_contracciones():
    """Valida que 'It's not that easy (or is it?)' se convierta a <em> sin truncarse."""
    texto = "'It\'s not that easy (or is it?)'"
    convertido = SanitizadorLiterario.convertir_comillas_a_rayas(texto)
    assert "<em>It's not that easy (or is it?)</em>" in convertido


def test_desacoplar_respuestas_efimeras_alucinadas():
    """Valida que atribuciones habladas sobre manchas de agua sean removidas."""
    texto = "Las manchas de agua formaron: ⟦H:frank_wilde⟧ —Ya lo has logrado. He despertado. —afirmó Frank Wilde.\n\nTodo tipo de pensamientos vinieron a su mente."
    limpio = sanitizar_rayas_espurias_y_asteriscos(texto)
    assert "⟦H:frank_wilde⟧" not in limpio
    assert "—afirmó Frank Wilde" not in limpio
    assert "«Ya lo has logrado. He despertado.»" in limpio


def test_patron_cierre_penso_dual_internamente():
    """Valida que adverbios como 'internamente' sean absorbidos sin dejar un párrafo colgado."""
    texto = "<em>Esta situación parece seria.</em> pensó Lin Jie internamente."
    m = PATRON_CIERRE_PENSO_DUAL.search(texto)
    assert m is not None
    resto = (m.group("resto") or "").strip()
    assert resto == ""


def test_purga_calmo_verbo_habla():
    """Valida que 'calmó' no figure como verbo dicendi ni genere acotación de habla."""
    assert "calmó" not in VERBOS_BASE_FALLBACK
    assert "calmo" not in VERBOS_BASE_FALLBACK
    assert "calmaba" not in VERBOS_BASE_FALLBACK


def test_roles_anonimos_expansion():
    """Valida que extras anónimos como 'One boy' o 'An outer disciple' sean detectados."""
    assert PATRON_SUJETO_ROL_GENERICO.search("One boy cautiously asked") is not None
    assert PATRON_SUJETO_ROL_GENERICO.search("An outer disciple stepped forward") is not None
    assert PATRON_SUJETO_ROL_GENERICO.search("Un discípulo externo comentó") is not None
    assert PATRON_SUJETO_ROL_GENERICO.search("Un chico levantó la mano") is not None


def test_filtro_entidades_relacionales_y_objetos():
    """Valida que entidades polucionadas como 'master_de_wilde' o 'gargola' sean descartadas."""
    candidatos = {
        "master_de_wilde": {"nombre_mostrar": "Master de Wilde", "alias": []},
        "gargola": {"nombre_mostrar": "Gárgola", "alias": []},
        "lin_jie": {"nombre_mostrar": "Lin Jie", "alias": ["Librero"]},
        "wang_jin": {"nombre_mostrar": "Wang Jin", "alias": ["Steward Wang"]}
    }
    filtrados, _ = DescubridorOffline.purgar_entidades_polucionadas(candidatos)
    assert "master_de_wilde" not in filtrados
    assert "gargola" not in filtrados
    assert "lin_jie" in filtrados
    assert "wang_jin" in filtrados


def test_no_deadlock_actualizar_o_crear_personaje(tmp_path):
    """Valida que actualizar_o_crear_personaje no caiga en deadlock ni timeout al purgar o fusionar entidades."""
    from core.repositorio_novela import RepositorioNovela
    repo = RepositorioNovela(tmp_path)
    repo.actualizar_o_crear_personaje("test_novel", "frank_wilde", {"nombre_mostrar": "Frank Wilde", "alias": []})
    repo.actualizar_o_crear_personaje("test_novel", "old_wil", {"nombre_mostrar": "Old Wil"})
    repo.actualizar_o_crear_personaje("test_novel", "gargola", {"nombre_mostrar": "Gárgola"})

    personajes = repo.leer_personajes("test_novel")
    assert "frank_wilde" in personajes
    assert "gargola" not in personajes

