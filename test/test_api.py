"""Testy lokalnego API Cenzora i hooka dla agenta.

Zasada, ktorej pilnuja: agent dostaje znaczniki i sciezki, nigdy oryginalu, slownika
ani odkreconego tekstu. Uruchomienie:

    venv/bin/python -m pytest test/test_api.py -q
"""
import json
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "bin"))
import api  # noqa: E402

HOOK = SKILL / "paczka-agenta" / ".claude" / "hooks" / "cenzor_hook.py"
DOKUMENT = "Umowe podpisal Jan Kowalski, PESEL 85010212342.\n"


@pytest.fixture(scope="module")
def srodowisko(tmp_path_factory):
    katalog = tmp_path_factory.mktemp("cenzor")
    api.KATALOG = katalog
    serwer = api.uruchom(port=0)
    threading.Thread(target=serwer.serve_forever, daemon=True).start()
    yield {"adres": f"http://127.0.0.1:{serwer.server_address[1]}", "katalog": katalog}
    serwer.shutdown()


def zapytaj(adres, trasa, dane, naglowki=None):
    h = {"Content-Type": "application/json", **(naglowki or {})}
    req = urllib.request.Request(adres + trasa, data=json.dumps(dane).encode(), headers=h, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def hook(srodowisko, dane, projekt=None):
    env = {**os.environ, "CENZOR_API": srodowisko["adres"], "CENZOR_KATALOG": str(srodowisko["katalog"]),
           "CLAUDE_PROJECT_DIR": str(projekt or srodowisko["katalog"])}
    wynik = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(dane), capture_output=True,
                           text=True, env=env, timeout=180)
    return json.loads(wynik.stdout) if wynik.stdout.strip() else None


def dokument_word(katalog):
    from docx import Document
    plik = katalog / "umowa.docx"
    d = Document()
    d.add_paragraph(DOKUMENT.strip())
    d.save(plik)
    return plik


# --- API ---

def test_wytnij_oddaje_znaczniki_bez_oryginalu(srodowisko, tmp_path):
    plik = tmp_path / "umowa.txt"
    plik.write_text(DOKUMENT, encoding="utf-8")
    kod, wynik = zapytaj(srodowisko["adres"], "/wytnij", {"plik": str(plik)})
    assert kod == 200
    odpowiedz = json.dumps(wynik, ensure_ascii=False)
    assert "Kowalski" not in odpowiedz and "85010212342" not in odpowiedz
    assert "[OSOBA_1]" in wynik["tekst"]
    assert Path(wynik["slownik"]).is_file()


def test_odkrec_zapisuje_plik_i_nie_oddaje_danych(srodowisko, tmp_path):
    plik = tmp_path / "umowa.txt"
    plik.write_text(DOKUMENT, encoding="utf-8")
    _, w = zapytaj(srodowisko["adres"], "/wytnij", {"plik": str(plik)})
    gotowe = tmp_path / "gotowe.txt"
    kod, wynik = zapytaj(srodowisko["adres"], "/odkrec",
                         {"tekst": w["tekst"], "slownik": w["slownik"], "wyjscie": str(gotowe)})
    assert kod == 200
    assert "Kowalski" not in json.dumps(wynik, ensure_ascii=False)
    assert gotowe.read_text(encoding="utf-8") == DOKUMENT
    assert str(gotowe.resolve()) in (srodowisko["katalog"] / "odkrecone.txt").read_text(encoding="utf-8")


def test_odkrec_nie_nadpisuje_istniejacego_pliku(srodowisko, tmp_path):
    plik = tmp_path / "umowa.txt"
    plik.write_text(DOKUMENT, encoding="utf-8")
    _, w = zapytaj(srodowisko["adres"], "/wytnij", {"plik": str(plik)})
    kod, _ = zapytaj(srodowisko["adres"], "/odkrec",
                     {"tekst": w["tekst"], "slownik": w["slownik"], "wyjscie": str(plik)})
    assert kod == 409
    assert plik.read_text(encoding="utf-8") == DOKUMENT


def test_strona_internetowa_odrzucona(srodowisko, tmp_path):
    kod, _ = zapytaj(srodowisko["adres"], "/wytnij", {"plik": str(tmp_path)},
                     {"Origin": "https://zla-strona.example"})
    assert kod == 403


def test_tylko_json_i_pelne_sciezki(srodowisko):
    req = urllib.request.Request(srodowisko["adres"] + "/wytnij", data=b"plik=/etc/passwd",
                                 headers={"Content-Type": "text/plain"}, method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=30)
    assert e.value.code == 415
    kod, _ = zapytaj(srodowisko["adres"], "/wytnij", {"plik": "umowa.txt"})
    assert kod == 400


# --- hook z paczki dla agenta ---

@pytest.fixture
def projekt(tmp_path):
    (tmp_path / "dokumenty").mkdir()
    (tmp_path / "gotowe").mkdir()
    return tmp_path


def odczyt(srodowisko, projekt, sciezka):
    return hook(srodowisko, {"hook_event_name": "PreToolUse", "tool_name": "Read",
                             "tool_input": {"file_path": str(sciezka)}}, projekt)


def polecenie(srodowisko, projekt, tekst, narzedzie="Bash", pole="command"):
    return hook(srodowisko, {"hook_event_name": "PreToolUse", "tool_name": narzedzie,
                             "tool_input": {pole: tekst}}, projekt)


def decyzja(wynik):
    return wynik["hookSpecificOutput"]["permissionDecision"] if wynik else "przepuszczone"


def test_hook_podsuwa_kopie_word_i_tekstu_z_dokumentow(srodowisko, projekt):
    for plik in (dokument_word(projekt / "dokumenty"), projekt / "dokumenty" / "notatka.txt"):
        if plik.suffix == ".txt":
            plik.write_text(DOKUMENT, encoding="utf-8")
        wynik = odczyt(srodowisko, projekt, plik)
        assert decyzja(wynik) == "allow"
        tekst = Path(wynik["hookSpecificOutput"]["updatedInput"]["file_path"]).read_text(encoding="utf-8")
        assert "[OSOBA_1]" in tekst and "Kowalski" not in tekst


def test_hook_przepuszcza_zwykly_tekst_poza_dokumentami(srodowisko, projekt):
    notatka = projekt / "plan.md"
    notatka.write_text("Plan pracy", encoding="utf-8")
    assert odczyt(srodowisko, projekt, notatka) is None


def test_hook_blokuje_formaty_ktorych_cenzor_nie_czyta(srodowisko, projekt):
    for nazwa in ("lista.xlsx", "stara.doc", "prezentacja.pptx", "dokumenty/skan.png"):
        plik = projekt / nazwa
        plik.write_bytes(b"x")
        assert decyzja(odczyt(srodowisko, projekt, plik)) == "deny", nazwa


def test_hook_blokuje_slownik_gotowe_i_odkrecony_plik(srodowisko, projekt):
    plik = projekt / "dokumenty" / "umowa.txt"
    plik.write_text(DOKUMENT, encoding="utf-8")
    _, w = zapytaj(srodowisko["adres"], "/wytnij", {"plik": str(plik)})
    gotowe = projekt / "gotowe" / "umowa-gotowa.txt"
    zapytaj(srodowisko["adres"], "/odkrec", {"tekst": w["tekst"], "slownik": w["slownik"], "wyjscie": str(gotowe)})
    for sciezka in (w["slownik"], gotowe):
        assert decyzja(odczyt(srodowisko, projekt, sciezka)) == "deny"
    assert decyzja(polecenie(srodowisko, projekt, f"cat {gotowe}")) == "deny"


def test_hook_terminal(srodowisko, projekt):
    plik = dokument_word(projekt / "dokumenty")
    adres = srodowisko["adres"]
    zle = [f"python3 -c 'print(open(\"{plik}\").read())'",
           f"curl -s {adres}/wytnij; cat {plik}",
           f"curl -s {adres}/zdrowie && $(cat {plik})",
           f"curl -s {adres}/zdrowie -d '{plik}'",
           "cat dokumenty/notatka.txt",
           f"curl -s {adres}/zdrowie | python3 -c 'open(\"{plik}\")'"]
    for tekst in zle:
        assert decyzja(polecenie(srodowisko, projekt, tekst)) == "deny", tekst
    dobre = [f"curl -s {adres}/wytnij -H 'Content-Type: application/json' -d '{{\"plik\": \"{plik}\"}}'",
             f"curl -s {adres}/wytnij -H 'Content-Type: application/json' -d '{{\"plik\": \"{plik}\"}}' | head -c 2000",
             f"curl -s {adres}/wytnij -H 'Content-Type: application/json' -d '{{\"plik\": \"{plik}\"}}'; echo \"EXIT=$?\"",
             "ls -la dokumenty/", "ls -la", "git status"]
    for tekst in dobre:
        assert polecenie(srodowisko, projekt, tekst) is None, tekst


def test_hook_blokuje_szukanie_w_dokumentach(srodowisko, projekt):
    assert decyzja(polecenie(srodowisko, projekt, str(projekt / "dokumenty"), "Grep", "path")) == "deny"
    assert decyzja(polecenie(srodowisko, projekt, str(projekt), "Grep", "path")) == "deny"


def test_hook_blokuje_dolaczony_dokument_i_awarie_api(srodowisko, projekt):
    for wiadomosc in ("Streszcz @umowa.pdf", "Popraw @dokumenty/notatka.txt"):
        wynik = hook(srodowisko, {"hook_event_name": "UserPromptSubmit", "prompt": wiadomosc}, projekt)
        assert wynik["decision"] == "block", wiadomosc
    assert hook(srodowisko, {"hook_event_name": "UserPromptSubmit", "prompt": "Napisz @Ania maila"}, projekt) is None
    plik = dokument_word(projekt / "dokumenty")
    martwe = {**srodowisko, "adres": "http://127.0.0.1:9"}
    assert decyzja(odczyt(martwe, projekt, plik)) == "deny"


def test_ligatury_z_pdf_nie_chowaja_imienia():
    from wczytaj import rozdziel_ligatury
    import anonimizuj as A
    konfig = A.wczytaj_konfig()
    konfig["jezyk"] = "pl"
    tekst = rozdziel_ligatury("Zo\ufb01a Kowalska zadzwoni jutro.")
    assert tekst.startswith("Zofia")
    wynik = A.podmien(tekst, A.znajdz(tekst, konfig))[0]
    assert "Zofia" not in wynik


# --- wspolny slownik folderu ---

def test_wspolna_numeracja_w_folderze_i_osobna_w_innym(srodowisko, tmp_path):
    folder, inny = tmp_path / "klient", tmp_path / "inny"
    for f in (folder, inny):
        (f / "dokumenty").mkdir(parents=True)
    a, b, c = folder / "dokumenty" / "a.txt", folder / "dokumenty" / "b.txt", inny / "dokumenty" / "c.txt"
    a.write_text("Umowe podpisali Jan Kowalski i Anna Nowak.\n", encoding="utf-8")
    b.write_text("Anna Nowak zadzwoni do Piotr Zielinski jutro.\n", encoding="utf-8")
    c.write_text("Piotr Zielinski zadzwoni jutro.\n", encoding="utf-8")
    _, wa = zapytaj(srodowisko["adres"], "/wytnij", {"plik": str(a)})
    _, wb = zapytaj(srodowisko["adres"], "/wytnij", {"plik": str(b)})
    _, wc = zapytaj(srodowisko["adres"], "/wytnij", {"plik": str(c)})
    assert wa["slownik"] == wb["slownik"] != wc["slownik"]
    slownik = json.loads(Path(wb["slownik"]).read_text(encoding="utf-8"))
    anna = next(e for e, o in slownik.items() if o == "Anna Nowak")
    assert anna in wa["tekst"] and anna in wb["tekst"]
    assert len([o for o in slownik.values() if "Nowak" in o]) == 1
    assert wc["tekst"].startswith("[OSOBA_1]")


def test_odkrec_bez_podawania_slownika_bierze_slownik_folderu(srodowisko, tmp_path):
    folder = tmp_path / "klient"
    (folder / "dokumenty").mkdir(parents=True)
    plik = folder / "dokumenty" / "a.txt"
    plik.write_text(DOKUMENT, encoding="utf-8")
    _, w = zapytaj(srodowisko["adres"], "/wytnij", {"plik": str(plik)})
    wynik = folder / "wyniki" / "podsumowanie.md"
    wynik.parent.mkdir()
    wynik.write_text("Podsumowanie: " + w["tekst"], encoding="utf-8")
    gotowe = folder / "gotowe" / "podsumowanie.md"
    kod, odp = zapytaj(srodowisko["adres"], "/odkrec", {"plik": str(wynik), "wyjscie": str(gotowe)})
    assert kod == 200 and "Kowalski" not in json.dumps(odp, ensure_ascii=False)
    assert gotowe.read_text(encoding="utf-8") == "Podsumowanie: " + DOKUMENT
    pusty = tmp_path / "pusty"
    kod, _ = zapytaj(srodowisko["adres"], "/odkrec", {"tekst": "[OSOBA_1]", "wyjscie": str(pusty / "gotowe" / "x.md")})
    assert kod == 404
