"""
ui/api/efectos_catalogo_data.py - Catálogo canónico de efectos visuales Zero-Reflow (<= 350 LOC).
Define los estilos dinámicos atómicos y las capas del motor para el Estudio FX.
"""

from typing import Any, Dict

from core.fx_catalogo_data import ESTILOS_DINAMICOS_ATOMICOS

__all__ = ["CAPAS_MOTOR", "ESTILOS_DINAMICOS_ATOMICOS"]

CAPAS_MOTOR: Dict[str, Any] = {
    "escalas_intensidad": [
        {"id": "escala-susurro", "clase": "escala-susurro", "nombre": "Susurro (0.85em)", "muestra": "un tenue murmullo"},
        {"id": "escala-fuerte", "clase": "escala-fuerte", "nombre": "Énfasis Fuerte (1.15em)", "muestra": "palabras firmes"},
        {"id": "escala-grito", "clase": "escala-grito", "nombre": "Grito (1.30em)", "muestra": "¡Grito de combate!"},
        {"id": "escala-rugido", "clase": "escala-rugido", "nombre": "Rugido (2.4–3.6rem)", "muestra": "¡RUGIDO ATURDIDOR!"},
        {"id": "escala-colosal", "clase": "escala-colosal", "nombre": "Colosal (3.0–5.2rem)", "muestra": "¡COLOSAL!"},
        {"id": "escala-ensordecedor", "clase": "escala-ensordecedor", "nombre": "Ensordecedor (1.50em)", "muestra": "¡¡RUIDO RETUMBANTE!!"}
    ],
    "fisica_vocal": [
        {"id": "fx-grito", "clase": "fx-grito", "nombre": "Grito Desgarrador", "descripcion": "Tipografía agitada de alta tensión."},
        {"id": "fx-terror", "clase": "fx-terror", "nombre": "Terror Demencial", "descripcion": "Vibración escalofriante de pánico."},
        {"id": "fx-impacto", "clase": "fx-impacto", "nombre": "Onda de Choque", "descripcion": "Expansión súbita y temblor."},
        {"id": "fx-revelacion", "clase": "fx-revelacion", "nombre": "Revelación Sublime", "descripcion": "Destello gradual dorado."},
        {"id": "fx-locura", "clase": "fx-locura", "nombre": "Locura Psicodélica", "descripcion": "Gradiente cromático disonante."},
        {"id": "fx-susurro", "clase": "fx-susurro", "nombre": "Susurro Espectral", "descripcion": "Atenuación suave difusa."}
    ],
    "manifestacion_materia": [
        {"id": "fx-sangre", "clase": "fx-sangre", "nombre": "Sangre Letal", "descripcion": "Goteo carmesí y densidad visceral."},
        {"id": "fx-corte", "clase": "fx-corte", "nombre": "Corte del Vacío", "descripcion": "Tajo diagonal limpio que divide el texto."},
        {"id": "fx-fuego", "clase": "fx-fuego", "nombre": "Fuego Infernal", "descripcion": "Ascenso de brasas y calor abrasador."},
        {"id": "fx-hielo", "clase": "fx-hielo", "nombre": "Hielo Absoluto", "descripcion": "Cristalización y aliento blanco invernal."},
        {"id": "fx-veneno", "clase": "fx-veneno", "nombre": "Veneno Corrosivo", "descripcion": "Burbujeo ácido esmeralda."},
        {"id": "fx-luz", "clase": "fx-luz", "nombre": "Luz Sagrada", "descripcion": "Halo de purificación celestial."},
        {"id": "fx-oscuridad", "clase": "fx-oscuridad", "nombre": "Oscuridad Abismal", "descripcion": "Sombra corrupta y aberración cromática."}
    ]
}

