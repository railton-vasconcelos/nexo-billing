#!/bin/bash
# Troca o login do painel no servidor: bash config/trocar_senha.sh <usuario>
# A senha é digitada escondida e só o hash vai para o .env.
set -euo pipefail
cd "$(dirname "$0")/.."
user=${1:?uso: trocar_senha.sh <usuario>}
read -rsp "Nova senha: " p; echo
read -rsp "Repita a senha: " p2; echo
[ "$p" = "$p2" ] && [ ${#p} -ge 8 ] || { echo "Senhas diferentes ou com menos de 8 caracteres."; exit 1; }
hash=$(printf %s "$p" | sudo docker exec -i ap132-api python -c 'import secrets,sys; from backend.api.deps import hash_password_pbkdf2 as h; print(h(sys.stdin.read(), secrets.token_hex(16)))')
sudo sed -i -e '/^ADMIN_USERNAME=/d' -e '/^ADMIN_PASSWORD=/d' -e '$a\' .env
# Aspas simples: sem elas o docker compose interpreta os "$" do hash.
printf "ADMIN_USERNAME=%s\nADMIN_PASSWORD='%s'\n" "$user" "$hash" | sudo tee -a .env >/dev/null
sudo docker compose -p ap132 -f config/docker-compose.yml up -d api
echo "Pronto. Entre com o usuário $user."
