#!/usr/bin/env python3
"""Hook Claude Code: agent nie widzi dokumentu z danymi, tylko kopie przepuszczona przez lokalne API Cenzora.

Podlaczony w .claude/settings.json tej paczki (Read, Grep, Bash, UserPromptSubmit).
- PDF, DOCX, ODT w dowolnym miejscu oraz kazdy plik tekstowy w folderze dokumenty/:
  odczyt idzie przez API (/wytnij), agent dostaje kopie ze znacznikami [OSOBA_1].
- Formaty, ktorych Cenzor nie czyta (Excel, PowerPoint, stary Word, RTF, poczta, obrazy
  w dokumenty/): blokada z rada, jak zapisac plik.
- Folder gotowe/, slowniki (~/.cenzor/slowniki, pliki -slownik.json) i pliki zapisane przez /odkrec: blokada.
- Terminal: polecenie, ktore dotyka dokumentu, przechodzi tylko jako curl do /wytnij
  albo /odkrec, ewentualnie ls (lista nazw). Reszta: blokada.
- Wiadomosc z dokumentem dolaczonym znakiem @: blokada.
- API nie odpowiada albo hook ma blad: blokada. Lepiej nic niz oryginal.

Zmienne: CENZOR_API (domyslnie http://127.0.0.1:8770), CENZOR_KATALOG (domyslnie ~/.cenzor).
"""
import hashlib
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

API = os.environ.get("CENZOR_API", "http://127.0.0.1:8770").rstrip("/")
KATALOG = Path(os.environ.get("CENZOR_KATALOG", Path.home() / ".cenzor")).expanduser()
KOPIE = (KATALOG / "kopie").resolve()
SLOWNIKI = (KATALOG / "slowniki").resolve()
CENZOR_CZYTA = {".pdf", ".docx", ".odt"}
TEKSTOWE = {".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html", ".htm", ".eml", ".log", ".yaml", ".yml"}
NIE_CZYTA = {".doc", ".rtf", ".xlsx", ".xls", ".xlsm", ".ods", ".pptx", ".ppt", ".odp", ".pages",
             ".numbers", ".key", ".msg", ".zip"}
WRAZLIWE = CENZOR_CZYTA | NIE_CZYTA
WZOR_ROZSZERZENIA = re.compile(r"\.(" + "|".join(sorted(e[1:] for e in WRAZLIWE)) + r")\b", re.I)
SLOWNIK = "-slownik.json"
PODSTAWIENIE = re.compile(r"`|\$\(")
SEPARATOR = re.compile(r"\|\||&&|[;|&\n]")


def projekt(dane):
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or dane.get("cwd") or ".").resolve()


def odkrecone():
    spis = KATALOG / "odkrecone.txt"
    if not spis.exists():
        return set()
    return {l.strip() for l in spis.read_text(encoding="utf-8").splitlines() if l.strip()}


def zablokuj(powod, zdarzenie="PreToolUse"):
    if zdarzenie == "UserPromptSubmit":
        print(json.dumps({"decision": "block", "reason": powod}, ensure_ascii=False))
    else:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
              "permissionDecision": "deny", "permissionDecisionReason": powod}}, ensure_ascii=False))
    sys.exit(0)


def w_folderze(sciezka, folder):
    return sciezka == folder or folder in sciezka.parents


def zakazany(sciezka, dane):
    """Pliki, ktorych agent nie czyta w zadnej postaci."""
    return (str(sciezka).endswith(SLOWNIK) or str(sciezka) in odkrecone()
            or w_folderze(sciezka, SLOWNIKI) or w_folderze(sciezka, projekt(dane) / "gotowe"))


def wytnij(plik, folder):
    skrot = hashlib.sha256(str(plik).encode()).hexdigest()[:10]
    wyjscie = KOPIE / skrot / f"{plik.stem}-anon.txt"
    zapytanie = urllib.request.Request(
        f"{API}/wytnij", method="POST", headers={"Content-Type": "application/json"},
        data=json.dumps({"plik": str(plik), "wyjscie": str(wyjscie), "folder": str(folder)}).encode())
    with urllib.request.urlopen(zapytanie, timeout=180) as r:
        return json.loads(r.read())


def czytanie(dane):
    wejscie = dane.get("tool_input") or {}
    sciezka = Path(wejscie.get("file_path") or "").expanduser().resolve()
    if zakazany(sciezka, dane):
        zablokuj("To slownik albo plik z odkreconymi, prawdziwymi danymi (gotowe/). Otwiera go czlowiek, nie agent.")
    if w_folderze(sciezka, KOPIE):
        sys.exit(0)  # kopia ze znacznikami
    rozszerzenie = sciezka.suffix.lower()
    w_dokumentach = w_folderze(sciezka, projekt(dane) / "dokumenty")
    if rozszerzenie in NIE_CZYTA:
        zablokuj(f"Cenzor nie czyta plikow {rozszerzenie}, a moga w nich byc dane osobowe. "
                 "Popros czlowieka o zapis jako PDF, DOCX albo TXT.")
    if rozszerzenie not in CENZOR_CZYTA and not w_dokumentach:
        sys.exit(0)  # zwykly plik poza dokumenty/
    if w_dokumentach and rozszerzenie not in CENZOR_CZYTA | TEKSTOWE:
        zablokuj(f"{sciezka.name} lezy w dokumenty/, a Cenzor czyta tylko tekst, PDF, DOCX i ODT. "
                 "Obrazy przepuszcza sie przez AutoRedact.")
    if not sciezka.is_file():
        sys.exit(0)  # Read sam zglosi brak pliku
    try:
        wynik = wytnij(sciezka, projekt(dane))
    except Exception as e:
        zablokuj(f"Cenzor API nie odpowiada ({type(e).__name__}). Dokument zablokowany. "
                 "Czlowiek musi uruchomic API: venv/bin/python bin/api.py w katalogu Cenzora.")
    nowe = dict(wejscie)
    nowe["file_path"] = wynik["plik_anon"]
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
          "permissionDecisionReason": f"Cenzor wycial {wynik['wycietych']} miejsc z {sciezka.name}. "
                                      "Agent czyta kopie ze znacznikami.",
          "updatedInput": nowe}}, ensure_ascii=False))
    sys.exit(0)


def wrazliwy_tekst(tekst, dane):
    p = projekt(dane)
    return bool(WZOR_ROZSZERZENIA.search(tekst) or SLOWNIK in tekst or "slowniki" in tekst
                or any(x in tekst for x in odkrecone())
                or re.search(r"(^|[\s'\"/=])(dokumenty|gotowe)(/|\b)", tekst)
                or str(p / "dokumenty") in tekst or str(p / "gotowe") in tekst)


def dozwolony_czlon(czlon):
    czlon = czlon.strip()
    if czlon.startswith("curl") and (f"{API}/wytnij" in czlon or f"{API}/odkrec" in czlon):
        return True
    return czlon == "ls" or czlon.startswith("ls ")


def terminal(dane):
    polecenie = (dane.get("tool_input") or {}).get("command") or ""
    if not wrazliwy_tekst(polecenie, dane):
        sys.exit(0)
    if PODSTAWIENIE.search(polecenie):
        zablokuj("Polecenie dotyka dokumentu i ma podstawienie polecenia. Zablokowane.")
    for czlon in SEPARATOR.split(polecenie):
        if wrazliwy_tekst(czlon, dane) and not dozwolony_czlon(czlon):
            zablokuj("Dokumentow z danymi agent nie otwiera w terminalu. Odczytaj plik narzedziem Read "
                     "(dostaniesz kopie z Cenzora) albo wyslij sciezke do API: curl -s "
                     f"{API}/wytnij -H 'Content-Type: application/json' -d '{{\"plik\": \"/pelna/sciezka\"}}'")
    sys.exit(0)


def szukanie(dane):
    wejscie = dane.get("tool_input") or {}
    cel = " ".join(str(wejscie.get(k) or "") for k in ("path", "glob", "pattern"))
    sciezka = Path(wejscie.get("path") or ".").expanduser().resolve()
    p = projekt(dane)
    przeszukuje_projekt = sciezka == p or p in sciezka.parents or sciezka in p.parents
    if (wrazliwy_tekst(cel, dane) or w_folderze(sciezka, p / "dokumenty") or w_folderze(sciezka, p / "gotowe")
            or (przeszukuje_projekt and not wejscie.get("glob"))):
        zablokuj("Szukanie po tresci dokumentow pokazaloby dane. Szukaj w kopii ze znacznikami "
                 "albo zawez szukanie (glob) do plikow bez danych.")
    sys.exit(0)


def main():
    dane = json.load(sys.stdin)
    zdarzenie = dane.get("hook_event_name", "")
    if zdarzenie == "UserPromptSubmit":
        for zalacznik in re.findall(r"@(\S+)", dane.get("prompt") or ""):
            if wrazliwy_tekst(zalacznik, dane) or Path(zalacznik).suffix.lower() in CENZOR_CZYTA:
                zablokuj("Dokument dolaczony znakiem @ trafilby do modelu bez Cenzora. "
                         "Napisz sciezke bez @ i popros agenta, zeby go odczytal.", zdarzenie)
        sys.exit(0)
    narzedzie = dane.get("tool_name")
    if narzedzie == "Read":
        czytanie(dane)
    elif narzedzie == "Bash":
        terminal(dane)
    elif narzedzie == "Grep":
        szukanie(dane)
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        zablokuj(f"Blad hooka Cenzora ({type(e).__name__}: {e}). Na wszelki wypadek blokuje.")
