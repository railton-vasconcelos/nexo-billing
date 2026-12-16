"""Enel Ceará digital invoice capture via IMAP email and local PDF unlock/parsing (zero CAPTCHA)."""

from __future__ import annotations

import email
import imaplib
import io
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from email.header import decode_header
from email.message import Message
from typing import Literal

from pypdf import PdfReader, PdfWriter

from backend.domain.billing import parse_billing_month, quantize_money
from config.settings import Settings

logger = logging.getLogger(__name__)

EnelStatus = Literal["success", "not_found", "auth_error", "email_error", "pdf_error"]

BRL_VALUE_RE = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2})")
DATE_BR_RE = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})\b")
UC_RE = re.compile(r"(?:instala[çc][ãa]o|uc)[^\d]{0,12}(\d{5,12})", re.IGNORECASE)
CLIENT_RE = re.compile(r"(?:n[°º]?\s*do\s*cliente|cliente)[^\d]{0,12}(\d{5,12})", re.IGNORECASE)


@dataclass(frozen=True)
class EnelInvoiceResult:
    status: EnelStatus
    amount: Decimal | None = None
    due_date: date | None = None
    uc_found: str | None = None
    pdf_bytes: bytes | None = None
    pdf_filename: str | None = None
    reason: str = ""
    saved_pdf_path: str | None = None


def unlock_and_extract_enel_pdf(
    pdf_bytes: bytes,
    password: str | None = None,
) -> tuple[str, bytes, bool]:
    """Decrypt an Enel Ceará PDF using the first 5 CPF digits (if encrypted) and extract text.

    Returns (extracted_text, unlocked_pdf_bytes, was_encrypted).
    """
    reader = PdfReader(io.BytesIO(pdf_bytes))
    was_encrypted = bool(reader.is_encrypted)
    if was_encrypted:
        pwd = (password or "").strip()
        if not pwd:
            raise ValueError(
                "O PDF da Enel está protegido por senha (5 primeiros dígitos do CPF) e ENEL_PDF_PASSWORD não está configurado."
            )
        dec_result = reader.decrypt(pwd)
        if dec_result == 0:
            raise ValueError("Senha do PDF da Enel rejeitada (verifique ENEL_PDF_PASSWORD no .env).")

    pages_text: list[str] = []
    for page in reader.pages[:4]:
        txt = (page.extract_text() or "").strip()
        if txt:
            pages_text.append(txt)

    unlocked_bytes = pdf_bytes
    if was_encrypted:
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        out_buf = io.BytesIO()
        writer.write(out_buf)
        unlocked_bytes = out_buf.getvalue()

    return "\n".join(pages_text), unlocked_bytes, was_encrypted


def parse_enel_text(
    text: str,
    *,
    expected_uc: str | None = None,
    expected_client: str | None = None,
) -> tuple[Decimal | None, date | None, str | None, bool]:
    """Extract (amount, due_date, uc_found, matches_expected_uc) from Enel email or PDF text."""
    cleaned = text or ""
    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]

    uc_found = None
    uc_m = UC_RE.search(cleaned)
    if uc_m:
        uc_found = uc_m.group(1)

    client_m = CLIENT_RE.search(cleaned)
    client_found = client_m.group(1) if client_m else None

    expected_tokens = [
        re.sub(r"\D+", "", tok)
        for tok in (expected_uc or "", expected_client or "")
        if re.sub(r"\D+", "", tok)
    ]
    if expected_tokens:
        digits_blob = re.sub(r"\D+", " ", cleaned)
        matches_uc = any(tok in digits_blob.split() or tok in cleaned for tok in expected_tokens)
    else:
        matches_uc = True

    # Extract amount prioritizing Enel labels ("Quanto eu vou pagar?", "Total a pagar", "Valor a pagar")
    amount: Decimal | None = None
    for idx, line in enumerate(lines):
        low = line.lower()
        if any(
            k in low
            for k in (
                "quanto eu vou pagar",
                "total a pagar",
                "valor a pagar",
                "valor da fatura",
                "valor total",
            )
        ):
            window = " ".join(lines[idx : min(len(lines), idx + 3)])
            m = BRL_VALUE_RE.search(window)
            if m:
                amount = quantize_money(Decimal(m.group(1).replace(".", "").replace(",", ".")))
                break

    if amount is None:
        all_vals = BRL_VALUE_RE.findall(cleaned)
        if all_vals:
            amount = quantize_money(Decimal(all_vals[0].replace(".", "").replace(",", ".")))

    # Extract due date prioritizing "vencimento"
    due_date: date | None = None
    for idx, line in enumerate(lines):
        if "vencimento" in line.lower():
            window = " ".join(lines[idx : min(len(lines), idx + 3)])
            dm = DATE_BR_RE.search(window)
            if dm:
                try:
                    due_date = date(int(dm.group(3)), int(dm.group(2)), int(dm.group(1)))
                    break
                except ValueError:
                    pass

    if due_date is None:
        dm = DATE_BR_RE.search(cleaned)
        if dm:
            try:
                due_date = date(int(dm.group(3)), int(dm.group(2)), int(dm.group(1)))
            except ValueError:
                due_date = None

    return amount, due_date, uc_found or client_found, matches_uc


def looks_like_enel_invoice_pdf(text: str) -> bool:
    low = (text or "").lower()
    return ("enel" in low or "coelce" in low) and any(
        k in low for k in ("fatura", "energia", "consumo", "kwh", "vencimento", "unidade consumidora")
    )


def process_enel_pdf_bytes(
    pdf_bytes: bytes,
    *,
    settings: Settings,
    filename: str = "fatura_enel.pdf",
    enforce_uc: bool = True,
) -> EnelInvoiceResult:
    """Unlock and parse an Enel Ceará PDF uploaded via UI or forwarded via WhatsApp."""
    try:
        pdf_text, unlocked_bytes, _was_enc = unlock_and_extract_enel_pdf(
            pdf_bytes, password=settings.enel_pdf_password
        )
    except ValueError as exc:
        return EnelInvoiceResult(status="pdf_error", reason=str(exc))
    except Exception as exc:
        logger.exception("Falha ao processar PDF da Enel.")
        return EnelInvoiceResult(status="pdf_error", reason=f"Erro ao ler PDF da Enel: {exc}")

    amount, due_date, uc_found, matches_uc = parse_enel_text(
        pdf_text,
        expected_uc=settings.enel_uc,
        expected_client=settings.enel_client_number,
    )

    if enforce_uc and not matches_uc and (settings.enel_uc or settings.enel_client_number):
        return EnelInvoiceResult(
            status="not_found",
            uc_found=uc_found,
            reason=(
                f"PDF ignorado: pertence a outra UC ({uc_found or 'não identificada'}), "
                f"esperado UC {settings.enel_uc or settings.enel_client_number}."
            ),
        )

    if amount is None:
        return EnelInvoiceResult(
            status="pdf_error",
            uc_found=uc_found,
            reason="PDF desbloqueado, mas não foi possível identificar o valor total da fatura.",
        )

    out_bytes = unlocked_bytes if settings.enel_unlock_pdf_before_send else pdf_bytes
    return EnelInvoiceResult(
        status="success",
        amount=amount,
        due_date=due_date,
        uc_found=uc_found,
        pdf_bytes=out_bytes,
        pdf_filename=filename,
        reason=f"Fatura Enel Ceará lida do PDF com sucesso (R$ {amount:.2f}).",
    )


def _decode_mime_header(value: str | None) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    decoded: list[str] = []
    for chunk, charset in parts:
        if isinstance(chunk, bytes):
            decoded.append(chunk.decode(charset or "utf-8", errors="replace"))
        else:
            decoded.append(str(chunk))
    return "".join(decoded)


def _extract_email_body_and_pdf(msg: Message) -> tuple[str, bytes | None, str | None]:
    body_parts: list[str] = []
    pdf_bytes: bytes | None = None
    pdf_filename: str | None = None

    for part in msg.walk():
        ctype = (part.get_content_type() or "").lower()
        disp = str(part.get("Content-Disposition") or "").lower()
        fname = _decode_mime_header(part.get_filename())

        if "pdf" in ctype or fname.lower().endswith(".pdf"):
            payload = part.get_payload(decode=True)
            if payload and pdf_bytes is None:
                pdf_bytes = payload
                pdf_filename = fname or "fatura_enel.pdf"
        elif ctype == "text/plain" and "attachment" not in disp:
            payload = part.get_payload(decode=True)
            if payload:
                charset = part.get_content_charset() or "utf-8"
                body_parts.append(payload.decode(charset, errors="replace"))

    return "\n".join(body_parts), pdf_bytes, pdf_filename


class EnelEmailFetcher:
    """Reads Enel Ceará digital invoices from IMAP inbox, filtering by UC/client and unlocking PDF."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def fetch_current_invoice(self, billing_month: str) -> EnelInvoiceResult:
        if not self.settings.enel_enabled:
            return EnelInvoiceResult(
                status="not_found",
                reason="Captura automática da Enel Ceará desabilitada via ENEL_ENABLED=false.",
            )

        if not (self.settings.enel_imap_user and self.settings.enel_imap_password):
            return EnelInvoiceResult(
                status="auth_error",
                reason=(
                    "E-mail IMAP da Enel não configurado no .env "
                    "(preencha ENEL_IMAP_USER e ENEL_IMAP_PASSWORD com Senha de App do Gmail, "
                    "ou envie o PDF manualmente no painel/WhatsApp)."
                ),
            )

        target_year, target_month = parse_billing_month(billing_month)
        since_date = (datetime.now() - timedelta(days=75)).strftime("%d-%b-%Y")

        try:
            with imaplib.IMAP4_SSL(self.settings.enel_imap_host, self.settings.enel_imap_port) as imap:
                imap.login(self.settings.enel_imap_user, self.settings.enel_imap_password)
                imap.select("INBOX")

                sender_filter = self.settings.enel_sender_filter.strip() or "enel"
                typ, data = imap.search(None, f'(SINCE "{since_date}" FROM "{sender_filter}")')
                if typ != "OK" or not data or not data[0]:
                    return EnelInvoiceResult(
                        status="not_found",
                        reason=f"Nenhum e-mail recente da Enel encontrado na caixa {self.settings.enel_imap_user}.",
                    )

                msg_ids = list(reversed(data[0].split()))[:20]
                for msg_id in msg_ids:
                    fetch_typ, msg_data = imap.fetch(msg_id, "(RFC822)")
                    if fetch_typ != "OK" or not msg_data:
                        continue
                    raw_email = None
                    for item in msg_data:
                        if isinstance(item, tuple) and len(item) >= 2:
                            raw_email = item[1]
                            break
                    if not raw_email:
                        continue

                    parsed_msg = email.message_from_bytes(raw_email)
                    body_text, pdf_bytes, pdf_filename = _extract_email_body_and_pdf(parsed_msg)

                    combined_text = body_text
                    unlocked_pdf: bytes | None = pdf_bytes
                    if pdf_bytes:
                        try:
                            pdf_text, dec_pdf, _ = unlock_and_extract_enel_pdf(
                                pdf_bytes, password=self.settings.enel_pdf_password
                            )
                            combined_text = f"{body_text}\n{pdf_text}"
                            if self.settings.enel_unlock_pdf_before_send:
                                unlocked_pdf = dec_pdf
                        except Exception as exc:
                            logger.warning("Não foi possível desbloquear anexo PDF da Enel: %s", exc)

                    amount, due_date, uc_found, matches_uc = parse_enel_text(
                        combined_text,
                        expected_uc=self.settings.enel_uc,
                        expected_client=self.settings.enel_client_number,
                    )
                    if not matches_uc:
                        continue
                    if amount is None:
                        continue
                    # Match billing month if due_date is known
                    if due_date is not None and (
                        due_date.year != target_year or due_date.month != target_month
                    ):
                        continue

                    return EnelInvoiceResult(
                        status="success",
                        amount=amount,
                        due_date=due_date,
                        uc_found=uc_found,
                        pdf_bytes=unlocked_pdf,
                        pdf_filename=pdf_filename or f"fatura_enel_{billing_month}.pdf",
                        reason=f"Fatura Enel Ceará (UC {uc_found or self.settings.enel_uc}) capturada via e-mail (R$ {amount:.2f}).",
                    )

                return EnelInvoiceResult(
                    status="not_found",
                    reason=(
                        f"Nenhuma fatura da UC {self.settings.enel_uc or self.settings.enel_client_number} "
                        f"para {billing_month} localizada nos e-mails recentes."
                    ),
                )
        except imaplib.IMAP4.error as exc:
            logger.warning("Falha de autenticação IMAP Enel: %s", exc)
            return EnelInvoiceResult(
                status="auth_error",
                reason=f"Falha de login IMAP no e-mail ({exc}). Verifique a Senha de App do Google.",
            )
        except Exception as exc:
            logger.exception("Erro isolado ao consultar e-mail da Enel.")
            return EnelInvoiceResult(
                status="email_error",
                reason=f"Falha ao consultar e-mail da Enel: {exc}",
            )
