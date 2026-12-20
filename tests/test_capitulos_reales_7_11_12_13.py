"""
tests/test_capitulos_reales_7_11_12_13.py - Suite de integración E2E sobre capítulos reales (<= 350 LOC).
Verifica la compilación real y el DOM final de los Capítulos 7, 11, 12 y 13 de
'no_soy_vasallo_del_dios_demonio' sin mocks sintéticos.
"""

import re
import sys
from pathlib import Path
from typing import List

import pytest
from bs4 import BeautifulSoup, Tag

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from main import StudioEngine
from tests.fixtures_helper import preparar_engine_capitulos_reales_hermetico, requiere_novela_local

pytestmark = requiere_novela_local("no_soy_vasallo_del_dios_demonio", "capitulos_crudos/capitulo_7.txt")


@pytest.fixture(scope="module")
def capitulos_compilados(tmp_path_factory):
    """Compila los capítulos reales 7, 11, 12 y 13 en un directorio aislado y devuelve sus DOM."""
    base_dir = Path(__file__).resolve().parent.parent
    tmp_bib = tmp_path_factory.mktemp("reales_7_11_12_13")
    slug = "no_soy_vasallo_del_dios_demonio"
    engine = preparar_engine_capitulos_reales_hermetico(
        base_dir, tmp_bib, slug, ("capitulo_7", "capitulo_11", "capitulo_12", "capitulo_13"),
    )
    resultados = {}
    for cap in ("capitulo_7", "capitulo_11", "capitulo_12", "capitulo_13"):
        html_path, _, html_str = engine.compilar_capitulo(slug, cap)
        assert html_path.exists(), f"No se generó el archivo HTML para {cap}"
        soup = BeautifulSoup(html_str, "html.parser")
        contenedor = soup.find(class_="hoja-lectura") or soup.find("main") or soup.find("body")
        assert contenedor is not None
        nodos: List[Tag] = [
            el for el in contenedor.find_all(["h1", "h2", "p", "div", "blockquote", "figure"], recursive=False)
        ]
        resultados[cap] = {
            "path": html_path,
            "html": html_str,
            "soup": soup,
            "nodos": nodos,
        }
    return resultados


def _texto_limpio(el: Tag) -> str:
    txt = re.sub(r"\s+", " ", el.get_text(" ", strip=True))
    return re.sub(r"\s+([.,;!?])", r"\1", txt)


def test_capitulo_7_real_manchas_de_agua_y_desacoplamiento(capitulos_compilados):
    """Verifica que el Capítulo 7 real conserve las 7 escrituras efímeras de manchas de agua y desacoples."""
    datos = capitulos_compilados["capitulo_7"]
    nodos = datos["nodos"]

    # 1. Título del capítulo
    assert nodos[0].name == "h1"
    assert "Capítulo 7: Gárgola" in _texto_limpio(nodos[0])

    # 2. Las 8 inscripciones líquidas (.fx-escritura-efimera) deben existir intactas
    efimeras = [el for el in nodos if "fx-escritura-efimera" in (el.get("class") or [])]
    textos_efimeras = [_texto_limpio(el) for el in efimeras]
    assert len(efimeras) == 8, f"Se esperaban 8 bloques .fx-escritura-efimera, se hallaron {len(efimeras)}: {textos_efimeras}"
    assert any("«Ha pasado un tiempo»" in t for t in textos_efimeras)
    assert any("«No.»" in t for t in textos_efimeras)
    assert any("«...»" in t for t in textos_efimeras)
    assert any(t for t in textos_efimeras if "despertado" in t or "despertar" in t)
    assert sum(1 for t in textos_efimeras if "«Sí.»" in t) == 4

    # 3. Las preguntas de Lin Jie durante el intercambio con las manchas son diálogos reales
    dialogos = [el for el in nodos if "linea-dialogo" in (el.get("class") or [])]
    textos_dialogos = [_texto_limpio(el) for el in dialogos]
    assert any("¿Fue porque le pedí" in t and "recomendara mi libro" in t and "[ ☕ Lin Jie ]" in t for t in textos_dialogos)
    assert any("Hacer que otros" in t and "propaguen mis propios libros" in t and "[ ☕ Lin Jie ]" in t for t in textos_dialogos)
    assert any(("¿Esto te beneficia?" in t or "¿Te beneficia esto?" in t) and "[ ☕ Lin Jie ]" in t for t in textos_dialogos)
    assert any("entonces no hay absolutamente ningún problema" in t and "solemnemente" in t for t in textos_dialogos)

    # 4. Pensamientos internos limpios sin verbos cognitivos colgados
    parrafos_normales = [el for el in nodos if el.name == "p" and "linea-dialogo" not in (el.get("class") or [])]
    textos_parrafos = [_texto_limpio(el) for el in parrafos_normales]
    assert any("antirrobo" in t for t in textos_parrafos)
    assert any("Lin Jie asintió con satisfacción" in t and "mostrador" in t for t in textos_parrafos)
    assert any("[ 💭 Lin Jie ]" in t and ("eso creía yo" in t or "demonios no son tan descuidados" in t) for t in textos_parrafos)
    assert any("[ 💭 Lin Jie ]" in t and "directo y conciso" in t for t in textos_parrafos)
    assert not any("rezongó Lin Jie para sus adentros" in t for t in textos_parrafos)


def test_capitulo_11_real_atribucion_y_regla_5b(capitulos_compilados):
    """Verifica la corrección de todos los hallazgos del Capítulo 11 real."""
    datos = capitulos_compilados["capitulo_11"]
    nodos = datos["nodos"]
    html = datos["html"]

    # 1. Título traducido
    assert nodos[0].name == "h1"
    assert _texto_limpio(nodos[0]) == "Capítulo 11: El amor es un campo de batalla"

    # 2. P003-P004: Cita tras dos puntos convertida en línea de diálogo de Ji Zhixiu
    dialogos = [el for el in nodos if "linea-dialogo" in (el.get("class") or [])]
    textos_dialogos = [_texto_limpio(el) for el in dialogos]
    assert any(
        ("Sí, fallé" in t or "Sí, he fracasado" in t or "Él escapó" in t)
        and "[ 🩸 Ji Zhixiu ]" in t
        for t in textos_dialogos
    )

    # 3. P005-P006: Pensamiento desacoplado de 'Lin Jie fruncía el ceño.'
    parrafos = [el for el in nodos if el.name == "p" and "linea-dialogo" not in (el.get("class") or [])]
    textos_parrafos = [_texto_limpio(el) for el in parrafos]
    assert any("[ 💭 Lin Jie ]" in t and "grave" in t for t in textos_parrafos)
    assert any("Lin Jie fruncía el ceño" in t or "Lin Jie frunció el ceño" in t for t in textos_parrafos)

    # 4. Verbo dicendi 'relató' / 'explicó' reconocido sin robo de turno por Lin Jie ni doble acotación
    linea_relato = next((el for el in dialogos if "Luché contra él" in _texto_limpio(el)), None)
    assert linea_relato is not None
    txt_relato = _texto_limpio(linea_relato)
    assert "[ 🩸 Ji Zhixiu ]" in txt_relato
    assert "[ ☕ Lin Jie ]" not in txt_relato
    assert len(linea_relato.find_all("span", class_="acotacion")) == 1

    # 5. Regla 5B: ningún párrafo narrativo mezcla <em> con oraciones narrativas fuera de <em>
    for p in parrafos:
        if p.find("em"):
            clon = BeautifulSoup(str(p), "html.parser")
            for tag in clon.find_all(["em", "span"]):
                tag.decompose()
            resto_plano = clon.get_text(" ", strip=True)
            assert resto_plano == "", f"Mezcla de narración y pensamiento en Cap 11: {p}"

    # 6. Cero términos residuales en inglés y cero '. —' antes de acotación
    assert "White Wolves" not in html
    assert "Norzin City" not in html
    assert "Faceless Black-scaled Man" not in html
    assert "Lobos Blancos" in html
    assert "Ciudad de Norzin" in html
    assert any(term in html for term in ("Hombre sin Rostro de Escamas Negras", "Hombre de escamas negras sin rostro", "hombre de escamas negras sin rostro"))
    for d in dialogos:
        hablas = d.find_all("span", class_="dialogo-habla")
        acots = d.find_all("span", class_="acotacion")
        if hablas and acots:
            txt_h = hablas[0].get_text(strip=True)
            assert not (txt_h.endswith(".") and not txt_h.endswith("...")), f"Punto espurio antes de acotación: {d}"


def test_capitulo_12_real_ruen_dialogos_y_pensamientos(capitulos_compilados):
    """Verifica la corrección de todos los hallazgos del Capítulo 12 real."""
    datos = capitulos_compilados["capitulo_12"]
    nodos = datos["nodos"]
    html = datos["html"]

    # 1. Título
    assert any(tit in _texto_limpio(nodos[0]) for tit in ("Capítulo 12: ¿Adónde se fue?", "Capítulo 12: ¿A dónde fue?"))

    parrafos = [el for el in nodos if el.name == "p" and "linea-dialogo" not in (el.get("class") or [])]
    textos_parrafos = [_texto_limpio(el) for el in parrafos]
    dialogos = [el for el in nodos if "linea-dialogo" in (el.get("class") or [])]
    textos_dialogos = [_texto_limpio(el) for el in dialogos]

    # 2. Pensamiento de Ruen sobre la gárgola desacoplado y con insignia [ 💭 Ruen ]
    assert any("gárgola de piedra" in t and "no parecía excepcional" in t for t in textos_parrafos)
    assert any("[ 💭 Ruen ]" in t and "hogares comunes" in t for t in textos_parrafos)
    assert any("su mirada recayó sobre ji zhixiu" in t.lower() for t in textos_parrafos)
    assert not any(t.startswith("sus adentros.") for t in textos_parrafos)

    # 3. Pensamiento de Ruen tras 'Ruen estaba perplejo.' desacoplado y con insignia
    assert any("Ruen estaba perplejo" in t for t in textos_parrafos)
    assert any("[ 💭 Ruen ]" in t and ("sentidos de rata" in t or "viejo" in t) for t in textos_parrafos)

    # 4. Ráfaga retórica '¿Eso es todo? ¡¿Eso es todo?!' detectada como pensamiento de Ruen y desacoplada
    assert any(
        t.startswith("[ 💭 Ruen ]") and "¿Eso es todo?" in t and "El ceño de Ruen" not in t
        for t in textos_parrafos
    )
    assert any(t.startswith("El ceño de Ruen se frunció.") or "ceño de Ruen" in t for t in textos_parrafos)

    # 5. '—Haa...' es diálogo de Ruen (no pensamiento de Ji Zhixiu) y desacoplado de la narrativa posterior
    assert any("Haa..." in t and "—dijo [ 🐀 Ruen ]." in t for t in textos_dialogos)
    assert any(t.startswith("Ruen hizo su mayor esfuerzo por calmarse") or "Ruen intentó con todas sus fuerzas" in t for t in textos_parrafos)

    # 6. Diálogo de Ruen traducido al español
    assert "Boss, what the hell are you doing?!" not in html
    assert any("qué demonios" in t and "[ 🐀 Ruen ]" in t for t in textos_dialogos)

    # 7. Verbo 'recriminó' reconocido como acotación única de Ji Zhixiu (sin secuestro de Ruen)
    linea_recrimino = next((el for el in dialogos if ("¡Cierra la boca!" in _texto_limpio(el) or "¡Cállate!" in _texto_limpio(el))), None)
    assert linea_recrimino is not None
    txt_rec = _texto_limpio(linea_recrimino)
    assert "[ 🩸 Ji Zhixiu ]" in txt_rec
    assert "[ 🐀 Ruen ]" not in txt_rec
    assert len(linea_recrimino.find_all("span", class_="acotacion")) == 1

    # 8. Onomatopeya ambiental en español y preservación de 'Sintiéndolo un poco extraño, Lin Jie preguntó:'
    sonidos = [el for el in nodos if "fx-sonido-ambiente" in (el.get("class") or [])]
    if sonidos:
        assert any("Tum" in _texto_limpio(el) or "Toc" in _texto_limpio(el) for el in sonidos)
    assert "Thump Thump Thump" not in html
    assert any("extraño, Lin Jie preguntó" in t for t in textos_parrafos)
    assert any("¿Ah? ¿Dónde está ese subordinado tuyo?" in t and "[ ☕ Lin Jie ]" in t for t in textos_dialogos)


def test_capitulo_13_real_estructura_pensamientos_y_titulos(capitulos_compilados):
    """Verifica la corrección de todos los hallazgos del Capítulo 13 real."""
    datos = capitulos_compilados["capitulo_13"]
    nodos = datos["nodos"]
    html = datos["html"]

    # 1. Título consistente con el cierre del capítulo
    assert _texto_limpio(nodos[0]) == "Capítulo 13: Determinación de Acero"

    parrafos = [el for el in nodos if el.name == "p" and "linea-dialogo" not in (el.get("class") or [])]
    textos_parrafos = [_texto_limpio(el) for el in parrafos]
    dialogos = [el for el in nodos if "linea-dialogo" in (el.get("class") or [])]

    # 2. Primera oración íntegra sin partir antes de «Rata»
    assert "jamás habría imaginado" in textos_parrafos[0] and "Rata" in textos_parrafos[0]

    # 3. Separación de prefijo narrativo indirecto, pensamiento directo, acción subordinada y continuación de pensamiento
    assert any(
        "Ji Zhixiu no sabía si estaba viendo" in t and "rojo sangre" in t
        for t in textos_parrafos
    )
    assert any(
        "[ 💭 Ji Zhixiu ]" in t and ("advertencia del propietario" in t or "advertencia del dueño" in t)
        for t in textos_parrafos
    )
    assert any(
        "Ji Zhixiu observaba a Lin Jie bajar" in t
        for t in textos_parrafos
    )
    assert any(
        t.startswith("[ 💭 Ji Zhixiu ]") and ("sospechas" in t or "falta de respeto" in t or "faltas de respeto" in t)
        for t in textos_parrafos
    )
    assert "pensó Ji Zhixiu mientras" not in html
    assert "marchar darse prisa" not in html

    # 4. '—Lee bien.' o '—Léelo bien.' sin espacio inicial tras raya ni errata 'Lée bien'
    assert "Lée bien" not in html
    linea_lee = next((el for el in dialogos if ("Léelo bien" in _texto_limpio(el) or "Lee bien" in _texto_limpio(el))), None)
    assert linea_lee is not None
    habla_lee = linea_lee.find("span", class_="dialogo-habla")
    assert habla_lee is not None
    assert any(habla_lee.get_text().strip().startswith(prefix) for prefix in ("Léelo bien", "Lee bien"))

    # 5. Títulos de obras con formato .fx-titulo-obra
    obras = [_texto_limpio(el) for el in datos["soup"].find_all("span", class_="fx-titulo-obra")]
    assert "«Así se templó el acero»" in obras
    assert "«Determinación de Acero»" in obras
