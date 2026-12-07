"""
scripts/scraping/url_guard.py - Guardián anti-SSRF, validador de redirecciones e interpolación segura.
"""

import ipaddress
import logging
import socket
from typing import Optional
from urllib.parse import urljoin, urlsplit

from scripts.scraping.models import ScraperError

logger = logging.getLogger("NovelaViva.URLGuard")

MAX_HTML_RESPONSE_BYTES: int = 10 * 1024 * 1024  # 10 MB
MAX_REDIRECTS: int = 5
_HOSTS_PROHIBIDOS = frozenset({
    "localhost", "localhost.localdomain", "metadata.google.internal",
    "metadata", "ip6-localhost", "ip6-loopback",
})


class URLInseguraError(ScraperError, ValueError):
    """Lanzada cuando una URL de scraping incumple las políticas anti-SSRF o de esquema."""


def es_ip_prohibida(ip_str: str) -> bool:
    """Determina si una dirección IPv4/IPv6 pertenece a rangos privados, loopback o reservados."""
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return bool(
        ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local
        or ip_obj.is_multicast or ip_obj.is_reserved or ip_obj.is_unspecified
    )


def validar_url_externa(url: str, resolver_dns: bool = True) -> str:
    """Valida que una URL utilice http/https y no apunte a hosts locales ni IPs privadas/reservadas."""
    if not isinstance(url, str) or not url.strip():
        raise URLInseguraError("La URL de scraping no puede estar vacía.")
    limpia = url.strip()
    partes = urlsplit(limpia)
    if partes.scheme.lower() not in ("http", "https"):
        raise URLInseguraError(f"Esquema URL no permitido ('{partes.scheme}'). Use http o https.")
    if partes.username is not None or partes.password is not None:
        raise URLInseguraError("No se permiten credenciales embebidas en la URL.")

    hostname = (partes.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise URLInseguraError(f"La URL no contiene un host válido: '{limpia}'")
    if hostname in _HOSTS_PROHIBIDOS or hostname.endswith((".local", ".internal", ".localhost")):
        raise URLInseguraError(f"Host local o interno bloqueado por protección SSRF: '{hostname}'")

    try:
        port = partes.port
    except ValueError as err:
        raise URLInseguraError(f"Puerto inválido en URL: '{limpia}'") from err

    try:
        ipaddress.ip_address(hostname)
        es_literal_ip = True
    except ValueError:
        es_literal_ip = False

    if es_literal_ip:
        if es_ip_prohibida(hostname):
            raise URLInseguraError(f"Dirección IP bloqueada por protección SSRF: '{hostname}'")
        return limpia

    if resolver_dns:
        puerto_efectivo = port or (443 if partes.scheme.lower() == "https" else 80)
        try:
            infos = socket.getaddrinfo(hostname, puerto_efectivo, type=socket.SOCK_STREAM)
        except socket.gaierror as err:
            raise URLInseguraError(f"No se pudo resolver el DNS del host '{hostname}': {err}") from err
        if not infos:
            raise URLInseguraError(f"Sin registros DNS para '{hostname}'.")
        for info in infos:
            ip_resuelta = str(info[4][0])
            if es_ip_prohibida(ip_resuelta):
                raise URLInseguraError(f"El host '{hostname}' resuelve a una IP interna bloqueada ({ip_resuelta}).")
    return limpia


def interpolar_url_capitulo(url_plantilla: str, numero: int, resolver_dns: bool = False) -> str:
    """Sustituye '{}' por el número de capítulo sin usar str.format() y valida la URL resultante."""
    if not isinstance(url_plantilla, str) or not url_plantilla.strip():
        raise URLInseguraError("La plantilla de URL no puede estar vacía.")
    num_int = int(numero)
    plantilla = url_plantilla.strip()
    url_final = plantilla.replace("{}", str(num_int), 1) if "{}" in plantilla else f"{plantilla.rstrip('/')}/{num_int}"
    return validar_url_externa(url_final, resolver_dns=resolver_dns)


def validar_enlace_navegacion(base_url: str, href: str) -> Optional[str]:
    """Resuelve un enlace relativo/absoluto de capítulo siguiente/anterior y verifica mismo dominio y seguridad."""
    if not href or not isinstance(href, str):
        return None
    href_limpio = href.strip()
    if not href_limpio or href_limpio.startswith(("#", "javascript:", "mailto:", "tel:", "data:")):
        return None
    candidata = urljoin(base_url, href_limpio)
    try:
        validar_url_externa(candidata, resolver_dns=False)
    except URLInseguraError as err:
        logger.debug(f"Enlace de navegación descartado por seguridad ({href_limpio}): {err}")
        return None
    base_host = (urlsplit(base_url).hostname or "").lower().removeprefix("www.")
    cand_host = (urlsplit(candidata).hostname or "").lower().removeprefix("www.")
    if base_host and cand_host and base_host != cand_host:
        return None
    return candidata
