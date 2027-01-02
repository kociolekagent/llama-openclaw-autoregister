# Instalacja i eksploatacja

## Bramki przed wdrożeniem

Najpierw przetestuj na odizolowanej instancji OpenClaw tej samej wersji. Uruchom tam `python3 -m scripts.smoke_gateway --disposable-gateway` z katalogu repozytorium i ze skonfigurowanym CLI. Test używa prawdziwych RPC oraz `models.list`, ale symuluje sondy laptopa. Sprawdza rejestrację, zmianę IP i modelu, brak odpowiedzi, TTL, wyrejestrowanie i zachowanie innych providerów oraz domyślnego modelu. **Nie uruchamiaj go na produkcyjnym Gateway.**

CLI lokalne ma wersję 2026.11.4. W tej wersji `replacePaths` musi wskazywać dokładną ścieżkę `models.providers.<provider>.models`, także przy usuwaniu dostawcy. Dokumentacja wskazuje, że `gateway.reload.mode=off` może odroczyć zastosowanie konfiguracji do restartu. Projekt nie wykonuje restartów. Jeżeli skonfigurowano `agents.defaults.modelPolicy.allow`, sprawdź, czy pozwala na model nowego providera; rejestrator jej nie zmienia.

Nie dostępiono hostowego Compose, definicji obrazu ani konfiguracji Caddy. Nie wolno zastępować entrypointu: `/app/docker-entrypoint.mjs` ma własną logikę lifecycle. Preferowany wariant: osobna usługa z Pythonem i dokładnie tą samą wersją CLI OpenClaw, ograniczonym dostępem do konfiguracji/Gateway i osobnym trwałym wolumenem SQLite. Mapowanie UID, ścieżek i uwierzytelnienia trzeba ustalić na NAS. Nie montuj docker.sock. Nie ma zweryfikowanego gotowego Compose w tej wersji projektu.

## Laptop Ubuntu

Zainstaluj python3-venv oraz iproute2. Utwórz użytkownika `llama`, venv `/opt/llama-autoreg`, zainstaluj projekt przez pip. Zarządzaj usługami llama.cpp niezależnie od agenta: jego jednostka czeka na sieć, ale nie uruchamia ani nie zatrzymuje żadnego modelu.

Skopiuj przykład do `/etc/llama-node/config.json`, ustaw własny interfejs LAN i stały LAN IPv4 NAS (nie laptopa). `ip route get` musi wskazać ten interfejs. VPN nie zostanie wybrany, jeśli nie jest wskazany w konfiguracji. W `endpoints` wpisz warianty w kolejności preferencji. `model_port` jest adresem portu dla NAS; opcjonalny `probe_port` jest portem sondy na 127.0.0.1. Dla jednego modelu nadal można użyć kluczy `model_port` i `probe_port` bez listy. Dopasuj właściciela plików do użytkownika usługi i chmod 600. Zainstaluj jednostkę do `/etc/systemd/system`, wykonaj `systemctl daemon-reload`, a po testach staging włącz agenta.

## NAS

Dopasuj `allowed_cidrs`, porty, identyfikator instalacji, rzeczywiste ID modeli z `/v1/models`, kontekst i max_tokens. Nazwy `qwen4-original` i `qwen4-obliterated` w przykładzie są aliasami do ustawienia po stronie modelu lub zastąpienia faktycznymi ID. Wartości kontekstu również dopasuj do działających instancji. Zapewnij katalog stanu 0700 i pliki 0600. Uruchom `llama-autoreg registrar run --config ...` pod nadzorem istniejącego systemu usług, bez podmiany entrypointu OpenClaw.

Wygeneruj token do pliku, nigdy w argumentach procesu:

```sh
umask 077
openssl rand -hex 32 > auth.token
```

Przekaż ten sam plik na drugą maszynę przez zaufane SSH/SCP. Zainstaluj certyfikat serwera z SAN dla nazwy rejestratora i zaufane CA na laptopie. Nie wyłączaj weryfikacji TLS. Przykład używa bezpośrednio TLS:9444. Sprawdź dostępność portu na hoście przed wdrożeniem; 9443 bywa zajęty przez Portainera. Integracja Caddy wymaga osobnego sprawdzenia istniejących tras; nie zmieniono jej tutaj.

Firewall: publiczne porty modeli (w przykładzie TCP 8000 i 8001) dostępne dla NAS-u; port wewnętrzny sondy nie powinien być publikowany. Port rejestratora TCP 9444 dostępny tylko z LAN laptopa. Nie publikuj portów w routerze.

Gdy reguły zaufanego proxy nie pozwalają na administracyjny RPC z sieci hosta, nie osłabiaj tych reguł. Osobny nieuprzywilejowany kontener rejestratora może współdzielić przestrzeń sieciową Gateway i korzystać z jego loopbacku. Podaj `listen_unix` zamiast `listen` i `port`, zamontuj prywatny katalog gniazda 0700 w obu stronach i wystaw strumień TLS przez `systemd-socket-proxyd` związany wyłącznie z adresem LAN NAS-a. TLS nadal kończy się w rejestratorze. Użyj tego samego obrazu OpenClaw, prywatnego stanu CLI i osobnego tokenu laptop → rejestrator; nie montuj produkcyjnego katalogu OpenClaw ani Docker socketa. Jeżeli kontener Gateway zostanie odtworzony pod nowym ID, odtwórz też sidecar, aby ponownie dołączył do jego przestrzeni sieciowej. W sieci niezaufanej potrzebny również TLS dla API modelu — aktualna sonda wspiera wyłącznie HTTP LAN.

## Diagnostyka, aktualizacja, usunięcie

`llama-autoreg agent|registrar doctor --config PATH`; `systemctl status llama-node-agent`; `journalctl -u llama-node-agent`; analogicznie dla rejestratora. Status dzierżawy przez uwierzytelnione GET `/api/v1/status`. Nie wpisuj tokenu do historii powłoki; użyj lokalnego klienta odczytującego plik.

Aktualizacja: zatrzymaj usługę, skopiuj bazę SQLite i konfiguracje do prywatnego backupu, zaktualizuj venv, uruchom testy i doctor, włącz usługę. Nie usuwaj bazy przy konflikcie: zawiera dowód własności. Po błędzie sprawdź stan bieżącego providera, owned i pending; ręcznie uzgodnij różnice. Nie przywracaj całego starego openclaw.json, bo nadpiszesz cudze zmiany.

Odinstalowanie: zatrzymaj agenta, pozostaw rejestrator do wygaśnięcia TTL, sprawdź brak wyłącznie własnego providera. Przy konflikcie potrzebna decyzja operatora. Następnie zatrzymaj i wyłącz rejestrator, usuń tylko jego jednostki, venv i pliki po wykonaniu backupu.

E2E na staging: uruchom model i agenta; sprawdź status, provider i wykonaj inferencję w OpenClaw; zmień DHCP; przerwij model; odłącz laptop; zaczekaj TTL; uruchom oba ponownie; zrestartuj rejestrator; edytuj własny provider ręcznie i potwierdź konflikt. Sprawdź niezmienność pozostałych providerów i domyślnego modelu.
