"""
tests/test_capitulos_reales_14_15_16.py - Suite de integración E2E sobre capítulos reales (<= 350 LOC).
Verifica la compilación real y el DOM final de los Capítulos 14, 15 y 16 de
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

pytestmark = requiere_novela_local("no_soy_vasallo_del_dios_demonio", "capitulos_crudos/capitulo_14.txt")


@pytest.fixture(scope="module")
def capitulos_compilados(tmp_path_factory):
    """Compila los capítulos reales 14, 15 y 16 en un directorio aislado y devuelve sus DOM."""
    base_dir = Path(__file__).resolve().parent.parent
    tmp_bib = tmp_path_factory.mktemp("reales_14_15_16")
    slug = "no_soy_vasallo_del_dios_demonio"
    engine = preparar_engine_capitulos_reales_hermetico(
        base_dir, tmp_bib, slug, ("capitulo_14", "capitulo_15", "capitulo_16"),
    )
    resultados = {}
    for cap in ("capitulo_14", "capitulo_15", "capitulo_16"):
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


def test_capitulo_14_real_alucinacion_y_separadores(capitulos_compilados):
    """Verifica la corrección de todos los hallazgos del Capítulo 14 real."""
    datos = capitulos_compilados["capitulo_14"]
    nodos = datos["nodos"]
    html = datos["html"]

    # 1. Título traducido
    assert nodos[0].name == "h1"
    h1_txt = _texto_limpio(nodos[0])
    assert h1_txt.startswith("Capítulo 14:")
    assert all(w not in h1_txt.lower() for w in ("chapter", "uncle", "ass"))
    assert any(
        tit in h1_txt
        for tit in (
            "Capítulo 14: ¡Tío, tus nalgas!",
            "Capítulo 14: ¡Tío, mis narices!",
            "Capítulo 14: ¡Tío tu abuela!",
            "Capítulo 14: ¡Tío ni qué narices!",
            "Capítulo 14: ¡Tío, y una mierda!",
        )
    )

    # 2. Sanación de alucinación de percepción: Ji Zhixiu vio a Lin Jie, no a sí misma ni a Frank Wilde
    parrafos = [el for el in nodos if el.name == "p" and "linea-dialogo" not in (el.get("class") or [])]
    textos_parrafos = [_texto_limpio(el) for el in parrafos]
    assert any("vio a Lin Jie" in t and ("estante" in t or "hojea" in t or "ojea" in t or "revisando" in t) for t in textos_parrafos)
    assert not any("vio a Ji Zhixiu" in t and ("estante" in t or "hojea" in t or "ojea" in t or "revisando" in t) for t in textos_parrafos)
    assert not any("vio a Frank Wilde" in t and ("estante" in t or "hojea" in t or "ojea" in t or "revisando" in t) for t in textos_parrafos)

    # 3. Desacoplamiento de pensamiento previo a cambio de escena
    idx_adm = next(
        (
            i for i, el in enumerate(nodos)
            if any(f in _texto_limpio(el) for f in ("¡Es simplemente demasiado admirable!", "¡Es sencillamente demasiado admirable!", "¡Es sencillamente admirable!"))
        ),
        None,
    )
    assert idx_adm is not None, "No se encontró el pensamiento sobre lo admirable"
    txt_adm = _texto_limpio(nodos[idx_adm])
    assert "[ 💭 Ji Zhixiu ]" in txt_adm
    assert idx_adm + 1 < len(nodos)
    idx_sig = idx_adm + 1
    if idx_sig < len(nodos) and "separador-escena" in (nodos[idx_sig].get("class") or []):
        idx_sig += 1
    assert idx_sig < len(nodos)
    assert any(p in _texto_limpio(nodos[idx_sig]) for p in ("Lin Jie estaba enderezando", "Lin Jie estaba ordenando"))
    if idx_sig > idx_adm + 1:
        assert len(datos["soup"].find_all(class_="separador-escena")) >= 1

    # 4. Pensamiento interno de Ji Zhixiu sobre el sello de Haywood
    assert any("[ 💭 Ji Zhixiu ]" in t and ("sello de Haywood" in t or "sigilo de Haywood" in t) and ("disipó" in t or "disipado" in t or "disipa" in t) for t in textos_parrafos)

    # 5. Título de obra formateado como «El Principito» o énfasis léxico neutro sin markdown residual
    titulos_obra = datos["soup"].find_all(class_=["fx-titulo-obra", "enfasis-lexico"])
    textos_obra = [_texto_limpio(t) for t in titulos_obra]
    assert any("principito" in t.lower() for t in textos_obra)
    assert "**" not in html

    # 6. Atribución exacta de diálogos de Joseph al entrar a la librería
    dialogos = [el for el in nodos if "linea-dialogo" in (el.get("class") or [])]
    textos_dialogos = [_texto_limpio(el) for el in dialogos]
    assert any(any(p in t for p in ("¿Eres el dueño de esta librería?", "¿Eres tú el dueño de esta librería?", "¿Es usted el dueño de esta librería?")) and "[ 🛡️ Joseph ]" in t for t in textos_dialogos)
    assert any(any(v in t for v in ("Sí, tío, así es", "Claro, tío, así es", "Así es, tío, el mismo", "Ajá, tío, así es", "Así es, tío")) and "[ ☕ Lin Jie ]" in t for t in textos_dialogos)
    assert any(("¿Tío?" in t or "¿«Tío»?" in t) and "[ 🛡️ Joseph ]" in t for t in textos_dialogos)
    assert any(any(p in t for p in ("¿Es tuya esta gárgola de piedra?", "¿Esta gárgola de piedra es tuya?", "¿Esta gárgola de piedra es suya?", "¿Es suya esta gárgola de piedra?")) and "[ 🛡️ Joseph ]" in t for t in textos_dialogos)

    # 7. Cero badges de Frank Wilde alucinados en este capítulo
    assert "[ 🐍 Frank Wilde ]" not in html


def test_capitulo_15_real_dialogo_asintio_y_vinetas(capitulos_compilados):
    """Verifica la corrección de todos los hallazgos del Capítulo 15 real."""
    datos = capitulos_compilados["capitulo_15"]
    nodos = datos["nodos"]
    html = datos["html"]

    # 1. Título
    assert nodos[0].name == "h1"
    assert any(
        tit in _texto_limpio(nodos[0])
        for tit in ("Capítulo 15: Amigos verdaderamente buenos", "Capítulo 15: Verdaderos buenos amigos")
    )

    # 2. Cero manchas de agua efímeras alucinadas en la conversación
    efimeras = datos["soup"].find_all(class_="fx-escritura-efimera")
    assert len(efimeras) == 0, f"Se hallaron escrituras efímeras alucinadas en Cap 15: {efimeras}"

    # 3. '— Sí — [ ☕ Lin Jie ] asintió' sin punto espurio antes de acotación
    dialogos = [el for el in nodos if "linea-dialogo" in (el.get("class") or [])]
    textos_dialogos = [_texto_limpio(el) for el in dialogos]
    assert any("— Sí — [ ☕ Lin Jie ] asintió" in t for t in textos_dialogos)

    # 4. Pensamiento de Joseph sobre el Viejo Wil y la gárgola
    parrafos = [el for el in nodos if el.name == "p" and "linea-dialogo" not in (el.get("class") or [])]
    textos_parrafos = [_texto_limpio(el) for el in parrafos]
    assert any(
        "[ 💭 Joseph ] Además de comprar o tomar prestados libros" in t
        and "gárgola de piedra aquí" in t
        for t in textos_parrafos
    )

    # 4b. Regresión idx 22 en Cap 15: pensamiento no se fusiona con '—Joseph frunció el ceño.'
    assert not any("—Joseph frunció" in t for t in textos_parrafos)
    assert any("Joseph frunció el ceño." in t for t in textos_parrafos)

    # 5. Viñeta dinámica climática: cita extraída del capítulo real, no cita estática del capítulo 1
    vinetas = datos["soup"].find_all("figure", class_="vineta-escena")
    if vinetas:
        textos_vinetas = [_texto_limpio(v) for v in vinetas]
        assert any(any(k in t for k in ("Joseph", "librería", "tío", "señor", "cuidadoso")) for t in textos_vinetas)
        assert not any("El joven de la librería sonrió cálidamente" in t for t in textos_vinetas)


def test_capitulo_16_real_titulos_reacciones_y_conciencia(capitulos_compilados):
    """Verifica la corrección de todos los hallazgos del Capítulo 16 real."""
    datos = capitulos_compilados["capitulo_16"]
    nodos = datos["nodos"]
    soup = datos["soup"]
    html = datos["html"]

    # 1. Título
    assert nodos[0].name == "h1"
    assert any(tit in _texto_limpio(nodos[0]) for tit in ("Capítulo 16: Cuento infantil para la hora de dormir", "Capítulo 16: Un cuento infantil para antes de dormir"))

    # 2. Títulos de obras con .fx-titulo-obra
    titulos_obra = soup.find_all(class_="fx-titulo-obra")
    textos_obra = [_texto_limpio(t) for t in titulos_obra]
    assert any("semilla del abismo" in t.lower() for t in textos_obra)
    assert any("principito" in t.lower() for t in textos_obra)

    # 3. Reacción muda pura sin falso '—dijo'
    reaccion_muda = soup.find(class_="fx-reaccion-muda")
    assert reaccion_muda is not None, "No se generó el span .fx-reaccion-muda"
    assert any(punct in reaccion_muda.get_text() for punct in ("¡!", "¡...!"))
    linea_muda = reaccion_muda.find_parent("p", class_="linea-dialogo")
    assert linea_muda is not None
    assert "—dijo" not in _texto_limpio(linea_muda)

    # 4. Diálogos de Joseph y Lin Jie
    dialogos = [el for el in nodos if "linea-dialogo" in (el.get("class") or [])]
    textos_dialogos = [_texto_limpio(el) for el in dialogos]
    assert any("¿Un cuento infantil?" in t and "[ 🛡️ Joseph ]" in t for t in textos_dialogos)
    assert any("mejor cuento infantil" in t and "[ ☕ Lin Jie ]" in t for t in textos_dialogos)
    assert any("Dámelo" in t and "[ 🛡️ Joseph ]" in t for t in textos_dialogos)

    # 5. Gating de personaje inconsciente: Joseph desmayado no piensa al final del capítulo
    parrafos = [el for el in nodos if el.name == "p" and "linea-dialogo" not in (el.get("class") or [])]
    textos_parrafos = [_texto_limpio(el) for el in parrafos]
    assert any("[ 💭 Lin Jie ] ¿Pero por qué se desmayaría de repente?" in t for t in textos_parrafos)
    assert any("¡No debería tener nada que ver con este libro" in t for t in textos_parrafos)
    assert not any("[ 💭 Joseph ]" in t and "desmayaría" in t for t in textos_parrafos)
    assert any("[ 💭 Lin Jie ] En este mundo, la gente no debería simplemente desmayarse al ver «El Principito»" in t or "[ 💭 Lin Jie ] En este mundo, la gente no se desmaya" in t for t in textos_parrafos)
