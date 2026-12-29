import base64
import json

import httpx

from backend.integrations.imob_site import decode, encode, fetch_latest_boleto
from workers.jobs import job_daily_rent_boleto


def test_encode_matches_site_and_round_trips():
    assert decode(encode("12345678900")) == "12345678900"


def test_fetch_latest_boleto_logs_in_and_takes_newest(test_settings):
    test_settings.rent_site_cpf, test_settings.rent_site_password = "123.456.789-00", "s3nha"
    payload = base64.urlsafe_b64encode(json.dumps({"sub": encode("imob")}).encode()).decode().rstrip("=")

    def handler(request: httpx.Request) -> httpx.Response:
        path, h = request.url.path, request.headers
        if path == "/ValidaImobiliaria":
            return httpx.Response(200, text=f"x.{payload}.y")
        assert h["token-imob"] == "imob"
        if path == "/AutenticaCliente":
            assert (decode(h["usuario"]), decode(h["password"])) == ("12345678900", "s3nha")
            return httpx.Response(200, json={"pes_isn": 7})
        if path == "/CarregaRecibosAC":
            return httpx.Response(200, json=[
                {"isn": 1, "vencimento": "10.12.2026"}, {"isn": 2, "vencimento": "10.01.2027"},
            ])
        assert h["codigo_recibo"] == "2"
        return httpx.Response(200, json={"base64": base64.b64encode(b"%PDF").decode()})

    assert fetch_latest_boleto(test_settings, httpx.MockTransport(handler)) == (b"%PDF", "boleto_2.pdf")


def test_job_reports_failure_instead_of_crashing(monkeypatch, db_session, test_settings, fake_evolution):
    def boom(_settings):
        raise ValueError("site fora")

    monkeypatch.setattr("workers.jobs.fetch_latest_boleto", boom)
    outcome = job_daily_rent_boleto(settings=test_settings, db_session=db_session, evolution=fake_evolution)
    assert outcome == {"status": "error", "reason": "site fora"}
