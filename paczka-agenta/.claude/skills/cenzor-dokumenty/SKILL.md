---
name: cenzor-dokumenty
description: Praca agenta z dokumentami zawierającymi dane osobowe przez lokalne API Cenzora — odczyt kopii ze znacznikami [OSOBA_1], wynik ze znacznikami w wyniki/ i odkręcenie do gotowe/, którego agent nie czyta. Użyj, gdy trzeba przeczytać, streścić, przerobić albo uzupełnić dokumenty z folderu dokumenty/ albo plik PDF, DOCX, ODT.
---

# Cenzor: dokumenty z danymi osobowymi

Cenzor działa na komputerze człowieka pod adresem `http://127.0.0.1:8770`. Sprawdzenie:

    curl -s http://127.0.0.1:8770/zdrowie

Brak odpowiedzi: poproś człowieka o uruchomienie API (`venv/bin/python bin/api.py` w katalogu Cenzora). Nie czytaj dokumentu inną drogą.

Cały folder ma jeden słownik. `[OSOBA_1]` to ta sama osoba w każdym dokumencie z `dokumenty/`, więc możesz łączyć informacje z kilku plików.

## 1. Odczyt

- PDF i pliki tekstowe: narzędzie Read. Hook sam podsuwa kopię ze znacznikami.
- DOCX i ODT: wyślij pełną ścieżkę do API:

      curl -s http://127.0.0.1:8770/wytnij -H 'Content-Type: application/json' \
        -d '{"plik": "/pełna/ścieżka/dokumenty/umowa.docx"}'

  W odpowiedzi jest `tekst` ze znacznikami.

## 2. Wynik ze znacznikami

Pisz na znacznikach: „[OSOBA_1] przekazuje [OSOBA_2] lokal…”. Nie zgaduj, kto się pod nimi kryje.
Zapisz wynik narzędziem Write w `wyniki/`, np. `wyniki/podsumowanie.md`.

## 3. Wersja z prawdziwymi danymi

    curl -s http://127.0.0.1:8770/odkrec -H 'Content-Type: application/json' \
      -d '{"plik": "/pełna/ścieżka/wyniki/podsumowanie.md", "wyjscie": "/pełna/ścieżka/gotowe/podsumowanie.md"}'

Słownika nie podajesz, Cenzor bierze słownik folderu. Odpowiedź to tylko ścieżka (`zapisano`). Tego pliku nie czytasz. Podaj ścieżkę człowiekowi.

## Czego nie robisz

- Nie otwierasz dokumentów w terminalu (cat, python, pandoc). Hook to blokuje.
- Nie czytasz plików w `gotowe/` ani słowników Cenzora.
- Nie obchodzisz blokad hooka.
