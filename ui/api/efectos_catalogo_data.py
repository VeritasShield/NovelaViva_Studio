"""
ui/api/efectos_catalogo_data.py - Catálogo canónico de efectos visuales Zero-Reflow (<= 350 LOC).
Define los estilos dinámicos atómicos y las capas del motor para el Estudio FX.
"""

from typing import Any, Dict, List

ESTILOS_DINAMICOS_ATOMICOS: List[Dict[str, Any]] = [
    {
        "id": "aura-oscura",
        "clase": "fx-aura-oscura",
        "nombre": "Aura Oscura",
        "categoria": "dinamico",
        "color_muestra": "#c084fc",
        "descripcion": "Resplandor violáceo profundo con sombra esotérica."
    },
    {
        "id": "susurro-mental",
        "clase": "fx-susurro-mental",
        "nombre": "Susurro Mental",
        "categoria": "dinamico",
        "color_muestra": "#93c5fd",
        "descripcion": "Prosa en cursiva celeste etérea para telepatía y monólogos íntimos."
    },
    {
        "id": "eco-metalico",
        "clase": "fx-eco-metalico",
        "nombre": "Eco Metálico",
        "categoria": "dinamico",
        "color_muestra": "#e2e8f0",
        "descripcion": "Brillo de acero pulido con espaciado expandido."
    },
    {
        "id": "resplandor-divino",
        "clase": "fx-resplandor-divino",
        "nombre": "Resplandor Divino",
        "categoria": "dinamico",
        "color_muestra": "#fef08a",
        "descripcion": "Aura dorada solar con destellos sacros de alta pureza."
    },
    {
        "id": "glamour-fae",
        "clase": "fx-glamour-fae",
        "nombre": "Glamour Fae",
        "categoria": "dinamico",
        "color_muestra": "#f472b6",
        "descripcion": "Espejismo rosado seductor e ilusorio de criaturas feéricas."
    },
    {
        "id": "pesadilla-vacio",
        "clase": "fx-pesadilla-vacio",
        "nombre": "Pesadilla del Vacío",
        "categoria": "dinamico",
        "color_muestra": "#a855f7",
        "descripcion": "Distorsión dimensional abisal con sombra envolvente."
    },
    {
        "id": "calor-magma",
        "clase": "fx-calor-magma",
        "nombre": "Calor de Magma",
        "categoria": "dinamico",
        "color_muestra": "#fb923c",
        "descripcion": "Calor ardiente anaranjado y brasas incandescentes."
    },
    {
        "id": "escarcha-artica",
        "clase": "fx-escarcha-artica",
        "nombre": "Escarcha Ártica",
        "categoria": "dinamico",
        "color_muestra": "#67e8f9",
        "descripcion": "Gélido brillo cian cristalino de congelación absoluta."
    },
    {
        "id": "chispa-electrica",
        "clase": "fx-chispa-electrica",
        "nombre": "Chispa Eléctrica",
        "categoria": "dinamico",
        "color_muestra": "#fde047",
        "descripcion": "Destello eléctrico amarillo vibrante de alta tensión."
    },
    {
        "id": "intencion-asesina",
        "clase": "fx-intencion-asesina",
        "nombre": "Intención Asesina",
        "categoria": "dinamico",
        "color_muestra": "#f87171",
        "descripcion": "Sed de sangre carmesí profunda con pulso oscuro y letal."
    },
    {
        "id": "inscripcion-liquida",
        "clase": "fx-inscripcion-liquida",
        "nombre": "Inscripción Líquida",
        "categoria": "dinamico",
        "color_muestra": "#38bdf8",
        "descripcion": "Letras translúcidas acuáticas con fulgor etéreo sobre superficies."
    },
    {
        "id": "sello-contrato",
        "clase": "fx-sello-contrato",
        "nombre": "Sello de Contrato",
        "categoria": "dinamico",
        "color_muestra": "#fbbf24",
        "descripcion": "Brillo rúnico ámbar con subrayado punteado y ligadura mágica."
    },
    {
        "id": "impacto-metalico",
        "clase": "fx-impacto-metalico",
        "nombre": "Impacto Metálico",
        "categoria": "dinamico",
        "color_muestra": "#cbd5e1",
        "descripcion": "Resonancia fría de titanio y acero con relieve sólido."
    },
    {
        "id": "delirio-protagonista",
        "clase": "fx-delirio-protagonista",
        "nombre": "Delirio del Protagonista",
        "categoria": "dinamico",
        "color_muestra": "#fde68a",
        "descripcion": "Malentendido cómico en dorado cálido y cursiva ingenua."
    }
]

CAPAS_MOTOR: Dict[str, Any] = {
    "escalas_intensidad": [
        {"id": "escala-susurro", "clase": "escala-susurro", "nombre": "Susurro (0.85em)", "muestra": "un tenue murmullo"},
        {"id": "escala-fuerte", "clase": "escala-fuerte", "nombre": "Énfasis Fuerte (1.15em)", "muestra": "palabras firmes"},
        {"id": "escala-grito", "clase": "escala-grito", "nombre": "Grito (1.30em)", "muestra": "¡Grito de combate!"},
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

