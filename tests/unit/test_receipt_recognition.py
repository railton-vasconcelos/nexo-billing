import pytest

from backend.integrations.pix_extractor import parse_pix_text
from backend.services.webhook_service import _extract_sender_identifiers

E2E = "ID da transação: E18236120202612051200abcdefghijk"


@pytest.mark.parametrize("kind", ["Pix Copia e Cola", "Pix com QR Code"])
def test_receipt_of_a_qr_payment_is_accepted(kind):
    receipt = parse_pix_text(f"Comprovante de transferência\nTipo: {kind}\nValor R$ 240,00\n{E2E}")
    assert receipt.is_pix and not receipt.is_scheduled_or_incomplete


def test_charge_screen_and_scheduled_pix_are_still_rejected():
    assert parse_pix_text("Pague com Pix\nPix Copia e Cola\nValor R$ 240,00").is_scheduled_or_incomplete
    assert parse_pix_text(f"Pix agendado\nValor R$ 240,00\n{E2E}").is_scheduled_or_incomplete


def test_phone_of_lid_sender_is_read_from_key():
    entry = {"key": {"remoteJid": "123@lid", "senderPn": "5585999990001@s.whatsapp.net"}}
    assert _extract_sender_identifiers(entry)[1:] == ("5585999990001", "123@lid")
