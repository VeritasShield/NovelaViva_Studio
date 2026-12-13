"""
core/paginacion_hojas_js.py - Plantilla JS canónica SSOT del paginador DOM `.nv-hoja-a4` (<= 350 LOC).
Consumida por `core/paginacion_hojas.py` para Playwright (PDF/WEBP) y vistas previas del navegador.
"""

import json
from typing import Sequence


def construir_script_paginacion_hojas_js(
    ancho_px: int,
    alto_px: int,
    pad_top_px: int,
    selectores_indivisibles: Sequence[str],
) -> str:
    """Genera el script JS canónico (async IIFE arrow) de paginación `.nv-hoja-a4`."""
    indiv_json = json.dumps(list(selectores_indivisibles))
    return f"""async (docArg, winArg) => {{
  const doc = docArg || document;
  const win = winArg || globalThis;
  const HOJA_W = {ancho_px};
  const HOJA_H = {alto_px};
  const PAD_Y = {pad_top_px};
  const INDIVISIBLES = {indiv_json};
  const cont = doc.querySelector(".novela-container") || doc.body;

  for (const img of Array.from(cont.querySelectorAll("img"))) {{
    img.style.removeProperty("max-height");
    img.loading = "eager";
    const esperaCarga = img.complete
      ? Promise.resolve()
      : new Promise((res) => {{
          const fin = () => res();
          img.addEventListener("load", fin, {{ once: true }});
          img.addEventListener("error", fin, {{ once: true }});
          setTimeout(fin, 4000);
        }});
    await esperaCarga;
    if (typeof img.decode === "function") {{
      await Promise.race([img.decode().catch(() => {{}}), new Promise((r) => setTimeout(r, 4000))]);
    }}
  }}
  if (doc.fonts && doc.fonts.ready) {{
    await Promise.race([doc.fonts.ready.catch(() => {{}}), new Promise((r) => setTimeout(r, 3000))]);
  }}
  await new Promise((r) => win.requestAnimationFrame(r));

  for (const hojaAnt of Array.from(cont.querySelectorAll(":scope > section.nv-hoja-a4"))) {{
    while (hojaAnt.firstChild) {{
      cont.insertBefore(hojaAnt.firstChild, hojaAnt);
    }}
    hojaAnt.remove();
  }}

  const cola = [];
  for (const el of Array.from(cont.children)) {{
    const st = win.getComputedStyle(el);
    if (st.display === "none" || el.tagName === "SCRIPT" || el.tagName === "STYLE") continue;
    cola.push(el);
    el.remove();
  }}
  for (const nodo of Array.from(cont.childNodes)) {{
    if (nodo.nodeType === (win.Node || Node).TEXT_NODE && !nodo.textContent.trim()) nodo.remove();
  }}

  const selIndiv = INDIVISIBLES.join(",");
  const esIndivisible = (el) => el.matches(selIndiv);
  const esEncabezado = (el) => /^H[1-3]$/i.test(el.tagName);
  const crearHoja = (num) => {{
    const s = doc.createElement("section");
    s.className = "nv-hoja-a4";
    s.dataset.pagina = String(num);
    cont.appendChild(s);
    return s;
  }};
  const desbordaHoja = (hoja) => {{
    const rectH = hoja.getBoundingClientRect();
    const limiteY = rectH.top + HOJA_H - PAD_Y;
    const ultimo = hoja.lastElementChild;
    if (!ultimo) return false;
    return hoja.scrollHeight > HOJA_H + 1 || ultimo.getBoundingClientRect().bottom > limiteY + 1;
  }};
  const ajustarIlustracionSiExcede = (hoja, el) => {{
    if (!el.matches("figure.ilustracion-editorial") || !desbordaHoja(hoja)) return;
    const img = el.querySelector("img");
    if (!img) return;
    const figcap = el.querySelector("figcaption");
    const extraCap = figcap ? figcap.getBoundingClientRect().height + 14 : 0;
    const utilH = HOJA_H - PAD_Y * 2 - extraCap - 42;
    img.style.maxHeight = `${{Math.max(140, Math.floor(utilH))}}px`;
  }};
  const contarLineasRange = (range) => {{
    const tops = new Set();
    for (const r of range.getClientRects()) {{
      if (r.width > 0.5 && r.height > 0.5) tops.add(Math.round(r.top / 4));
    }}
    return tops.size;
  }};
  const fondoRange = (range) => {{
    let maxB = -Infinity;
    for (const r of range.getClientRects()) {{
      if (r.width > 0.5 && r.height > 0.5 && r.bottom > maxB) maxB = r.bottom;
    }}
    return maxB === -Infinity ? range.getBoundingClientRect().bottom : maxB;
  }};
  const dividirParrafoEnLinea = (hoja, p) => {{
    const limiteY = hoja.getBoundingClientRect().top + HOJA_H - PAD_Y - 1;
    const walker = doc.createTreeWalker(p, (win.NodeFilter || NodeFilter).SHOW_TEXT);
    const cands = [];
    let textoVisto = false;
    let espPrev = false;
    let tn;
    while ((tn = walker.nextNode())) {{
      const txt = tn.nodeValue || "";
      for (const m of txt.matchAll(/\\S+/g)) {{
        if (textoVisto && (espPrev || m.index > 0)) {{
          cands.push({{ node: tn, offset: m.index }});
        }}
        textoVisto = true;
        espPrev = /\\s$/.test(txt.slice(m.index, m.index + m[0].length + 1));
      }}
      if (/\\s$/.test(txt)) espPrev = true;
    }}
    if (cands.length < 1) return null;

    let lo = 0, hi = cands.length - 1, best = -1;
    while (lo <= hi) {{
      const mid = (lo + hi) >> 1;
      const r = doc.createRange();
      r.setStart(p, 0);
      r.setEnd(cands[mid].node, cands[mid].offset);
      if (fondoRange(r) <= limiteY) {{
        best = mid;
        lo = mid + 1;
      }} else {{
        hi = mid - 1;
      }}
    }}
    if (best < 0) return null;

    const permiteSingleLine = hoja.children.length === 1;
    let elegido = -1;
    for (let idx = best; idx >= 0; idx--) {{
      const hR = doc.createRange();
      hR.setStart(p, 0);
      hR.setEnd(cands[idx].node, cands[idx].offset);
      const tR = doc.createRange();
      tR.setStart(cands[idx].node, cands[idx].offset);
      tR.setEnd(p, p.childNodes.length);
      const linH = contarLineasRange(hR);
      const linT = contarLineasRange(tR);
      if (linT === 0) continue;
      if ((linH >= 2 && linT >= 2) || (permiteSingleLine && linH >= 1 && linT >= 1)) {{
        elegido = idx;
        break;
      }}
    }}
    if (elegido < 0) return null;

    const punto = cands[elegido];
    const extR = doc.createRange();
    extR.setStart(punto.node, punto.offset);
    extR.setEnd(p, p.childNodes.length);
    const fragTail = extR.extractContents();
    if (!fragTail.textContent.trim() || !p.textContent.trim()) return null;
    const pTail = p.cloneNode(false);
    pTail.removeAttribute("id");
    pTail.appendChild(fragTail);
    for (const dup of Array.from(pTail.querySelectorAll("[id]"))) dup.removeAttribute("id");
    return pTail;
  }};

  const hojas = [];
  let hojaActual = crearHoja(1);
  hojas.push(hojaActual);

  while (cola.length > 0) {{
    const el = cola.shift();
    hojaActual.appendChild(el);

    if (esEncabezado(el) && cola.length > 0 && hojaActual.children.length > 1) {{
      const limiteY = hojaActual.getBoundingClientRect().top + HOJA_H - PAD_Y;
      if (el.getBoundingClientRect().bottom > limiteY - 90) {{
        hojaActual.removeChild(el);
        hojaActual = crearHoja(hojas.length + 1);
        hojas.push(hojaActual);
        hojaActual.appendChild(el);
        continue;
      }}
    }}

    if (desbordaHoja(hojaActual)) {{
      if (esIndivisible(el) || el.tagName !== "P") {{
        if (hojaActual.children.length > 1) {{
          hojaActual.removeChild(el);
          hojaActual = crearHoja(hojas.length + 1);
          hojas.push(hojaActual);
          hojaActual.appendChild(el);
        }}
        ajustarIlustracionSiExcede(hojaActual, el);
      }} else {{
        let tail = dividirParrafoEnLinea(hojaActual, el);
        if (tail) {{
          cola.unshift(tail);
          hojaActual = crearHoja(hojas.length + 1);
          hojas.push(hojaActual);
        }} else if (hojaActual.children.length > 1) {{
          hojaActual.removeChild(el);
          hojaActual = crearHoja(hojas.length + 1);
          hojas.push(hojaActual);
          hojaActual.appendChild(el);
          if (desbordaHoja(hojaActual)) {{
            tail = dividirParrafoEnLinea(hojaActual, el);
            if (tail) {{
              cola.unshift(tail);
              hojaActual = crearHoja(hojas.length + 1);
              hojas.push(hojaActual);
            }}
          }}
        }}
      }}
    }}
  }}

  for (let idx = hojas.length - 1; idx >= 0; idx--) {{
    if (hojas[idx].children.length === 0 && hojas.length > 1) {{
      hojas[idx].remove();
      hojas.splice(idx, 1);
    }}
  }}
  hojas.forEach((h, i) => {{ h.dataset.pagina = String(i + 1); }});

  const anims = typeof doc.getAnimations === "function" ? doc.getAnimations({{ subtree: true }}) : [];
  const paginas = hojas.map((h, i) => {{
    const animada = anims.some((a) => {{
      const t = a.effect && a.effect.target;
      return Boolean(t && h.contains(t));
    }});
    return {{ pagina: i + 1, animada, elementos: h.children.length }};
  }});
  return {{ total_paginas: hojas.length, ancho_px: HOJA_W, alto_px: HOJA_H, paginas }};
}}"""
