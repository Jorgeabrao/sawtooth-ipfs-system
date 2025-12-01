
# PoC Saúde — usando seu código original

Este pacote mantém **todo o seu código** em `sawtooth/` e adiciona apenas:
- `docker-compose.yml` para subir validator + devmode + REST + IPFS + seus TPs
- `requirements.txt`
- `scripts/` com exemplos

## 1) Subir a infraestrutura
```bash
docker compose up -d
docker ps
```

## 2) (Opcional) Rodar a interface Flask local
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cd sawtooth
python app.py
# http://localhost:5000
```

> Se quiser rodar o Flask em container, mudo o compose pra incluir um serviço `web` (me peça).

## 3) Testes T1–T4 pela CLI original
Sua CLI está em `sawtooth/client/dapp.py` (classe `PIBITIClient`). Use os *payloads* pelas rotas do Flask
ou gere chamadas exatamente como você já fazia. Também é possível consultar o estado via REST:
```
GET http://localhost:8008/state?address=<endereco>
```

## 4) IPFS
Um nó IPFS é exposto nas portas:
- API: 5001
- Gateway: 8080

A `app.py` já usa `ipfshttpclient`; ao enviar um arquivo em `/record`, o CID retornado é salvo no campo `bundle_hash` do `Record`.
