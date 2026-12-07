# Paczka dla agenta: dokumenty z danymi tylko przez Cenzora

Folder roboczy dla Claude Code. Agent pracuje na dokumentach z danymi osobowymi,
ale widzi tylko kopie ze znacznikami `[OSOBA_1]`. Prawdziwe dane zostają na Twoim dysku.

## Co jest w środku

| Plik | Do czego |
|---|---|
| `CLAUDE.md` | Zasady dla agenta, Claude Code wczytuje je sam |
| `.claude/skills/cenzor-dokumenty/SKILL.md` | Jak agent wycina i odkręca dane przez API Cenzora |
| `.claude/hooks/cenzor_hook.py` | Blokada: dokument z danymi trafia do agenta tylko przez Cenzora |
| `.claude/settings.json` | Podłączenie hooka |
| `dokumenty/` | Tu wrzucasz dokumenty z danymi |
| `wyniki/` | Tu agent zapisuje swoją pracę ze znacznikami `[OSOBA_1]` |
| `gotowe/` | Tu Cenzor zapisuje te same wyniki z prawdziwymi danymi. Agent ich nie czyta, otwierasz je Ty |

## Jak to działa w obie strony

1. Wrzucasz jeden albo kilka dokumentów do `dokumenty/` i piszesz np. „podsumuj mi to”.
2. Agent czyta kopie ze znacznikami. Cały folder ma jeden słownik, więc `[OSOBA_1]` to ta sama osoba w każdym dokumencie.
3. Agent zapisuje podsumowanie ze znacznikami w `wyniki/` i zamawia u Cenzora wersję z prawdziwymi danymi.
4. Cenzor zapisuje ją w `gotowe/`. Agent dostaje tylko ścieżkę, Ty otwierasz plik.

Słownik leży poza tym folderem, w `~/.cenzor/slowniki/`, z prawami tylko dla Ciebie.

## Instalacja

1. Zainstaluj Cenzora (README w katalogu wyżej, rozdział „Instalacja”).
2. Uruchom API Cenzora i zostaw okno terminala otwarte:

   ```
   cd ścieżka/do/cenzor
   venv/bin/python bin/api.py
   ```

3. Skopiuj ten folder w dowolne miejsce, np. jako `~/dokumenty-klientow`.
4. Wrzuć dokumenty do `dokumenty/`, otwórz terminal w tym folderze i uruchom `claude`.
   Przy pierwszym uruchomieniu Claude Code zapyta, czy ufasz folderowi. Hooki działają dopiero po zgodzie.

## Co blokuje hook

- **PDF i pliki tekstowe** w `dokumenty/`: agent dostaje kopię z Cenzora zamiast oryginału.
- **Word (DOCX) i ODT**: Claude Code nie czyta ich narzędziem Read, więc agent idzie przez API Cenzora.
- **Excel, PowerPoint, stary Word (.doc), RTF, poczta (.msg)**: blokada. Cenzor ich nie czyta. Zapisz plik jako PDF, DOCX albo TXT.
- **Obrazy w `dokumenty/`**: blokada. Do obrazów jest AutoRedact.
- **Terminal**: polecenie, które dotyka dokumentu, przechodzi tylko jako zapytanie do API Cenzora albo `ls`.
- **Szukanie po treści** (Grep) w `dokumenty/` i w całym folderze: blokada.
- **`@dokument` w wiadomości**: blokada, bo taki plik omija narzędzie Read.
- **Słownik i `gotowe/`**: agent ich nie czyta.
- **API nie działa**: dokument zablokowany. Lepiej nic niż oryginał.

## Czego hook nie załatwi

- Tekstu, który sam wkleisz do czatu.
- Polecenia napisanego tak, żeby ukryć nazwę pliku. Hook chroni przed pomyłką agenta,
  nie przed kimś, kto celowo go obchodzi.
- Narzędzi spoza Claude Code (serwery MCP z dostępem do plików). Nie podłączaj ich w tym folderze.
