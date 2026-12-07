#!/usr/bin/env python3
"""Lokalne API Cenzora dla agenta: wycina dane osobowe z pliku i odkreca je do pliku, slownik zostaje na dysku.

Slucha wylacznie na tym komputerze (127.0.0.1), bez kluczy. Agent dostaje tekst
ze znacznikami i sciezki plikow, nigdy oryginal ani zawartosc slownika.

    venv/bin/python bin/api.py            # port 8770, zmiana: CENZOR_API_PORT=8771

POST /wytnij  {"plik": "/pelna/sciezka/umowa.pdf", "jezyk": "pl", "wyjscie": "/opcjonalnie/umowa-anon.txt"}
  -> {"tekst": "... [OSOBA_1] ...", "plik_anon": "...", "slownik": "...-slownik.json", "wycietych": 12, "roznych": 7}
POST /odkrec  {"tekst" albo "plik": ..., "slownik": "...-slownik.json", "wyjscie": "/pelna/sciezka/gotowe.txt"}
  -> {"zapisano": "/pelna/sciezka/gotowe.txt", "wstawiono": 9}   (tekstu z prawdziwymi danymi API nie oddaje)
GET  /zdrowie -> {"status": "ok"}
"""
import functools
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

BIN = Path(__file__).resolve().parent
sys.path.insert(0, str(BIN))
import anonimizuj as A  # noqa: E402
from odwroc import wstaw  # noqa: E402
from wczytaj import wczytaj, BladOdczytu  # noqa: E402

ADRES = "127.0.0.1"
PORT = int(os.environ.get("CENZOR_API_PORT", "8770"))
JEZYK = os.environ.get("CENZOR_JEZYK", "pl")
# Spis plikow z odkreconymi danymi: hook Cenzora nie pozwala agentowi ich czytac.
KATALOG = Path(os.environ.get("CENZOR_KATALOG", Path.home() / ".cenzor")).expanduser()

# Silnik (Presidio + spaCy) laduje sie kilka sekund. W API budujemy go raz na jezyk.
A.zbuduj_silnik = functools.lru_cache(maxsize=2)(A.zbuduj_silnik)


class Blad(Exception):
    def __init__(self, kod, tresc):
        super().__init__(tresc)
        self.kod = kod


def sciezka(dane, pole, musi_istniec=True):
    wartosc = dane.get(pole)
    if not isinstance(wartosc, str) or not wartosc:
        raise Blad(400, f"Brak pola '{pole}'.")
    p = Path(wartosc).expanduser()
    if not p.is_absolute():
        raise Blad(400, f"Pole '{pole}' musi byc pelna sciezka, np. /Users/ja/umowa.pdf.")
    if musi_istniec and not p.is_file():
        raise Blad(404, f"Nie ma pliku: {p}")
    return p


def wytnij(dane):
    zrodlo = sciezka(dane, "plik")
    konfig = A.wczytaj_konfig()
    konfig["jezyk"] = dane.get("jezyk") or JEZYK
    try:
        tekst, format_pliku = wczytaj(zrodlo)
    except BladOdczytu as e:
        raise Blad(422, str(e))
    trafienia = A.znajdz(tekst, konfig)
    czysty, slownik = A.podmien(tekst, trafienia)
    if dane.get("wyjscie"):
        wyjscie = sciezka(dane, "wyjscie", musi_istniec=False)
    else:
        wyjscie = zrodlo.with_name(zrodlo.stem + "-anon" + (zrodlo.suffix if format_pliku == "txt" else ".txt"))
    wyjscie.parent.mkdir(parents=True, exist_ok=True)
    plik_slownika = wyjscie.with_name(wyjscie.stem + "-slownik.json")
    wyjscie.write_text(czysty, encoding="utf-8")
    plik_slownika.write_text(json.dumps(slownik, ensure_ascii=False, indent=2), encoding="utf-8")
    A.zabezpiecz(plik_slownika)
    return {"tekst": czysty, "plik_anon": str(wyjscie), "slownik": str(plik_slownika),
            "wycietych": len(trafienia), "roznych": len(slownik), "format": format_pliku}


def odkrec(dane):
    plik_slownika = sciezka(dane, "slownik")
    if isinstance(dane.get("tekst"), str):
        tekst = dane["tekst"]
    else:
        tekst = sciezka(dane, "plik").read_text(encoding="utf-8")
    wyjscie = sciezka(dane, "wyjscie", musi_istniec=False)
    if wyjscie.exists() and not dane.get("nadpisz"):
        raise Blad(409, f"Plik juz istnieje: {wyjscie}. Podaj inna sciezke albo \"nadpisz\": true.")
    slownik = json.loads(plik_slownika.read_text(encoding="utf-8"))
    gotowy, wstawione = wstaw(tekst, slownik)
    wyjscie.parent.mkdir(parents=True, exist_ok=True)
    wyjscie.write_text(gotowy, encoding="utf-8")
    KATALOG.mkdir(parents=True, exist_ok=True)
    with (KATALOG / "odkrecone.txt").open("a", encoding="utf-8") as spis:
        spis.write(str(wyjscie.resolve()) + "\n")
    return {"zapisano": str(wyjscie), "wstawiono": wstawione}


TRASY = {"/wytnij": wytnij, "/odkrec": odkrec}


class Uchwyt(BaseHTTPRequestHandler):
    def _odpowiedz(self, kod, dane):
        tresc = json.dumps(dane, ensure_ascii=False).encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(tresc)))
        self.end_headers()
        self.wfile.write(tresc)

    def _straz(self):
        """Zapytania tylko z tego komputera, nie ze stron w przegladarce."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost"):
            raise Blad(403, "Zly adres. API przyjmuje tylko 127.0.0.1.")
        if self.headers.get("Origin"):
            raise Blad(403, "API nie przyjmuje zapytan ze stron internetowych.")

    def do_GET(self):
        try:
            self._straz()
            if self.path != "/zdrowie":
                raise Blad(404, "Nie ma takiego adresu.")
            self._odpowiedz(200, {"status": "ok"})
        except Blad as e:
            self._odpowiedz(e.kod, {"blad": str(e)})

    def do_POST(self):
        try:
            self._straz()
            if self.path not in TRASY:
                raise Blad(404, "Nie ma takiego adresu. Sa: /wytnij, /odkrec.")
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                raise Blad(415, "Wysylaj JSON (Content-Type: application/json).")
            dlugosc = int(self.headers.get("Content-Length", 0))
            try:
                dane = json.loads(self.rfile.read(dlugosc) or b"{}")
            except json.JSONDecodeError:
                raise Blad(400, "To nie jest poprawny JSON.")
            self._odpowiedz(200, TRASY[self.path](dane))
        except Blad as e:
            self._odpowiedz(e.kod, {"blad": str(e)})
        except (Exception, SystemExit) as e:  # silnik konczy sys.exit, gdy brakuje modelu
            self._odpowiedz(500, {"blad": f"{type(e).__name__}: {e}"})

    def log_message(self, *a):
        pass  # cisza: nazwy plikow to tez dane


def uruchom(port=PORT):
    serwer = HTTPServer((ADRES, port), Uchwyt)
    threading.Thread(target=lambda: A.zbuduj_silnik(JEZYK), daemon=True).start()  # rozgrzewka
    return serwer


def main():
    A.konsola_utf8()
    try:
        serwer = uruchom()
    except OSError as e:
        sys.exit(f"Nie moge zajac portu {PORT} na {ADRES}: {e}\nZmien port: CENZOR_API_PORT=8771")
    print(f"Cenzor API: http://{ADRES}:{PORT}  (tylko ten komputer, Ctrl+C konczy)")
    try:
        serwer.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
