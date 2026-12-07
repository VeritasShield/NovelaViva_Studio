"""
core/cli_interactivo.py - Interfaz interactiva de línea de comandos para NovelaViva Studio (<= 350 LOC).
"""

from typing import Any

from core.seguridad_rutas import resolver_directorio_novela, resolver_ruta_segura, sanitizar_nombre_capitulo, sanitizar_slug


class Colores:
    RESET, BOLD, GREEN, BLUE, CYAN, YELLOW, RED, MAGENTA = (
        "\033[0m", "\033[1m", "\033[92m", "\033[94m", "\033[96m", "\033[93m", "\033[91m", "\033[95m"
    )


def ejecutar_cli_interactivo(studio: Any) -> None:
    """Ejecuta la interfaz de línea de comandos interactiva."""
    print(f"\n{Colores.CYAN}{Colores.BOLD}=== NOVELAVIVA STUDIO v1.0 ==={Colores.RESET}")
    print(f"{Colores.CYAN}Motor Editorial Híbrido Autónomo (HTML5 + CSS v4.0 + SVG Puro + PDF){Colores.RESET}\n")

    novelas = studio.listar_novelas()
    print(f"{Colores.BOLD}Novelas en Biblioteca:{Colores.RESET}")
    for idx, nov in enumerate(novelas, 1):
        print(f"  [{idx}] {nov}")
    print("  [0] Crear Nueva Novela")

    eleccion = input(f"\n{Colores.YELLOW}Selecciona una opción: {Colores.RESET}").strip()
    slug_seleccionado = ""

    if eleccion == "0":
        titulo = input(f"{Colores.BOLD}Título de la Novela: {Colores.RESET}").strip()
        genero = input(f"{Colores.BOLD}Género (ej: LitRPG, Fantasía, Misterio): {Colores.RESET}").strip()
        slug_seleccionado = studio.crear_novela(titulo, genero)
        print(f"{Colores.GREEN}✓ Novela creada en biblioteca_novelas/{slug_seleccionado}/{Colores.RESET}")
    else:
        try:
            num = int(eleccion)
            if 1 <= num <= len(novelas):
                slug_seleccionado = novelas[num - 1]
            else:
                print(f"{Colores.RED}Opción inválida.{Colores.RESET}")
                return
        except ValueError:
            slug_seleccionado = eleccion

    slug_seleccionado = sanitizar_slug(slug_seleccionado)
    print(f"\n{Colores.GREEN}Novela activa: {slug_seleccionado}{Colores.RESET}")
    novel_dir = resolver_directorio_novela(studio.biblioteca_path, slug_seleccionado, debe_existir=True)
    capitulos_crudos = list((novel_dir / "capitulos_crudos").glob("*.txt"))

    print(f"\n{Colores.BOLD}Capítulos crudos disponibles:{Colores.RESET}")
    for idx, c in enumerate(capitulos_crudos, 1):
        print(f"  [{idx}] {c.stem}")
    print("  [0] Pegar nuevo texto directamente")

    opc_cap = input(f"\n{Colores.YELLOW}Selecciona un capítulo: {Colores.RESET}").strip()
    nombre_cap = "capitulo_nuevo"
    texto_crudo = ""

    if opc_cap == "0":
        nombre_cap = sanitizar_nombre_capitulo(input("Nombre del archivo (ej: capitulo_1): ").strip())
        print("Pega el texto a continuación (termina con una línea que contenga solo EOF):")
        lineas = []
        while True:
            try:
                linea = input()
                if linea.strip() == "EOF":
                    break
                lineas.append(linea)
            except EOFError:
                break
        texto_crudo = "\n".join(lineas)
        raw_target = resolver_ruta_segura(novel_dir / "capitulos_crudos", f"{nombre_cap}.txt")
        with open(raw_target, "w", encoding="utf-8") as f:
            f.write(texto_crudo)
    else:
        try:
            idx_c = int(opc_cap) - 1
            if 0 <= idx_c < len(capitulos_crudos):
                cap_file = capitulos_crudos[idx_c]
                nombre_cap = cap_file.stem
                with open(cap_file, "r", encoding="utf-8") as f:
                    texto_crudo = f.read()
        except ValueError:
            print(f"{Colores.RED}Selección inválida.{Colores.RESET}")
            return

    print(f"\n{Colores.CYAN}--- PASO 3: Fast Scan de Personajes ---{Colores.RESET}")
    reconocidos, nuevas = studio.escanear_capitulo(slug_seleccionado, texto_crudo)
    print(f"{Colores.BOLD}Personajes Registrados Detectados:{Colores.RESET}")
    for r in reconocidos:
        print(f"  {Colores.GREEN}✓ {r}{Colores.RESET}")

    if nuevas:
        print(f"\n{Colores.YELLOW}Nuevas Entidades Sugeridas por IA:{Colores.RESET}")
        for n in nuevas:
            print(f"  [ {n.emoji} ] {n.nombre_mostrar} ({n.id}) - {n.personalidad}")
            conf = input(f"  ¿Confirmar y persistir '{n.nombre_mostrar}' para siempre? [S/N]: ").strip().lower()
            if conf in ["s", "si", "y", "yes"]:
                if getattr(n, "tipo", "personaje") == "sitio":
                    studio.gestor_ia.persistir_sitio(slug_seleccionado, n)
                else:
                    studio.gestor_ia.persistir_personaje(slug_seleccionado, n)
                print(f"  {Colores.GREEN}✓ Guardado en base de datos de universo{Colores.RESET}")

    print(f"\n{Colores.CYAN}--- PASO 4: Compilación Instantánea HTML5/PDF ---{Colores.RESET}")
    html_salida, pdf_salida, _ = studio.compilar_capitulo(slug_seleccionado, nombre_cap, texto_crudo)
    print(f"{Colores.GREEN}✓ HTML5 compilado con éxito:{Colores.RESET} {html_salida}")
    if pdf_salida and pdf_salida.exists():
        print(f"{Colores.GREEN}✓ PDF exportado con éxito:{Colores.RESET} {pdf_salida}")
    else:
        print(f"{Colores.YELLOW}ℹ Para exportar a PDF, abre el HTML en tu navegador y selecciona 'Imprimir a PDF'.{Colores.RESET}")
