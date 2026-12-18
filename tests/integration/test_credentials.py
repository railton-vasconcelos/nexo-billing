from backend.db.models import AdminCredential


def _login(client, username, password, ip="10.0.0.1"):
    return client.post(
        "/api/auth/login", json={"username": username, "password": password}, headers={"X-Real-IP": ip}
    )


def _change(client, **body):
    return client.post("/api/auth/credentials", json=body)


def test_env_password_moves_to_argon2_on_first_login(api_client, db_session, test_settings):
    assert _login(api_client, "admin", test_settings.admin_password).status_code == 200
    row = db_session.get(AdminCredential, "ap132")
    assert row.password_hash.startswith("$argon2id$")
    assert test_settings.admin_password not in row.password_hash
    # Continua entrando depois da migração.
    assert _login(api_client, "ADMIN", test_settings.admin_password).status_code == 200


def test_user_changes_own_login_and_old_sessions_drop(api_client, test_settings):
    from fastapi.testclient import TestClient

    assert _login(api_client, "admin", test_settings.admin_password).status_code == 200
    other_device = TestClient(api_client.app)
    assert _login(other_device, "admin", test_settings.admin_password, ip="10.0.0.2").status_code == 200

    wrong = _change(api_client, current_password="errada", username="san", new_password="nova-senha-123")
    assert wrong.status_code == 401
    short = _change(
        api_client, current_password=test_settings.admin_password, username="san", new_password="curta"
    )
    assert short.status_code == 422

    ok = _change(
        api_client, current_password=test_settings.admin_password, username="san", new_password="nova-senha-123"
    )
    assert ok.status_code == 200 and ok.json()["username"] == "san"
    assert api_client.get("/api/auth/me").status_code == 200  # esta sessão segue
    assert other_device.get("/api/auth/me").status_code == 401  # a outra caiu

    assert _login(api_client, "admin", test_settings.admin_password).status_code == 401
    assert _login(api_client, "san", "nova-senha-123").status_code == 200


def test_each_user_only_changes_their_own_login(api_client, db_session, test_settings, monkeypatch):
    monkeypatch.setenv("APJ_ADMIN_USERNAME", "Carol")
    monkeypatch.setenv("APJ_ADMIN_PASSWORD", "07092022")
    assert _login(api_client, "carol", "07092022").status_code == 200

    # Não dá para pegar o usuário do outro apartamento.
    taken = _change(api_client, current_password="07092022", username="admin", new_password=None)
    assert taken.status_code == 422
    ok = _change(api_client, current_password="07092022", username="Carol", new_password="senha-nova-carol")
    assert ok.status_code == 200 and ok.json()["unit"] == "apj"

    assert db_session.get(AdminCredential, "apj").username == "Carol"
    # O login do AP132 não mudou.
    assert _login(api_client, "admin", test_settings.admin_password).json()["unit"] == "ap132"


def test_apj_never_inherits_the_owner_login(api_client, test_settings, monkeypatch):
    monkeypatch.delenv("APJ_ADMIN_USERNAME", raising=False)
    monkeypatch.delenv("APJ_ADMIN_PASSWORD", raising=False)
    res = _login(api_client, "admin", test_settings.admin_password).json()
    assert (res["unit"], res["locked"]) == ("ap132", False)


def test_login_locks_username_across_ips(api_client):
    codes = [_login(api_client, "admin", "errada123", ip=f"10.1.0.{i}").status_code for i in range(11)]
    assert codes == [401] * 10 + [429]


def test_api_rate_limit_per_ip(api_client, test_settings):
    codes = [_login(api_client, "admin", test_settings.admin_password, ip="10.2.0.1").status_code for _ in range(11)]
    assert codes == [200] * 10 + [429]
    # Outro IP não é afetado.
    assert _login(api_client, "admin", test_settings.admin_password, ip="10.2.0.2").status_code == 200
