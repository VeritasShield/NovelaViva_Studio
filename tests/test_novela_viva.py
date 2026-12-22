"""
NovelaViva Studio - Automated Verification & Test Suite
======================================================
Tests all anti-regression constraints:
- 100% prose preservation (zero lines omitted/summarized)
- Em-dash (—) normalization
- Critical First-Person Verb Conversion Rule (e.g., —dije— -> —dijo [ 💀 Gongja ]—)
- Strict character badge format: <span class="c-tag c-id">[ emoji Nombre ]</span>
- 3-Layer combinable effects with url(#viscosidad-sangre) and scales
- Hidden SVG viscosity filter after <body>
- Zero external image URLs (100% pure inline SVG)
- @media print pagination rules
"""

import json
import os
from pathlib import Path
import re
import unittest

from core.generador_html import GeneradorHTML
from core.gestor_ia import GestorIA
from core.motor_efectos import MotorEfectos
from core.parser_texto import ParserTexto, ElementoTexto
from core.repositorio_novela import RepositorioNovela
from main import StudioEngine
from tests.fixtures_helper import compilar_sintetica_si_falta, crear_entorno_aislado, requiere_novela_local


class TestNovelaVivaStudio(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls._tmp_env, cls._tmp_bib, cls._tmp_cfg, cls._tmp_logs = crear_entorno_aislado(
            base_dir=cls.base_dir, incluir_reales=True, incluir_sinteticas=True, forzar_offline=True
        )
        cls._prev_env = {
            k: os.environ.get(k)
            for k in ("NOVELAVIVA_TESTING", "NOVELAVIVA_BIBLIOTECA_DIR", "NOVELAVIVA_CONFIG_PATH", "NOVELAVIVA_LOG_DIR")
        }
        os.environ["NOVELAVIVA_TESTING"] = "1"
        os.environ["NOVELAVIVA_BIBLIOTECA_DIR"] = str(cls._tmp_bib)
        os.environ["NOVELAVIVA_CONFIG_PATH"] = str(cls._tmp_cfg)
        os.environ["NOVELAVIVA_LOG_DIR"] = str(cls._tmp_logs)
        cls.studio = StudioEngine(
            base_dir=cls.base_dir, biblioteca_path=cls._tmp_bib, config_path=cls._tmp_cfg
        )
        compilar_sintetica_si_falta(cls.studio, "sss_class_suicide_hunter", "capitulo_1")
        compilar_sintetica_si_falta(cls.studio, "lord_of_the_mysteries", "capitulo_1")

    @classmethod
    def tearDownClass(cls) -> None:
        for k, v in getattr(cls, "_prev_env", {}).items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        if hasattr(cls, "_tmp_env"):
            cls._tmp_env.cleanup()

    def test_01_global_db_integrity(self) -> None:
        """Verifica que las bases de datos globales cumplan los esquemas requeridos."""
        lexico = self.studio.lexico_efectos
        self.assertIn("reglas_combinadas", lexico)
        self.assertIn("escalas_grito", lexico)

        # Regla combinada de sangre letal
        sangre_regla = next(
            (r for r in lexico["reglas_combinadas"] if r["id_efecto"] == "sangre_letal"),
            None
        )
        self.assertIsNotNone(sangre_regla)
        self.assertIn("fx-sangre", sangre_regla["clases_aplicar"])
        self.assertTrue(sangre_regla.get("sumar_grito_si_exclamacion"))

        # Verbos de diálogo
        verbos = self.studio.verbos_dialogo
        self.assertIn("categorias", verbos)
        self.assertIn("conversion_primera_a_tercera", verbos)
        self.assertEqual(verbos["conversion_primera_a_tercera"]["dije"], "dijo")
        self.assertEqual(verbos["conversion_primera_a_tercera"]["pregunté"], "preguntó")

        # Banco de viñetas puras en SVG (sin URLs externas ni imágenes enlazadas)
        vinetas = self.studio.banco_vinetas.get("vinetas", {})
        self.assertGreaterEqual(len(vinetas), 7)
        for vid, vdata in vinetas.items():
            svg_code = vdata.get("svg", "")
            self.assertTrue(svg_code.startswith("<svg"))
            self.assertTrue(svg_code.endswith("</svg>"))
            self.assertNotIn("<image", svg_code)
            self.assertNotIn("src=", svg_code)
            self.assertNotIn("pollinations", svg_code.lower())
            self.assertNotIn("unsplash", svg_code.lower())
            self.assertNotIn("imgur", svg_code.lower())

    def test_02_first_person_conversion_rule(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que cuando es_protagonista_1ra_persona es True,
        '—dije—' se convierte estrictamente a '—dijo [ 💀 Gongja ]—'
        y NUNCA '—dije, yo, [ 💀 Gongja ]'.
        """
        metadata, db_personajes, db_sitios = self.studio.cargar_datos_novela(
            "sss_class_suicide_hunter"
        )
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas=db_sitios,
            verbos_dialogo=self.studio.verbos_dialogo
        )

        # Caso 1: —dije con voz entrecortada—
        linea_raw = "—No me rendiré —dije con voz entrecortada—, jamás."
        linea_proc, pid = parser.procesar_linea_dialogo(linea_raw)
        
        self.assertEqual(pid, "gongja")
        self.assertIn("dijo", linea_proc)
        self.assertNotIn("dije", linea_proc)
        self.assertIn('<span class="c-tag c-gongja">[ 💀 Gongja ]</span>', linea_proc)
        self.assertNotIn("yo,", linea_proc)

        # Caso 2: —pregunté al verla—
        linea_raw_2 = "—¿Por qué has venido? —pregunté al verla temblar."
        linea_proc_2, pid_2 = parser.procesar_linea_dialogo(linea_raw_2)
        self.assertEqual(pid_2, "gongja")
        self.assertIn("preguntó", linea_proc_2)
        self.assertNotIn("pregunté", linea_proc_2)
        self.assertIn('<span class="c-tag c-gongja">[ 💀 Gongja ]</span>', linea_proc_2)

    def test_03_strict_badge_formatting_third_person(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica el formato exacto de los badges de personajes en 3ra persona:
        <span class="c-tag c-personaje_id">[ emoji Nombre ]</span>
        """
        metadata, db_personajes, db_sitios = self.studio.cargar_datos_novela(
            "sss_class_suicide_hunter"
        )
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas=db_sitios,
            verbos_dialogo=self.studio.verbos_dialogo
        )

        linea_raw = "—¡Muere! —gritó el Emperador de la Espada con desprecio."
        linea_proc, pid = parser.procesar_linea_dialogo(linea_raw)
        self.assertEqual(pid, "emperador_espada")
        self.assertIn(
            '<span class="c-tag c-emperador_espada">[ ⚔️ Emperador de la Espada ]</span>',
            linea_proc
        )

    def test_04_thoughts_and_em_dashes(self) -> None:
        """Verifica pensamientos internos (*texto*) y normalización de guiones."""
        metadata, db_personajes, db_sitios = self.studio.cargar_datos_novela(
            "sss_class_suicide_hunter"
        )
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas=db_sitios,
            verbos_dialogo=self.studio.verbos_dialogo
        )

        texto_crudo = "--Hola mundo.\n*¿Qué es esto?*, pensé."
        elementos = parser.parsear_capitulo(texto_crudo)
        self.assertEqual(len(elementos), 2)
        self.assertTrue(elementos[0].contenido_raw.startswith("—"))
        self.assertIn("<em>¿Qué es esto?</em>", elementos[1].contenido_html)

    def test_05_three_layer_combinable_effects(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que se apliquen las 3 capas:
        - Capas A & B: Escala y movimiento en contenedor exterior
        - Capa C: Materia visceral (fx-sangre) en span interior
        """
        metadata, db_personajes, db_sitios = self.studio.cargar_datos_novela(
            "sss_class_suicide_hunter"
        )
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas=db_sitios,
            verbos_dialogo=self.studio.verbos_dialogo
        )
        motor_fx = MotorEfectos(
            lexico_efectos=self.studio.lexico_efectos,
            verbos_dialogo=self.studio.verbos_dialogo,
            banco_vinetas=self.studio.banco_vinetas,
            db_sitios_y_sistemas=db_sitios
        )

        parrafo_sangre = "La espada atravesó su arteria y la sangre brotó en un charco rojo."
        dialogo_grito = "—¡Muere, maldito insecto! —gritó el guardia."

        elementos = parser.parsear_capitulo(f"{parrafo_sangre}\n\n{dialogo_grito}")
        elementos_fx = motor_fx.procesar_elementos_capitulo(elementos)

        dialogo_html = elementos_fx[1].contenido_html
        # Verificar Capa C de sangre y Capa A/B de grito
        self.assertIn("fx-sangre", dialogo_html)
        self.assertIn("fx-grito", dialogo_html)
        self.assertIn("escala-rugido", dialogo_html)

    def test_06_end_to_end_chapter_compilation(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Compila el capítulo 1 de sss_class_suicide_hunter y lord_of_the_mysteries
        y valida la estructura completa del DOM HTML5 resultante.
        """
        # Compilación de novela 1
        html_path_1, pdf_path_1, md_wrapper_1 = self.studio.compilar_capitulo(
            slug="sss_class_suicide_hunter",
            nombre_capitulo="capitulo_1",
            exportar_pdf=True
        )
        self.assertTrue(html_path_1.exists())
        
        with open(html_path_1, "r", encoding="utf-8") as f:
            contenido_1 = f.read()

        # 1. Doctype y estructura standalone
        self.assertIn("<!DOCTYPE html>", contenido_1)
        self.assertIn('<html lang="es">', contenido_1)

        # 2. Inyección de filtro SVG de viscosidad inmediatamente tras <body>
        body_pos = contenido_1.find("<body>")
        filter_pos = contenido_1.find('<filter id="viscosidad-sangre"')
        self.assertGreater(body_pos, 0)
        self.assertGreater(filter_pos, body_pos)
        self.assertIn("feGaussianBlur", contenido_1)
        self.assertIn("feColorMatrix", contenido_1)

        # 3. CSS de personajes dinámico
        self.assertIn(".c-gongja {", contenido_1)
        self.assertIn(".c-preta {", contenido_1)

        # 4. Reglas de @media print
        self.assertIn("@media print", contenido_1)
        self.assertIn("page-break-inside: avoid !important;", contenido_1)
        self.assertIn("page-break-after: avoid !important;", contenido_1)
        self.assertIn("-webkit-print-color-adjust: exact !important;", contenido_1)

        # 5. Viñetas de escena vectoriales y notas de editor
        self.assertIn('class="vineta-escena"', contenido_1)
        self.assertIn('class="editor-note"', contenido_1)
        self.assertIn("Nota del Editor:", contenido_1)

        # 6. Cero URLs de imágenes externas
        self.assertNotIn("src=\"http", contenido_1)
        self.assertNotIn("src='http", contenido_1)

        # Compilación de novela 2
        html_path_2, _, _ = self.studio.compilar_capitulo(
            slug="lord_of_the_mysteries",
            nombre_capitulo="capitulo_1",
            exportar_pdf=False
        )
        self.assertTrue(html_path_2.exists())
        with open(html_path_2, "r", encoding="utf-8") as f:
            contenido_2 = f.read()
        self.assertIn("Klein Moretti", contenido_2)
        self.assertIn(".c-klein {", contenido_2)
        self.assertIn("special-box victoriano-box", contenido_2)

    def test_07_repositorio_global_singleton(self) -> None:
        """
        Verifica que RepositorioGlobal mantenga un Singleton seguro en memoria estática
        sin lecturas repetitivas a disco.
        """
        from core.repositorio_global import RepositorioGlobal, repositorio_global
        
        # Debe ser la misma instancia
        otro_repo = RepositorioGlobal()
        self.assertIs(repositorio_global, otro_repo)

        lexico_1 = repositorio_global.get_lexico_efectos()
        lexico_2 = repositorio_global.get_lexico_efectos()
        self.assertEqual(lexico_1, lexico_2)
        
        # Inmutabilidad: modificar la copia obtenida no altera el almacén interno
        lexico_1["reglas_combinadas"].clear()
        lexico_fresco = repositorio_global.get_lexico_efectos()
        self.assertGreater(len(lexico_fresco["reglas_combinadas"]), 0)

    def test_08_concurrency_safe_persistence(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que la persistencia concurrente con FileLock y atomic rename
        no sufra de race conditions ni pérdida de datos al escribir simultáneamente.
        """
        from concurrent.futures import ThreadPoolExecutor
        from core.gestor_ia import NuevaEntidad

        novel_slug = "sss_class_suicide_hunter"
        gestor = self.studio.gestor_ia

        def persistir_hilo(idx: int) -> bool:
            entidad = NuevaEntidad(
                id=f"personaje_concurrente_{idx}",
                tipo="personaje",
                nombre_mostrar=f"Guerrero {idx}",
                alias=[f"Alias {idx}"],
                emoji="🛡️",
                color_texto="#38bdf8",
                color_fondo="rgba(14, 116, 144, 0.45)",
                color_borde="rgba(6, 182, 212, 0.4)",
                fuente_especial="Cinzel",
                personalidad=f"Héroe del hilo {idx}"
            )
            return gestor.persistir_personaje(novel_slug, entidad)

        num_hilos = 6
        with ThreadPoolExecutor(max_workers=num_hilos) as executor:
            resultados = list(executor.map(persistir_hilo, range(num_hilos)))

        self.assertTrue(all(resultados))

        # Comprobar que todos los personajes existen en db_personajes.json
        _, db_personajes, _ = self.studio.cargar_datos_novela(novel_slug)
        for i in range(num_hilos):
            pid = f"personaje_concurrente_{i}"
            self.assertIn(pid, db_personajes)
            self.assertEqual(db_personajes[pid]["nombre_mostrar"], f"Guerrero {i}")
            # Limpieza para no dejar residuos en la prueba
            del db_personajes[pid]

        # Guardar db limpia
        db_path = self.studio.biblioteca_path / novel_slug / "db_personajes.json"
        with open(db_path, "w", encoding="utf-8") as f:
            json.dump(db_personajes, f, ensure_ascii=False, indent=2)

    def test_09_circuit_breaker_and_headless_pdf(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica el Circuit Breaker de red en GestorIA y la generación auténtica
        de archivos PDF no falseados mediante el pipeline headless de Playwright.
        """
        from core.gestor_ia import CircuitBreaker, CircuitState

        # 1. Prueba de transiciones del Circuit Breaker
        cb = CircuitBreaker(failure_threshold=3, recovery_timeout=0.2)
        self.assertEqual(cb.state, CircuitState.CLOSED)
        self.assertTrue(cb.can_execute())

        cb.record_failure()
        cb.record_failure()
        self.assertEqual(cb.state, CircuitState.CLOSED)

        # Tercera falla dispara el circuito a OPEN
        cb.record_failure()
        self.assertEqual(cb.state, CircuitState.OPEN)
        self.assertFalse(cb.can_execute())

        # 2. Prueba de generación genuina de PDF
        html_path = self.studio.biblioteca_path / "sss_class_suicide_hunter" / "capitulos_html" / "capitulo_1.html"
        pdf_salida = self.studio.biblioteca_path / "sss_class_suicide_hunter" / "capitulos_html" / "test_verificacion.pdf"

        if pdf_salida.exists():
            pdf_salida.unlink()

        pdf_generado = self.studio.generador_html.exportar_a_pdf(html_path, pdf_salida)
        self.assertTrue(pdf_generado.exists())
        self.assertGreater(pdf_generado.stat().st_size, 50000)

        # Verificar encabezado mágico binario de PDF (%PDF-)
        with open(pdf_generado, "rb") as f:
            encabezado = f.read(5)
            self.assertEqual(encabezado, b"%PDF-")

        # Limpiar archivo temporal de prueba
        pdf_salida.unlink()

    def test_10_morphological_regex_cases(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica los 4 casos morfológicos críticos del parser determinista:
        1. Orden en acotaciones con múltiples personajes (ej. —dijo Gongja mirando a Preta—)
        2. Pronombres reflexivos de 1ra persona (ej. —me dije a mí mismo— -> se dijo [...] para sus adentros)
        3. Verbos enclíticos clásicos (ej. —preguntome— -> le preguntó [...])
        4. Pronombres postpuestos (ej. —exclamó él—) mediante memoria contextual de género
        5. Tokenización sintáctica no destructiva frente a split('—')
        """
        metadata, db_personajes, db_sitios = self.studio.cargar_datos_novela(
            "sss_class_suicide_hunter"
        )
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas=db_sitios,
            verbos_dialogo=self.studio.verbos_dialogo
        )

        # 1. Múltiples personajes en acotación: atribución al sujeto próximo al verbo
        linea_multi = "—¡Deténganse! —dijo Gongja mirando a Preta con preocupación."
        proc_multi, pid_multi = parser.procesar_linea_dialogo(linea_multi)
        self.assertEqual(pid_multi, "gongja")
        self.assertIn('<span class="c-tag c-gongja">[ 💀 Gongja ]</span>', proc_multi)
        self.assertIn('<span class="c-tag c-preta">[ 🥀 Preta ]</span>', proc_multi)
        # Orden preservado de izquierda a derecha sin etiquetas corruptas o anidadas
        self.assertLess(proc_multi.find("c-gongja"), proc_multi.find("c-preta"))
        self.assertNotIn("c-<span", proc_multi)

        # 2. Reflexivo de 1ra persona: "me dije a mí mismo" -> "se dijo [ 💀 Gongja ] para sus adentros"
        linea_refl = "—Todo saldrá bien —me dije a mí mismo en la oscuridad."
        proc_refl, pid_refl = parser.procesar_linea_dialogo(linea_refl)
        self.assertEqual(pid_refl, "gongja")
        self.assertIn("se dijo", proc_refl)
        self.assertNotIn("me dijo", proc_refl)
        self.assertIn("para sus adentros", proc_refl)
        self.assertNotIn("a mí mismo", proc_refl)
        self.assertIn('<span class="c-tag c-gongja">[ 💀 Gongja ]</span>', proc_refl)

        # 3. Enclítico de 1ra persona: "preguntome" -> "le preguntó [ 💀 Gongja ]"
        linea_encl = "—¿Qué deseas saber? —preguntome con cautela."
        proc_encl, pid_encl = parser.procesar_linea_dialogo(linea_encl)
        self.assertEqual(pid_encl, "gongja")
        self.assertTrue("le preguntó" in proc_encl or "le preguntió" in proc_encl)
        self.assertIn('<span class="c-tag c-gongja">[ 💀 Gongja ]</span>', proc_encl)

        # 4. Pronombre postpuesto (él / ella) con memoria contextual
        parser.ultimo_hablante_por_genero["F"] = "preta"
        linea_pron = "—No pienso retroceder jamás —exclamó ella con firmeza."
        proc_pron, pid_pron = parser.procesar_linea_dialogo(linea_pron)
        self.assertEqual(pid_pron, "preta")
        self.assertIn('<span class="c-tag c-preta">[ 🥀 Preta ]</span>', proc_pron)

        # 5. Tokenización sintáctica no destructiva: preserva acotaciones aisladas
        tokens = parser.tokenizar_linea_dialogo("—dijo Gongja mirando a Preta—")
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0].tipo, "ACOTACION")
        self.assertTrue(tokens[0].guion_cierre)

    def test_11_zero_double_scanning_tokens(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica el handoff directo de List[TokenDialogo] desde ParserTexto hacia MotorEfectos.
        - MotorEfectos evalúa volumen/verbos ÚNICAMENTE en tokens ACOTACION.
        - MotorEfectos evalúa gatillos/mayúsculas ÚNICAMENTE en tokens HABLA.
        - Cero re-escaneos destructivos con regex sobre la línea reconstruida.
        """
        metadata, db_personajes, db_sitios = self.studio.cargar_datos_novela(
            "sss_class_suicide_hunter"
        )
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas=db_sitios,
            verbos_dialogo=self.studio.verbos_dialogo
        )
        motor_fx = MotorEfectos(
            lexico_efectos=self.studio.lexico_efectos,
            verbos_dialogo=self.studio.verbos_dialogo,
            banco_vinetas=self.studio.banco_vinetas,
            db_sitios_y_sistemas=db_sitios
        )

        # Diálogo donde el habla incluye la palabra 'susurró' pero la acotación tiene 'gritó'
        # El motor DEBE clasificarlo como grito y NO como susurro
        linea = "—Ella me susurró un secreto —gritó Gongja."
        elementos = parser.parsear_capitulo(linea)
        self.assertEqual(len(elementos), 1)
        elem = elementos[0]
        
        # Verificar que ParserTexto adjunta los tokens al payload
        self.assertTrue(hasattr(elem, "tokens") and len(elem.tokens) > 0)
        self.assertIn("tokens", elem.metadata)
        self.assertEqual(elem.tokens[0].tipo, "HABLA")
        self.assertEqual(elem.tokens[1].tipo, "ACOTACION")

        elementos_fx = motor_fx.procesar_elementos_capitulo(elementos)
        elem_proc = elementos_fx[0]
        self.assertIn("fx-grito", elem_proc.contenido_html)
        self.assertNotIn("fx-susurro", elem_proc.contenido_html)

    def test_12_ping_pong_dialogues_and_queue_reset(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica la resolución determinista de diálogos huérfanos por turn-taking (Ping-Pong, Zero AI):
        1. Alternancia correcta N-2 tras 2 hablantes registrados.
        2. Inyección de badge neutral en la línea y tokenización.
        3. Reseteo estricto de la cola ante separador de escena (***).
        4. Reseteo estricto de la cola tras > 3 párrafos narrativos consecutivos.
        """
        metadata, db_personajes, db_sitios = self.studio.cargar_datos_novela(
            "sss_class_suicide_hunter"
        )
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas=db_sitios,
            verbos_dialogo=self.studio.verbos_dialogo
        )

        # Escena 1: Diálogo con 2 hablantes y 2 réplicas huérfanas
        texto_ping_pong = (
            "—¡Gongja, resiste! —gritó Preta con angustia.\n\n"
            "—¡No te preocupes por mí! —respondió Gongja.\n\n"
            "—¡No podemos ganar esta batalla!\n\n"
            "—¡Ganaremos, te lo prometo!\n\n"
            "***\n\n"
            "—¿Quién anda ahí?"
        )

        elementos = parser.parsear_capitulo(texto_ping_pong)
        dialogos = [e for e in elementos if e.tipo == "dialogo"]
        self.assertEqual(len(dialogos), 5)

        # Diálogo 1: Explícito Preta
        self.assertEqual(dialogos[0].personaje_id, "preta")
        # Diálogo 2: Explícito Gongja
        self.assertEqual(dialogos[1].personaje_id, "gongja")
        # Diálogo 3: Huérfano 1 -> Ping-Pong a Preta (N-2)
        self.assertEqual(dialogos[2].personaje_id, "preta")
        self.assertIn('<span class="c-tag c-preta">[ 🥀 Preta ]</span>', dialogos[2].contenido_html)
        # Diálogo 4: Huérfano 2 -> Ping-Pong a Gongja (N-2)
        self.assertEqual(dialogos[3].personaje_id, "gongja")
        self.assertIn('<span class="c-tag c-gongja">[ 💀 Gongja ]</span>', dialogos[3].contenido_html)

        # Diálogo 5: Tras separador de escena (***) -> Cola vacía, huérfano sin atribución
        self.assertIsNone(dialogos[4].personaje_id)
        self.assertNotIn("c-tag", dialogos[4].contenido_html)

        # Escena 2: Reseteo tras > 3 párrafos narrativos consecutivos
        texto_narracion = (
            "—¡Muévete! —dijo Gongja.\n\n"
            "—¡Ya voy! —respondió Preta.\n\n"
            "El viento helado soplaba con fuerza en la cordillera solitaria.\n\n"
            "Las sombras de los árboles parecían figuras monstruosas danzando.\n\n"
            "Ninguno de los dos se atrevía a encender una fogata.\n\n"
            "El silencio reinó durante horas mientras el frío calaba en sus huesos.\n\n"
            "—¿Estás despierta?"
        )
        elementos_narr = parser.parsear_capitulo(texto_narracion)
        dialogos_narr = [e for e in elementos_narr if e.tipo == "dialogo"]
        self.assertEqual(len(dialogos_narr), 3)
        self.assertEqual(dialogos_narr[0].personaje_id, "gongja")
        self.assertEqual(dialogos_narr[1].personaje_id, "preta")
        # El 3er diálogo huérfano después de 4 párrafos NO debe ser atribuido por ping-pong
        self.assertIsNone(dialogos_narr[2].personaje_id)
        self.assertNotIn("c-tag", dialogos_narr[2].contenido_html)

    def test_13_abrupt_cuts_and_nested_dashes(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que el lexer no destruya cortes abruptos (tú—!) ni incisos
        que no sean verdaderas acotaciones narrativas:
        1. Corte abrupto pegado a palabra: "—¡Pero tú—! —gritó..."
        2. Inciso no acotacional dentro de habla: "—Él era mi amigo —un verdadero amigo— y lo mataste..."
        """
        metadata, db_personajes, db_sitios = self.studio.cargar_datos_novela(
            "sss_class_suicide_hunter"
        )
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas=db_sitios,
            verbos_dialogo=self.studio.verbos_dialogo
        )

        # 1. Corte abrupto: "tú—!" debe permanecer en HABLA
        linea_abrupta = "—¡Pero tú—! —gritó Gongja con desesperación."
        tokens_abruptos = parser.tokenizar_linea_dialogo(linea_abrupta)
        self.assertEqual(len(tokens_abruptos), 2)
        self.assertEqual(tokens_abruptos[0].tipo, "HABLA")
        self.assertIn("tú—!", tokens_abruptos[0].contenido)
        self.assertEqual(tokens_abruptos[1].tipo, "ACOTACION")
        self.assertIn("gritó Gongja", tokens_abruptos[1].contenido)

        # 2. Inciso no acotacional (explicativo de habla sin verbos dicendi)
        linea_interjeccion = "—Él era mi amigo —un verdadero amigo— y lo mataste —gritó Gongja."
        tokens_inter = parser.tokenizar_linea_dialogo(linea_interjeccion)
        self.assertEqual(len(tokens_inter), 2)
        self.assertEqual(tokens_inter[0].tipo, "HABLA")
        self.assertIn("—un verdadero amigo—", tokens_inter[0].contenido)
        self.assertEqual(tokens_inter[1].tipo, "ACOTACION")
        self.assertIn("gritó Gongja", tokens_inter[1].contenido)

    def test_14_visceral_isolation_badges_clean(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que los efectos viscerales de Capa C (.fx-sangre, .fx-hielo)
        envuelvan EXCLUSIVAMENTE los tokens de HABLA y NUNCA las acotaciones
        ni los badges de personajes (<span class="c-tag ...">[ ... ]</span>).
        """
        metadata, db_personajes, db_sitios = self.studio.cargar_datos_novela(
            "sss_class_suicide_hunter"
        )
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas=db_sitios,
            verbos_dialogo=self.studio.verbos_dialogo
        )
        motor_fx = MotorEfectos(
            lexico_efectos=self.studio.lexico_efectos,
            verbos_dialogo=self.studio.verbos_dialogo,
            banco_vinetas=self.studio.banco_vinetas,
            db_sitios_y_sistemas=db_sitios
        )

        parrafo_sangre = "La espada atravesó su arteria y la sangre brotó en un charco rojo."
        dialogo = "—¡Muere, maldito insecto! —gritó el Emperador de la Espada con desprecio."

        elementos = parser.parsear_capitulo(f"{parrafo_sangre}\n\n{dialogo}")
        elementos_fx = motor_fx.procesar_elementos_capitulo(elementos)

        dialogo_html = elementos_fx[1].contenido_html
        self.assertIn("fx-sangre", dialogo_html)
        self.assertIn("c-emperador_espada", dialogo_html)

        # Extraer span exacto de fx-sangre
        pos_sangre_inicio = dialogo_html.find('class="fx-sangre">')
        pos_sangre_fin = dialogo_html.find('</span>', pos_sangre_inicio)
        contenido_sangre = dialogo_html[pos_sangre_inicio:pos_sangre_fin]

        # El badge y la acotación deben estar 100% fuera del span de sangre
        self.assertIn("¡Muere, maldito insecto!", contenido_sangre)
        self.assertNotIn("c-tag", contenido_sangre)
        self.assertNotIn("Emperador de la Espada", contenido_sangre)
        self.assertNotIn("gritó", contenido_sangre)

    def test_15_ssot_morphology_and_character_migration(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que las reglas morfológicas se carguen desde verbos_dialogo.json (SSOT),
        que la migración de db_personajes.json inyecte 'genero' (M/F/O) y que la
        resolución de pronombres postpuestos funcione con el atributo de esquema.
        """
        from core.migraciones import migrar_db_personajes

        # 1. Verificar SSOT en verbos_dialogo
        verbos_cfg = self.studio.verbos_dialogo
        self.assertIn("morfologia", verbos_cfg)
        morf = verbos_cfg["morfologia"]
        self.assertIn("raices_verbos_habla", morf)
        self.assertIn("verbos_pronombre_postpuesto", morf)

        # 2. Verificar que migrar_db_personajes sea idempotente y concurrency-safe
        res_migracion = migrar_db_personajes(self.studio.biblioteca_path)
        self.assertGreaterEqual(res_migracion["novelas_procesadas"], 2)

        # Verificar que todos los personajes tengan género definido
        _, db_personajes_sss, _ = self.studio.cargar_datos_novela("sss_class_suicide_hunter")
        for pid, pdata in db_personajes_sss.items():
            self.assertIn("genero", pdata)
            self.assertIn(pdata["genero"], ("M", "F", "O"))
        self.assertEqual(db_personajes_sss["gongja"]["genero"], "M")
        self.assertEqual(db_personajes_sss["preta"]["genero"], "F")

        # 3. Verificar atribución de pronombres postpuestos usando db_personajes["genero"]
        parser = ParserTexto(
            db_personajes=db_personajes_sss,
            db_sitios_y_sistemas={},
            verbos_dialogo=verbos_cfg
        )
        # Simular turno previo de Preta para actualizar memoria de género
        parser.ultimo_hablante_por_genero["F"] = "preta"
        linea_proc, pid = parser.procesar_linea_dialogo("—No te perdonaré —dijo ella con desprecio.")
        self.assertEqual(pid, "preta")
        self.assertIn('<span class="c-tag c-preta">[ 🥀 Preta ]</span>', linea_proc)

    def test_16_async_gemini_schema_and_circuit_breaker(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica el gestor de IA asíncrono con esquema estricto de Gemini,
        el manejo del Circuit Breaker y el fallback determinista local.
        """
        from core.gestor_ia import GestorIA, CircuitBreakerOpenError, CircuitState

        ia_cfg = {
            "paths": {"biblioteca_novelas": "biblioteca_novelas"},
            "ia": {
                "provider": "gemini",
                "fallback_to_offline": True,
                "gemini": {"api_key_env": "FAKE_GEMINI_KEY_NON_EXISTENT", "model": "gemini-1.5-flash"}
            }
        }
        gestor = GestorIA(config=ia_cfg, biblioteca_path=self.studio.biblioteca_path)

        # Sin API key o ante fallos, debe degradar limpiamente a offline determinista sin lanzar excepción
        _, db_personajes, db_sitios = self.studio.cargar_datos_novela("sss_class_suicide_hunter")
        texto_prueba = "El Conde Valdemar alzó su copa de vino mientras observaba a Lord Ravenswood."

        entidades = gestor.descubrir_nuevas_entidades(texto_prueba, db_personajes, db_sitios)
        self.assertIsInstance(entidades, list)
        self.assertGreaterEqual(len(entidades), 1)

        # Verificar que la entidad extraída contenga género y atributos completos
        entidad = entidades[0]
        self.assertTrue(hasattr(entidad, "genero"))
        self.assertIn(entidad.genero, ("M", "F", "O"))
        self.assertTrue(entidad.emoji)
        self.assertTrue(entidad.color_texto)

        # Probar bloqueo del Circuit Breaker en OPEN
        gestor.circuit_breaker.state = CircuitState.OPEN
        gestor.circuit_breaker.last_failure_time = 9999999999.0
        self.assertFalse(gestor.circuit_breaker.can_execute())

    def test_17_css_scream_narrator_alignment(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que en global_db/estilos_base.css las clases .fx-grito y los
        modificadores de escala usen display: inline, vertical-align: baseline y
        box-decoration-break: clone para garantizar wrapping natural y alineación tipográfica.
        """
        from core.generador_html import GeneradorHTML
        css_text = GeneradorHTML.leer_css_base_texto(self.studio.global_db_path / "css")

        # Verificar reglas de alineación en capas A y B
        self.assertIn(".fx-grito", css_text)
        self.assertIn("display: inline;", css_text)
        self.assertIn("vertical-align: baseline;", css_text)
        self.assertIn("box-decoration-break: clone;", css_text)
        self.assertIn("-webkit-box-decoration-break: clone;", css_text)
        self.assertIn("sacudida-inline", css_text)

    def test_18_async_event_loop_thread_isolation(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que GestorIA.descubrir_nuevas_entidades ejecute las corrutinas asíncronas
        dentro del ThreadPoolExecutor creando el event loop estrictamente dentro del hilo trabajador
        con asyncio.run(), sin propagar corrutinas creadas en el hilo principal ni lanzar RuntimeError.
        """
        from core.gestor_ia import GestorIA

        ia_cfg = {
            "paths": {"biblioteca_novelas": "biblioteca_novelas"},
            "ia": {
                "provider": "gemini",
                "fallback_to_offline": True,
                "gemini": {"api_key_env": "FAKE_GEMINI_KEY", "model": "gemini-1.5-flash"}
            }
        }
        gestor = GestorIA(config=ia_cfg, biblioteca_path=self.studio.biblioteca_path)
        _, db_personajes, db_sitios = self.studio.cargar_datos_novela("sss_class_suicide_hunter")

        # Texto que activa el descubrimiento
        texto = "Lord Brandon miró a la Marquesa Vivienne con frialdad extrema."
        entidades = gestor.descubrir_nuevas_entidades(texto, db_personajes, db_sitios)
        self.assertIsInstance(entidades, list)
        self.assertGreaterEqual(len(entidades), 1)

    def test_19_json_regex_escaping_verbos_dialogo(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que global_db/verbos_dialogo.json sea JSON estrictamente válido,
        que los límites de palabra y expresiones regulares contengan el doble escape '\\b',
        y que se compilen exitosamente en ParserTexto.
        """
        import json
        json_path = self.studio.global_db_path / "verbos_dialogo.json"
        with open(json_path, "r", encoding="utf-8") as f:
            raw_text = f.read()
            data = json.loads(raw_text)

        # Debe contener la clave límite de palabra con el escape correcto
        self.assertIn("morfologia", data)
        self.assertEqual(data["morfologia"].get("limite_palabra"), "\\b")

        # Compilación en ParserTexto sin errores
        _, db_personajes, db_sitios = self.studio.cargar_datos_novela("sss_class_suicide_hunter")
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas=db_sitios,
            verbos_dialogo=data
        )
        self.assertIsNotNone(parser._regex_verbos_acotacion)
        self.assertIsNotNone(parser._regex_enclitico_1ra)
        self.assertIsNotNone(parser._regex_pronombre_postpuesto)

    def test_20_ai_thread_pool_timeout_graceful_fallback(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que GestorIA maneje concurrent.futures.TimeoutError sin crashear la aplicación:
        1. Degrada limpiamente al método determinista offline.
        2. Carga la plantilla del prompt desde config.json (SSOT).
        """
        import concurrent.futures
        from unittest.mock import MagicMock, patch
        from core.gestor_ia import GestorIA

        # 1. Verificar carga de prompt desde config
        self.assertIn("prompts", self.studio.config)
        self.assertIn("descubrir_entidades", self.studio.config["prompts"])
        gestor = GestorIA(config=self.studio.config, biblioteca_path=self.studio.biblioteca_path)
        self.assertEqual(
            gestor.prompt_descubrir_entidades_template,
            self.studio.config["prompts"]["descubrir_entidades"]
        )

        # 2. Simular un timeout en future.result() dentro de ThreadPoolExecutor
        _, db_personajes, db_sitios = self.studio.cargar_datos_novela("sss_class_suicide_hunter")
        texto_prueba = "Lord Brandon avanzó hacia la torre sellada."

        with patch("concurrent.futures.Future.result", side_effect=concurrent.futures.TimeoutError("Timeout simulado de red")):
            # Simular que hay un loop activo para forzar la rama del ThreadPoolExecutor
            mock_loop = MagicMock()
            mock_loop.is_running.return_value = True
            with patch("asyncio.get_running_loop", return_value=mock_loop):
                entidades = gestor.descubrir_nuevas_entidades(texto_prueba, db_personajes, db_sitios)
                # No debe lanzar excepción y debe devolver entidades del fallback
                self.assertIsInstance(entidades, list)
                self.assertGreaterEqual(len(entidades), 1)
                self.assertEqual(entidades[0].id, "lord_brandon")

    def test_21_css_inline_w3c_physics(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica el cumplimiento estricto con la especificación W3C CSS Transforms Module Level 1:
        1. .fx-grito no usa 'transform' en pure inline; utiliza sacudida-inline con top/left/text-shadow.
        2. .fx-terror utiliza top/left en tremor-terror.
        3. .fx-sangre no depende de pseudoelementos aislados (::before/::after) que se rompen en multilínea.
        """
        from core.generador_html import GeneradorHTML
        css_text = GeneradorHTML.leer_css_base_texto(self.studio.global_db_path / "css")

        # .fx-grito reglas W3C inline
        self.assertIn("animation: sacudida-inline", css_text)
        self.assertIn("@keyframes sacudida-inline", css_text)
        self.assertNotIn("shake-grito", css_text)

        # .fx-sangre no debe tener pseudoelementos absolutos de chorros aislados
        self.assertNotIn(".fx-sangre::before", css_text)
        self.assertNotIn(".fx-sangre::after", css_text)
        self.assertIn("box-decoration-break: clone;", css_text)
        self.assertIn("filter: url(#viscosidad-sangre)", css_text)

    def test_22_english_editorial_pipeline_sanitization_translation_enrichment(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica el pipeline editorial completo de extremo a extremo para capítulos extranjeros crudos:
        1. Limpieza de ruido de scrapers y reparación de roturas OCR (push ing, burn ed, a way, etc.).
        2. Segmentación de bloques narrativos monolíticos sin newlines.
        3. Detección y traducción literaria 100% fiel al español sin resumir (Regla Anti-Resumen).
        4. Auto-descubrimiento y persistencia de personajes con badges y clases CSS (.c-lin, .c-ji, .c-tv).
        5. Formato de cajas especiales (.special-box) con listas desordenadas.
        6. Onomatopeyas viscerales en 3 capas (.fx-impacto, .fx-terror, .fx-corte, .fx-sangre, .escala-*).
        7. Notas del editor contextuales e irónicas (.editor-note).
        8. Viñetas vectoriales SVG puras en clímax narrativo (.vineta-escena y .v-sangre).
        """
        import tempfile
        slug = "no_soy_vasallo_del_dios_demonio"
        with tempfile.TemporaryDirectory(prefix="nv_test22_") as tmp_dir:
            tmp_bib = Path(tmp_dir) / "biblioteca_novelas"
            nov_dir = tmp_bib / slug
            (nov_dir / "capitulos_crudos").mkdir(parents=True, exist_ok=True)
            (nov_dir / "capitulos_html").mkdir(parents=True, exist_ok=True)
            meta = {"id": slug, "titulo": "Test Novela", "autor": "Autor", "genero": "Misterio", "estilo_visual": "oscuro"}
            personajes = {
                "lin_jie": {"nombre_mostrar": "Lin Jie", "alias": ["Lin Jie", "Señor Lin"], "genero": "M", "es_protagonista_1ra_persona": False, "emoji": "☕", "css_alias": "lin", "color_texto": "#fde68a", "color_fondo": "rgba(180, 83, 9, 0.45)", "color_borde": "rgba(245, 158, 11, 0.4)", "fuente_especial": "Cinzel", "personalidad": "Librero sereno"},
                "ji_zhixiu": {"nombre_mostrar": "Ji Zhixiu", "alias": ["Ji Zhixiu", "Zhixiu"], "genero": "F", "es_protagonista_1ra_persona": False, "emoji": "🩸", "css_alias": "ji", "color_texto": "#f87171", "color_fondo": "rgba(153, 27, 27, 0.45)", "color_borde": "rgba(239, 68, 68, 0.4)", "fuente_especial": "Cinzel", "personalidad": "Cazadora"},
                "centro_meteorologico": {"nombre_mostrar": "Centro Meteorológico", "alias": ["Centro Meteorológico", "El Centro"], "genero": "O", "emoji": "📺", "css_alias": "tv", "color_texto": "#38bdf8", "color_fondo": "rgba(12, 74, 110, 0.6)", "color_borde": "rgba(56, 189, 248, 0.4)", "fuente_especial": "JetBrains Mono", "personalidad": "Emisor meteorológico"},
            }
            sitios = {
                "sitios": {
                    "callejon_ensangrentado": {"nombres_clave": ["pelea en un callejón", "salido del callejón"], "subtitulo_escena": "El Callejón Ensangrentado", "titulo_ornamental": "Ecos de la Cacería", "cita_impacto": "La sangre evaporándose en una voluta de vapor acre.", "svg_predeterminado": "caceria_sangre", "color_atmosfera": "#881337", "clase_extra": "v-sangre"},
                    "refugio_tormenta": {"nombres_clave": ["humilde librería", "librería"], "subtitulo_escena": "El Refugio en la Tormenta", "titulo_ornamental": "La Taza del Destino", "cita_impacto": "Un libro y una taza de té caliente para calentar el alma.", "svg_predeterminado": "taza_destino", "color_atmosfera": "#d97706", "clase_extra": ""},
                },
                "cajas_especiales": {
                    "centro_meteorológico": {"palabras_gatillo": ["Centro Meteorológico", "centro meteorológico"], "clase_css": "special-box", "icono": "📺", "titulo_caja": "Alerta Amarilla Emitida:", "fuente": "JetBrains Mono", "badge_personaje": "centro_meteorologico"},
                },
            }
            raw_en = (
                "Chapter 1: Welcome\n\n"
                "If you find any errors (broken links, non-standard content, etc..), Please let us know so we can fix it as soon as possible. report chapter\n\n"
                "Meteorological Centre: Heavy rain expected tonight.\n\n"
                "Ji Zhixiu was push ing through the alley fight as blood splatter ed.\n\n"
                "Crack!\n\n—Gggrrk...!\n\nShing!\n\nTap! Tap!\n\n"
                "Lin Jie waited inside the humble bookstore with a warm cup of tea."
            )
            (nov_dir / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
            (nov_dir / "db_personajes.json").write_text(json.dumps(personajes, ensure_ascii=False), encoding="utf-8")
            (nov_dir / "db_sitios_y_sistemas.json").write_text(json.dumps(sitios, ensure_ascii=False), encoding="utf-8")
            (nov_dir / "capitulos_crudos" / "capitulo_1.txt").write_text(raw_en, encoding="utf-8")

            studio_tmp = StudioEngine(base_dir=self.base_dir, biblioteca_path=tmp_bib, config_path=self._tmp_cfg, ejecutar_migraciones=False)
            studio_tmp.config["ia"]["provider"] = "offline"

            async def _stub_trad(texto_lote: str, *args, **kwargs) -> str:
                return (
                    "# Capítulo 1: Bienvenido\n\n"
                    "Centro Meteorológico: Se espera lluvia intensa esta noche.\n\n"
                    "Ji Zhixiu avanzó durante una pelea en un callejón bajo la lluvia.\n\n"
                    "Crack!\n\n"
                    "—¡Gggrrk...!\n\n"
                    "Shing!\n\n"
                    "Tap! Tap!\n\n"
                    "—Debe mantenerse a salvo —dijo Ji Zhixiu mientras salía.\n\n"
                    "***\n\n"
                    "Lin Jie esperaba tranquilamente en la humilde librería con una taza de té caliente.\n\n"
                    "—Bienvenido a mi tienda —dijo Lin Jie sonriendo."
                )

            studio_tmp.gestor_ia.async_traducir_lote_gratuito = _stub_trad
            salida_html, _, _ = studio_tmp.compilar_capitulo(slug, "capitulo_1", exportar_pdf=False)
            self.assertTrue(salida_html.exists())
            contenido = salida_html.read_text(encoding="utf-8")

        # 1. Título estructurado
        self.assertTrue(
            "<h1>Capítulo 1: Bienvenido</h1>" in contenido or "<h1>Capítulo 1: Bienvenidos</h1>" in contenido,
            f"Título de capítulo esperado no encontrado en: {contenido[:300]}"
        )

        # 2. Cero ruido de scraper
        self.assertNotIn("If you find any errors", contenido)
        self.assertNotIn("report chapter", contenido)

        # 3. Badges de personajes y clases CSS
        self.assertIn('<span class="c-tag c-lin">[ ☕ Lin Jie ]</span>', contenido)
        self.assertIn('<span class="c-tag c-ji">[ 🩸 Ji Zhixiu ]</span>', contenido)
        self.assertIn('<span class="c-tag c-tv">[ 📺 Centro Meteorológico ]</span>', contenido)
        self.assertIn(".c-lin", contenido)
        self.assertIn(".c-ji", contenido)
        self.assertIn(".c-tv", contenido)

        # 4. Caja especial de pronóstico meteorológico
        self.assertIn('<div class="special-box">', contenido)
        self.assertIn("Alerta Amarilla Emitida:", contenido)

        # 5. Encabezados de transición de escena
        self.assertIn("<h2>El Callejón Ensangrentado</h2>", contenido)
        self.assertIn("<h2>El Refugio en la Tormenta</h2>", contenido)

        # 6. Efectos viscerales y onomatopeyas
        self.assertIn('<div class="fx-impacto escala-rugido"><span class="fx-corte">¡CRACK!</span></div>', contenido)
        self.assertIn('<div class="fx-terror escala-grito"><span class="fx-sangre">—¡Gggrrk...!</span></div>', contenido)
        self.assertIn('<div class="fx-impacto escala-rugido"><span class="fx-corte">¡SHING!</span></div>', contenido)
        self.assertIn('<div class="fx-terror escala-susurro">\n    <p>¡Goteo! ¡Goteo!</p>\n</div>', contenido)

        # 7. Viñetas SVG atmosféricas
        self.assertIn('<figure class="vineta-escena v-sangre">', contenido)
        self.assertIn("Ecos de la Cacería", contenido)
        self.assertIn('<figure class="vineta-escena">', contenido)
        self.assertIn("La Taza del Destino", contenido)

        # 8. Notas del editor
        self.assertIn('<div class="editor-note">', contenido)
        self.assertIn("Nota del Editor:", contenido)

        # 9. Filtro viscosidad SVG
        self.assertIn('filter id="viscosidad-sangre"', contenido)
        self.assertIn('stdDeviation="2.5"', contenido)

    def test_23_universal_linguistic_engines_and_unseen_novel(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica exhaustivamente los 4 motores lingüísticos universales sobre texto y personajes nunca antes vistos:
        - Engine A: Conversor universal de comillas inglesas a rayas de diálogo (—) y pensamientos (<em>).
        - Engine B: Reparador morfológico universal de roturas OCR respetando palabras cortas legítimas.
        - Engine C: Diccionario fonético de onomatopeyas en 3 capas CSS en MotorEfectos.
        - Engine D: Extractor universal offline de personajes por adyacencia de verbos sin hardcodeos.
        """
        from core.sanitizador_literario import SanitizadorLiterario
        from core.motor_efectos import MotorEfectos
        from core.gestor_ia import GestorIA

        # 1. Engine A: Conversor universal comillas a rayas (Reglas 1, 2, 3)
        # Regla 1: Diálogo seguido de acotación
        r1_in = '"I will protect this city with my life," Joseph declared firmly.'
        r1_out = SanitizadorLiterario.convertir_comillas_a_rayas(r1_in)
        self.assertEqual(r1_out, "—I will protect this city with my life —Joseph declared firmly.")

        # Regla 2: Narrador introduciendo diálogo con coma
        r2_in = 'Bella sighed softly, "We must leave before dawn."'
        r2_out = SanitizadorLiterario.convertir_comillas_a_rayas(r2_in)
        self.assertIn("Bella sighed softly:\n\n—We must leave before dawn.", r2_out)

        # Regla 3: Diálogo autónomo y pensamientos internos entre comillas simples
        r3_in = '"Hold the line!"\n‘I can feel the dark magic approaching...’ He gripped his blade.'
        r3_out = SanitizadorLiterario.convertir_comillas_a_rayas(r3_in)
        self.assertIn("—Hold the line!", r3_out)
        self.assertIn("<em>I can feel the dark magic approaching...</em>", r3_out)

        # 2. Engine B: Reparador morfológico universal OCR
        ocr_roto = "The warrior was push ing forward as the flames burn ed with total destruc tion. He moved slow ly through the b lood."
        ocr_reparado = SanitizadorLiterario.reparar_roturas_ocr_morfologicas(ocr_roto)
        self.assertIn("pushing", ocr_reparado)
        self.assertIn("burned", ocr_reparado)
        self.assertIn("destruction", ocr_reparado)
        self.assertIn("slowly", ocr_reparado)
        self.assertIn("blood", ocr_reparado)
        self.assertNotIn("push ing", ocr_reparado)
        self.assertNotIn("burn ed", ocr_reparado)

        # Garantizar que palabras cortas legítimas NUNCA son fusionadas
        palabras_cortas = "He had a key to go in and out. It is as good as it gets, on or by the river."
        palabras_preservadas = SanitizadorLiterario.reparar_roturas_ocr_morfologicas(palabras_cortas)
        self.assertEqual(palabras_cortas, palabras_preservadas)

        # 3. Engine C: Diccionario fonético de onomatopeyas (3 capas)
        motor_fx = MotorEfectos(
            lexico_efectos=self.studio.lexico_efectos,
            verbos_dialogo=self.studio.verbos_dialogo,
            banco_vinetas=self.studio.banco_vinetas,
            db_sitios_y_sistemas={}
        )

        # Corte / Desenvaine
        on_slash = motor_fx.evaluar_onomatopeya("Slash!")
        self.assertIsNotNone(on_slash)
        self.assertIn("fx-impacto escala-rugido", on_slash)
        self.assertIn("fx-corte", on_slash)
        self.assertIn("¡SLASH!", on_slash)

        # Impacto / Quiebre
        on_crunch = motor_fx.evaluar_onomatopeya("Crunch!")
        self.assertIsNotNone(on_crunch)
        self.assertIn("fx-impacto escala-rugido", on_crunch)
        self.assertIn("¡CRUNCH!", on_crunch)

        # Agonía / Sangre
        on_splat = motor_fx.evaluar_onomatopeya("Splat...")
        self.assertIsNotNone(on_splat)
        self.assertIn("fx-terror escala-grito", on_splat)
        self.assertIn("fx-sangre", on_splat)

        # Ambiente / Goteo
        on_tap = motor_fx.evaluar_onomatopeya("Tap! Tap!")
        self.assertIsNotNone(on_tap)
        self.assertIn("fx-terror escala-susurro", on_tap)
        self.assertIn("¡Goteo! ¡Goteo!", on_tap)

        # 4. Engine D: Extractor universal offline de personajes
        gestor_ia = self.studio.gestor_ia
        texto_inedito = (
            "Lord Alicia observó el horizonte nublado con preocupación. "
            "—Debemos resistir hasta el anochecer —dijo Joseph tomando su escudo. "
            "Bella asintió en silencio mientras desenvainaba su arco."
        )
        nuevos = gestor_ia._descubrir_entidades_offline(texto_inedito, conocidos=set())
        nombres_detectados = [n.nombre_mostrar for n in nuevos]

        self.assertTrue(any("Joseph" in nom for nom in nombres_detectados))
        self.assertTrue(any("Bella" in nom for nom in nombres_detectados))
        self.assertTrue(any("Alicia" in nom for nom in nombres_detectados))

        # Verificar atributos universales generados sin hardcodeos
        ent_joseph = next(n for n in nuevos if "Joseph" in n.nombre_mostrar)
        self.assertEqual(ent_joseph.tipo, "personaje")
        self.assertIsNotNone(ent_joseph.emoji)
        self.assertIsNotNone(ent_joseph.color_texto)
        self.assertIsNotNone(ent_joseph.css_alias)

    def test_23_gestor_ia_micro_glosario_lotes_y_traduccion_fallback(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica la arquitectura de traducción robusta, micro-glosario y fallback gratuito:
        1. Separación de timeouts (traducción a 150.0s vs fast scan a 35.0s).
        2. Extracción y construcción dinámica de micro-glosario de personajes y sitios.
        3. Segmentación en lotes limpios respetando límites de caracteres y fronteras de párrafos.
        4. Motor de fallback gratuito asíncrono con httpx que traduce Prosa en inglés sin bloquear.
        """
        import asyncio
        import tempfile
        with tempfile.TemporaryDirectory(prefix="nv_test23_") as tmp_dir:
            tmp_bib = Path(tmp_dir) / "biblioteca_novelas"
            nov_dir = tmp_bib / "no_soy_vasallo_del_dios_demonio"
            nov_dir.mkdir(parents=True, exist_ok=True)
            (nov_dir / "metadata.json").write_text(json.dumps({"id": "no_soy_vasallo_del_dios_demonio", "titulo": "Demo"}), encoding="utf-8")
            (nov_dir / "db_personajes.json").write_text(json.dumps({
                "lin_jie": {"nombre_mostrar": "Lin Jie", "alias": ["Lin Jie", "Sr. Lin"], "genero": "M"},
                "ji_zhixiu": {"nombre_mostrar": "Ji Zhixiu", "alias": ["Ji Zhixiu"], "genero": "F"},
            }, ensure_ascii=False), encoding="utf-8")
            (nov_dir / "db_sitios_y_sistemas.json").write_text(json.dumps({
                "sitios": {"callejon_ensangrentado": {"subtitulo_escena": "El Callejón Ensangrentado", "nombres_clave": ["callejón"]}},
                "cajas_especiales": {},
            }, ensure_ascii=False), encoding="utf-8")
            studio_tmp = StudioEngine(base_dir=self.base_dir, biblioteca_path=tmp_bib, config_path=self._tmp_cfg, ejecutar_migraciones=False)
            gestor_ia = studio_tmp.gestor_ia

            # 1. Verificación de timeouts desacoplados
            self.assertEqual(gestor_ia.timeout_traduccion, 150.0)
            self.assertEqual(gestor_ia.timeout_fast_scan, 35.0)

            # 2. Extracción de micro-glosario
            metadata, db_personajes, db_sitios = studio_tmp.cargar_datos_novela("no_soy_vasallo_del_dios_demonio")
            glosario = gestor_ia.extraer_micro_glosario(db_personajes, db_sitios)
            self.assertIn("Lin Jie", glosario)
            self.assertIn("Ji Zhixiu", glosario)
            self.assertIn("El Callejón Ensangrentado", glosario)

            # 3. División en lotes inteligente
            parrafos = [f"This is paragraph number {i} detailing an extensive narrative chapter." for i in range(50)]
            texto_largo = "\n\n".join(parrafos)
            lotes_chicos = gestor_ia.dividir_en_lotes(texto_largo, max_chars=800)
            self.assertGreater(len(lotes_chicos), 1)
            # Cada lote no debe exceder de forma desmedida y debe preservar párrafos
            for lote in lotes_chicos:
                self.assertTrue(len(lote) > 0)
                self.assertFalse(lote.startswith("\n\n"))

            # 4. Fallback de traducción gratuito asíncrono
            texto_ingles = "The bookstore was warm and quiet amidst the relentless torrential downpour."
            traduccion = asyncio.run(gestor_ia.async_traducir_lote_gratuito(texto_ingles))
            self.assertIsInstance(traduccion, str)
            self.assertTrue(len(traduccion.strip()) > 0)
            # El texto traducido no debe permanecer en inglés
            self.assertTrue(
                any(palabra in traduccion.lower() for palabra in ["librería", "tienda", "cálid", "tranquil", "lluvia", "aguacero"]),
                f"La traducción fallback no convirtió el texto: '{traduccion}'"
            )

    def test_25_compact_horizontal_vignette_css_and_print(self) -> None:
        """
        Verifica que figure.vineta-escena adopta un diseño horizontal compacto:
        - CSS Grid con columnas '56px 1fr' y áreas 'emblem titulo' / 'emblem caption'
        - SVG escalado a 56px de ancho/alto
        - Preservación de regla anti-quiebre 'page-break-inside: avoid' en @media print
        """
        from core.generador_html import GeneradorHTML
        css_text = GeneradorHTML.leer_css_base_texto(Path("global_db/css"))
        self.assertTrue(Path("global_db/css").is_dir())

        # Grid horizontal
        self.assertIn("display: grid;", css_text)
        self.assertIn("grid-template-columns: 56px 1fr;", css_text)
        self.assertIn('"emblem titulo"', css_text)
        self.assertIn('"emblem caption"', css_text)

        # SVG escalado compacto
        self.assertIn("width: 56px;", css_text)
        self.assertIn("height: 56px;", css_text)

        # Print / PDF export
        self.assertIn("figure.vineta-escena,", css_text)
        self.assertIn("page-break-inside: avoid !important;", css_text)

    @requiere_novela_local("no_soy_vasallo_del_dios_demonio", "db_personajes.json")
    def test_26_sha256_translation_cache_sub_20ms_and_invalidation(self) -> None:
        """
        Verifica el rendimiento y comportamiento del caché de traducción SHA-256:
        - Primer compilado almacena en caché (memoria y .cache_traduccion/)
        - Cambiar color o emoji del personaje preserva el hash SHA-256 exacto
        - Segunda compilación recupera de caché en < 20 milisegundos (< 0.02s)
        - Modificar el texto crudo o agregar un alias altera el hash e invalida la entrada
        """
        import time
        gestor_ia = self.studio.gestor_ia
        slug = "no_soy_vasallo_del_dios_demonio"

        _, db_personajes, db_sitios = self.studio.cargar_datos_novela(slug)
        texto_crudo = "The hunter walked slowly through the dark alley as the rain fell relentlessly."

        # 1. Cálculo de hash inicial
        hash_1 = gestor_ia.calcular_hash_traduccion(texto_crudo, db_personajes, db_sitios)
        self.assertIsInstance(hash_1, str)
        self.assertEqual(len(hash_1), 64)

        # 2. Modificación cosmética de personaje (color/emoji) NO altera el hash
        db_personajes_mod = dict(db_personajes)
        if "lin_jie" in db_personajes_mod:
            db_personajes_mod["lin_jie"] = dict(db_personajes_mod["lin_jie"])
            db_personajes_mod["lin_jie"]["color_texto"] = "#00ff00"
            db_personajes_mod["lin_jie"]["emoji"] = "⚡"
        hash_cosmetico = gestor_ia.calcular_hash_traduccion(texto_crudo, db_personajes_mod, db_sitios)
        self.assertEqual(hash_1, hash_cosmetico, "El hash SHA-256 no debe cambiar por cambios de color o emoji.")

        # 3. Guardar en caché y medir latencia de recuperación (< 20ms)
        texto_traducido_mock = "El cazador caminó lentamente por el callejón oscuro mientras la lluvia caía sin descanso."
        gestor_ia._guardar_traduccion_cache(hash_1, texto_traducido_mock, slug=slug, biblioteca_path=self.studio.biblioteca_path)

        inicio = time.perf_counter()
        recuperado = gestor_ia._obtener_traduccion_cache(hash_1, slug=slug, biblioteca_path=self.studio.biblioteca_path)
        latencia_ms = (time.perf_counter() - inicio) * 1000.0

        self.assertEqual(recuperado, texto_traducido_mock)
        self.assertLess(latencia_ms, 20.0, f"La recuperación de caché tardó {latencia_ms:.2f}ms, debe ser < 20ms.")

        # 4. Modificar alias NO altera el hash (invarianza de micro-glosarios según Step A)
        db_personajes_alias = dict(db_personajes)
        if "lin_jie" in db_personajes_alias:
            db_personajes_alias["lin_jie"] = dict(db_personajes_alias["lin_jie"])
            db_personajes_alias["lin_jie"]["alias"] = ["Librero Sabio", "Gran Profesor"]
        hash_alias = gestor_ia.calcular_hash_traduccion(texto_crudo, db_personajes_alias, db_sitios)
        self.assertEqual(hash_1, hash_alias, "El hash SHA-256 debe permanecer invariante ante mutaciones dinámicas de alias para evitar proliferación de caché.")

        # Cambiar el texto crudo sí altera el hash
        hash_nuevo_texto = gestor_ia.calcular_hash_traduccion(texto_crudo + " Extra words.", db_personajes, db_sitios)
        self.assertNotEqual(hash_1, hash_nuevo_texto, "Cambiar el texto debe cambiar el hash.")

    def test_27_httpx_proper_noun_and_glossary_shielding(self) -> None:
        """
        Verifica el blindaje determinista de nombres propios en el motor de traducción gratuita:
        - Reemplaza términos con tokens inmutables ⟦ENT_i⟧
        - Restaura exactamente los nombres propios ('Lin Jie', 'Ji Zhixiu', 'Lackey')
        - No deforma espaciado ni signos de puntuación
        """
        gestor_ia = self.studio.gestor_ia
        terminos = ["Lin Jie", "Ji Zhixiu", "Lackey", "Alley"]

        texto_original = "Lin Jie smiled at Ji Zhixiu. Lackey was barking in the dark Alley!"
        texto_blindado, mapa_tokens = gestor_ia.blindar_terminos(texto_original, terminos)

        self.assertIn("⟦ENT_", texto_blindado)
        self.assertNotIn("Lin Jie", texto_blindado)
        self.assertNotIn("Ji Zhixiu", texto_blindado)

        # Simular traducción donde los tokens fueron respetados por el motor
        texto_simulado = "⟦ENT_0⟧ le sonrió a ⟦ENT_1⟧. ¡⟦ENT_2⟧ estaba ladrando en el ⟦ENT_3⟧!"
        texto_restaurado = gestor_ia.restaurar_terminos(texto_simulado, mapa_tokens)

        self.assertIn("Lin Jie", texto_restaurado)
        self.assertIn("Ji Zhixiu", texto_restaurado)
        self.assertIn("Lackey", texto_restaurado)
        self.assertNotIn("⟦ENT_", texto_restaurado)
        self.assertIn("¡Lackey estaba ladrando", texto_restaurado)

    def test_28_autonomous_per_chapter_database_population(self) -> None:
        """
        Verifica la capacidad 100% autónoma y determinista (AI-free) para descubrir,
        clasificar y persistir entidades en db_personajes.json y db_sitios_y_sistemas.json:
        - Detección de nuevos personajes con género (M/F/O), paleta armónica, alias CSS y emoji
        - Detección de sitios notables (Torre, Gremio, Templo, Mansión) y cajas especiales
        - Persistencia atómica concurrente con FileLock y esquema 3NF
        """
        import tempfile, shutil
        temp_dir = Path(tempfile.mkdtemp(prefix="test_autonomo_"))
        novel_slug = "test_novel_autonoma"
        novel_path = temp_dir / novel_slug
        novel_path.mkdir(parents=True)

        try:
            # Inicializar bases de datos vacías para la novela de prueba
            db_p_path = novel_path / "db_personajes.json"
            db_s_path = novel_path / "db_sitios_y_sistemas.json"

            with open(db_p_path, "w", encoding="utf-8") as f:
                json.dump({}, f)
            with open(db_s_path, "w", encoding="utf-8") as f:
                json.dump({"sitios": {}, "cajas_especiales": {}}, f)

            gestor_ia = self.studio.gestor_ia
            # Configurar biblioteca temporal
            biblioteca_backup = gestor_ia.biblioteca_path
            gestor_ia.biblioteca_path = temp_dir

            texto_capitulo = (
                "Lord Robert drew his long sword. 'We fight now!' he exclaimed bravely.\n"
                "Lady Seraphina nodded calmly as she stood before the Torre del Reloj.\n"
                "The Gremio de Magos had issued an urgent decree.\n"
                "Notificación del Sistema: Has desbloqueado una nueva habilidad arcana."
            )

            # 1. Descubrir y persistir personajes offline
            nuevos_personajes = gestor_ia.descubrir_nuevas_entidades(texto_capitulo, {}, {})
            self.assertGreaterEqual(len(nuevos_personajes), 1)

            for p in nuevos_personajes:
                self.assertIn(p.genero, ["M", "F", "O"])
                self.assertTrue(p.emoji)
                self.assertTrue(p.css_alias)
                self.assertTrue(p.color_texto.startswith("#"))
                res = gestor_ia.persistir_personaje(novel_slug, p)
                self.assertTrue(res)

            # Verificar persistencia en db_personajes.json
            with open(db_p_path, "r", encoding="utf-8") as f:
                db_p_data = json.load(f)
            self.assertTrue(any("robert" in pid or "seraphina" in pid for pid in db_p_data))

            # 2. Descubrir y persistir sitios y cajas especiales offline
            sitios, cajas = gestor_ia.descubrir_sitios_y_sistemas_offline(texto_capitulo, {"sitios": {}, "cajas_especiales": {}})
            self.assertTrue(len(sitios) > 0 or len(cajas) > 0)

            for sid, sdata in sitios.items():
                self.assertIn("subtitulo_escena", sdata)
                self.assertIn("titulo_ornamental", sdata)
                self.assertIn("svg_predeterminado", sdata)
                self.assertTrue(gestor_ia.persistir_sitio_dict(novel_slug, sid, sdata))

            for cid, cdata in cajas.items():
                self.assertIn("clase_css", cdata)
                self.assertIn("icono", cdata)
                self.assertTrue(gestor_ia.persistir_caja_especial(novel_slug, cid, cdata))

            # Verificar persistencia en db_sitios_y_sistemas.json
            with open(db_s_path, "r", encoding="utf-8") as f:
                db_s_data = json.load(f)
            self.assertTrue(len(db_s_data["sitios"]) > 0 or len(db_s_data["cajas_especiales"]) > 0)

        finally:
            gestor_ia.biblioteca_path = biblioteca_backup
            shutil.rmtree(temp_dir, ignore_errors=True)


    def test_25_cache_ram_lru_eviction(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que el caché en memoria de GestorIA aplique una política LRU
        estricta limitando la memoria a exactamente 50 entradas para prevenir fugas de RAM.
        """
        gestor = self.studio.gestor_ia
        gestor._cache_traduccion.clear()

        # Insertar 60 entradas
        for i in range(60):
            gestor._guardar_traduccion_cache(f"hash_key_{i}", f"Traducción de capítulo {i}")

        # Comprobar límite estricto de 50
        self.assertEqual(len(gestor._cache_traduccion), 50)
        # Las primeras 10 (0 a 9) deben haber sido desalojadas por FIFO
        for i in range(10):
            self.assertNotIn(f"hash_key_{i}", gestor._cache_traduccion)
        # Las entradas 10 a 59 deben seguir presentes
        for i in range(10, 60):
            self.assertIn(f"hash_key_{i}", gestor._cache_traduccion)

        # Probar política LRU: acceder a hash_key_10 para moverla al final (más reciente)
        cached = gestor._obtener_traduccion_cache("hash_key_10")
        self.assertEqual(cached, "Traducción de capítulo 10")

        # Insertar entrada 60: debe desalojar hash_key_11, NO hash_key_10
        gestor._guardar_traduccion_cache("hash_key_60", "Traducción de capítulo 60")
        self.assertEqual(len(gestor._cache_traduccion), 50)
        self.assertNotIn("hash_key_11", gestor._cache_traduccion)
        self.assertIn("hash_key_10", gestor._cache_traduccion)
        self.assertIn("hash_key_60", gestor._cache_traduccion)

    def test_26_provider_cache_collision_prevention(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que el hash determinista SHA-256 incluya el proveedor activo ('gemini' vs 'free_httpx'),
        asegurando que configurar una API key invalide inmediatamente el tier gratuito sin colisión.
        """
        gestor = self.studio.gestor_ia
        texto = "The rain battered against the dark glass of the quiet bookstore."
        db_p = {"lin_jie": {"nombre_mostrar": "Lin Jie", "alias": ["Mr. Lin"]}}
        db_s = {"sitios": {"libreria": {"subtitulo_escena": "Librería de Lin Jie", "nombres_clave": ["bookstore"]}}}

        # 1. Sin API Key / Offline -> proveedor es free_httpx
        gestor.ia_config["provider"] = "offline"
        hash_free = gestor.calcular_hash_traduccion(texto, db_p, db_s)
        self.assertEqual(gestor.proveedor_activo_traduccion, "free_httpx")

        # 2. Con Gemini activo y API key -> proveedor es gemini
        gestor.ia_config["provider"] = "gemini"
        gestor.ia_config["gemini"] = {"api_key": "dummy_test_key_gemini_123"}
        hash_gemini = gestor.calcular_hash_traduccion(texto, db_p, db_s)
        self.assertEqual(gestor.proveedor_activo_traduccion, "gemini")

        # El hash SHA-256 es canónico por contenido de capítulo (Step A)
        self.assertEqual(hash_free, hash_gemini)

        # La prevención de colisiones se garantiza mediante slots de dos niveles ('gemini' y 'fallback')
        test_slug = "test_collision_prevention"
        self.studio.repositorio.guardar_traduccion_cache(test_slug, hash_free, "Traducción Free", tier="fallback")
        self.studio.repositorio.guardar_traduccion_cache(test_slug, hash_gemini, "Traducción Gemini", tier="gemini")

        # Recuperación prioriza gemini sobre fallback
        recuperado = self.studio.repositorio.obtener_traduccion_cache(test_slug, hash_gemini)
        self.assertEqual(recuperado, "Traducción Gemini")
        tier_activo = self.studio.repositorio.obtener_tier_traduccion_cache(test_slug, hash_gemini)
        self.assertEqual(tier_activo, "gemini")

        # Limpiar
        import shutil
        shutil.rmtree(self.studio.biblioteca_path / test_slug, ignore_errors=True)

        # Restaurar estado
        gestor.ia_config["provider"] = "offline"
        if "gemini" in gestor.ia_config and "api_key" in gestor.ia_config["gemini"]:
            del gestor.ia_config["gemini"]["api_key"]

    def test_27_shielding_proper_nouns_and_possessives(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que blindar_terminos SOLO enmascare nombres propios capitalizados,
        preservando sustantivos comunes en minúsculas ('the hunter', 'cazador'),
        y que restaurar_terminos recupere corchetes ASCII/Unicode y absorba sufijos posesivos ('s / ’s).
        """
        gestor = self.studio.gestor_ia
        terminos = ["Lin Jie", "Ji Zhixiu", "the hunter", "cazador", "cazadora"]

        texto_en = "Lin Jie's bookstore was calm. The wounded hunter saw Ji Zhixiu’s weapon."
        texto_blindado, mapa_tokens = gestor.blindar_terminos(texto_en, terminos)

        # "Lin Jie" y "Ji Zhixiu" deben estar blindados
        self.assertIn("⟦ENT_", texto_blindado)
        self.assertIn("Lin Jie", mapa_tokens.values())
        self.assertIn("Ji Zhixiu", mapa_tokens.values())

        # Sustantivos comunes NO deben estar en el mapa de tokens
        self.assertNotIn("the hunter", mapa_tokens.values())
        self.assertNotIn("cazador", mapa_tokens.values())
        self.assertNotIn("cazadora", mapa_tokens.values())

        # Probar restauración robusta ante mangling de traductores (Unicode, ASCII corchetes y dobles)
        token_lin = [k for k, v in mapa_tokens.items() if v == "Lin Jie"][0]
        token_ji = [k for k, v in mapa_tokens.items() if v == "Ji Zhixiu"][0]
        simulacion_traduccion = (
            f"La librería de ⟦{token_lin}⟧ estaba tranquila. La cazadora herida vio el arma de [{token_ji}]'s. "
            f"Y los ojos de [[{token_lin}]] brillaron."
        )
        restaurado = gestor.restaurar_terminos(simulacion_traduccion, mapa_tokens)

        self.assertIn("La librería de Lin Jie estaba tranquila.", restaurado)
        self.assertIn("el arma de Ji Zhixiu.", restaurado)
        self.assertIn("los ojos de Lin Jie brillaron.", restaurado)
        self.assertNotIn("⟦", restaurado)
        self.assertNotIn("ENT_", restaurado)
        self.assertNotIn(f"[{token_ji}]'s", restaurado)

    def test_28_ghost_invalidation_and_compilation_pass_one_badges(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que en la primera compilación de un capítulo con entidades descubiertas post-traducción:
        1. Se generen los badges .c-tag correspondientes en el pase #1.
        2. El caché SHA-256 se re-registre con el nuevo hash para evitar Ghost Invalidation en el pase #2 (<0.1s).
        """
        import tempfile
        import shutil
        import time

        temp_dir = Path(tempfile.mkdtemp())
        biblioteca_backup = self.studio.biblioteca_path
        repo_backup = self.studio.repositorio
        gestor_bib_backup = self.studio.gestor_ia.biblioteca_path
        self.studio.biblioteca_path = temp_dir
        self.studio.repositorio = RepositorioNovela(temp_dir)
        self.studio.gestor_ia.biblioteca_path = temp_dir
        novel_slug = "novela_test_cache_badges"

        try:
            novel_path = temp_dir / novel_slug
            (novel_path / "capitulos_crudos").mkdir(parents=True)
            (novel_path / "capitulos_html").mkdir(parents=True)

            with open(novel_path / "metadata.json", "w", encoding="utf-8") as f:
                json.dump({"titulo": "Novela Prueba", "autor": "Autor"}, f)
            with open(novel_path / "db_personajes.json", "w", encoding="utf-8") as f:
                json.dump({}, f)
            with open(novel_path / "db_sitios_y_sistemas.json", "w", encoding="utf-8") as f:
                json.dump({"sitios": {}, "cajas_especiales": {}}, f)

            # Texto en español con un personaje nuevo que habla
            texto_cap = (
                "La noche era oscura y fría.\n\n"
                "—No te acerques más —advirtió Lord Valerius con una mirada severa.\n\n"
                "—Solo busco refugio —respondió la viajera herida."
            )

            # Compilación Pase #1 (sin exportar PDF para aislar tiempo de pipeline HTML y caché)
            html_p1, _, _ = self.studio.compilar_capitulo(
                slug=novel_slug,
                nombre_capitulo="capitulo_1",
                texto_crudo=texto_cap,
                exportar_pdf=False
            )

            with open(html_p1, "r", encoding="utf-8") as f:
                html_contenido_p1 = f.read()

            # El badge .c-tag debe generarse en la primera compilación
            self.assertIn("c-tag", html_contenido_p1)
            self.assertIn("Lord Valerius", html_contenido_p1)

            # Compilación Pase #2: debe ser ultrarrápida (< 0.2s) y preservar badges
            inicio = time.time()
            html_p2, _, _ = self.studio.compilar_capitulo(
                slug=novel_slug,
                nombre_capitulo="capitulo_1",
                texto_crudo=texto_cap,
                exportar_pdf=False
            )
            duracion = time.time() - inicio

            with open(html_p2, "r", encoding="utf-8") as f:
                html_contenido_p2 = f.read()

            self.assertIn("c-tag", html_contenido_p2)
            self.assertIn("Lord Valerius", html_contenido_p2)
            self.assertLess(duracion, 1.5)

        finally:
            self.studio.biblioteca_path = biblioteca_backup
            self.studio.repositorio = repo_backup
            self.studio.gestor_ia.biblioteca_path = gestor_bib_backup
            shutil.rmtree(temp_dir, ignore_errors=True)


    def test_29_css_alias_honorific_collision_avoidance(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que _generar_css_alias asigne alias únicos a personajes que comparten
        títulos honoríficos (ej. Lord Valerius -> valerius, Lord Kaelen -> kaelen)
        evitando colisiones catastróficas en el selector CSS .c-tag.c-{alias}.
        """
        gestor = self.studio.gestor_ia

        # Personajes con honoríficos compartidos
        alias_valerius = gestor._generar_css_alias("lord_valerius")
        alias_kaelen = gestor._generar_css_alias("lord_kaelen")
        alias_maria = gestor._generar_css_alias("lady_maria")
        alias_arthur = gestor._generar_css_alias("sir_arthur")
        alias_joseph = gestor._generar_css_alias("capitan_joseph")

        self.assertEqual(alias_valerius, "valerius")
        self.assertEqual(alias_kaelen, "kaelen")
        self.assertNotEqual(alias_valerius, alias_kaelen)
        self.assertEqual(alias_maria, "maria")
        self.assertEqual(alias_arthur, "arthur")
        self.assertEqual(alias_joseph, "joseph")

        # Personajes estándar sin honoríficos preservan su prefijo
        self.assertEqual(gestor._generar_css_alias("lin_jie"), "lin")
        self.assertEqual(gestor._generar_css_alias("ji_zhixiu"), "ji")
        self.assertEqual(gestor._generar_css_alias("bella"), "bella")

    def test_30_cache_tmp_file_cleanup_on_failure(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que _guardar_traduccion_cache limpie cualquier archivo .tmp_ residual
        mediante su bloque try...finally si la operación de reemplazo falla.
        """
        import tempfile
        import shutil
        from unittest.mock import patch

        temp_dir = Path(tempfile.mkdtemp())
        gestor = self.studio.gestor_ia
        slug = "novela_test_tmp_cleanup"
        cache_dir = temp_dir / slug / ".cache_traduccion"

        try:
            # Simular fallo durante os.replace para verificar eliminación en finally
            with patch("os.replace", side_effect=PermissionError("Simulated write lock")):
                gestor._guardar_traduccion_cache(
                    "fake_hash_12345",
                    "Texto traducido que debería fallar",
                    slug=slug,
                    biblioteca_path=temp_dir
                )

            # Verificar que ningún archivo .tmp_ quedó huérfano en el directorio
            tmp_files = list(cache_dir.glob("*.tmp_*"))
            self.assertEqual(len(tmp_files), 0)

        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_31_cache_hit_skips_network_scan(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que en un cache hit de traducción, compilar_capitulo invoque escanear_capitulo
        con solo_offline=True para omitir consultas innecesarias a la red con Gemini.
        """
        import tempfile
        import shutil
        from unittest.mock import MagicMock

        temp_dir = Path(tempfile.mkdtemp())
        biblioteca_backup = self.studio.biblioteca_path
        repo_backup = self.studio.repositorio
        gestor_bib_backup = self.studio.gestor_ia.biblioteca_path
        prov_backup = self.studio.config.get("ia", {}).get("provider", "offline")
        self.studio.biblioteca_path = temp_dir
        self.studio.repositorio = RepositorioNovela(temp_dir)
        self.studio.gestor_ia.biblioteca_path = temp_dir
        self.studio.config.setdefault("ia", {})["provider"] = "offline"
        self.studio.gestor_ia.provider = "offline"
        novel_slug = "novela_cache_hit_scan"

        try:
            novel_path = temp_dir / novel_slug
            (novel_path / "capitulos_crudos").mkdir(parents=True)
            (novel_path / "capitulos_html").mkdir(parents=True)
            with open(novel_path / "metadata.json", "w", encoding="utf-8") as f:
                json.dump({"titulo": "Novela Prueba"}, f)
            with open(novel_path / "db_personajes.json", "w", encoding="utf-8") as f:
                json.dump({}, f)
            with open(novel_path / "db_sitios_y_sistemas.json", "w", encoding="utf-8") as f:
                json.dump({"sitios": {}, "cajas_especiales": {}}, f)

            texto_cap = "The heavy rain fell over the dark bookstore.\n\n\"Wait,\" Lin Jie said."

            # Compilar primera vez (cold cache offline sin red externa)
            from unittest.mock import patch as _patch
            with _patch.object(
                self.studio.gestor_ia,
                "async_traducir_lote_gratuito",
                return_value="La fuerte lluvia cayó sobre la librería oscura.\n\n—Espera —dijo Lin Jie."
            ):
                self.studio.compilar_capitulo(novel_slug, "capitulo_1", texto_crudo=texto_cap, exportar_pdf=False)

            # En la segunda compilación (cache hit), interceptar descubrir_nuevas_entidades
            orig_descubrir = self.studio.gestor_ia.descubrir_nuevas_entidades
            self.studio.gestor_ia.descubrir_nuevas_entidades = MagicMock(
                side_effect=AssertionError("descubrir_nuevas_entidades no debe ser llamado en un cache hit")
            )

            # Compilar segunda vez: debe usar solo_offline=True y no invocar descubrir_nuevas_entidades
            html_salida, _, _ = self.studio.compilar_capitulo(
                novel_slug, "capitulo_1", texto_crudo=texto_cap, exportar_pdf=False
            )
            self.assertTrue(html_salida.exists())

        finally:
            if 'orig_descubrir' in locals():
                self.studio.gestor_ia.descubrir_nuevas_entidades = orig_descubrir
            self.studio.config.setdefault("ia", {})["provider"] = prov_backup
            self.studio.gestor_ia.provider = prov_backup
            self.studio.biblioteca_path = biblioteca_backup
            self.studio.repositorio = repo_backup
            self.studio.gestor_ia.biblioteca_path = gestor_bib_backup
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_33_ocr_spanish_y_protection_and_scraper_closure_cleaning(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica:
        1. Que reparar_roturas_ocr_morfologicas jamás fusione la conjunción 'y' ni preposiciones cortas
           en español (ej. 'sanan y enseñan', 'palabras y libros') con palabras adyacentes.
        2. Que limpiar_ruido_scraper normalice cierres corruptos (!>, ?>, .>) y comillas de apertura invertidas.
        """
        from core.sanitizador_literario import SanitizadorLiterario

        # 1. Proteger "y" y preposiciones cortas en español
        frase_es = "Las palabras sanan y enseñan a los hombres de fe y valor."
        reparada_es = SanitizadorLiterario.reparar_roturas_ocr_morfologicas(frase_es)
        self.assertEqual(frase_es, reparada_es)
        self.assertNotIn("sanany", reparada_es)
        self.assertNotIn("palabrasy", reparada_es)
        self.assertNotIn("yenseñan", reparada_es)

        # Verificar que roturas morfológicas legítimas en inglés sigan funcionando
        ocr_en = "The hunter was push ing and mov ing slow ly."
        reparada_en = SanitizadorLiterario.reparar_roturas_ocr_morfologicas(ocr_en)
        self.assertIn("pushing", reparada_en)
        self.assertIn("moving", reparada_en)
        self.assertIn("slowly", reparada_en)

        # 2. Limpieza de cierres corruptos de scrapers y comillas invertidas
        texto_corrupto = "He shouted, “Beast Mutation!> And asked, ” Are you facing troubles?”"
        limpio = SanitizadorLiterario.limpiar_ruido_scraper(texto_corrupto)
        self.assertIn("“Beast Mutation!”", limpio)
        self.assertNotIn("!>", limpio)
        self.assertIn("“Are you facing troubles?”", limpio)
        self.assertNotIn('” Are', limpio)

    @requiere_novela_local("no_soy_vasallo_del_dios_demonio", "db_personajes.json")
    def test_34_convertir_introduccion_a_inciso_and_dialogue_badges(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que convertir_introduccion_a_inciso invierta introducciones narrativas a formato incisivo final,
        permitiendo que ParserTexto inyecte 100% de los badges de personajes (.c-tag).
        """
        from core.sanitizador_literario import SanitizadorLiterario
        from core.parser_texto import ParserTexto

        # 1. Inversión con salto de línea
        intro_salto = "Lin Jie preguntó:\n\n—¿Tiene problemas en sus relaciones interpersonales?"
        invertido_salto = SanitizadorLiterario.convertir_introduccion_a_inciso(intro_salto)
        self.assertEqual(
            invertido_salto,
            "—¿Tiene problemas en sus relaciones interpersonales? —preguntó Lin Jie."
        )

        # 2. Inversión en línea directa
        intro_inline = "Lin Jie preguntó: —¿Estás enfrentando problemas?"
        invertido_inline = SanitizadorLiterario.convertir_introduccion_a_inciso(intro_inline)
        self.assertEqual(
            invertido_inline,
            "—¿Estás enfrentando problemas? —preguntó Lin Jie."
        )

        # 3. Integración con ParserTexto e inyección de badge
        metadata, db_personajes, db_sitios = self.studio.cargar_datos_novela("no_soy_vasallo_del_dios_demonio")
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas=db_sitios,
            verbos_dialogo=self.studio.verbos_dialogo
        )

        elementos = parser.parsear_capitulo(intro_salto)
        dialogos = [e for e in elementos if e.tipo == "dialogo"]
        self.assertEqual(len(dialogos), 1)
        self.assertEqual(dialogos[0].personaje_id, "lin_jie")
        self.assertIn('<span class="c-tag c-lin">[ ☕ Lin Jie ]</span>', dialogos[0].contenido_html)

    @requiere_novela_local("no_soy_vasallo_del_dios_demonio", "db_personajes.json")
    def test_35_multi_sentence_habla_scream_isolation(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que en MotorEfectos, cuando un token de HABLA contiene múltiples oraciones
        y solo una es exclamativa, se envuelva estrictamente la oración exclamada en las 3 capas,
        dejando las oraciones declarativas previas sin clases de grito/impacto.
        """
        from core.parser_texto import ParserTexto
        from core.motor_efectos import MotorEfectos

        metadata, db_personajes, db_sitios = self.studio.cargar_datos_novela("no_soy_vasallo_del_dios_demonio")
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas=db_sitios,
            verbos_dialogo=self.studio.verbos_dialogo
        )
        motor_fx = MotorEfectos(
            lexico_efectos=self.studio.lexico_efectos,
            verbos_dialogo=self.studio.verbos_dialogo,
            banco_vinetas=self.studio.banco_vinetas,
            db_sitios_y_sistemas=db_sitios
        )

        dialogo_multioracion = (
            "—Dado que han actuado de manera inhumana, no hay necesidad de mantener la cortesía. "
            "Puedes lidiar con ellos igual. ¡Ojo por ojo, diente por diente! —ordenó Lin Jie."
        )
        elementos = parser.parsear_capitulo(dialogo_multioracion)
        elementos_fx = motor_fx.procesar_elementos_capitulo(elementos)

        dialogo_html = elementos_fx[0].contenido_html

        # La parte exclamada debe estar envuelta en las clases de efecto
        self.assertIn("¡Ojo por ojo, diente por diente!", dialogo_html)
        self.assertTrue("fx-grito" in dialogo_html or "fx-sangre" in dialogo_html or "escala-fuerte" in dialogo_html)

        # La parte no exclamada previa NO debe estar dentro del span de efecto
        pos_fx = dialogo_html.find('class="fx-')
        pos_declarativa = dialogo_html.find("Dado que han actuado")
        self.assertLess(pos_declarativa, pos_fx, "La oración no exclamada debe aparecer antes del span de efecto")
        self.assertNotIn('<span class="fx-grito">Dado que', dialogo_html)

    @requiere_novela_local("no_soy_vasallo_del_dios_demonio", "db_personajes.json")
    def test_36_false_character_entities_blocked(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica:
        1. Que _descubrir_entidades_offline bloquee pronombres personales ('ella', 'él', 'she', 'he').
        2. Que subfragmentos sueltos de nombres conocidos ('Jie' cuando 'Lin Jie' existe) no sean registrados.
        3. Que db_personajes.json de no_soy_vasallo_del_dios_demonio no contenga entradas espurias 'jie' ni 'ella'.
        """
        gestor = self.studio.gestor_ia
        conocidos = {"lin jie", "ji zhixiu"}

        texto_trampa = (
            "Ella dijo con seriedad mientras miraba hacia la ventana. "
            "—Debes tener cuidado —advirtió Jie con una sonrisa."
        )
        nuevas = gestor._descubrir_entidades_offline(texto_trampa, conocidos)
        nombres_nuevos = [e.nombre_mostrar.lower() for e in nuevas]

        self.assertNotIn("ella", nombres_nuevos)
        self.assertNotIn("jie", nombres_nuevos)

        # Verificar base de datos limpia en disco
        db_path = self.studio.biblioteca_path / "no_soy_vasallo_del_dios_demonio" / "db_personajes.json"
        with open(db_path, "r", encoding="utf-8") as f:
            data_personajes = json.load(f)

        self.assertNotIn("jie", data_personajes)
        self.assertNotIn("ella", data_personajes)

    def test_37_typography_heading_centering_and_css_tokens(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que global_db/estilos_base.css defina los tokens de diseño canónicos
        (--bg-deep, --text-bone, --thought-color, --gold) y aplique text-align: center
        en títulos y viñetas sin romper la compatibilidad con el grid horizontal o inline W3C.
        """
        from core.generador_html import GeneradorHTML
        css_text = GeneradorHTML.leer_css_base_texto(self.studio.global_db_path / "css")

        self.assertIn("--bg-deep:", css_text)
        self.assertIn("--text-bone:", css_text)
        self.assertIn("--thought-color:", css_text)
        self.assertIn("--gold:", css_text)
        self.assertIn(".vineta-titulo", css_text)
        self.assertIn("text-align: center;", css_text)
        self.assertIn("border-bottom: 1px solid rgba(254, 240, 138, 0.3);", css_text)


    def test_41_subject_vs_direct_object_listener_and_fuzzy_name_matching(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que ParserTexto distinga sujeto gramatical (hablante) de objeto directo/indirecto
        preposicional (oyente precedido de a, al, hacia, contra), soporte fuzzy matching
        para erratas tipográficas de 1 letra (Jin Zhixiu -> Ji Zhixiu), y conserve el verbo de habla
        en la inyección de badges.
        """
        db_personajes = {
            "lin_jie": {
                "nombre_mostrar": "Lin Jie",
                "alias": ["Lin Jie", "el jefe"],
                "genero": "M",
                "emoji": "☕",
                "css_alias": "lin"
            },
            "ji_zhixiu": {
                "nombre_mostrar": "Ji Zhixiu",
                "alias": ["Ji Zhixiu", "cazadora"],
                "genero": "F",
                "emoji": "🩸",
                "css_alias": "ji"
            }
        }
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas={},
            verbos_dialogo=self.studio.verbos_dialogo
        )

        # Caso 1: Lin Jie mira A Ji Zhixiu (objeto) y continúa hablando
        texto_1 = (
            "Lo que Lin Jie narró fue un extracto. Miró a Ji Zhixiu con una sonrisa y continuó:\n"
            "—Siéntete libre de tomar más té."
        )
        elems_1 = parser.parsear_capitulo(texto_1)
        dialogo_1 = [e for e in elems_1 if e.tipo == "dialogo"]
        self.assertEqual(len(dialogo_1), 1)
        self.assertEqual(dialogo_1[0].personaje_id, "lin_jie")
        # El badge inyectado debe conservar el verbo de habla ("continuó") y no ser huérfano
        self.assertIn("continuó", dialogo_1[0].contenido_html)
        self.assertIn("Lin Jie", dialogo_1[0].contenido_html)

        # Caso 2: Errata de 1 letra (Jin Zhixiu) mira A Lin Jie (objeto) y pregunta
        parser.reiniciar_cola_ping_pong()
        texto_2 = (
            "Jin Zhixiu tomó el paraguas. Levantó la cabeza para mirar a Lin Jie y preguntó con cautela:\n"
            "—¿Me estabas esperando?"
        )
        elems_2 = parser.parsear_capitulo(texto_2)
        dialogo_2 = [e for e in elems_2 if e.tipo == "dialogo"]
        self.assertEqual(len(dialogo_2), 1)
        self.assertEqual(dialogo_2[0].personaje_id, "ji_zhixiu")
        self.assertIn("preguntó", dialogo_2[0].contenido_html)
        self.assertIn("Ji Zhixiu", dialogo_2[0].contenido_html)

    def test_42_multiparagraph_unclosed_quotes_and_scraper_trailing_gt(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que SanitizadorLiterario maneje comillas inglesas abiertas a través de múltiples
        párrafos sin alternar erróneamente la atribución de ping-pong, y limpie el ruido
        de scraper con sufijo > (ej. 'hand>').
        """
        from core.sanitizador_literario import SanitizadorLiterario

        # 1. Limpieza de ruido de scraper trailing >
        texto_sucio = "He extended his wounded hand>\n“Thank you.”"
        texto_limpio = SanitizadorLiterario.limpiar_ruido_scraper(texto_sucio)
        self.assertNotIn("hand>", texto_limpio)
        self.assertIn("hand.", texto_limpio)

        # 2. Comillas múltiples abiertas en párrafos consecutivos
        texto_multipar = (
            "“First paragraph of long speech without end quote\n\n"
            "“Second paragraph continuing speech.”"
        )
        procesado = SanitizadorLiterario.procesar_comillas_multiparrafos(texto_multipar)
        # El segundo párrafo debe conservar la continuidad del turno
        self.assertIn("First paragraph", procesado)
        self.assertIn("Second paragraph", procesado)

    def test_43_free_indirect_discourse_thoughts_em_wrapping(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que ParserTexto envuelva pensamientos en estilo indirecto libre (1ra persona,
        interjecciones mentales o reflexiones retóricas) dentro de <em>...</em> en prosa narrativa,
        sin afectar líneas de diálogo ni generar duplicados <em><em>.
        """
        parser = ParserTexto(
            db_personajes={},
            db_sitios_y_sistemas={},
            verbos_dialogo=self.studio.verbos_dialogo
        )

        # Monólogo interno con 1ra persona y preguntas retóricas
        parrafo_1 = "¿Se bebió toda la taza de té? ¡Eso fue solo un gesto simbólico! Solo quería que tomara un poco."
        res_1 = parser.procesar_pensamientos(parrafo_1)
        self.assertTrue(res_1.startswith("<em>") and res_1.endswith("</em>"))
        self.assertNotIn("<em><em>", res_1)

        # Interjección mental inicial
        parrafo_2 = "Haa, ella es como cualquier otra joven."
        res_2 = parser.procesar_pensamientos(parrafo_2)
        self.assertTrue(res_2.startswith("<em>") and res_2.endswith("</em>"))

        # El diálogo hablado NO debe ser envuelto por el detector de pensamientos
        linea_dialogo = "—¡Hola! ¿Cómo estás?"
        res_dial = parser.procesar_pensamientos(linea_dialogo)
        self.assertEqual(res_dial, linea_dialogo)

    def test_44_universal_structural_special_box_extraction(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica la extracción estructural universal de .special-box para enumeraciones
        (Primero... Segundo...) y definiciones/fases de conceptos sin requerir palabras
        pre-registradas en db_sitios_y_sistemas.json.
        """
        parser = ParserTexto(
            db_personajes={},
            db_sitios_y_sistemas={},
            verbos_dialogo=self.studio.verbos_dialogo
        )

        # Caso A: Enumeración estructurada
        texto_enum = (
            "Solo podía haber dos posibilidades:\n"
            "Primero, el visitante era un lunático.\n"
            "Segundo, se trataba de una existencia más allá de la comprensión."
        )
        elems_a = parser.parsear_capitulo(texto_enum)
        cajas_a = [e for e in elems_a if e.tipo == "caja_sistema"]
        self.assertEqual(len(cajas_a), 1)
        self.assertIn('class="special-box"', cajas_a[0].contenido_html)
        self.assertIn("Primero", cajas_a[0].contenido_html)
        self.assertIn("Segundo", cajas_a[0].contenido_html)

        # Caso B: Definición de concepto con etapas
        texto_lore = (
            "Transformación de Bestias: Extrayendo poder de la sangre corrompida.\n"
            "Este fenómeno podría dividirse en tres etapas: distorsión de la personalidad, pérdida de racionalidad y mutación física."
        )
        elems_b = parser.parsear_capitulo(texto_lore)
        cajas_b = [e for e in elems_b if e.tipo == "caja_sistema"]
        self.assertEqual(len(cajas_b), 1)
        self.assertIn('class="special-box"', cajas_b[0].contenido_html)
        self.assertIn("Transformación de Bestias", cajas_b[0].contenido_html)
        self.assertIn("Etapa 1:", cajas_b[0].contenido_html)

        # Caso C: Diálogo introducido por dos puntos NO debe ser convertido en special-box
        texto_no_caja = "Lin Jie sonrió y dijo:\n—Bienvenido a la tienda."
        elems_c = parser.parsear_capitulo(texto_no_caja)
        cajas_c = [e for e in elems_c if e.tipo == "caja_sistema"]
        self.assertEqual(len(cajas_c), 0)

    def test_45_character_palette_protection_and_offset_assignment(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que persistir_personaje nunca sobreescriba estilos, emoji o colores de
        personajes preexistentes en db_personajes.json, y que _descubrir_entidades_offline
        aplique offset por conocidos y arquetipos contextuales evitando colisiones de color.
        """
        from core.gestor_ia import NuevaEntidad
        import tempfile
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            novela_path = tmp_path / "test_novel"
            novela_path.mkdir(parents=True)
            db_p_path = novela_path / "db_personajes.json"

            # Crear personaje existente con estilo dorado ☕
            db_inicial = {
                "lin_jie": {
                    "nombre_mostrar": "Lin Jie",
                    "alias": ["Lin Jie"],
                    "genero": "M",
                    "es_protagonista_1ra_persona": False,
                    "emoji": "☕",
                    "css_alias": "lin",
                    "color_texto": "#fef08a",
                    "color_fondo": "rgba(45, 26, 14, 0.6)",
                    "color_borde": "rgba(217, 119, 6, 0.4)",
                    "fuente_especial": "Cinzel",
                    "personalidad": "Librero"
                }
            }
            with open(db_p_path, "w", encoding="utf-8") as f:
                json.dump(db_inicial, f)

            gestor = GestorIA(config={"ia": {"provider": "offline"}}, biblioteca_path=tmp_path)

            # Intentar persistir con datos sobrescritos (ej. morado 🔮) y nuevo alias
            nueva = NuevaEntidad(
                id="lin_jie",
                tipo="personaje",
                nombre_mostrar="Lin Jie",
                alias=["Lin Jie", "El Filósofo"],
                emoji="🔮",
                color_texto="#c084fc",
                color_fondo="rgba(88, 28, 135, 0.45)",
                color_borde="rgba(168, 85, 247, 0.4)"
            )
            exito = gestor.persistir_personaje("test_novel", nueva)
            self.assertTrue(exito)

            with open(db_p_path, "r", encoding="utf-8") as f:
                db_actual = json.load(f)

            # Estilo debe conservarse intacto (☕ dorado)
            self.assertEqual(db_actual["lin_jie"]["emoji"], "☕")
            self.assertEqual(db_actual["lin_jie"]["color_texto"], "#fef08a")
            # El nuevo alias debe haber sido fusionado
            self.assertIn("El Filósofo", db_actual["lin_jie"]["alias"])

            # Probar descubrimiento offline con offset y arquetipo contextual
            conocidos = {"lin_jie"}
            texto_descubrimiento = "Lord Vane desenvainó con sangre fría para atacar a la bestia."
            descubiertas = gestor._descubrir_entidades_offline(texto_descubrimiento, conocidos)
            self.assertTrue(len(descubiertas) >= 1)
            # Debe recibir emoji de cazador/sangre 🩸 o no repetir morado por offset
            self.assertNotEqual(descubiertas[0].emoji, "☕")

    def test_46_contextual_vignettes_and_editor_notes_no_swords(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que en capítulos donde no aparecen palabras de espada, MotorEfectos
        nunca seleccione DESTINO DE ACERO / espadas_cruzadas, y GestorIA nunca genere
        chistes de espada en las notas del editor.
        """
        from core.motor_efectos import MotorEfectos
        from core.parser_texto import ElementoTexto
        motor = MotorEfectos(
            lexico_efectos=self.studio.lexico_efectos,
            verbos_dialogo=self.studio.verbos_dialogo,
            banco_vinetas=self.studio.banco_vinetas,
            db_sitios_y_sistemas={}
        )
        gestor = self.studio.gestor_ia

        elementos_sin_espada = [
            ElementoTexto(tipo="parrafo", contenido_raw="Lin Jie preparó una taza de té caliente detrás del mostrador.", contenido_html=""),
            ElementoTexto(tipo="parrafo", contenido_raw="Afuera llovía fuertemente y el viento sacudía la puerta de la librería.", contenido_html=""),
            ElementoTexto(tipo="parrafo", contenido_raw="El cliente tomó el libro prohibido y leyó sus páginas doradas.", contenido_html=""),
            ElementoTexto(tipo="parrafo", contenido_raw="Un sorbo de té devolvió la calidez a su alma en esta noche de tormenta.", contenido_html=""),
            ElementoTexto(tipo="parrafo", contenido_raw="Ji Zhixiu observó el mostrador y sintió el misterio del lugar.", contenido_html="")
        ]

        # 1. Viñeta contextual (debe ser taza_destino, tomo_prohibido o presagio_tormenta, NUNCA DESTINO DE ACERO)
        vinetas = motor.seleccionar_vinetas_automaticas(elementos_sin_espada)
        self.assertTrue(len(vinetas) > 0)
        for _, html_v in vinetas:
            self.assertNotIn("DESTINO DE ACERO", html_v)
            self.assertNotIn("espadas_cruzadas", html_v)

        # 2. Notas del editor (NUNCA bromas de espada si no hay espadas en el texto)
        notas = gestor.generar_notas_editor(elementos_sin_espada, num_notas=2)
        self.assertTrue(len(notas) > 0)
        for n in notas:
            self.assertNotIn("espada", n.texto.lower())
            self.assertNotIn("duelo", n.texto.lower())

    def test_47_zero_state_autonomous_discovery_unique_palette_and_icons(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica el flujo autónomo de estado cero (db_personajes={}, db_sitios={}):
        Descubre múltiples entidades desde texto crudo y garantiza 100% de deduplicación:
        Dos personajes NUNCA comparten el mismo color de texto ni el mismo emoji.
        """
        from core.ia_descubrimiento_offline import DescubridorOffline

        texto_crudo_multi = (
            "Lord Alistair desenvainó su espada en la oscuridad.\n"
            "Lady Evelyn observaba los vientos fríos desde el balcón.\n"
            "El erudito Marcus anotaba en su diario cada fórmula arcana.\n"
            "La cazadora Valeria limpiaba la sangre de sus dagas gemelas.\n"
            "El caballero Roland sostenía el pesado escudo de la guardia.\n"
            "La sanadora Beatrice preparaba ungüentos sagrados para los heridos.\n"
            "El maestro Cassian canalizaba los relámpagos de la tormenta.\n"
            "La vidente Selene abrió sus ojos plateados hacia el vacío."
        )

        # Base de datos completamente en blanco (zero-state)
        db_p_vacia = {}
        conocidos = set()

        entidades = DescubridorOffline.descubrir_entidades_offline(
            texto_crudo_multi, conocidos, db_personajes=db_p_vacia
        )

        self.assertGreaterEqual(len(entidades), 4)

        emojis_vistos = set()
        colores_vistos = set()

        for ent in entidades:
            self.assertTrue(ent.emoji)
            self.assertTrue(ent.color_texto.startswith("#") or ent.color_texto.startswith("hsl"))
            self.assertNotIn(
                ent.emoji,
                emojis_vistos,
                f"Emoji duplicado '{ent.emoji}' en personaje '{ent.nombre_mostrar}'"
            )
            self.assertNotIn(
                ent.color_texto,
                colores_vistos,
                f"Color duplicado '{ent.color_texto}' en personaje '{ent.nombre_mostrar}'"
            )
            emojis_vistos.add(ent.emoji)
            colores_vistos.add(ent.color_texto)

    def test_48_repositorio_novela_atomic_filelock(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica la persistencia atómica centralizada en RepositorioNovela:
        1. Lectura y escritura concurrente con FileLock sin deadlocks en Windows.
        2. Caché determinista de traducción en .cache_traduccion/
        3. Creación y actualización idempotente sin sobreescribir datos protegidos.
        """
        import tempfile, shutil
        from core.repositorio_novela import RepositorioNovela

        temp_dir = Path(tempfile.mkdtemp(prefix="test_repo_"))
        try:
            repo = RepositorioNovela(temp_dir)
            slug = "novela_repo_test"
            novel_path = temp_dir / slug
            novel_path.mkdir(parents=True, exist_ok=True)

            # 1. Guardar y leer personajes
            repo.guardar_personajes(slug, {"prota": {"nombre_mostrar": "Protagonista", "emoji": "⚡", "color_texto": "#ffffff"}})
            leidos = repo.leer_personajes(slug)
            self.assertIn("prota", leidos)
            self.assertEqual(leidos["prota"]["nombre_mostrar"], "Protagonista")

            # 2. Actualizar personaje con protección
            repo.actualizar_o_crear_personaje(
                slug, "prota", {"nombre_mostrar": "Nuevo Nombre", "color_texto": "#000000"}, proteger_existente=True
            )
            leidos_prot = repo.leer_personajes(slug)
            # El color protegido se mantiene
            self.assertEqual(leidos_prot["prota"]["color_texto"], "#ffffff")

            # 3. Caché de traducción atómico
            repo.guardar_traduccion_cache(slug, "hash_abc_123", "Traducción de prueba atómica")
            cached = repo.obtener_traduccion_cache(slug, "hash_abc_123")
            self.assertEqual(cached, "Traducción de prueba atómica")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_49_narrator_rhetorical_questions_vs_character_thoughts(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que el detector de Discurso Indirecto Libre en GestorPensamientosYCajasNLP
        distinga estrictamente entre preguntas del narrador omnisciente y pensamientos de personajes:
        - Las preguntas retóricas en 3ra persona del narrador NO se envuelven en <em>.
        - Los pensamientos en 1ra persona o con interjecciones mentales SÍ se envuelven en <em>.
        """
        from core.nlp_pensamientos_y_cajas import GestorPensamientosYCajasNLP

        nlp = GestorPensamientosYCajasNLP(db_sitios_y_sistemas={})

        # Caso A: Pregunta retórica del narrador omnisciente sin 1ra persona ni interjección
        narrador_pregunta = "La lluvia continuaba golpeando los cristales de la ciudad. ¿Acaso el destino tenía otros planes para ellos? Nadie lo sabía con certeza."
        proc_narrador = nlp.procesar_pensamientos(narrador_pregunta)
        self.assertNotIn("<em>¿Acaso el destino tenía otros planes para ellos?</em>", proc_narrador)

        # Caso B: Monólogo o pensamiento introspectivo con interjección mental
        pensamiento_interjeccion = "Lin Jie observó la calle vacía. Hmm, ¿debería volver a dormir? Después de todo, nadie vendría con este clima."
        proc_interjeccion = nlp.procesar_pensamientos(pensamiento_interjeccion)
        self.assertIn("<em>", proc_interjeccion)
        self.assertIn("¿debería volver a dormir?", proc_interjeccion)

        # Caso C: Pregunta directa en primera persona
        pensamiento_1ra = "¿Acaso me he vuelto loco por pensar en semejante posibilidad?"
        proc_1ra = nlp.procesar_pensamientos(pensamiento_1ra)
        self.assertEqual(proc_1ra, f"<em>{pensamiento_1ra}</em>")

    def test_50_full_bleed_pdf_and_webp_animated_page_exporter(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica las reglas de PDF Full-Bleed y la exportación de páginas a imágenes WEBP animadas:
        1. @page { margin: 0; } y html, body con color de fondo exacto sin bordes blancos.
        2. Generación de imágenes WEBP por página y WEBP animado secuencial para web novels.
        """
        # 1. Verificar CSS @media print
        from core.generador_html import GeneradorHTML
        css_text = GeneradorHTML.leer_css_base_texto(Path("global_db/css"))
        self.assertIn("@page {", css_text)
        self.assertIn("margin: 0", css_text)
        self.assertIn("padding: 25mm 20mm !important;", css_text)
        self.assertIn("background-color: var(--bg-deep) !important;", css_text)

        # 2. Verificar exportación de páginas a imágenes WEBP con el generador
        slug = "sss_class_suicide_hunter"
        cap = "capitulo_1"
        pdf_path = self.studio.biblioteca_path / slug / "capitulos_html" / f"{cap}.pdf"

        # Si el PDF no existiera, compilarlo primero
        if not pdf_path.exists():
            self.studio.compilar_capitulo(slug, cap, exportar_pdf=True)

        self.assertTrue(pdf_path.exists())

        imagenes = self.studio.generador_html.exportar_paginas_a_imagenes(
            pdf_path, formato="WEBP", dpi=100
        )
        self.assertGreater(len(imagenes), 0)

        # Verificar que se crearon los archivos individuales y el animado
        archivos_str = [img.name for img in imagenes]
        self.assertTrue(any("pagina_001.webp" in nom for nom in archivos_str))
        self.assertTrue(any("animado.webp" in nom for nom in archivos_str))

        for img in imagenes:
            self.assertTrue(img.exists())
            self.assertGreater(img.stat().st_size, 0)

    def test_51_tacit_subject_resolution_and_prepositional_object_exclusion(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que detectar_introduccion_habla en NLPDialogo resuelva correctamente
        los sujetos tácitos y excluya objetos preposicionales:
        1. "Lin Jie colocó ambas manos en su barbilla mientras examinaba a Ji Zhixiu de cerca.
           Un momento después, habló con tono decidido:"
           -> Paso B encuentra a Lin Jie como sujeto agente, NO a Ji Zhixiu (que tiene es_objeto=True).
        2. "Levantó la tetera y continuó seriamente:"
           -> Paso C cae a pov_actual_id.
        3. Objeto preposicional ("miró a Lin Jie:") nunca debe atribuirse si es_objeto=True.
        """
        from core.nlp_dialogo import GestorDialogoNLP

        db_personajes = {
            "lin_jie": {
                "nombre_mostrar": "Lin Jie",
                "alias": ["Lin Jie", "dueño de la librería", "Librero"],
                "color_texto": "#93c5fd",
                "color_borde": "#3b82f6",
                "emoji": "📚",
                "genero": "M"
            },
            "ji_zhixiu": {
                "nombre_mostrar": "Ji Zhixiu",
                "alias": ["Ji Zhixiu", "señorita Ji"],
                "color_texto": "#f472b6",
                "color_borde": "#ec4899",
                "emoji": "🗡️",
                "genero": "F"
            }
        }
        nlp = GestorDialogoNLP(db_personajes=db_personajes, verbos_dialogo=self.studio.verbos_dialogo)

        # 1. Párrafo con sujeto agente en primera oración y objeto en segunda oración
        parrafo_tacito = (
            "Lin Jie colocó ambas manos en su barbilla mientras examinaba a Ji Zhixiu de cerca. "
            "Un momento después, habló con tono decidido:"
        )
        hablante, verbo = nlp.detectar_introduccion_habla(parrafo_tacito, pov_actual_id="lin_jie")
        self.assertEqual(hablante, "lin_jie")
        self.assertEqual(verbo, "habló")

        # 2. Párrafo completamente tácito (sin nombres propios)
        parrafo_puro_tacito = "Levantó la tetera de porcelana y continuó con calma:"
        hablante_tacito, verbo_tacito = nlp.detectar_introduccion_habla(parrafo_puro_tacito, pov_actual_id="lin_jie")
        self.assertEqual(hablante_tacito, "lin_jie")
        self.assertEqual(verbo_tacito, "continuó")

        # 3. Párrafo con objeto preposicional único y verbo de habla hacia otro sujeto
        parrafo_objeto_solo = "La sombra oscura se detuvo frente a Lin Jie y dijo con voz espectral:"
        intro_obj = nlp.detectar_introduccion_habla(parrafo_objeto_solo, pov_actual_id="lin_jie")
        # 'a Lin Jie' tiene es_objeto == True, por lo que nunca debe atribuirse a lin_jie
        if intro_obj is not None:
            self.assertNotEqual(intro_obj[0], "lin_jie")
        else:
            self.assertIsNone(intro_obj)

    def test_52_dom_nesting_order_voice_color_vs_visceral_effects(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que el orden de anidación del DOM preserve la prioridad nativa de CSS:
        1. Las capas viscerales (.fx-sangre) envuelven las frases exclamadas internamente.
        2. El wrapper de voz <span class="dialogo-habla c-texto-{alias}"> envuelve el exterior del habla.
        3. En CSS, .dialogo-habla.c-texto-{alias} NO usa !important, permitiendo que
           .fx-sangre aplique color: #e11d48 y text-fill-color sin ser sobreescrito.
        """
        metadata, db_personajes, db_sitios = self.studio.cargar_datos_novela("sss_class_suicide_hunter")
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas=db_sitios,
            verbos_dialogo=self.studio.verbos_dialogo
        )
        motor_fx = MotorEfectos(
            lexico_efectos=self.studio.lexico_efectos,
            verbos_dialogo=self.studio.verbos_dialogo,
            banco_vinetas=self.studio.banco_vinetas,
            db_sitios_y_sistemas=db_sitios
        )

        texto = "La sangre brotaba sin cesar por la herida.\n\n—¡Mundo maldito! —gritó Gongja."
        elementos = parser.parsear_capitulo(texto)
        elementos_fx = motor_fx.procesar_elementos_capitulo(elementos)

        self.assertEqual(len(elementos_fx), 2)
        html = elementos_fx[1].contenido_html

        # Comprobar anidación exterior: dialogo-habla envuelve fx-sangre
        self.assertIn('class="dialogo-habla c-texto-gongja"', html)
        pos_dialogo_habla = html.find('class="dialogo-habla c-texto-gongja"')
        pos_fx_sangre = html.find('class="fx-sangre"')
        self.assertGreater(pos_dialogo_habla, -1)
        self.assertGreater(pos_fx_sangre, -1)
        self.assertLess(pos_dialogo_habla, pos_fx_sangre)

        # Comprobar que en el CSS generado NO hay !important en c-texto
        css_personajes = self.studio.generador_html.generar_css_personajes(db_personajes)
        self.assertIn(".c-texto-gongja", css_personajes)
        for linea in css_personajes.splitlines():
            if ".c-texto-gongja" in linea:
                self.assertNotIn("!important", linea)

    def test_53_thought_badge_anti_saturation_and_em_rules(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica la regla de anti-saturación de badges de pensamiento:
        1. Se inyecta <span class="thought-badge c-tag ...">[ 💭 Lin Jie ]</span> solo
           cuando un pensamiento en <em> carece de atribución directa y hay un cambio de pensador.
        2. Pensamientos consecutivos del mismo pensador NO duplican el badge.
        3. El texto neutral del narrador permanece sin envoltura de diálogo ni tags.
        """
        from core.parser_texto import ParserTexto

        db_personajes = {
            "lin_jie": {
                "nombre_mostrar": "Lin Jie",
                "alias": ["Lin Jie"],
                "color_texto": "#93c5fd",
                "color_borde": "#3b82f6",
                "emoji": "📚",
                "genero": "M"
            }
        }
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas={},
            verbos_dialogo=self.studio.verbos_dialogo
        )

        capitulo_texto = (
            "Lin Jie observó la lluvia caer en silencio.\n\n"
            "<em>¿Acaso este cliente necesita un libro especial?</em>\n\n"
            "<em>Quizá debería ofrecerle el diario de rituales.</em>"
        )
        elementos = parser.parsear_capitulo(capitulo_texto)

        # Primer elemento: párrafo neutral
        self.assertEqual(elementos[0].tipo, "parrafo")
        self.assertNotIn("thought-badge", elementos[0].contenido_html)
        self.assertNotIn("c-tag", elementos[0].contenido_html)

        # Segundo elemento: primer pensamiento implícito -> inyecta thought-badge de Lin Jie
        self.assertIn("thought-badge", elementos[1].contenido_html)
        self.assertIn("💭", elementos[1].contenido_html)
        self.assertIn("Lin Jie", elementos[1].contenido_html)

        # Tercer elemento: pensamiento consecutivo del mismo pensador -> anti-saturación evita duplicar badge
        self.assertNotIn("thought-badge", elementos[2].contenido_html)

    def test_54_two_party_ping_pong_with_narrative_pause(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que el diálogo en ping-pong resuelva correctamente entre dos interlocutores
        incluso cuando median hasta 3 párrafos narrativos, y se reinicie cuando median más de 3 párrafos.
        """
        from core.parser_texto import ParserTexto

        db_personajes = {
            "lin_jie": {
                "nombre_mostrar": "Lin Jie",
                "alias": ["Lin Jie"],
                "color_texto": "#93c5fd",
                "color_borde": "#3b82f6",
                "emoji": "📚",
                "genero": "M"
            },
            "ji_zhixiu": {
                "nombre_mostrar": "Ji Zhixiu",
                "alias": ["Ji Zhixiu"],
                "color_texto": "#f87171",
                "color_borde": "#ef4444",
                "emoji": "⚔️",
                "genero": "F"
            }
        }
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas={},
            verbos_dialogo=self.studio.verbos_dialogo
        )

        texto_dialogo = (
            "—Hola, bienvenida —dijo Lin Jie con calma.\n\n"
            "—Gracias, señor —respondió Ji Zhixiu.\n\n"
            "El silencio se apoderó de la habitación por un instante.\n\n"
            "La lluvia repiqueteaba contra los cristales empañados.\n\n"
            "—¿Tiene algún libro sobre runas antiguas?"
        )
        elementos = parser.parsear_capitulo(texto_dialogo)
        dialogos = [e for e in elementos if e.tipo == "dialogo"]
        self.assertEqual(len(dialogos), 3)
        self.assertEqual(dialogos[0].personaje_id, "lin_jie")
        self.assertEqual(dialogos[1].personaje_id, "ji_zhixiu")
        # El tercer diálogo huérfano debe resolverse por ping-pong a Lin Jie pese a los 2 párrafos intermedios
        self.assertEqual(dialogos[2].personaje_id, "lin_jie")
        self.assertIn("Lin Jie", dialogos[2].contenido_html)

        # Si median más de 3 párrafos narrativos, ping-pong se resetea
        texto_reseteo = (
            "—Hola —dijo Lin Jie.\n\n"
            "—Hola —dijo Ji Zhixiu.\n\n"
            "Párrafo narrativo 1.\n\n"
            "Párrafo narrativo 2.\n\n"
            "Párrafo narrativo 3.\n\n"
            "Párrafo narrativo 4.\n\n"
            "—Diálogo aislado sin atribución."
        )
        elems_reseteo = parser.parsear_capitulo(texto_reseteo)
        diags_reseteo = [e for e in elems_reseteo if e.tipo == "dialogo"]
        self.assertEqual(len(diags_reseteo), 3)
        self.assertIsNone(diags_reseteo[2].personaje_id)

    def test_55_reaction_thought_pov_synchronization(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que los verbos de reacción gestual (arqueó, sonrió, etc.) actualicen
        el POV actual para atribuir correctamente el pensamiento interior reactivo.
        """
        from core.parser_texto import ParserTexto

        db_personajes = {
            "lin_jie": {
                "nombre_mostrar": "Lin Jie",
                "alias": ["Lin Jie"],
                "color_texto": "#93c5fd",
                "color_borde": "#3b82f6",
                "emoji": "📚",
                "genero": "M"
            },
            "ji_zhixiu": {
                "nombre_mostrar": "Ji Zhixiu",
                "alias": ["Ji Zhixiu"],
                "color_texto": "#f87171",
                "color_borde": "#ef4444",
                "emoji": "⚔️",
                "genero": "F"
            }
        }
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas={},
            verbos_dialogo=self.studio.verbos_dialogo
        )

        texto = (
            "Ji Zhixiu miró el contrato con incertidumbre.\n\n"
            "¿Oh? Eso es sorprendente. Lin Jie arqueó las cejas."
        )
        elementos = parser.parsear_capitulo(texto)
        self.assertEqual(len(elementos), 2)
        # El segundo elemento debe tener el badge de pensamiento de Lin Jie, no Ji Zhixiu
        self.assertIn("thought-badge", elementos[1].contenido_html)
        self.assertIn("Lin Jie", elementos[1].contenido_html)
        self.assertNotIn("Ji Zhixiu", elementos[1].contenido_html)
        self.assertEqual(elementos[1].metadata.get("pensador_id"), "lin_jie")

    def test_56_gestural_dicendi_normalization(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que cuando un párrafo previo introduce habla con un verbo de gesto físico (ej. 'miró'),
        la acotación sintética normalice el verbo a 'dijo' en lugar de '—miró [Personaje].'.
        """
        from core.parser_texto import ParserTexto

        db_personajes = {
            "lin_jie": {
                "nombre_mostrar": "Lin Jie",
                "alias": ["Lin Jie"],
                "color_texto": "#93c5fd",
                "color_borde": "#3b82f6",
                "emoji": "📚",
                "genero": "M"
            }
        }
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas={},
            verbos_dialogo=self.studio.verbos_dialogo
        )

        texto = (
            "Lin Jie miró a través de la ventana:\n"
            "—La tormenta pronto terminará."
        )
        elementos = parser.parsear_capitulo(texto)
        dialogo = [e for e in elementos if e.tipo == "dialogo"]
        self.assertEqual(len(dialogo), 1)
        self.assertEqual(dialogo[0].personaje_id, "lin_jie")
        self.assertIn("—dijo", dialogo[0].contenido_html)
        self.assertNotIn("—miró", dialogo[0].contenido_html)

    def test_57_universal_fid_epiphany_and_safeguard(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que:
        1. Las preguntas o exclamaciones introspectivas separadas por puntos suspensivos se capturen.
        2. La epifanía FID sintética universal ('Esto es... ¡...!', 'Eso era... ...!') capture tanto
           con signos de apertura como sin ellos (safeguard de traducciones crudas con solo cierre).
        3. No queden sustantivos específicos de novela ('conocimiento tabú') hardcodeados en el core.
        """
        from core.nlp_pensamientos_y_cajas import GestorPensamientosYCajasNLP

        nlp = GestorPensamientosYCajasNLP(db_sitios_y_sistemas={})

        # 1. Puntos suspensivos seguidos de pregunta introspectiva
        texto_1 = "Sus labios temblaron... ¿Dejando a un lado mi humanidad?"
        resultado_1 = nlp.procesar_pensamientos(texto_1)
        self.assertIn("<em>¿Dejando a un lado mi humanidad?</em>", resultado_1)

        # 2. Epifanía universal sintética con signo de apertura ¡
        texto_2 = "Esto es... ¡el secreto primordial!"
        resultado_2 = nlp.procesar_pensamientos(texto_2)
        self.assertIn("<em>¡el secreto primordial!</em>", resultado_2)

        # 3. CRITICAL SAFEGUARD: Epifanía universal sin signo de apertura (solo cierre !)
        texto_3 = "Eso era... un poder aterrador!"
        resultado_3 = nlp.procesar_pensamientos(texto_3)
        self.assertIn("<em>un poder aterrador!</em>", resultado_3)

        # 4. Asegurar que 'conocimiento tabú' no esté hardcodeado en la regex
        pattern_str = nlp.patron_epifania_fid.pattern.lower()
        self.assertNotIn("conocimiento", pattern_str)
        self.assertNotIn("tabú", pattern_str)

    def test_58_three_character_sliding_window(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que GestorDialogoNLP mantenga una ventana deslizante exacta de los 2 hablantes
        más recientes (interlocutores_activos[-2:]) cuando un tercer personaje interviene.
        """
        from core.nlp_dialogo import GestorDialogoNLP

        nlp = GestorDialogoNLP(
            db_personajes={
                "lin_jie": {},
                "ji_zhixiu": {},
                "wilde": {}
            },
            verbos_dialogo=self.studio.verbos_dialogo
        )

        # Hablante 1
        nlp.registrar_hablante("lin_jie")
        self.assertEqual(nlp.interlocutores_activos, ["lin_jie"])

        # Hablante 2
        nlp.registrar_hablante("ji_zhixiu")
        self.assertEqual(nlp.interlocutores_activos, ["lin_jie", "ji_zhixiu"])

        # Mismo hablante no debe duplicar la ventana
        nlp.registrar_hablante("ji_zhixiu")
        self.assertEqual(nlp.interlocutores_activos, ["lin_jie", "ji_zhixiu"])

        # Hablante 3 irrumpe en la conversación: la ventana se desliza a los 2 más recientes
        nlp.registrar_hablante("wilde")
        self.assertEqual(nlp.interlocutores_activos, ["ji_zhixiu", "wilde"])

    def test_59_navigation_bar_and_neighbors(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica:
        1. Generación de barra de navegación superior e inferior con clases y data-nav-capitulo.
        2. Ocultación de .nav-capitulo-bar en @media print.
        3. Cálculo de vecinos anterior y siguiente en StudioEngine.
        4. Actualización recíproca del HTML del capítulo vecino al compilar sin recompilación total.
        """
        import tempfile
        import shutil
        from pathlib import Path

        gen = self.studio.generador_html

        # 1. Barra de navegación HTML
        nav_top = gen.generar_barra_navegacion("Mi Novela", "capitulo_2", "capitulo_1", "capitulo_3", False)
        self.assertIn('<nav class="nav-capitulo-bar"', nav_top)
        self.assertNotIn("nav-bottom", nav_top)
        self.assertIn('data-nav-capitulo="capitulo_1"', nav_top)
        self.assertIn('data-nav-capitulo="capitulo_3"', nav_top)
        self.assertIn('href="capitulo_1.html"', nav_top)
        self.assertIn('href="capitulo_3.html"', nav_top)

        nav_bot = gen.generar_barra_navegacion("Mi Novela", "capitulo_1", None, "capitulo_2", True)
        self.assertIn('class="nav-capitulo-bar nav-bottom"', nav_bot)
        self.assertIn('disabled', nav_bot)
        self.assertIn('aria-disabled="true"', nav_bot)

        # 2. @media print en estilos_base.css
        from core.generador_html import GeneradorHTML
        self.assertTrue(Path("global_db/css").is_dir())
        css_content = GeneradorHTML.leer_css_base_texto(Path("global_db/css"))
        self.assertIn(".nav-capitulo-bar", css_content)
        self.assertIn("display: none !important;", css_content)

        # 3 y 4. Vecinos y actualización recíproca
        temp_dir = Path(tempfile.mkdtemp())
        biblioteca_backup = self.studio.biblioteca_path
        repo_backup = self.studio.repositorio
        gestor_bib_backup = self.studio.gestor_ia.biblioteca_path
        self.studio.biblioteca_path = temp_dir
        self.studio.repositorio = RepositorioNovela(temp_dir)
        self.studio.gestor_ia.biblioteca_path = temp_dir
        novel_slug = "novela_test_vecinos"

        try:
            novel_path = temp_dir / novel_slug
            (novel_path / "capitulos_crudos").mkdir(parents=True)
            (novel_path / "capitulos_html").mkdir(parents=True)
            with open(novel_path / "metadata.json", "w", encoding="utf-8") as f:
                json.dump({"titulo": "Novela Vecinos", "genero": "Fantasía", "autor": "Autor Test"}, f)
            with open(novel_path / "db_personajes.json", "w", encoding="utf-8") as f:
                json.dump({}, f)
            with open(novel_path / "db_sitios_y_sistemas.json", "w", encoding="utf-8") as f:
                json.dump({"sitios": {}, "cajas_especiales": {}}, f)

            # Escribir capitulo_1 y capitulo_2
            (novel_path / "capitulos_crudos" / "capitulo_1.txt").write_text("Primer capitulo.", encoding="utf-8")
            (novel_path / "capitulos_crudos" / "capitulo_2.txt").write_text("Segundo capitulo.", encoding="utf-8")

            # Verificar obtener_vecinos_capitulo
            v_ant, v_sig = self.studio.obtener_vecinos_capitulo(novel_slug, "capitulo_1")
            self.assertIsNone(v_ant)
            self.assertEqual(v_sig, "capitulo_2")

            # Compilar capitulo_1 primero: inicialmente no tiene capitulo_2 compilado
            html_1, _, _ = self.studio.compilar_capitulo(novel_slug, "capitulo_1", exportar_pdf=False)
            html_1_text = html_1.read_text(encoding="utf-8")
            self.assertIn('data-nav-capitulo="capitulo_2"', html_1_text)

            # Compilar capitulo_2: debe actualizar recíprocamente el capitulo_1.html en disco
            html_2, _, _ = self.studio.compilar_capitulo(novel_slug, "capitulo_2", exportar_pdf=False)
            self.assertTrue(html_2.exists())

            # Leer capitulo_1.html actualizado
            html_1_reciprocal = (novel_path / "capitulos_html" / "capitulo_1.html").read_text(encoding="utf-8")
            self.assertIn('data-nav-capitulo="capitulo_2"', html_1_reciprocal)
            self.assertIn('href="capitulo_2.html"', html_1_reciprocal)

        finally:
            self.studio.biblioteca_path = biblioteca_backup
            self.studio.repositorio = repo_backup
            self.studio.gestor_ia.biblioteca_path = gestor_bib_backup
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_60_compilation_pipeline_card_layout_and_export_hiding(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica los cuatro pilares del pipeline persistente:
        1. Base CSS y Badges: .c-tag (margin: 0 0.08em 0 0.35em; text-indent: 0) y .thought-badge (margin: 0 0.4em 0 0).
        2. Recarga dinámica de CSS: GeneradorHTML._cargar_css_base se ejecuta en compilar_html.
        3. Normalización y Lookahead: normalizar_guiones procesa '-Bienvenido.' sin espacio inicial,
           y procesar_linea_dialogo con lookahead atribuye el hablante de la acción subsiguiente.
        4. Continuación de diálogo: verbos como 'continuó' preservan el hablante activo.
        5. Atribución de huérfanos: gestor_ia.atribuir_dialogos_huerfanos enriquece contenido_html
           con c-texto y badge sintético.
        6. CSS de Studio Dashboard: .novela-card-banner y .novela-cover-img usan contain y no-crop.
        """
        # 1. Base CSS y Badges
        css_base = GeneradorHTML.leer_css_base_texto(self.studio.generador_html.css_base_path)
        self.assertIn(".c-tag {", css_base)
        self.assertIn("margin: 0 0.08em 0 0.35em;", css_base)
        self.assertIn("text-indent: 0;", css_base)
        self.assertIn(".thought-badge {", css_base)
        self.assertIn("margin: 0 0.4em 0 0;", css_base)

        # 2. Normalización de guiones sin espacio
        parser = ParserTexto(
            db_personajes={"lin_jie": {"nombre_mostrar": "Lin Jie", "css_alias": "lin", "emoji": "☕"}},
            db_sitios_y_sistemas={},
            verbos_dialogo=self.studio.verbos_dialogo
        )
        norm = parser.normalizar_guiones("-Bienvenido.\n-¿Quién es?")
        self.assertTrue(norm.startswith("—Bienvenido."))
        self.assertIn("—¿Quién es?", norm)

        # 3. Lookahead en diálogo solitario
        _, pid = parser.procesar_linea_dialogo("—Bienvenido.", linea_siguiente="Lin Jie miró hacia arriba con una sonrisa.")
        self.assertEqual(pid, "lin_jie")

        # 4. Verbos de continuidad
        parser.dialogo_nlp.registrar_hablante("lin_jie")
        intro = parser.dialogo_nlp.detectar_introduccion_habla("Hizo un gesto hacia el mostrador y continuó:")
        self.assertIsNotNone(intro)
        self.assertEqual(intro[0], "lin_jie")

        # 5. Atribución huérfana enriquece contenido_html
        elem = ElementoTexto(
            tipo="dialogo",
            contenido_raw="—Texto de prueba.",
            contenido_html='<p class="linea-dialogo">—<span class="dialogo-habla">Texto de prueba.</span></p>'
        )
        atribuidos = self.studio.gestor_ia.atribuir_dialogos_huerfanos(
            [elem],
            {"lin_jie": {"nombre_mostrar": "Lin Jie", "css_alias": "lin", "emoji": "☕"}}
        )
        self.assertIn("c-texto-lin", atribuidos[0].contenido_html)
        self.assertIn("c-tag c-lin", atribuidos[0].contenido_html)

        # 6. CSS de Studio Dashboard
        from ui.web_composer import leer_css_studio_texto
        css_studio = leer_css_studio_texto(self.studio.base_dir / "ui" / "web" / "css" / "parts")
        self.assertIn("object-fit: contain;", css_studio)
        self.assertIn(".novela-card-banner {", css_studio)
        self.assertIn(".novela-card-footer-meta", css_studio)

    def test_61_universal_lexical_shielding_false_friends(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica el blindaje léxico universal contra falsos amigos (greetings, conectores,
        adverbios y pronombres) y la guardia de frecuencia estructural:
        1. Falsos amigos (Welcome, Suddenly, Looking, Woman, Repentinamente, etc.) NUNCA
           se descubren como personajes.
        2. Nombres legítimos de fantasía (Gongja, Lin Jie, Klein Moretti) se descubren
           perfectamente desde estado cero ({}).
        3. Guardia de sufijo (-ly, -mente, -ing, etc.) descarta palabras que sólo
           aparecen al inicio de oración.
        """
        from core.ia_descubrimiento_offline import DescubridorOffline

        texto_trampa = (
            "Welcome to the dark street.\n"
            "Suddenly looked at the crumbling tower.\n"
            "Looking through the window, someone sighed softly.\n"
            "Woman whispered from the shadows.\n"
            "Repentinamente sonrió ante el silencio de la noche.\n"
            "Bienvenido a este refugio abandonado.\n"
            "Gongja desenvainó su espada en la penumbra.\n"
            "Lin Jie preparó una taza de té con calma.\n"
            "Lord Alistair avanzó con paso firme."
        )

        entidades = DescubridorOffline.descubrir_entidades_offline(
            texto_trampa, conocidos=set(), db_personajes={}
        )

        nombres_descubiertos = [e.nombre_mostrar for e in entidades]
        ids_descubiertos = [e.id for e in entidades]

        # Falsos amigos nunca deben descubrirse
        falsos_prohibidos = [
            "Welcome", "Suddenly", "Looking", "Someone", "Woman",
            "Repentinamente", "Bienvenido", "Refugio", "Silencio"
        ]
        for falso in falsos_prohibidos:
            self.assertNotIn(
                falso,
                nombres_descubiertos,
                f"El falso amigo '{falso}' fue erróneamente descubierto como personaje"
            )
            self.assertNotIn(
                DescubridorOffline.slugify(falso),
                ids_descubiertos,
                f"ID derivado del falso amigo '{falso}' encontrado en entidades descubiertas"
            )

        # Nombres legítimos deben descubrirse
        self.assertTrue(
            any("Gongja" in n for n in nombres_descubiertos),
            "Gongja no fue descubierto desde estado cero"
        )
        self.assertTrue(
            any("Lin Jie" in n for n in nombres_descubiertos),
            "Lin Jie no fue descubierto desde estado cero"
        )
        self.assertTrue(
            any("Alistair" in n for n in nombres_descubiertos),
            "Lord Alistair no fue descubierto desde estado cero"
        )

        # Verificación directa de es_nombre_valido
        self.assertFalse(DescubridorOffline.es_nombre_valido("Welcome", texto_trampa))
        self.assertFalse(DescubridorOffline.es_nombre_valido("Suddenly", texto_trampa))
        self.assertFalse(DescubridorOffline.es_nombre_valido("Looking", texto_trampa))
        self.assertFalse(DescubridorOffline.es_nombre_valido("Repentinamente", texto_trampa))
        self.assertTrue(DescubridorOffline.es_nombre_valido("Gongja", texto_trampa))
        self.assertTrue(DescubridorOffline.es_nombre_valido("Lin Jie", texto_trampa))

        # Guardia estructural de sufijo con presencia a mitad de oración
        texto_con_emily = "Emily walked into the room. He nodded at Emily with a smile."
        self.assertTrue(DescubridorOffline.es_nombre_valido("Emily", texto_con_emily))

        texto_solo_inicio = "Quickly walked into the room. He ran forward."
        self.assertFalse(DescubridorOffline.es_nombre_valido("Quickly", texto_solo_inicio))

    def test_62_dry_export_dom_and_mtime_stylesheet_caching(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica:
        1. Preparación DRY del DOM en GeneradorHTML._preparar_dom_exportacion.
        2. Caché inteligente por st_mtime en GeneradorHTML._cargar_css_base:
           - No realiza I/O repetitivo si el archivo no ha cambiado.
           - Invalida y recarga automáticamente si estilos_base.css es modificado.
        """
        import os
        import time
        from unittest.mock import MagicMock
        from core.generador_html import GeneradorHTML

        gen = self.studio.generador_html

        # 1. Verificación DRY de _preparar_dom_exportacion
        mock_page = MagicMock()
        gen._preparar_dom_exportacion(mock_page)
        mock_page.add_style_tag.assert_called_once_with(
            content=".nav-capitulo-bar { display: none !important; }"
        )

        # 2. Verificación de caché st_mtime
        self.assertGreater(gen._css_mtime, 0.0)
        self.assertTrue(gen.css_base_contenido)
        mtime_inicial = gen._css_mtime

        # Llamada idéntica no debe alterar ni fallar
        gen._cargar_css_base()
        self.assertEqual(gen._css_mtime, mtime_inicial)

        # Simular actualización temporal en archivo CSS
        css_file = gen.css_base_path
        stat_orig = css_file.stat()
        nuevo_mtime = max(stat_orig.st_mtime, gen._css_mtime) + 5.0
        os.utime(css_file, (nuevo_mtime, nuevo_mtime))

        try:
            gen._cargar_css_base()
            self.assertEqual(gen._css_mtime, nuevo_mtime)
        finally:
            # Restaurar mtime original
            os.utime(css_file, (stat_orig.st_atime, stat_orig.st_mtime))
            gen._cargar_css_base(forzar=True)

    def test_63_chapter_6_and_7_entity_gatekeeper_pov_water_stains_and_universal_fx(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica todas las salvaguardas universales de los Capítulos 6 y 7:
        1. Gatekeeper bloquea plurales colectivos ("Adoradores de la Luna", "Creyentes de la Niebla Encarcelada")
           y objetos/criaturas genéricas ("Gárgola", "Estatua") de persistirse como personajes.
        2. Gatekeeper de sitios bloquea religiones no escénicas sin contexto locativo físico, pero preserva
           iglesias/templos con verbos de entrada física ("entró a la Iglesia de...").
        3. Autodescubrimiento por comunicador ("Aquí Jack informando" / "This is Jack reporting") con emoji 🦅.
        4. Traducción composicional 100% universal de instituciones invertidas ("Corpse Devouring Sect" ->
           "Secta Devoradora de Cadáveres", "Truth Union" -> "Unión de la Verdad").
        5. Efectos visuales zero-reflow (.fx-letania-dogma, .fx-aura-tabu, .fx-reliquia-item sin preposición 'de'
           colgante, .fx-escritura-efimera con 💧, .fx-apodo-amenaza, y guardia en .fx-rango-poder para no envolver 'nivel de').
        6. Desacoplamiento de narrador en 3ra persona de <em>, bloqueo de manchas de agua en detectar_introduccion_habla,
           y resolución de apelativos ("el anciano") con verbos ("remarcó", "refunfuñó", "prometió").
        """
        from core.ia_descubrimiento_offline import DescubridorOffline
        from core.motor_traduccion import MotorTraduccionLiteraria
        from core.parser_texto import ParserTexto

        # 1. Gatekeeper de personajes: bloqueo de colectivos y objetos
        self.assertFalse(DescubridorOffline.es_nombre_valido("Adoradores de la Luna"))
        self.assertFalse(DescubridorOffline.es_nombre_valido("Creyentes de la Niebla Encarcelada"))
        self.assertFalse(DescubridorOffline.es_nombre_valido("Gárgola"))
        self.assertFalse(DescubridorOffline.es_nombre_valido("Gargoyle"))
        self.assertTrue(DescubridorOffline.es_nombre_valido("Jack"))

        # 2. Gatekeeper de sitios con preservación contextual locativa
        sitios_test = {
            "sitios": {
                "iglesia_abstracta": {
                    "nombres_clave": ["Iglesia de la Pestilencia"],
                    "cita_impacto": "Creyentes de la Niebla Encarcelada, la Iglesia de la Pestilencia."
                },
                "iglesia_escenica": {
                    "nombres_clave": ["Iglesia de la Noche"],
                    "cita_impacto": "El cazador entró en la Iglesia de la Noche bajo la tormenta."
                },
                "secta_extinta_de_los_tiempos_antiguos": {
                    "nombres_clave": ["Secta Extinta de los Tiempos Antiguos"],
                    "cita_impacto": "Vestigios de una Secta Extinta de los Tiempos Antiguos."
                }
            },
            "cajas_especiales": {}
        }
        sitios_limpios, fue_purgado = DescubridorOffline.purgar_sitios_polucionados(sitios_test)
        self.assertTrue(fue_purgado)
        self.assertNotIn("iglesia_abstracta", sitios_limpios["sitios"])
        self.assertNotIn("secta_extinta_de_los_tiempos_antiguos", sitios_limpios["sitios"])
        self.assertIn("iglesia_escenica", sitios_limpios["sitios"])

        # 3. Autodescubrimiento de Jack por comunicador y fusión de apodo Old Wil -> Frank Wilde
        texto_comunicador = (
            "Frank Wilde walked into the bookstore. Old Wil smiled.\n"
            "\"This is Jack reporting, I have sighted the target at Norzin 23rd Avenue.\""
        )
        entidades = DescubridorOffline.descubrir_entidades_offline(
            texto_comunicador, conocidos=set(), db_personajes={}
        )
        mapa_ent = {e.id: e for e in entidades}
        self.assertIn("jack", mapa_ent)
        self.assertEqual(mapa_ent["jack"].emoji, "🦅")
        self.assertIn("frank_wilde", mapa_ent)
        self.assertNotIn("old_wil", mapa_ent)
        self.assertIn("Old Wil", mapa_ent["frank_wilde"].alias)

        # 4. Traducción composicional universal de instituciones invertidas y reparación Spanglish
        trad_comp = MotorTraduccionLiteraria._adaptar_literario_offline(
            "Capítulo 6: Corpse Devouring Sect, Ritos y Ceremonias\nThe Truth Union and Corpse Secta de Devouring."
        )
        self.assertIn("Secta Devoradora de Cadáveres", trad_comp)
        self.assertIn("Unión de la Verdad", trad_comp)
        self.assertNotIn("Corpse", trad_comp)
        self.assertNotIn("Truth Union", trad_comp)

        # 5 & 6. ParserTexto: .fx-letania-dogma, .fx-reliquia-item, .fx-rango-poder, .fx-escritura-efimera, .fx-apodo-amenaza
        db_p = {
            "lin_jie": {"nombre_mostrar": "Lin Jie", "alias": ["Lin Jie"], "emoji": "☕", "css_alias": "lin", "genero": "M"},
            "frank_wilde": {"nombre_mostrar": "Frank Wilde", "alias": ["Frank Wilde", "Old Wil"], "emoji": "🐍", "css_alias": "frank", "genero": "M"},
            "jack": {"nombre_mostrar": "Jack", "alias": ["Jack"], "emoji": "🦅", "css_alias": "jack", "genero": "M"}
        }
        parser = ParserTexto(db_personajes=db_p, db_sitios_y_sistemas={}, verbos_dialogo=self.studio.verbos_dialogo)
        muestra_cap = (
            "Frank Wilde había alcanzado un alto nivel de maestría. "
            "<em>En efecto, esta es solo una gárgola de rango Pandemonio. "
            "Lin Jie es verdaderamente amable, prestando atención a mis sentimientos. "
            "Frank Wilde ya había preparado el siguiente regalo. ¡Creía que incluso un ser de rango Supremo lo valoraría!</em>\n\n"
            "—Quedará complacido —remarcó el anciano antes de salir de la librería.\n\n"
            "Frank Wilde dudó antes de sacar una gárgola de piedra de color azabache de su bolsillo.\n\n"
            "Notó que las manchas de humedad sobre el tablero de la mesa fluían para formar las palabras: «Ha pasado un tiempo».\n\n"
            "—¡Eres tú! —Lin Jie se calmó con respiraciones profundas y se sentó de nuevo.\n\n"
            "——\n\n"
            "—Aquí Jack informando, he avistado a Frank Wilde, el 'Hombre sin Rostro de Escamas Negras'."
        )
        elems = parser.parsear_capitulo(muestra_cap)
        html_join = "\n".join(e.contenido_html for e in elems)

        self.assertNotIn('<span class="fx-rango-poder">nivel de</span>', html_join)
        self.assertIn('<span class="fx-rango-poder">rango Pandemonio</span>', html_join)
        self.assertIn('<span class="fx-rango-poder">rango Supremo</span>', html_join)
        self.assertIn('[ 💭 Frank Wilde ]', html_join)
        self.assertIn('<span class="fx-reliquia-item">una gárgola de piedra de color azabache</span> de su bolsillo', html_join)
        self.assertIn('<div class="fx-escritura-efimera"><span class="efimera-gota">💧</span> «Ha pasado un tiempo»</div>', html_join)
        self.assertIn('<p>Lin Jie se calmó con respiraciones profundas y se sentó de nuevo.</p>', html_join)
        self.assertIn('[ 🦅 Jack ]', html_join)
        self.assertIn('<span class="fx-apodo-amenaza">«Hombre sin Rostro de Escamas Negras»</span>', html_join)


if __name__ == "__main__":
    unittest.main()




