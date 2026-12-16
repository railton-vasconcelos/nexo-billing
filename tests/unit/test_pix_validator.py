"""Unit tests for strict Pix receipt extraction and validation."""

from __future__ import annotations

from decimal import Decimal

from backend.domain.pix_validator import (
    ExpectedPixDestination,
    PixReceiptData,
    validate_pix_receipt,
)
from backend.integrations.pix_extractor import parse_pix_text

EXPECTED_DEST = ExpectedPixDestination(
    recipient_names=["Railton Santiago", "Railton S Silva"],
    recipient_document="123.456.789-00",
    keys=["railton@ap132.com", "85999990000"],
    institutions=["Nubank", "Nu Pagamentos", "Banco Inter"],
    account_hints=["0001", "987654-3"],
)


def test_valid_nubank_style_pix_receipt_approves():
    raw = """
    Comprovante de transferência Pix
    Valor
    R$ 292,98
    ID da transação: E1823612020261204153012345678901

    Destino
    Nome: Railton Santiago
    CPF: ***.456.789-**
    Instituição: NU PAGAMENTOS - IP
    Chave Pix: railton@ap132.com
    Agência: 0001
    Conta: 987654-3

    Origem
    Nome: Maria Oliveira
    Instituição: Banco Bradesco S.A.
    """
    parsed = parse_pix_text(raw)
    assert parsed.is_pix is True
    assert parsed.amount == Decimal("292.98")
    assert parsed.recipient_name == "Railton Santiago"
    assert parsed.payer_name == "Maria Oliveira"
    assert "nu pagamentos" in (parsed.recipient_institution or "").lower()

    result = validate_pix_receipt(
        receipt=parsed,
        expected_dest=EXPECTED_DEST,
        expected_amount=Decimal("292.98"),
    )
    assert result.status == "approved"
    assert result.amount_matched is True
    assert result.recipient_matched is True
    assert result.destination_matched is True


def test_amount_overpay_and_underpay_up_to_2_brl_approve_while_larger_underpay_diverges():
    base_receipt = PixReceiptData(
        is_pix=True,
        amount=Decimal("290.98"),
        recipient_name="Railton Santiago",
        recipient_key="railton@ap132.com",
        recipient_institution="Nubank",
        raw_text="Comprovante Pix",
    )
    # Até R$ 2,00 a menos (292.98 - 2.00 = 290.98) -> aprova
    res_within_2 = validate_pix_receipt(
        receipt=base_receipt,
        expected_dest=EXPECTED_DEST,
        expected_amount=Decimal("292.98"),
    )
    assert res_within_2.status == "approved"
    assert res_within_2.amount_matched is True

    # Mais de R$ 2,00 a menos (290.97) -> divergente
    res_too_low = validate_pix_receipt(
        receipt=PixReceiptData(**{**base_receipt.__dict__, "amount": Decimal("290.97")}),
        expected_dest=EXPECTED_DEST,
        expected_amount=Decimal("292.98"),
    )
    assert res_too_low.status == "divergente"
    assert res_too_low.amount_matched is False

    # Qualquer valor a mais (300.00) -> aprova
    res_high = validate_pix_receipt(
        receipt=PixReceiptData(**{**base_receipt.__dict__, "amount": Decimal("300.00")}),
        expected_dest=EXPECTED_DEST,
        expected_amount=Decimal("292.98"),
    )
    assert res_high.status == "approved"
    assert res_high.amount_matched is True


def test_wrong_recipient_never_approves():
    receipt = PixReceiptData(
        is_pix=True,
        amount=Decimal("292.98"),
        recipient_name="Fulano Desconhecido",
        recipient_key="railton@ap132.com",
        recipient_institution="Nubank",
        raw_text="Comprovante Pix Fulano",
    )
    result = validate_pix_receipt(
        receipt=receipt,
        expected_dest=EXPECTED_DEST,
        expected_amount=Decimal("292.98"),
    )
    assert result.status == "divergente"
    assert result.recipient_matched is False


def test_wrong_destination_bank_or_key_never_approves():
    wrong_bank = PixReceiptData(
        is_pix=True,
        amount=Decimal("292.98"),
        recipient_name="Railton Santiago",
        recipient_institution="Banco Bradesco S.A.",
        raw_text="Comprovante Pix Bradesco",
    )
    res_bank = validate_pix_receipt(
        receipt=wrong_bank,
        expected_dest=EXPECTED_DEST,
        expected_amount=Decimal("292.98"),
    )
    assert res_bank.status == "divergente"
    assert res_bank.destination_matched is False

    wrong_key = PixReceiptData(
        is_pix=True,
        amount=Decimal("292.98"),
        recipient_name="Railton Santiago",
        recipient_key="outra.chave@gmail.com",
        recipient_institution="Nubank",
        raw_text="Comprovante Pix outra chave",
    )
    res_key = validate_pix_receipt(
        receipt=wrong_key,
        expected_dest=EXPECTED_DEST,
        expected_amount=Decimal("292.98"),
    )
    assert res_key.status == "divergente"


def test_scheduled_pix_and_unreadable_receipt_never_approve():
    scheduled = parse_pix_text(
        """
        Comprovante de Pix Agendado
        Valor: R$ 292,98
        Destino
        Nome: Railton Santiago
        Instituição: Nubank
        Chave Pix: railton@ap132.com
        """
    )
    assert scheduled.is_scheduled_or_incomplete is True
    res_sched = validate_pix_receipt(
        receipt=scheduled,
        expected_dest=EXPECTED_DEST,
        expected_amount=Decimal("292.98"),
    )
    assert res_sched.status == "divergente"

    unreadable = parse_pix_text("img borrada")
    res_unreadable = validate_pix_receipt(
        receipt=unreadable,
        expected_dest=EXPECTED_DEST,
        expected_amount=Decimal("292.98"),
    )
    assert res_unreadable.status == "em_analise"

    qr_screen = parse_pix_text(
        """
        Pague com Pix
        Escaneie o QR Code ou use o Pix Copia e Cola
        Valor: R$ 292,98
        Recebedor: Railton Santiago
        Instituição: Nubank
        """
    )
    assert qr_screen.is_scheduled_or_incomplete is True
    res_qr = validate_pix_receipt(
        receipt=qr_screen,
        expected_dest=EXPECTED_DEST,
        expected_amount=Decimal("292.98"),
    )
    assert res_qr.status == "divergente"


def test_unconfigured_destination_refuses_auto_approval():
    valid_receipt = PixReceiptData(
        is_pix=True,
        amount=Decimal("292.98"),
        recipient_name="Railton Santiago",
        recipient_institution="Nubank",
        raw_text="Comprovante Pix",
    )
    result = validate_pix_receipt(
        receipt=valid_receipt,
        expected_dest=ExpectedPixDestination(),
        expected_amount=Decimal("292.98"),
    )
    assert result.status == "em_analise"


def test_institution_match_ignores_spaces_eaten_by_ocr():
    from backend.domain.pix_validator import _institution_matches

    assert _institution_matches("MercadoPagoIpLTDA.", ["Mercado Pago"])
    assert not _institution_matches("BancoInterS.A.", ["Mercado Pago"])


def test_tolerated_account_approves_with_warning():
    from decimal import Decimal

    from backend.domain.pix_validator import ExpectedPixDestination, PixReceiptData, validate_pix_receipt

    dest = ExpectedPixDestination(
        recipient_names=["Railton Lima Vasconcelos"],
        keys=["chave@picpay.com"],
        institutions=["PicPay"],
        tolerated_institutions=["Mercado Pago"],
    )

    def run(name, institution, amount="34.86"):
        receipt = PixReceiptData(
            is_pix=True,
            amount=Decimal(amount),
            recipient_name=name,
            recipient_institution=institution,
            recipient_key="outra@chave.com",
        )
        return validate_pix_receipt(receipt=receipt, expected_dest=dest, expected_amount=Decimal("34.86"))

    ok = run("RailtonLimaVasconcelos", "MercadoPagoIpLTDA.")
    assert ok.status == "approved" and ok.wrong_account
    assert run("Outra Pessoa", "Mercado Pago").status == "divergente"
    assert run("Railton Lima Vasconcelos", "Mercado Pago", "10.00").status == "divergente"
    assert run("Railton Lima Vasconcelos", "Banco Inter").status == "divergente"
