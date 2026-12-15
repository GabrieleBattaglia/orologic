# Orologic, prove delle chiavi dei menu tradotte per la plancia.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Le chiavi dei menu nella finestra parlano la lingua di chi legge, e la
risposta al menu resta la chiave italiana (segnalazione di Yeter Orhan del
15 dicembre 2026)."""

import gettext
import os

import pytest

from orologic_modules import chiavi_dei_menu, config, plancia

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINGUE = ("en", "es", "fr", "pt", "tr")


@pytest.fixture
def in_lingua(monkeypatch):
    def metti(lingua):
        traduzione = gettext.translation("messages", os.path.join(RADICE, "locales"), languages=[lingua])
        monkeypatch.setattr(config, "_", traduzione.gettext)

    return metti


def test_ogni_chiave_dei_menu_ha_la_sua_traduzione():
    nel_censimento = {chiave for chiavi in chiavi_dei_menu.MENU.values() for chiave in chiavi}
    assert nel_censimento == set(chiavi_dei_menu._nomi())


def test_in_italiano_le_chiavi_restano_come_sono():
    assert chiavi_dei_menu.nome("gioca") == "gioca"
    assert chiavi_dei_menu.nome("INVIO") == "INVIO"
    # I nomi degli orologi, dei giocatori e i numeri non si toccano.
    assert chiavi_dei_menu.nome("Blitz 3+2") == "Blitz 3+2"
    assert chiavi_dei_menu.nome("01") == "01"


@pytest.mark.parametrize("lingua", LINGUE)
def test_in_ogni_menu_parole_tutte_diverse(lingua, in_lingua):
    in_lingua(lingua)
    for menu, chiavi in chiavi_dei_menu.MENU.items():
        nomi = [chiavi_dei_menu.nome(chiave) for chiave in chiavi]
        assert all(nome.strip() for nome in nomi), (menu, nomi)
        assert len(set(nomi)) == len(nomi), (menu, nomi)


@pytest.mark.parametrize("lingua", LINGUE)
def test_le_chiavi_parlano_la_lingua_scelta(lingua, in_lingua):
    in_lingua(lingua)
    assert chiavi_dei_menu.nome("impostazioni") != "impostazioni"
    assert chiavi_dei_menu.nome("orologi") != "orologi"


def test_la_plancia_mostra_la_chiave_tradotta_e_risponde_con_quella_italiana(in_lingua):
    in_lingua("tr")
    livello = plancia.Livello(("orologic.py", "Main"), [("gioca", "Motor"), (".", "Esci")], vuoto="procedi")
    assert plancia.voci_del_menu(livello) == [
        ("oyna: Motor", "gioca", True),
        (".: Esci", ".", False),
        ("ENTER", "procedi", False),
    ]
    assert plancia.voci_della_domanda() == [("ENTER", "\r"), ("ESC", "\x1b")]
