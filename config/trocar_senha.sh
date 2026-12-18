#!/bin/bash
# Troca o login do painel no servidor: bash config/trocar_senha.sh <usuario> [ap132|apj]
# Com "apj" é o login do Apartamento J (entra direto nele). Também dá para trocar pelo painel.
# A senha é digitada escondida e só o hash Argon2id vai para o banco.
set -euo pipefail
user=${1:?uso: trocar_senha.sh <usuario> [ap132|apj]}
unit=${2:-ap132}
read -rsp "Nova senha: " p; echo
read -rsp "Repita a senha: " p2; echo
[ "$p" = "$p2" ] || { echo "Senhas diferentes."; exit 1; }
printf %s "$p" | sudo docker exec -i ap132-api python -m backend.cli set-login "$unit" "$user"
