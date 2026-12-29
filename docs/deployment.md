# Instalacja i eksploatacja

## Bramki przed wdrożeniem

Najpierw przetestuj na odizolowanej instancji OpenClaw tej samej wersji: format JSON config.get, replacePaths przy usuwaniu dostawcy, obsługę baseHash, uprawnienia Gateway oraz reload. CLI lokalne ma wersję 2026.11.4. Dokumentacja wskazuje, że config.patch RPC potwierdza zastosowanie, ale `gateway.reload.mode=off` może odroczyć je do restartu. Projekt nie wykonuje restartów. Nie używaj przy wyłączonym reload bez odrębnej procedury operatora.

Nie dostępiono hostowego Compose, definicji obrazu ani konfiguracji Caddy. Nie wolno zastępować entrypointu: `/app/docker-entrypoint.mjs` ma własną logikę lifecycle. Preferowany wariant: osobna usługa z Pythonem i dokładnie tą samą wersją CLI OpenClaw, ograniczonym dostępem do konfiguracji/Gateway i osobnym trwałym wolumenem SQLite. Mapowanie UID, ścieżek i uwierzytelnienia trzeba ustalić na NAS. Nie montuj docker.sock. Nie ma zweryfikowanego gotowego Compose w tej wersji projektu.

## Laptop Ubuntu

Zainstaluj python3-venv oraz iproute2. Utwórz użytkownika `llama`, venv `/opt/llama-autoreg`, zainstaluj projekt przez pip. Przygotuj własną jednostkę `llama-server.service`, uruchamianą bez roota z absolutnymi ścieżkami binarki/modelu, portem 8000, bind LAN i jawnym kontekstem. Agent ma Wants/After, nie zatrzymuje automatycznie serwera. Dostarczona jednostka agenta wymaga istniejącej jednostki serwera.

Skopiuj przykład do `/etc/llama-node/config.json`, ustaw własny interfejs LAN i stały LAN IPv4 NAS (nie laptopa). `ip route get` musi wskazać ten interfejs. VPN nie zostanie wybrany, jeśli nie jest wskazany w konfiguracji. Dopasuj właściciela plików do użytkownika usługi i chmod 600. Zainstaluj jednostkę do `/etc/systemd/system`, wykonaj `systemctl daemon-reload`, następnie `systemctl enable --now llama-node-agent`.

## NAS

Dopasuj `allowed_cidrs`, porty, identyfikator instalacji, rzeczywiste ID modeli, kontekst i max_tokens. Wartość 32768 w przykładzie jest przykładowa, nie potwierdzona dla Twojego modelu. Zapewnij katalog stanu 0700 i pliki 0600. Uruchom `llama-autoreg registrar run --config ...` pod nadzorem istniejącego systemu usług, bez podmiany entrypointu OpenClaw.

Wygeneruj token do pliku, nigdy w argumentach procesu:

```sh
umask 077
openssl rand -hex 32 > auth.token
```

Przekaż ten sam plik na drugą maszynę przez zaufane SSH/SCP. Zainstaluj certyfikat serwera z SAN dla nazwy rejestratora i zaufane CA na laptopie. Nie wyłączaj weryfikacji TLS. Przykład używa bezpośrednio TLS:9443. Integracja Caddy wymaga osobnego sprawdzenia istniejących tras; nie zmieniono jej tutaj.

Firewall: laptop TCP 8000 tylko z IP NAS; NAS TCP 9443 tylko z LAN laptopa; nie publikuj portów w routerze. W sieci niezaufanej potrzebny również TLS dla API modelu — aktualna sonda wspiera wyłącznie HTTP LAN.

## Diagnostyka, aktualizacja, usunięcie

`llama-autoreg agent|registrar doctor --config PATH`; `systemctl status llama-node-agent`; `journalctl -u llama-node-agent`; analogicznie dla rejestratora. Status dzierżawy przez uwierzytelnione GET `/api/v1/status`. Nie wpisuj tokenu do historii powłoki; użyj lokalnego klienta odczytującego plik.

Aktualizacja: zatrzymaj usługę, skopiuj bazę SQLite i konfiguracje do prywatnego backupu, zaktualizuj venv, uruchom testy i doctor, włącz usługę. Nie usuwaj bazy przy konflikcie: zawiera dowód własności. Po błędzie sprawdź stan bieżącego providera, owned i pending; ręcznie uzgodnij różnice. Nie przywracaj całego starego openclaw.json, bo nadpiszesz cudze zmiany.

Odinstalowanie: zatrzymaj agenta, pozostaw rejestrator do wygaśnięcia TTL, sprawdź brak wyłącznie własnego providera. Przy konflikcie potrzebna decyzja operatora. Następnie zatrzymaj i wyłącz rejestrator, usuń tylko jego jednostki, venv i pliki po wykonaniu backupu.

E2E na staging: uruchom model i agenta; sprawdź status, provider i wykonaj inferencję w OpenClaw; zmień DHCP; przerwij model; odłącz laptop; zaczekaj TTL; uruchom oba ponownie; zrestartuj rejestrator; edytuj własny provider ręcznie i potwierdź konflikt. Sprawdź niezmienność pozostałych providerów i domyślnego modelu.
