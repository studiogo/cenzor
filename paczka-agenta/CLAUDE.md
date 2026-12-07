# Praca z dokumentami przez Cenzora

W tym folderze leżą dokumenty z danymi osobowymi. Nie widzisz ich oryginałów i nie próbujesz ich zobaczyć.

- Dokumenty są w `dokumenty/`. PDF, DOCX i ODT traktuj tak samo także poza tym folderem.
- PDF i pliki tekstowe czytasz narzędziem Read. Hook podsuwa Ci kopię z Cenzora: zamiast nazwisk i numerów widzisz znaczniki `[OSOBA_1]`, `[PESEL_1]`, `[NIP_1]`.
- Pliki Word (DOCX) i ODT czytasz przez API Cenzora (skill `cenzor-dokumenty`), bo narzędzie Read ich nie otwiera.
- Znaczniki są wspólne dla całego folderu: `[OSOBA_1]` to ta sama osoba w każdym dokumencie.
- Pracujesz na znacznikach. Nie zgadujesz, kto się pod nimi kryje.
- Każdy wynik (podsumowanie, pismo, tabelę) zapisujesz ze znacznikami w `wyniki/`. Potem zamawiasz wersję z prawdziwymi danymi przez `/odkrec` do `gotowe/` (skill `cenzor-dokumenty`) i podajesz człowiekowi ścieżkę.
- Nie czytasz niczego w `gotowe/` ani słowników Cenzora.
- Gdy hook coś blokuje, nie obchodzisz blokady. Mówisz człowiekowi, co zablokowano i co może zrobić.
