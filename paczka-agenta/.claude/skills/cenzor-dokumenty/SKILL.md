---
name: cenzor-dokumenty
description: Praca agenta z dokumentami zawierającymi dane osobowe przez lokalne API Cenzora — wycięcie danych przed odczytem (znaczniki [OSOBA_1]) i odkręcenie do pliku, którego agent nie czyta. Użyj, gdy trzeba przeczytać, streścić, przerobić albo uzupełnić dokument z folderu dokumenty/ albo plik PDF, DOCX, ODT.
---

# Cenzor: dokumenty z danymi osobowymi

Cenzor działa na komputerze człowieka pod adresem `http://127.0.0.1:8770`. Sprawdzenie:

    curl -s http://127.0.0.1:8770/zdrowie

Brak odpowiedzi: poproś człowieka o uruchomienie API (`venv/bin/python bin/api.py` w katalogu Cenzora). Nie czytaj dokumentu inną drogą.

## Odczyt

- PDF i pliki tekstowe: narzędzie Read. Hook sam podsuwa kopię ze znacznikami.
- DOCX i ODT: wyślij pełną ścieżkę do API:

      curl -s http://127.0.0.1:8770/wytnij -H 'Content-Type: application/json' \
        -d '{"plik": "/pełna/ścieżka/dokumenty/umowa.docx"}'

  W odpowiedzi: `tekst` ze znacznikami, `slownik` (ścieżka, nie otwierasz) i `wycietych`.

Zapamiętaj ścieżkę `slownik`. Jest potrzebna do odkręcenia.

## Praca

Pisz na znacznikach: „[OSOBA_1] przekazuje [OSOBA_2] lokal…”. Nie zgaduj, kto się pod nimi kryje.

## Odkręcenie

Gdy człowiek chce gotowy dokument z prawdziwymi danymi:

    curl -s http://127.0.0.1:8770/odkrec -H 'Content-Type: application/json' \
      -d '{"tekst": "<Twój tekst ze znacznikami>", "slownik": "<ścieżka slownik z /wytnij>", "wyjscie": "/pełna/ścieżka/gotowe/nazwa.txt"}'

API zapisuje plik i odpowiada tylko ścieżką (`zapisano`). Tego pliku nie czytasz. Podaj ścieżkę człowiekowi.

## Czego nie robisz

- Nie otwierasz dokumentów w terminalu (cat, python, pandoc). Hook to blokuje.
- Nie czytasz `-slownik.json` ani plików w `gotowe/`.
- Nie obchodzisz blokad hooka.
