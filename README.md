# Nexo Billing

Sistema web de gestão de rateio, captura de faturas **Enel Ceará**, validação Pix local e cobranças automatizadas via **Evolution API**.

## Stack

- **Backend:** Python 3.12 · FastAPI · SQLAlchemy · Pydantic v2 · APScheduler · PyJWT · Argon2
- **OCR / PDF:** `rapidocr-onnxruntime` · `pypdf` · `Pillow`
- **Frontend:** React · TypeScript · Vite
- **Infra:** Docker / Docker Compose · Caddy · GitHub Actions (self-hosted runner)

## Estrutura

```text
├── backend/       # API FastAPI, domínio, serviços, integrações e banco
├── frontend/      # Interface React/TypeScript (Vite)
├── workers/       # Jobs e agendamento (APScheduler)
├── config/        # Settings, units, Dockerfile, docker-compose e Caddyfile
├── tests/         # Testes automatizados (pytest)
└── pyproject.toml # Dependências e configuração (pytest, ruff)
```

## Desenvolvimento Local

```bash
# Backend
pip install -e ".[dev]"
pytest
ruff check backend config workers tests

# Frontend
cd frontend
npm ci
npm run dev
```

Configure as variáveis de ambiente a partir de `config/.env.example`.

## Licença

Proprietário — todos os direitos reservados. Consulte o arquivo [LICENSE](LICENSE).
