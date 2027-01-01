"""Downloads the newest rent boleto from the agency's client area (Imobsoft API)."""

from __future__ import annotations

import base64
import json
import ssl
from datetime import datetime

import httpx

from config.settings import Settings

API_URL = "https://cadimo.imobsoft.com.br:8053"
# Chave fixa do JavaScript do site: só embaralha os campos, não é segredo nosso.
_KEY = "7Qg$gm&SDcY$g$Ld"


def _xor(text: str) -> str:
    return "".join(chr(ord(c) ^ ord(_KEY[i % len(_KEY)])) for i, c in enumerate(text))


def encode(text: str) -> str:
    hexed = "".join(f"{ord(c):02x}" for c in _xor(text))
    return base64.urlsafe_b64encode(hexed.encode()).decode().rstrip("=")


def decode(text: str) -> str:
    hexed = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)).decode()
    return _xor(bytes.fromhex(hexed).decode("latin-1"))


def _get(client: httpx.Client, path: str, headers: dict[str, str]):
    response = client.get(path, headers=headers)
    response.raise_for_status()
    # O site devolve o token como texto puro e o resto como JSON.
    try:
        return response.json()
    except ValueError:
        return response.text.strip()


def fetch_latest_boleto(settings: Settings, transport: httpx.BaseTransport | None = None) -> tuple[bytes, str]:
    """Return (pdf, filename) of the boleto with the latest due date. Raises on any failure."""
    # O site só aceita cifra com troca de chave RSA, que o Python 3.12 deixa de fora por padrão.
    tls = ssl.create_default_context()
    tls.set_ciphers("DEFAULT")
    with httpx.Client(base_url=API_URL, timeout=30.0, transport=transport, verify=tls) as client:
        jwt = _get(client, "/ValidaImobiliaria", {"token-conta": settings.rent_site_token})
        payload = jwt.split(".")[1]
        sub = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["sub"]
        headers = {"Authorization": f"Bearer {jwt}", "token-imob": decode("".join(sub.split())).strip()}

        user = _get(client, "/AutenticaCliente", {
            **headers,
            "usuario": encode("".join(c for c in settings.rent_site_cpf if c.isalnum())),
            "password": encode(settings.rent_site_password),
        })
        if not isinstance(user, dict) or not user.get("pes_isn"):
            raise ValueError("Login recusado pelo site da imobiliária.")

        receipts = _get(client, "/CarregaRecibosAC", {**headers, "codigo_cliente": str(user["pes_isn"])})
        if not receipts:
            raise ValueError("O site não listou nenhum boleto.")
        latest = max(receipts, key=lambda r: datetime.strptime(r["vencimento"][:10], "%d.%m.%Y"))

        receipt = _get(client, "/GerarRecibo", {**headers, "codigo_recibo": str(latest["isn"])})
        return base64.b64decode(receipt["base64"]), f"boleto_{latest['isn']}.pdf"
