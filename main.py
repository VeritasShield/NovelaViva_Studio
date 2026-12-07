"""
NovelaViva Studio - Hybrid Editorial Engine
==========================================
Fachada ligera de entrada CLI y re-exportación retrocompatible de StudioEngine (<= 350 LOC).
"""

import argparse

from core.cli_interactivo import Colores, ejecutar_cli_interactivo
from core.seguridad_rutas import resolver_directorio_novela, resolver_ruta_segura, sanitizar_nombre_capitulo, sanitizar_slug
from core.studio_engine import StudioEngine

__all__ = ["StudioEngine", "Colores", "ejecutar_cli_interactivo", "main"]


def main() -> None:
    """Punto de entrada principal con soporte de argumentos CLI."""
    parser = argparse.ArgumentParser(
        description="NovelaViva Studio - Hybrid Editorial Engine"
    )
    parser.add_argument("--list-novels", action="store_true", help="Lista las novelas en la biblioteca")
    parser.add_argument("--create-novel", type=str, help="Título de la nueva novela a crear")
    parser.add_argument("--genre", type=str, default="Fantasía", help="Género de la novela")
    parser.add_argument("--novel", type=str, help="Slug de la novela a procesar")
    parser.add_argument("--chapter", type=str, help="Nombre del capítulo a compilar (sin .txt)")
    parser.add_argument("--compile", action="store_true", help="Compilar capítulo automáticamente")
    parser.add_argument("--auto-confirm", action="store_true", help="Auto-confirmar nuevas entidades descubiertas")
    parser.add_argument("--pdf", action="store_true", default=False, help="Exportar a PDF (por defecto False)")
    parser.add_argument("--no-pdf", action="store_true", help="Omitir exportación a PDF")
    parser.add_argument("--ui", action="store_true", help="Inicia la interfaz gráfica local Web Studio")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Host para el servidor UI (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Puerto para el servidor UI (default: 8000)")

    args = parser.parse_args()

    if args.ui:
        from ui.server import start_server
        start_server(host=args.host, port=args.port)
        return

    studio = StudioEngine()

    if args.list_novels:
        novelas = studio.listar_novelas()
        print("Novelas en biblioteca:")
        for n in novelas:
            print(f" - {n}")
        return

    if args.create_novel:
        slug = studio.crear_novela(args.create_novel, args.genre)
        print(f"Novela creada con éxito: {slug}")
        return

    if args.novel and args.chapter and args.compile:
        clean_novel = sanitizar_slug(args.novel)
        clean_chapter = sanitizar_nombre_capitulo(args.chapter)
        print(f"Compilando {clean_chapter} para novela {clean_novel}...")
        novel_dir = resolver_directorio_novela(studio.biblioteca_path, clean_novel, debe_existir=True)
        raw_file = resolver_ruta_segura(novel_dir / "capitulos_crudos", f"{clean_chapter}.txt")
        with open(raw_file, "r", encoding="utf-8") as f:
            texto = f.read()

        reconocidos, nuevas = studio.escanear_capitulo(
            clean_novel, texto, auto_confirmar=args.auto_confirm
        )
        print(f"Personajes reconocidos: {len(reconocidos)}")
        print(f"Nuevas entidades: {len(nuevas)}")

        html_salida, pdf_salida, _ = studio.compilar_capitulo(
            slug=clean_novel,
            nombre_capitulo=clean_chapter,
            texto_crudo=texto,
            exportar_pdf=bool(args.pdf and not args.no_pdf),
        )
        print(f"HTML generado en: {html_salida}")
        if pdf_salida:
            print(f"PDF generado en: {pdf_salida}")
        return

    ejecutar_cli_interactivo(studio)


if __name__ == "__main__":
    main()
