def test_login_blocks_after_five_failures_per_real_ip(api_client):
    def attempt(ip):
        return api_client.post(
            "/api/auth/login",
            json={"username": "x", "password": "errada123"},
            headers={"X-Real-IP": ip},
        ).status_code

    assert [attempt("1.1.1.1") for _ in range(6)] == [401] * 5 + [429]
    assert attempt("2.2.2.2") == 401  # outro IP não é afetado


def test_docs_hidden_and_security_headers(api_client):
    res = api_client.get("/openapi.json")
    assert "openapi" not in res.text
    assert res.headers["X-Frame-Options"] == "DENY"
