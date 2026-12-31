# Architektura, protokół i zagrożenia

Laptop → HTTPS na skonfigurowanym porcie NAS. NAS → HTTP na ogłoszonym porcie laptopa, np. 8000 dla oryginału lub 8001 dla Obliterated. NAS → lokalne CLI → Gateway config RPC. Nie ma tunelu SSH ani Docker socket.

Agent próbuje lokalnie `/v1/models` na `127.0.0.1`, w kolejności portów sondy z `endpoints`. Ogłasza port LAN pierwszego odpowiadającego profilu, nie port sondy. Przy przełączeniu modeli następny heartbeat aktualizuje jeden provider. NAS niezależnie sprawdza ogłoszony adres, port i faktyczne ID przed zapisem.

POST `/api/v1/register`, `/heartbeat`, `/deregister` (wszystkie pod prefiksem `/api/v1`) wymagają `Authorization: Bearer TOKEN`. JSON: `version:1`, `installation`, `ipv4`, `port`, opcjonalne `capabilities`. Heartbeat wykonuje pełną walidację, odkrycie modeli i synchronizację, dzięki czemu odbudowuje wpis. Wyrejestrowanie wymaga wersji i tożsamości. GET `/api/v1/status` wymaga tokenu, `/healthz` jest publiczne i nie ujawnia stanu.

Jeden token / instalacja / dostawca na proces. Nie jest to system wielodostępny. Metadane możliwości są zatwierdzane administracyjnie w konfiguracji NAS, nie przyjmowane na wiarę od klienta. `vision_confirmed` ustaw tylko po przetestowaniu obrazu z rzeczywistym multimodalnym projektorem llama.cpp. ID musi odpowiadać `/v1/models` (można ustawić alias serwera).

IP jest literalnym IPv4 w jawnej liście CIDR i portów; brak DNS, redirectów i systemowego proxy w sondzie. Loopback, link-local i multicast są zabronione. Wybierz możliwie wąski CIDR LAN. Uwierzytelniony posiadacz tokenu nadal może wskazać inny host w dozwolonej podsieci — firewall ograniczający wyjście NAS jest dodatkową granicą. X-Forwarded-For jest ignorowane, źródło TCP nie jest tożsamością. NAT wymaga jawnego routingu; sam rejestrator nie zapewnia osiągalności laptopa.

Token porównywany przez hmac.compare_digest; pliki 0600. Limit body 8192 B, odpowiedzi sondy 65536 B, sonda 3 s, socket HTTP 5 s, klient 10 s, CLI 45 s. Globalny limit uwierzytelnionych POST: 1/s. HTTPServer obsługuje żądania szeregowo; reverse proxy/firewall muszą zapewnić ochronę przed zalewem połączeń i powolnym TLS.

Heartbeat 30 s, TTL 120 s, zdrowie co 15 s, usuwanie po 3 kolejnych błędach. Jedna utrata heartbeat nie usuwa wpisu. Trzy nieudane sondy mogą usunąć wpis wcześniej niż TTL; powrót sond odbudowuje wpis przed końcem dzierżawy. Czasy są przybliżone: opóźnia je czas sond i CLI. Lease używa zegara ściennego, więc synchronizuj czas NAS.

Synchronizacja: odczyt config.get → porównanie własności → walidacja patch dry-run → config.patch z baseHash → validate i odczyt kontrolny. Zapis intencji do SQLite poprzedza zmianę zewnętrzną. Ręczna zmiana powoduje konflikt i blokuje automatyczne usunięcie. Nie przejmujemy istniejącego dostawcy. Blokada wątku chroni jeden proces; nie uruchamiaj dwóch instancji na jednej bazie.
