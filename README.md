# llama-openclaw-autoregister

Eksperymentalny rejestrator lokalnego llama.cpp dla OpenClaw. Python 3.10+, bez zależności wykonawczych. **Wersja 0.1 jest prototypem, nie wdrażać bez wykonania bramek opisanych w docs/deployment.md.**

Laptop inicjuje uwierzytelnione połączenie HTTPS, odnawia dzierżawę, a NAS niezależnie odpytuje `/v1/models`. SQLite zachowuje własność wpisu i operacje w toku. Projekt nie zmienia domyślnego modelu, aliasów ani fallbacków.

## Szybki start lokalny

```sh
python3 -m venv .venv
.venv/bin/pip install .
python3 -m unittest discover -s tests -v
```

Konfiguracje: `examples/laptop.json`, `examples/nas.json`. Jednostki usług w `llama-node-agent/` i `openclaw-llama-registrar/`. Współdzielony kod jest w `autoreg/`.

```sh
llama-autoreg agent doctor --config /etc/llama-node/config.json
llama-autoreg agent start --config /etc/llama-node/config.json
llama-autoreg agent status --config /etc/llama-node/config.json
llama-autoreg agent stop --config /etc/llama-node/config.json
```

Zobacz [wdrożenie](docs/deployment.md), [architekturę i bezpieczeństwo](docs/architecture.md) i [wynik przeglądu](docs/review.md).
