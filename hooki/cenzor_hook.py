#!/usr/bin/env python3
"""Hook Claude Code: agent nie czyta oryginalu dokumentu, tylko kopie przepuszczona przez lokalne API Cenzora.

Podlacz w .claude/settings.json (PreToolUse dla Read i Bash oraz UserPromptSubmit), przyklad w README.
- Read na PDF, DOCX, ODT: dokument idzie do API (/wytnij), agent dostaje kopie ze znacznikami.
- Read albo Bash na slowniku (-slownik.json) i na plikach odkreconych przez API: blokada.
- Bash, ktory dotyka PDF, DOCX, ODT (poza zapytaniem curl do API): blokada.
- Wiadomosc z dolaczonym dokumentem (@umowa.pdf): blokada, bo taki plik omija narzedzie Read.
- API nie odpowiada: blokada. Lepiej nic niz oryginal.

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
KOPIE = KATALOG / "kopie"
ODKRECONE = KATALOG / "odkrecone.txt"
DOKUMENTY = (".pdf", ".docx", ".odt", ".doc")
SLOWNIK = "-slownik.json"
WZOR_DOKUMENTU = re.compile(r"\.(pdf|docx|odt|doc)\b", re.I)
WZOR_ZALACZNIKA = re.compile(r"@\S+\.(pdf|docx|odt|doc)\b", re.I)
PODSTAWIENIE = re.compile(r"`|\$\(")
SEPARATOR = re.compile(r"\|\||&&|[;|&\n]")


def zapytanie_do_api(polecenie):
    """Pierwsze polecenie to curl do API Cenzora; kolejne (po ;, &&, |) nie dotykaja dokumentow."""
    if PODSTAWIENIE.search(polecenie):
        return False
    czlony = SEPARATOR.split(polecenie)
    pierwszy = czlony[0].strip()
    if not (pierwszy.startswith("curl") and API in pierwszy):
        return False
    return not any(WZOR_DOKUMENTU.search(c) or SLOWNIK in c for c in czlony[1:])


def odkrecone():
    if not ODKRECONE.exists():
        return set()
    return {l.strip() for l in ODKRECONE.read_text(encoding="utf-8").splitlines() if l.strip()}


def zablokuj(powod, zdarzenie="PreToolUse"):
    if zdarzenie == "UserPromptSubmit":
        print(json.dumps({"decision": "block", "reason": powod}, ensure_ascii=False))
    else:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
              "permissionDecision": "deny", "permissionDecisionReason": powod}}, ensure_ascii=False))
    sys.exit(0)


def wytnij(plik):
    skrot = hashlib.sha256(str(plik).encode()).hexdigest()[:10]
    wyjscie = KOPIE / skrot / f"{plik.stem}-anon.txt"
    zapytanie = urllib.request.Request(
        f"{API}/wytnij", method="POST", headers={"Content-Type": "application/json"},
        data=json.dumps({"plik": str(plik), "wyjscie": str(wyjscie)}).encode())
    with urllib.request.urlopen(zapytanie, timeout=120) as r:
        return json.loads(r.read())


def czytanie(wejscie):
    sciezka = Path(wejscie.get("file_path") or "").expanduser().resolve()
    tekst = str(sciezka)
    if tekst.endswith(SLOWNIK):
        zablokuj("To slownik z prawdziwymi danymi. Agent go nie czyta.")
    if tekst in odkrecone():
        zablokuj("To plik z odkreconymi, prawdziwymi danymi. Otwiera go czlowiek, nie agent.")
    if sciezka.suffix.lower() not in DOKUMENTY or KOPIE.resolve() in sciezka.parents:
        sys.exit(0)
    if not sciezka.is_file():
        sys.exit(0)  # Read sam zglosi brak pliku
    try:
        wynik = wytnij(sciezka)
    except Exception as e:
        zablokuj(f"Cenzor API nie odpowiada ({type(e).__name__}). Dokument zablokowany. "
                 "Uruchom: venv/bin/python bin/api.py")
    nowe = dict(wejscie)
    nowe["file_path"] = wynik["plik_anon"]
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
          "permissionDecisionReason": f"Cenzor wycial {wynik['wycietych']} miejsc z {sciezka.name}. "
                                      f"Agent czyta kopie ze znacznikami: {wynik['plik_anon']}",
          "updatedInput": nowe}}, ensure_ascii=False))
    sys.exit(0)


def terminal(wejscie):
    polecenie = wejscie.get("command") or ""
    if SLOWNIK in polecenie or any(p in polecenie for p in odkrecone()):
        zablokuj("Polecenie dotyka slownika albo pliku z prawdziwymi danymi. Agent tego nie czyta.")
    if not WZOR_DOKUMENTU.search(polecenie):
        sys.exit(0)
    if not zapytanie_do_api(polecenie):
        zablokuj("Dokumentow (PDF, DOCX, ODT) agent nie otwiera w terminalu. Odczytaj plik narzedziem Read "
                 "(dostaniesz kopie z Cenzora) albo wyslij sciezke do API Cenzora: curl -s "
                 f"{API}/wytnij -H 'Content-Type: application/json' -d '{{\"plik\": \"/pelna/sciezka\"}}'")
    sys.exit(0)


def main():
    dane = json.load(sys.stdin)
    zdarzenie = dane.get("hook_event_name", "")
    if zdarzenie == "UserPromptSubmit":
        if WZOR_ZALACZNIKA.search(dane.get("prompt") or ""):
            zablokuj("Dolaczony dokument (@plik) trafilby do modelu bez Cenzora. Napisz sciezke bez @ "
                     "i popros agenta, zeby go odczytal.", zdarzenie)
        sys.exit(0)
    narzedzie = dane.get("tool_name")
    wejscie = dane.get("tool_input") or {}
    if narzedzie == "Read":
        czytanie(wejscie)
    elif narzedzie == "Bash":
        terminal(wejscie)
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        zablokuj(f"Blad hooka Cenzora ({type(e).__name__}: {e}). Na wszelki wypadek blokuje.")
