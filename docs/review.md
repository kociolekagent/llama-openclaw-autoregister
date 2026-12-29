# Raport 0.1

Wykonano: odczyt pomocy CLI 2026.11.4, lokalnych oficjalnych dokumentów custom providers i config RPC, fragmentu entrypointu; wyszukiwanie repozytoriów GitHub `openclaw llama registrar` (brak wyników). Nie zmieniano konfiguracji produkcyjnej. Nie ustalono hostowego Compose ani stanu Caddy.

8 wykonanych testów unittest: rejestracja/idempotencja/wizja, zmiana IP, awaria/odbudowa zdrowia, TTL/restart/powrót, odrzucenie zapisu, konflikt ręczny, polityka sieci/tożsamość/wersja, 20 współbieżnych rejestracji. Backend testowy i sonda są obiektami Python, nie serwerem HTTP.

Pozostałe bramki: integracyjne testy HTTP/TLS i tokenów; mock API działające na gnieździe; testy kontraktu prawdziwego CLI w izolacji; walidacja konfiguracji wejściowej przy starcie; ograniczenie czasu handshake TLS; blokada wielu procesów; pełne logi operacyjne; potwierdzanie faktycznej rejestracji przez komendę start; gotowy, zweryfikowany Compose NAS. Projekt jest prototypem, nie kompletnym wdrożeniem wymaganych wszystkich scenariuszy.

Ryzyko: błąd RPC po utrwaleniu konfiguracji może oznaczać nieznany stan zastosowania. Pending pozwala uzgodnić własność, ale nie dowodzi runtime reload. Ręczny operator powinien wtedy sprawdzić Gateway. Nie wykonujemy ślepego rollbacku całej konfiguracji.
