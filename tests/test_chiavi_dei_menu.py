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


# I segnaposto dei comandi di partita.


def test_ogni_segnaposto_ha_la_sua_traduzione():
    assert set(chiavi_dei_menu.SEGNAPOSTO) == set(chiavi_dei_menu._segnaposto())


def test_in_italiano_i_comandi_restano_come_sono():
    for testo in ("-[col|trv|casa]", ".s oppure .b", ",[pezzo]", "-[pezzo_casa]", "_[commento]"):
        assert chiavi_dei_menu.comando(testo) == testo


@pytest.mark.parametrize("lingua", LINGUE)
def test_i_segnaposto_parlano_la_lingua_scelta(lingua, in_lingua):
    in_lingua(lingua)
    tradotto = chiavi_dei_menu.comando("-[col|trv|casa] : Esplora")
    assert "col|trv|casa" not in tradotto and tradotto.endswith(" : Esplora")
    assert "oppure" not in chiavi_dei_menu.comando(".s oppure .b")
    # Le lettere dei pezzi non si toccano.
    assert chiavi_dei_menu.comando(",[P,N,B,R,Q,K]") == ",[P,N,B,R,Q,K]"
    assert chiavi_dei_menu.comando(",[kqrbnp]") == ",[kqrbnp]"


def test_la_plancia_dei_comandi_in_turco(in_lingua):
    in_lingua("tr")
    esplora, scacchiera = plancia.comandi_della_partita({"-[col|trv|casa]": "Esplora", ".s oppure .b": "Scacchiera"})
    assert esplora.etichetta == "-[sütun|sat\u0131r|kare]: Esplora"
    assert [figlio.etichetta for figlio in esplora.figli] == ["sütun", "sat\u0131r", "kare"]
    # Il comando che si scrive resta quello di sempre.
    assert esplora.figli[0].figli[0].testo == "-a"
    assert scacchiera.etichetta == ".s veya .b: Scacchiera"
    assert [(figlio.etichetta, figlio.testo) for figlio in scacchiera.figli] == [(".s", ".s"), (".b", ".b")]


def test_la_parola_fra_due_forme_tradotte_non_e_un_comando():
    """Le righe di Lichess arrivano gia' tradotte: ".s or .b" faceva un ramo
    con tre voci, e la seconda scriveva or nel prompt."""
    (ramo,) = plancia.comandi_della_partita([(".s or .b", ".s or .b : Show chessboard")])
    assert [figlio.testo for figlio in ramo.figli] == [".s", ".b"]


def test_le_chiavi_delle_righe_di_lichess_senza_spazio_prima_dei_due_punti():
    from orologic_modules import lichess_board

    righe = [".3: Tiempo para ambos", ".5\xa0: À qui le trait", ".  : Esci", "-[col|trv|casa] : Explore"]
    assert [chiave for chiave, _riga in lichess_board._comandi_delle_righe(righe)] == [".3", ".5", ".", "-[col|trv|casa]"]


def test_nel_terminale_l_aiuto_resta_quello_di_sempre():
    comandi = {"-[col|trv|casa]": "Esplora"}
    assert chiavi_dei_menu.aiuto(comandi) is comandi
    assert chiavi_dei_menu.righe_dell_aiuto(["-[casa] : x"]) == ["-[casa] : x"]
