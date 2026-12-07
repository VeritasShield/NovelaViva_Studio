"""
NovelaViva Studio - Resolución de Identidad Difusa Universal
============================================================
Resuelve identidades de entidades con posibles erratas morfosintácticas u OCR (Levenshtein <= 1).
"""

from typing import Any, Dict, Optional

from core.ia_arquetipos_paleta import distancia_edicion_levenshtein


def resolver_identidad_difusa_universal(
    nombre_candidato: str,
    entidades_conocidas: Dict[str, Any]
) -> Optional[str]:
    """
    Resuelve la identidad de un nombre con posible errata OCR/morfosintáctica (Levenshtein <= 1).
    Restricciones estrictas anti-falsos positivos:
    - Coincidencia exacta de cantidad de tokens o sub-token >= 5 caracteres.
    - Para nombres de 1 sola palabra: longitud mínima >= 4 con anclaje de bordes.
    - Para múltiples palabras: a lo sumo un token puede tener distancia == 1.
    """
    if not nombre_candidato or not entidades_conocidas:
        return None

    cand_tokens = [t.lower() for t in nombre_candidato.strip().split() if t.strip()]
    if not cand_tokens:
        return None

    num_tokens_cand = len(cand_tokens)
    if num_tokens_cand == 1 and len(cand_tokens[0]) < 4:
        return None

    for pid, pdata in entidades_conocidas.items():
        nombres_comparar = []
        if isinstance(pdata, dict):
            if pdata.get("nombre_mostrar"):
                nombres_comparar.append(pdata["nombre_mostrar"])
            for al in pdata.get("alias", []):
                if al and al not in nombres_comparar:
                    nombres_comparar.append(al)
        elif isinstance(pdata, str):
            nombres_comparar.append(pdata)

        for ref_nombre in nombres_comparar:
            ref_tokens = [t.lower() for t in ref_nombre.strip().split() if t.strip()]
            if len(ref_tokens) == num_tokens_cand:
                if num_tokens_cand == 1:
                    c_tok = cand_tokens[0]
                    r_tok = ref_tokens[0]
                    if len(c_tok) < 4 or len(r_tok) < 4:
                        continue
                    if len(c_tok) == 4 or len(r_tok) == 4:
                        if not (c_tok[:2] == r_tok[:2] and c_tok[-1] == r_tok[-1]):
                            continue
                    if distancia_edicion_levenshtein(c_tok, r_tok) <= 1:
                        return pid
                else:
                    distancias = [distancia_edicion_levenshtein(c, r) for c, r in zip(cand_tokens, ref_tokens)]
                    if all(d <= 1 for d in distancias) and sum(distancias) <= 1:
                        return pid
            elif num_tokens_cand == 1 and len(cand_tokens[0]) >= 5:
                cand = cand_tokens[0]
                for r_tok in ref_tokens:
                    if len(r_tok) >= 5 and distancia_edicion_levenshtein(cand, r_tok) <= 1:
                        return pid

    return None

