# Raport 0.1

Wykonano: odczyt pomocy CLI 2026.11.4, lokalnych oficjalnych dokumentów custom providers i config RPC, fragmentu entrypointu; wyszukiwanie repozytoriów GitHub `openclaw llama registrar` (brak wyników). Nie zmieniano konfiguracji produkcyjnej. Nie ustalono hostowego Compose ani stanu Caddy.

8 wykonanych testów unittest: rejestracja/idempotencja/wizja, zmiana IP, awaria/odbudowa zdrowia, TTL/restart/powrót, odrzucenie zapisu, konflikt ręczny, polityka sieci/tożsamość/wersja, 20 współbieżnych rejestracji. Backend testowy i sonda są obiektami Python, nie serwerem HTTP.

Uzupełnienie: odizolowany kontener z prawdziwym Gateway 2026.11.4 przeszedł `scripts.smoke_gateway`: rejestracja i pojawienie się w `models.list`, przełączenie portu/modelu przy zmianie IP, znikanie po utracie sond, TTL i wyrejestrowaniu. Sondy laptopa były symulowane. Osobne testy używają rzeczywistego lokalnego HTTP oraz HTTPS z weryfikacją certyfikatu; timeout handshake ustawiany jest przed rozpoczęciem TLS. OpenClaw uzupełnia `reasoning` i `api` w modelach, a replacement dla RPC musi wskazywać dokładnie tablicę `models`, także przy kasowaniu providera.

Pozostałe bramki: pełny test laptop → HTTPS → NAS → Gateway z tokenami i faktyczną inferencją, schemat konfiguracji produkcyjnej, blokada wielu procesów, pełne logi operacyjne, potwierdzanie faktycznej rejestracji przez komendę start i zweryfikowany Compose NAS. Projekt pozostaje prototypem do pilotażu, nie kompletnym wdrożeniem.

Ryzyko: błąd RPC po utrwaleniu konfiguracji może oznaczać nieznany stan zastosowania. Pending pozwala uzgodnić własność, ale nie dowodzi runtime reload. Ręczny operator powinien wtedy sprawdzić Gateway. Nie wykonujemy ślepego rollbacku całej konfiguracji.
