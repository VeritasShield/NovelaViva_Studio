"""
tests/test_audit_chapters_11_12_13_fixes.py - Test suite for Chapters 11, 12, 13 rendering fixes and indirect style.
"""

import json
import os
from pathlib import Path
import unittest

from core.migraciones import migrar_consistencia_emojis_entidades
from core.nlp_pensamientos_y_cajas import GestorPensamientosYCajasNLP
from core.parser_modelos import PATRON_CIERRE_PENSO_DUAL
from core.parser_texto import ParserTexto
from core.sanitizador_segmentacion import desempaquetar_dialogos_multiples
from main import StudioEngine
from tests.fixtures_helper import requiere_novela_local


@requiere_novela_local("no_soy_vasallo_del_dios_demonio", "db_personajes.json")
class TestAuditChapters111213Fixes(unittest.TestCase):
    """Pruebas unitarias para las correcciones de los hallazgos en Capítulos 11, 12 y 13."""

    def setUp(self) -> None:
        self.studio = StudioEngine()
        self.repo = self.studio.repositorio
        self.novela_slug = "no_soy_vasallo_del_dios_demonio"
        self.db_personajes = self.repo.leer_personajes(self.novela_slug)
        self.db_sitios = self.repo.leer_sitios_y_sistemas(self.novela_slug)
        self.parser = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)

    def test_01_falso_dogma_bloqueado_en_intro_dialogo(self) -> None:
        """Verifica que líneas que terminan en dos puntos con verbos de habla no activen fx-letania-dogma."""
        texto = (
            "Ji Zhixiu se quedó perpleja por un momento, pero asintió obedientemente después:\n\n"
            "⟦H:ji_zhixiu⟧ —Por favor, adelante.\n\n"
            "Lin Jie se levantó y desapareció subiendo las escaleras hacia el segundo piso."
        )
        elementos = self.parser.parsear_capitulo(texto)
        tipos = [e.tipo for e in elementos]
        self.assertNotIn("html_bloque", tipos)
        for e in elementos:
            self.assertNotIn("fx-letania-dogma", e.contenido_html)
            self.assertNotIn("❖", e.contenido_html)
            self.assertNotIn("☽", e.contenido_html)

    def test_02_patron_penso_dual_absorbe_complemento_temporal(self) -> None:
        """Verifica que PATRON_CIERRE_PENSO_DUAL absorba 'un momento' sin decapitar la siguiente oración."""
        linea = "<em>¿Por qué siento que algo no está bien?</em> Lin Jie reflexionó un momento. El único cambio notable fue que los transeúntes saludaban."
        m = PATRON_CIERRE_PENSO_DUAL.match(linea)
        self.assertIsNotNone(m)
        assert m is not None
        self.assertEqual(m.group("autor2"), "Lin Jie")
        self.assertEqual(m.group("resto").strip(), "El único cambio notable fue que los transeúntes saludaban.")

        elementos = self.parser.parsear_capitulo(linea)
        self.assertEqual(len(elementos), 2)
        self.assertIn("thought-badge", elementos[0].contenido_html)
        self.assertIn("Lin Jie", elementos[0].contenido_html)
        self.assertIn("<p>El único cambio notable fue que los transeúntes saludaban.</p>", elementos[1].contenido_html)
        self.assertNotIn("<p>un momento.", elementos[1].contenido_html)

    def test_03_reconstruccion_de_subordinada_gerundio_huérfana(self) -> None:
        """Verifica que 'mientras fruncía el ceño' se reconstruya gramaticalmente ligada al sujeto."""
        linea = "<em>Esta situación parece un tanto seria,</em> pensó Lin Jie mientras fruncía el ceño."
        elementos = self.parser.parsear_capitulo(linea)
        self.assertEqual(len(elementos), 2)
        self.assertIn("thought-badge", elementos[0].contenido_html)
        self.assertIn("Lin Jie", elementos[0].contenido_html)
        self.assertIn("<p>Lin Jie fruncía el ceño.</p>", elementos[1].contenido_html)
        self.assertNotIn("<p>Mientras fruncía el ceño.</p>", elementos[1].contenido_html)

    def test_04_desacoplamiento_turnos_multiples_y_rutina(self) -> None:
        """Verifica el desacoplamiento de bloques colapsados de múltiples turnos y transiciones narrativas."""
        bloque = (
            "La expresión de Lin Jie cambió sutilmente mientras dejaba su taza de té y decía: "
            "⟦H:lin_jie⟧ —Lo siento, hay algo de lo que debo ocuparme. Terminaré en unos cinco minutos. "
            "Como era su rutina, Lin Jie estaba leyendo y disfrutando de su té mientras esperaba a los clientes."
        )
        desacoplado = desempaquetar_dialogos_multiples(bloque)
        parrafos = [p.strip() for p in desacoplado.split("\n\n") if p.strip()]
        self.assertGreaterEqual(len(parrafos), 3)
        self.assertIn("La expresión de Lin Jie", parrafos[0])
        self.assertTrue(parrafos[1].startswith("⟦H:lin_jie⟧ —Lo siento"))
        self.assertIn("Como era su rutina", parrafos[2])

        elementos = self.parser.parsear_capitulo(bloque)
        dialogo_lin = next((e for e in elementos if "Lo siento" in e.contenido_html), None)
        self.assertIsNotNone(dialogo_lin)
        assert dialogo_lin is not None
        self.assertIn("Lin Jie", dialogo_lin.contenido_html)
        self.assertNotIn("Ruen", dialogo_lin.contenido_html)

    def test_05_sincronizacion_pov_narracion_continua(self) -> None:
        """Verifica que narraciones continuas tras un diálogo hereden el POV del hablante del turno."""
        self.parser.pov_actual_id = "ji_zhixiu"
        texto = (
            "⟦H:lin_jie⟧ —No te preocupes demasiado. Todo saldrá bien —dijo Lin Jie.\n\n"
            "Sin embargo, Lin Jie dio un sorbo de té en silencio. <em>¿Por qué siento que algo no está bien?</em>"
        )
        elementos = self.parser.parsear_capitulo(texto)
        self.assertGreaterEqual(len(elementos), 2)
        self.assertIn("Lin Jie", elementos[0].contenido_html)
        # El pensamiento generado debe pertenecer a Lin Jie, no a Ji Zhixiu
        elem_pens = next((e for e in elementos if "thought-badge" in e.contenido_html), None)
        self.assertIsNotNone(elem_pens)
        assert elem_pens is not None
        self.assertIn("Lin Jie", elem_pens.contenido_html)
        self.assertNotIn("Ji Zhixiu", elem_pens.contenido_html)

    def test_06_rescate_estilo_indirecto_libre_em(self) -> None:
        """Verifica que descripciones en 3ra persona en <em> sin marcas de 1ra persona se desenvuelvan a texto plano."""
        gestor = GestorPensamientosYCajasNLP(self.db_sitios)
        t1 = "<em>Ji Zhixiu no sabía si estaba viendo cosas, pero la gárgola de piedra parecía cobrar vida.</em>"
        res1 = gestor._desacoplar_narrador_de_em(t1)
        self.assertNotIn("<em>", res1)
        self.assertIn("Ji Zhixiu no sabía si estaba viendo cosas", res1)

        # Monólogo genuino en 1ra persona con signo interrogativo debe preservarse en <em>
        t2 = "<em>¿Por qué me siento tan abrumada en este momento?</em>"
        res2 = gestor._desacoplar_narrador_de_em(t2)
        self.assertIn("<em>", res2)

    def test_07_migracion_consistencia_emoji_ruen(self) -> None:
        """Verifica que la función de migración sincronice el emoji de Ruen de db_personajes con la caché."""
        import tempfile
        from core.repositorio_novela import RepositorioNovela
        with tempfile.TemporaryDirectory(prefix="nv_test07_") as tmp_dir:
            tmp_bib = Path(tmp_dir) / "biblioteca_novelas"
            nov_dir = tmp_bib / "no_soy_vasallo_del_dios_demonio"
            cache_dir = nov_dir / ".cache_traduccion"
            cache_dir.mkdir(parents=True, exist_ok=True)
            (nov_dir / "db_personajes.json").write_text(
                json.dumps({"ruen": {"nombre_mostrar": "Ruen", "alias": ["Ruen"], "genero": "M", "emoji": "👤"}}, ensure_ascii=False),
                encoding="utf-8",
            )
            (cache_dir / "cap11_entidades.json").write_text(
                json.dumps([{"id": "ruen", "emoji": "🐀"}], ensure_ascii=False),
                encoding="utf-8",
            )
            res = migrar_consistencia_emojis_entidades(tmp_bib)
            self.assertIn("no_soy_vasallo_del_dios_demonio", res["detalles"])
            db_p = RepositorioNovela(tmp_bib).leer_personajes("no_soy_vasallo_del_dios_demonio")
            self.assertEqual(db_p.get("ruen", {}).get("emoji"), "🐀")


if __name__ == "__main__":
    unittest.main()
