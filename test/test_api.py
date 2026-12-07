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

HOOK = SKILL / "hooki" / "cenzor_hook.py"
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


def hook(srodowisko, dane):
    env = {**os.environ, "CENZOR_API": srodowisko["adres"], "CENZOR_KATALOG": str(srodowisko["katalog"])}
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


# --- hook ---

def test_hook_podsuwa_kopie_dokumentu_word(srodowisko, tmp_path):
    plik = dokument_word(tmp_path)
    wynik = hook(srodowisko, {"hook_event_name": "PreToolUse", "tool_name": "Read",
                              "tool_input": {"file_path": str(plik)}})
    decyzja = wynik["hookSpecificOutput"]
    assert decyzja["permissionDecision"] == "allow"
    kopia = Path(decyzja["updatedInput"]["file_path"])
    tekst = kopia.read_text(encoding="utf-8")
    assert "[OSOBA_1]" in tekst and "Kowalski" not in tekst


def test_hook_blokuje_slownik_i_odkrecony_plik(srodowisko, tmp_path):
    plik = tmp_path / "umowa.txt"
    plik.write_text(DOKUMENT, encoding="utf-8")
    _, w = zapytaj(srodowisko["adres"], "/wytnij", {"plik": str(plik)})
    gotowe = tmp_path / "odpowiedz-gotowa.txt"
    zapytaj(srodowisko["adres"], "/odkrec", {"tekst": w["tekst"], "slownik": w["slownik"], "wyjscie": str(gotowe)})
    for sciezka in (w["slownik"], str(gotowe)):
        wynik = hook(srodowisko, {"hook_event_name": "PreToolUse", "tool_name": "Read",
                                  "tool_input": {"file_path": sciezka}})
        assert wynik["hookSpecificOutput"]["permissionDecision"] == "deny"
    wynik = hook(srodowisko, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                              "tool_input": {"command": f"cat {gotowe}"}})
    assert wynik["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_hook_terminal(srodowisko, tmp_path):
    plik = dokument_word(tmp_path)
    zly = hook(srodowisko, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                            "tool_input": {"command": f"python3 -c 'print(open(\"{plik}\").read())'"}})
    assert zly["hookSpecificOutput"]["permissionDecision"] == "deny"
    lancuch = hook(srodowisko, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                "tool_input": {"command": f"curl -s {srodowisko['adres']}/wytnij; cat {plik}"}})
    assert lancuch["hookSpecificOutput"]["permissionDecision"] == "deny"
    z_echo = hook(srodowisko, {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {
        "command": f"curl -s {srodowisko['adres']}/wytnij -H 'Content-Type: application/json' "
                   f"-d '{{\"plik\": \"{plik}\"}}'; echo; echo \"EXIT=$?\""}})
    assert z_echo is None
    lancuch = hook(srodowisko, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                "tool_input": {"command": f"curl -s {srodowisko['adres']}/zdrowie && $(cat {plik})"}})
    assert lancuch["hookSpecificOutput"]["permissionDecision"] == "deny"
    dobry = hook(srodowisko, {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {
        "command": f"curl -s {srodowisko['adres']}/wytnij -H 'Content-Type: application/json' "
                   f"-d '{{\"plik\": \"{plik}\"}}'"}})
    assert dobry is None
    z_head = hook(srodowisko, {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {
        "command": f"curl -s {srodowisko['adres']}/wytnij -H 'Content-Type: application/json' "
                   f"-d '{{\"plik\": \"{plik}\"}}' | head -c 20000"}})
    assert z_head is None
    przemyt = hook(srodowisko, {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {
        "command": f"curl -s {srodowisko['adres']}/zdrowie | python3 -c 'open(\"{plik}\")'"}})
    assert przemyt["hookSpecificOutput"]["permissionDecision"] == "deny"
    zwykly = hook(srodowisko, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                               "tool_input": {"command": "ls -la"}})
    assert zwykly is None


def test_hook_blokuje_dolaczony_dokument_i_awarie_api(srodowisko, tmp_path):
    wynik = hook(srodowisko, {"hook_event_name": "UserPromptSubmit", "prompt": "Streszcz @umowa.pdf"})
    assert wynik["decision"] == "block"
    plik = dokument_word(tmp_path)
    martwe = {**srodowisko, "adres": "http://127.0.0.1:9"}
    wynik = hook(martwe, {"hook_event_name": "PreToolUse", "tool_name": "Read", "tool_input": {"file_path": str(plik)}})
    assert wynik["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_ligatury_z_pdf_nie_chowaja_imienia():
    from wczytaj import rozdziel_ligatury
    import anonimizuj as A
    konfig = A.wczytaj_konfig()
    konfig["jezyk"] = "pl"
    tekst = rozdziel_ligatury("Zo\ufb01a Kowalska zadzwoni jutro.")
    assert tekst.startswith("Zofia")
    wynik = A.podmien(tekst, A.znajdz(tekst, konfig))[0]
    assert "Zofia" not in wynik
