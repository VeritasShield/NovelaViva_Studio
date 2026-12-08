"""
core/auditoria_redaccion.py - Redacción recursiva de credenciales en trazas de auditoría (<= 110 LOC).
Garantiza cero exposición de API keys, query params ?key= o cabeceras sensibles en disco/UI.
"""

import hashlib
import re
from typing import Any, FrozenSet, Optional

REDACTION_TOKEN = "[REDACTED]"

_RE_URL_QUERY_SECRET = re.compile(
    r'([?&](?:key|api_key|apikey|token)=)([^&\s\'"<>#]+)',
    re.IGNORECASE,
)
_RE_GOOGLE_API_KEY = re.compile(r'(?<![0-9A-Za-z_-])AIza[0-9A-Za-z_-]{20,}(?![0-9A-Za-z_-])')
_RE_AQ_TOKEN = re.compile(r'(?<![0-9A-Za-z_.-])AQ\.[A-Za-z0-9_-]{15,}(?![A-Za-z0-9_-])')
_RE_SK_TOKEN = re.compile(r'(?<![0-9A-Za-z_-])sk-[A-Za-z0-9]{20,}(?![A-Za-z0-9])')
_RE_BEARER_TOKEN = re.compile(
    r'(\bBearer\s+)([A-Za-z0-9._~+/=-]{8,})',
    re.IGNORECASE,
)
_RE_HEADER_KV_SECRET = re.compile(
    r'((?:x-goog-api-key|api[-_]?key|authorization)\s*[:=]\s*["\']?)(?!Bearer\s)([^\s"\',;}\]]+)',
    re.IGNORECASE,
)

_SENSITIVE_DICT_KEYS: FrozenSet[str] = frozenset({
    "api_key",
    "apikey",
    "key",
    "x-goog-api-key",
    "authorization",
    "secret",
    "password",
    "token",
    "access_token",
    "refresh_token",
    "gemini_api_key",
})


def huella_secreto(secreto: Optional[str]) -> str:
    """Retorna una huella SHA-256 truncada no reversible para correlación sin exponer el secreto."""
    if not secreto:
        return ""
    digest = hashlib.sha256(secreto.encode("utf-8")).hexdigest()[:8]
    return f"sha256:{digest}"


def redactar_texto(texto: str, token: str = REDACTION_TOKEN) -> str:
    """Enmascara URLs con ?key=, claves AIza/AQ/sk, tokens Bearer y cabeceras de autenticación."""
    if not texto:
        return texto
    resultado = _RE_URL_QUERY_SECRET.sub(lambda m: f"{m.group(1)}{token}", texto)
    resultado = _RE_GOOGLE_API_KEY.sub(lambda _m: token, resultado)
    resultado = _RE_AQ_TOKEN.sub(lambda _m: token, resultado)
    resultado = _RE_SK_TOKEN.sub(lambda _m: token, resultado)
    resultado = _RE_BEARER_TOKEN.sub(lambda m: f"{m.group(1)}{token}", resultado)
    resultado = _RE_HEADER_KV_SECRET.sub(lambda m: f"{m.group(1)}{token}", resultado)
    return resultado


def redactar_secretos(valor: Any) -> Any:
    """Sanitiza recursivamente dicts, listas, tuplas y cadenas preservando metadatos seguros."""
    if isinstance(valor, dict):
        sanitizado: dict[Any, Any] = {}
        for k, v in valor.items():
            clave_norm = str(k).strip().lower()
            if clave_norm in _SENSITIVE_DICT_KEYS and v not in (None, ""):
                sanitizado[k] = REDACTION_TOKEN
            else:
                clave_limpia = redactar_texto(k) if isinstance(k, str) else k
                sanitizado[clave_limpia] = redactar_secretos(v)
        return sanitizado
    if isinstance(valor, list):
        return [redactar_secretos(item) for item in valor]
    if isinstance(valor, tuple):
        return tuple(redactar_secretos(item) for item in valor)
    if isinstance(valor, str):
        return redactar_texto(valor)
    return valor
