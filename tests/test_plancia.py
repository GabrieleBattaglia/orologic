# Orologic, prove della plancia (tappa T4 della GUI).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""La plancia: l'albero dei menu senza finestra, poi la finestra vera sul
desktop nascosto di conftest.py, con un nucleo finto che usa menu,
enter_escape e dgt di GBUtils, e la voce e i suoni sostituiti da registri."""

import queue
import time

import pytest
import wx
from conftest import attiva, pompa, rami_della_plancia, voce_della_plancia
from GBUtils import dgt, enter_escape, menu

from orologic_modules import (
    board_utils,
    config,
    game_flow,
    lichess_app,
    lichess_board,
    lichess_eventi,
    plancia,
    strato,
)

# L'albero, senza finestra.


def test_i_livelli_si_aprono_e_si_chiudono_coi_siti():
    albero = plancia.Albero()
    albero.menu("principale", [("orologi", "Orologi"), (".", "Esci")])
    albero.scelto("orologi")
    albero.menu("orologi", [("elimina", "Elimina"), (".", "Indietro")])
    assert albero.percorso() == ("orologi",)
    albero.scelto("elimina")
    albero.menu("quale", [("lampo", ""), (".", "Indietro")])
    assert albero.percorso() == ("orologi", "elimina")
    # Lo stesso menu con voci diverse resta dov'e'.
    albero.menu("quale", [(".", "Indietro")])
    assert albero.percorso() == ("orologi", "elimina")
    assert albero.adesso().voci == [(".", "Indietro")]
    # Tornare a un menu della pila chiude quelli sotto.
    albero.menu("principale", [("orologi", "Orologi"), (".", "Esci")])
    assert albero.percorso() == ()
    # Il menu principale riparte dalla radice.
    albero.scelto("orologi")
    albero.menu("altro", [("x", "X")])
    albero.menu("principale", [("orologi", "Orologi")], alla_radice=True)
    assert len(albero.livelli) == 1


def test_la_strada_verso_una_voce():
    albero = plancia.Albero()
    albero.menu("principale", [("orologi", "Orologi"), ("analizza", "Analisi"), (".", "Esci")])
    assert albero.strada(("orologi",)) == ("avanti", "orologi")
    albero.scelto("orologi")
    albero.menu("orologi", [("crea", "Nuovo"), (".", "Indietro")])
    assert albero.strada(("orologi",)) == ("arrivato", None)
    assert albero.strada(("orologi",), "crea") == ("finale", "crea")
    assert albero.strada((), "analizza") == ("indietro", ".")
    albero.scelto("crea")
    albero.menu("senza punto", [("a", "A"), ("b", "B")])
    assert albero.strada(()) == ("indietro", None)


def test_con_i_menu_numerati_le_voci_hanno_il_numero():
    # Prima l'impostazione c'era ma nella finestra i numeri non si vedevano.
    albero = plancia.Albero()
    albero.menu(None, [(".", "Esci"), ("gioca", "Partita"), ("orologi", "Orologi")], vuoto="procedi", numerati=True)
    assert plancia.voci_del_menu(albero.adesso()) == [
        ("1. .: Esci", ".", False),
        ("2. gioca: Partita", "gioca", False),
        ("3. orologi: Orologi", "orologi", False),
        ("INVIO", "procedi", False),
    ]
    albero.menu(None, [(".", "Esci")])
    assert plancia.voci_del_menu(albero.adesso()) == [(".: Esci", ".", False)]


def test_dentro_un_ramo_il_punto_non_si_vede():
    livello = plancia.Livello(None, [(".", "Indietro"), ("crea", "Nuovo")])
    assert plancia.voci_del_menu(livello, dentro_un_ramo=True) == [("crea: Nuovo", "crea", False)]
    # Nel menu principale resta: li' il punto e' Esci.
    assert plancia.voci_del_menu(livello)[0] == (".: Indietro", ".", False)
    # Se e' l'unica voce resta anche nel ramo, che altrimenti sarebbe vuoto.
    solo = plancia.Livello(None, [(".", "Indietro")])
    assert plancia.voci_del_menu(solo, dentro_un_ramo=True) == [(".: Indietro", ".", False)]


def test_le_voci_del_menu_hanno_il_testo_di_menu(monkeypatch):
    monkeypatch.setitem(plancia.RAMI, ("orologic.py", "Main"), {"orologi"})
    livello = plancia.Livello(("C:\\x\\orologic.py", "Main", 610), [(".", "Esci"), ("orologi", "Orologi"), ("7", "")])
    assert plancia.voci_del_menu(livello) == [(".: Esci", ".", False), ("orologi: Orologi", "orologi", True), ("7", "7", False)]
    livello = plancia.Livello(None, [("eco", "Codice ECO"), (".", "Torna")], "Scegli: ", "procedi")
    assert plancia.voci_del_menu(livello)[-1] == ("INVIO", "procedi", False)


def test_i_comandi_della_partita_dalle_righe_dell_aiuto():
    nodi = {nodo.etichetta: nodo for nodo in plancia.comandi_della_partita(config.DOT_COMMANDS)}
    assert nodi[".3: Mostra entrambi gli orologi"] == plancia.Nodo(".3: Mostra entrambi gli orologi", ".3")
    diagonale = nodi["/[col]: Esplora diagonale alto-destra"]
    assert [figlio.testo for figlio in diagonale.figli] == [f"/{c}" for c in "abcdefgh"]
    esplora = nodi["-[col|trv|casa]: Esplora colonna, traversa o casa"]
    assert [figlio.etichetta for figlio in esplora.figli] == ["col", "trv", "casa"]
    assert esplora.figli[2].figli[0].figli[7].testo == "-a8"
    # La ricerca dei pezzi, issue 86: i bianchi e i neri, coi nomi.
    assert ",[P,N,B,R,Q,K]: Posizioni di un pezzo specifico" not in nodi
    bianchi, neri = nodi[",[KQRBNP]: Cerca pezzi bianchi"], nodi[",[kqrbnp]: Cerca pezzi neri"]
    assert [figlio.testo for figlio in bianchi.figli] == [",K", ",Q", ",R", ",B", ",N", ",P"]
    assert [figlio.testo for figlio in neri.figli] == [",k", ",q", ",r", ",b", ",n", ",p"]
    assert [figlio.etichetta for figlio in neri.figli][:2] == [",k: Re", ",q: Donna"]
    assert list(nodi).index(",[KQRBNP]: Cerca pezzi bianchi") + 1 == list(nodi).index(",[kqrbnp]: Cerca pezzi neri")
    risultati = next(nodo for etichetta, nodo in nodi.items() if etichetta.startswith(".1-0 .0-1"))
    assert [figlio.testo for figlio in risultati.figli] == [".1-0", ".0-1", ".1/2", ".*"]
    assert [figlio.testo for figlio in nodi[".s oppure .b: Scacchiera testuale"].figli] == [".s", ".b"]
    motore = plancia.comandi_della_partita({".s#": "Livello", ".e#": "Elo", "_[testo]": "Chat"})
    assert [figlio.testo for figlio in motore[0].figli] == [f".s{n}" for n in range(21)]
    assert (motore[1].testo, motore[1].invio, motore[2].testo, motore[2].invio) == (".e", False, "_", False)
    lichess = plancia.comandi_della_partita([(".1", ".1 : Tempo Bianco")])
    assert lichess == [plancia.Nodo(".1 : Tempo Bianco", ".1")]
    # Le colonne, le traverse e le case degli altri due vocabolari.
    altri = {nodo.etichetta: nodo for nodo in plancia.comandi_della_partita({"-[riga]": "Riga", "-[1-8]": "Traversa", "-[casa]": "Casa", ",[pezzo]": "Pezzo"})}
    assert [figlio.testo for figlio in altri["-[riga]: Riga"].figli] == [f"-{n}" for n in range(1, 9)]
    assert [figlio.testo for figlio in altri["-[1-8]: Traversa"].figli] == [f"-{n}" for n in range(1, 9)]
    assert altri["-[casa]: Casa"].figli[7].figli[0].testo == "-h1"
    assert ",[KQRBNP]: Cerca pezzi bianchi" in altri


def test_l_esplorazione_nel_menu_delle_partite_di_lichess():
    """Issue 86: le partite di Lichess, giocate e osservate, hanno nel menu
    l'esplorazione che gia' funzionava scrivendola."""
    from orologic_modules import lichess_board
    from orologic_modules.easyfish import constants

    for righe in (lichess_board._righe_dell_osservazione(), lichess_board._righe_del_gioco(None)):
        nodi = plancia.comandi_della_partita(lichess_board._comandi_delle_righe(righe))
        testi = {nodo.testo for nodo in nodi}
        assert {"-", "+"} <= testi
        etichette = [nodo.etichetta for nodo in nodi]
        assert ",[kqrbnp]: Cerca pezzi neri" in etichette
        diagonale = next(nodo for nodo in nodi if nodo.etichetta.startswith("\\[col]"))
        assert diagonale.figli[0].testo == "\\a"
        esplora = next(nodo for nodo in nodi if nodo.etichetta.startswith("-[col|trv|casa]"))
        assert esplora.figli[2].figli[4].figli[3].testo == "-e4"
    nodi = plancia.comandi_della_partita(constants.MNMAIN)
    assert {"-", "+"} <= {nodo.testo for nodo in nodi}
    assert ",[kqrbnp]: Cerca pezzi neri" in [nodo.etichetta for nodo in nodi]


# La finestra.

PRINCIPALE = {"orologi": "Orologi", "analizza": "Analisi", ".": "Esci"}
OROLOGI = {"crea": "Nuovo orologio", "elimina": "Elimina orologio", ".": "Indietro"}


def _apri(finestra, etichetta):
    finestra.plancia.Expand(voce_della_plancia(finestra, etichetta))


def _chiudi(finestra, etichetta):
    finestra.plancia.Collapse(voce_della_plancia(finestra, etichetta))


def _selezionata(finestra):
    return finestra.plancia.GetItemText(finestra.plancia.GetSelection())


def test_l_albero_dei_menu(finestra, monkeypatch):
    monkeypatch.setitem(plancia.RAMI, ("test_plancia.py", "nucleo"), {"orologi"})
    esiti = []

    def orologi():
        while True:
            scelta = menu(OROLOGI)
            if scelta in (".", None):
                return
            esiti.append(scelta)
            if scelta == "crea":
                esiti.append(enter_escape("Confermi? "))
                esiti.append(dgt("Nome: "))

    def nucleo():
        print("Benvenuto.")
        while True:
            scelta = menu(PRINCIPALE, p="Scegli: ")
            if scelta == ".":
                break
            esiti.append(scelta)
            if scelta == "orologi":
                orologi()
        print("Fine.")

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: finestra.attesa.tipo == "menu")
    # Il testo e l'ordine dell'elenco di menu; nell'area niente voci.
    assert rami_della_plancia(finestra) == [(0, ".: Esci"), (0, "analizza: Analisi"), (0, "orologi: Orologi")]
    assert "Orologi" not in finestra.area.GetValue()
    assert finestra.plancia.ItemHasChildren(voce_della_plancia(finestra, "orologi: Orologi"))
    # Il primo menu lascia il fuoco sull'area, all'inizio del benvenuto.
    pompa(lambda: False, 0.2)
    assert wx.Window.FindFocus() is finestra.area
    assert finestra.area.GetInsertionPoint() == 0
    assert finestra.suonati == []
    # Alla plancia si va con F5, col suo suono.
    evento = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    evento.SetKeyCode(wx.WXK_F5)
    finestra._tasto_della_finestra(evento)
    assert pompa(lambda: wx.Window.FindFocus() is finestra.plancia)
    assert finestra.suonati == ["spostamento_f5"]
    # Freccia destra sul ramo: Orologic entra, e il ramo si apre.
    _apri(finestra, "orologi: Orologi")
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 5)
    # Dentro il ramo la voce punto non si vede: lo chiudono Esc e freccia
    # sinistra, che la usano senza mostrarla.
    assert rami_della_plancia(finestra)[3:] == [(1, "crea: Nuovo orologio"), (1, "elimina: Elimina orologio")]
    assert finestra.plancia.IsExpanded(voce_della_plancia(finestra, "orologi: Orologi"))
    assert _selezionata(finestra) == "orologi: Orologi"
    # Freccia sinistra sul ramo aperto: Orologic torna su col punto.
    _chiudi(finestra, "orologi: Orologi")
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 3 and finestra.attesa.tipo == "menu")
    assert _selezionata(finestra) == "orologi: Orologi"
    # Esc dentro il ramo lo chiude allo stesso modo, e il fuoco torna sulla
    # voce del ramo.
    _apri(finestra, "orologi: Orologi")
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 5)
    finestra.plancia.SelectItem(voce_della_plancia(finestra, "elimina: Elimina orologio"))
    evento = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    evento.SetKeyCode(wx.WXK_ESCAPE)
    finestra._tasto_della_plancia(evento)
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 3 and finestra.attesa.tipo == "menu")
    assert _selezionata(finestra) == "orologi: Orologi"
    # Una voce dentro il ramo: Orologic entra e la sceglie.
    _apri(finestra, "orologi: Orologi")
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 5)
    attiva(finestra, "crea: Nuovo orologio")
    # La domanda sotto la voce, con INVIO ed ESC; il fuoco all'area.
    assert pompa(lambda: finestra.attesa.tipo == "sino")
    assert rami_della_plancia(finestra)[3:7] == [(1, "crea: Nuovo orologio"), (2, "Confermi?"), (3, "INVIO"), (3, "ESC")]
    assert pompa(lambda: wx.Window.FindFocus() is finestra.area)
    # Il cursore sulla domanda, non sul benvenuto dove l'aveva lasciato il
    # primo menu.
    assert finestra.area.GetLineText(finestra._riga_e_colonna()[0]).startswith("Confermi?")
    attiva(finestra, "INVIO")
    assert pompa(lambda: finestra.attesa.tipo == "area" and "Nome:" in finestra.area.GetValue())
    for tasto in "Lampo\r":
        finestra.faccia.premi(tasto)
    # Di nuovo il menu degli orologi, con la voce scelta selezionata.
    assert pompa(lambda: finestra.attesa.tipo == "menu" and len(rami_della_plancia(finestra)) == 5)
    assert _selezionata(finestra) == "crea: Nuovo orologio"
    # Una voce del menu sopra: Orologic torna su e la sceglie.
    attiva(finestra, "analizza: Analisi")
    assert pompa(lambda: finestra.attesa.tipo == "menu" and len(rami_della_plancia(finestra)) == 3 and "analizza" in esiti)
    attiva(finestra, ".: Esci")
    assert pompa(lambda: not finestra.nucleo.is_alive())
    # Tre volte nel ramo: freccia sinistra, Esc e la voce scelta.
    assert esiti == ["orologi", "orologi", "orologi", "crea", True, "Lampo", "analizza"]
    assert "Fine." in finestra.area.GetValue()


def test_cio_che_si_scrive_mentre_la_plancia_aspetta(finestra):
    def nucleo():
        menu({"a": "Prima", "b": "Seconda"})

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: finestra.attesa.tipo == "menu")
    finestra.vai_all_area()
    pompa(lambda: False, 0.1)
    finestra._manda("x")
    assert wx.Window.FindFocus() is finestra.plancia
    # Esc nella plancia vale come Esc nel menu.
    evento = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    evento.SetKeyCode(wx.WXK_ESCAPE)
    finestra._tasto_della_plancia(evento)
    assert pompa(lambda: not finestra.nucleo.is_alive())


def test_i_comandi_della_partita_nella_plancia(finestra):
    esiti = []
    comandi = {".": "Esci", ".3": "Entrambi gli orologi", "/[col]": "Diagonale"}

    def nucleo():
        stato = type("Stato", (), {"flag_fallen": False, "ignore_clock": False, "refresh_interval": 0, "vista_ferma": False})()
        with strato.partita():
            esiti.append(game_flow.async_arbitration_input(stato, lambda: "1. e4 ", comandi))
            esiti.append(game_flow.async_arbitration_input(stato, lambda: "1. e4 ", comandi))
        esiti.append("fine")

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: finestra.comandi == comandi and finestra.attesa.tipo == "area")
    assert [r for r in rami_della_plancia(finestra) if r[0] == 0] == [(0, ".: Esci"), (0, ".3: Entrambi gli orologi"), (0, "/[col]: Diagonale")]
    attiva(finestra, ".3: Entrambi gli orologi")
    assert pompa(lambda: len(esiti) == 1)
    assert esiti == [".3"]
    # Il ramo della diagonale, con le otto colonne.
    _apri(finestra, "/[col]: Diagonale")
    attiva(finestra, "/e")
    assert pompa(lambda: esiti[-1] == "fine")
    assert esiti == [".3", "/e", "fine"]
    assert pompa(lambda: finestra.comandi is None and ".3: Entrambi gli orologi" not in [r for _p, r in rami_della_plancia(finestra)])


PARTITE_CHE_ARRIVANO = {"variante": ("crazyhouse", None, ".v"), "torneo": ("standard", "abcd", ".berserk"), "guardata": ("threeCheck", None, ".v")}


def _gioca_su_lichess(finestra, nella_plancia, quale):
    """La partita di Lichess, prima e dopo l'arrivo: una variante aggiunge .v
    ai comandi, un torneo arena il berserk."""
    chiave, torneo, comando = PARTITE_CHE_ARRIVANO[quale]
    coda = queue.Queue()
    guarda = quale == "guardata"
    stato = lichess_board.SpectatorGameState(board_utils.CustomBoard()) if guarda else lichess_board.GamePlayState(board_utils.CustomBoard(), "prova")
    ciclo = lichess_board.async_spectator_loop if guarda else lichess_board.async_play_loop

    def nucleo():
        with strato.partita():
            ciclo(coda, stato)

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: finestra.comandi and finestra.attesa.tipo == "area")
    if nella_plancia:
        finestra.plancia.SetFocus()
        finestra.plancia.SelectItem(voce_della_plancia(finestra, ".4 : Confronto tempi"))
    coda.put(
        {"tipo": "variante", "chiave": chiave}
        if guarda
        else {
            "type": "gameFull",
            "id": "abcd1234",
            "white": {"id": "prova", "name": "Prova", "rating": 1500},
            "black": {"id": "rossi", "name": "Rossi", "rating": 1500},
            "variant": {"key": chiave, "name": chiave},
            "tournamentId": torneo,
            "clock": {"initial": 600000, "increment": 0},
            "initialFen": "startpos",
            "state": {"type": "gameState", "moves": "", "wtime": 600000, "btime": 600000, "status": "started"},
        }
    )
    assert pompa(lambda: comando in dict(finestra.comandi or []))
    pompa(lambda: False, 0.2)
    return coda, comando


@pytest.mark.parametrize("rifatto", [False, True], ids=["voce aggiunta", "albero rifatto"])
@pytest.mark.parametrize("nella_plancia", [False, True], ids=["area", "plancia"])
@pytest.mark.parametrize("quale", list(PARTITE_CHE_ARRIVANO))
def test_i_comandi_che_cambiano_non_spostano_il_fuoco(finestra, monkeypatch, quale, nella_plancia, rifatto):
    """Issue 77: con una variante, o in un torneo, i comandi cambiano quando
    la partita arriva, e il fuoco passava dall'area alla plancia: d4 e Invio
    sceglievano draw, e proponevano patta. La voce nuova si aggiunge senza
    rifare l'albero; e anche rifatto, il fuoco resta dov'era."""
    if rifatto:
        monkeypatch.setattr(finestra, "_aggiungi_i_comandi", lambda: False)
    coda, comando = _gioca_su_lichess(finestra, nella_plancia, quale)
    try:
        assert wx.Window.FindFocus() is (finestra.plancia if nella_plancia else finestra.area)
        assert finestra.fuoco_voluto == ("plancia" if nella_plancia else "console")
        if nella_plancia:
            assert _selezionata(finestra) == ".4 : Confronto tempi"
        # La voce nuova sta dove la mette l'elenco dei comandi, e lo manda.
        in_cima = [riga for livello, riga in rami_della_plancia(finestra) if livello == 0]
        attesi = [nodo.etichetta for nodo in plancia.comandi_della_partita(finestra.comandi)]
        assert in_cima[-len(attesi) :] == attesi
        riga = next(riga for riga in in_cima if riga.startswith(comando))
        assert finestra.voci_della_plancia[voce_della_plancia(finestra, riga)][1].testo == comando
    finally:
        coda.put({"tipo": "fine"} if quale == "guardata" else {"type": "eof"})
        assert pompa(lambda: not finestra.nucleo.is_alive())


def test_la_voce_nuova_non_rifa_l_albero(finestra, monkeypatch):
    """Rifarlo manda a NVDA gli eventi di fuoco dell'albero, anche col fuoco
    nell'area."""
    rifatti = []
    vera = finestra._riscrivi_la_plancia
    monkeypatch.setattr(finestra, "_riscrivi_la_plancia", lambda: rifatti.append(".v" in dict(finestra.comandi or [])) or vera())
    coda, _comando = _gioca_su_lichess(finestra, False, "variante")
    assert True not in rifatti
    coda.put({"type": "eof"})
    assert pompa(lambda: not finestra.nucleo.is_alive())


def test_la_sfida_che_arriva_interrompe_il_menu_di_orolichess(finestra, monkeypatch):
    monkeypatch.setattr(lichess_app, "scorda_cache_rete", lambda: None)
    esiti = []
    voci = {"gioca": "Gioca", ".": "Esci"}

    def nucleo():
        esiti.append(lichess_app.scegli_ascoltando_le_sfide(voci, {}, "\nScegli: "))
        esiti.append(lichess_app.scegli_ascoltando_le_sfide(voci, {}, "\nScegli: "))

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: finestra.attesa.tipo == "menu")
    assert "Gioca" not in finestra.area.GetValue()
    lichess_eventi.sfida_arrivata.set()
    assert pompa(lambda: finestra.attesa.tipo == "sino")
    finestra.faccia.premi("\x1b")
    assert pompa(lambda: len(esiti) == 1 and finestra.attesa.tipo == "menu")
    attiva(finestra, "gioca: Gioca")
    assert pompa(lambda: not finestra.nucleo.is_alive())
    assert esiti == [None, "gioca"]
    assert not lichess_eventi.sfida_arrivata.is_set()


def test_il_ramo_che_non_si_apre_ferma_la_strada(finestra, monkeypatch):
    """Come arbitra senza orologi salvati: la voce e' un ramo, ma Orologic
    stampa e torna allo stesso menu. La plancia non riprova."""
    monkeypatch.setitem(plancia.RAMI, ("test_plancia.py", "nucleo"), {"arbitra"})
    scelte = []

    def nucleo():
        while True:
            scelta = menu({"arbitra": "Arbitraggio", ".": "Esci"})
            scelte.append(scelta)
            if scelta == ".":
                return
            print("Nessun orologio salvato.")

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: finestra.attesa.tipo == "menu")
    _apri(finestra, "arbitra: Arbitraggio")
    assert pompa(lambda: scelte == ["arbitra"] and finestra.attesa.tipo == "menu" and finestra.meta is None)
    pompa(lambda: False, 0.3)
    assert scelte == ["arbitra"]
    attiva(finestra, ".: Esci")
    assert pompa(lambda: not finestra.nucleo.is_alive())


def test_la_foglia_che_stampa_porta_il_fuoco_all_area(finestra, monkeypatch):
    """Come Lichess, amici, un amico, profilo: con gli annunci spenti, dopo
    una foglia che stampa, il fuoco va all'area, all'inizio di cio' che ha
    stampato; con gli annunci accesi, o se la foglia non stampa, resta alla
    plancia (Gabriele, collaudo della T5)."""
    monkeypatch.setitem(plancia.RAMI, ("test_plancia.py", "nucleo"), {"amici"})
    monkeypatch.setitem(finestra.annunci, "attivi", False)
    scelte = []

    def amici():
        while True:
            scelta = menu({"profilo": "Profilo", "zitto": "Niente", ".": "Indietro"})
            scelte.append(scelta)
            if scelta in (".", None):
                return
            if scelta == "profilo":
                print("\nProfilo di deejayrino:")
                print("Partite: 10")

    def nucleo():
        print("Benvenuto.")
        while True:
            if menu({"amici": "Amici", ".": "Esci"}) == ".":
                return
            amici()

    def posizione():
        _trovata, colonna, riga = finestra.area.PositionToXY(finestra.area.GetInsertionPoint())
        return finestra.area.GetLineText(riga), colonna

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: finestra.attesa.tipo == "menu")
    finestra.vai_alla_plancia()
    _apri(finestra, "amici: Amici")
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 4)
    assert pompa(lambda: wx.Window.FindFocus() is finestra.plancia)
    # Annunci spenti: all'area, sulla prima riga stampata, saltata la vuota.
    attiva(finestra, "profilo: Profilo")
    assert pompa(lambda: scelte == ["profilo"] and finestra.attesa.tipo == "menu" and wx.Window.FindFocus() is finestra.area)
    assert posizione() == ("Profilo di deejayrino:", 0)
    # Una foglia che non stampa: il fuoco resta alla plancia.
    finestra.vai_alla_plancia()
    attiva(finestra, "zitto: Niente")
    assert pompa(lambda: scelte[-1] == "zitto" and finestra.attesa.tipo == "menu")
    pompa(lambda: False, 0.3)
    assert wx.Window.FindFocus() is finestra.plancia
    # Annunci accesi: il fuoco resta alla plancia, come prima.
    finestra.annunci["attivi"] = True
    attiva(finestra, "profilo: Profilo")
    assert pompa(lambda: scelte[-1] == "profilo" and len(scelte) == 3 and finestra.attesa.tipo == "menu")
    pompa(lambda: False, 0.3)
    assert wx.Window.FindFocus() is finestra.plancia
    attiva(finestra, ".: Esci")
    assert pompa(lambda: not finestra.nucleo.is_alive())


def test_i_rami_del_censimento():
    principale = ("C:\\o\\orologic.py", "Main", 1)
    assert plancia.e_un_ramo(principale, "orologi") and not plancia.e_un_ramo(principale, "analizza")
    amici = ("C:\\o\\lichess_app.py", "menu_amici", 1)
    assert plancia.e_un_ramo(amici, "vedi", ["vedi", "cerca", "."]) and not plancia.e_un_ramo(amici, "cerca", ["vedi", "cerca", "."])
    assert plancia.e_un_ramo(amici, "gabry", ["gabry", "."]) and not plancia.e_un_ramo(amici, ".", ["gabry", "."])
    statistiche = ("C:\\o\\lichess_stats.py", "run_stats", 1)
    assert plancia.e_un_ramo(statistiche, "blitz", ["blitz", "."]) and not plancia.e_un_ramo(statistiche, "1", ["1", "2", "3", "."])
    # Le squadre di Lichess (issue 57): cerca chiede prima il nome.
    squadre = ("C:\\o\\lichess_squadre.py", "menu_squadre", 1)
    assert [chiave for chiave in ("mie", "cerca", "proposte", "organizza", ".") if plancia.e_un_ramo(squadre, chiave)] == ["mie", "proposte", "organizza"]
    scheda = ("C:\\o\\lichess_squadre.py", "_scheda", 1)
    assert [chiave for chiave in ("entra", "esci", "svizzeri", "arene", "organizza", "link", ".") if plancia.e_un_ramo(scheda, chiave)] == [
        "svizzeri",
        "arene",
        "organizza",
    ]
    tornei = ("C:\\o\\lichess_squadre.py", "_scegli_un_torneo", 1)
    assert plancia.e_un_ramo(tornei, "Blitz, 5+0") and not plancia.e_un_ramo(tornei, ".")
    elenco = ("C:\\o\\lichess_squadre.py", "_elenco", 1)
    voci = ["Lichess Swiss", "avanti", "indietro", "."]
    assert [chiave for chiave in voci if plancia.e_un_ramo(elenco, chiave, voci)] == ["Lichess Swiss"]


# I menu con sole foglie: nessuna loro voce apre un altro menu senza fare
# prima un'azione.
SOLO_FOGLIE = {
    ("orologic.py", "menu_impostazioni"),
    ("partita_di_tornello.py", "_scegli_fra"),
    ("clock.py", "SelectClock"),
    ("engine.py", "LoadPGNFromClipboard"),
    ("engine.py", "_parametri_analisi_automatica"),
    ("gioca.py", "_scegli_il_modello"),
    ("lichess_app.py", "get_game_params"),
    ("lichess_app.py", "menu_puzzle"),
    ("lichess_app.py", "menu_statistiche"),
    ("lichess_app.py", "rispondi_alle_sfide"),
    ("lichess_app.py", "run"),
    ("lichess_app.py", "scegli_la_variante"),
    ("lichess_organizza.py", "gestisci"),
    ("lichess_profiler.py", "choose_game_for_analysis"),
    ("lichess_squadre.py", "_organizza"),
    ("lichess_tornei.py", "_scheda"),
    ("lichess_tornei.py", "iscriviti"),
    ("memoboard_app.py", "show_leaderboard"),
    ("pgn_search.py", "_sfoglia_partite"),
}


def test_nessun_menu_resta_fuori_dal_censimento():
    """Un menu nuovo che non sta ne' in RAMI ne' fra quelli di sole foglie
    e' stato dimenticato: le sue voci che aprono altri menu nella plancia non
    si aprirebbero con freccia destra (issue 57)."""
    import ast
    import pathlib

    radice = pathlib.Path(plancia.__file__).parent.parent
    siti = set()
    for file in [radice / "orologic.py", *(radice / "orologic_modules").glob("*.py")]:
        for funzione in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if not isinstance(funzione, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for nodo in ast.walk(funzione):
                if isinstance(nodo, ast.Call) and getattr(nodo.func, "id", None) == "menu" and not any(k.arg == "show_only" for k in nodo.keywords):
                    siti.add((file.name, funzione.name))
    assert siti == set(plancia.RAMI) | SOLO_FOGLIE
    assert not set(plancia.RAMI) & SOLO_FOGLIE


def test_esc_risponde_alla_domanda_invio_o_esc_dalla_plancia_e_dall_area(finestra):
    """Collaudo della scacchiera, Gabriele: alle domande di fine partita Esc
    nella plancia non faceva niente, e bisognava scegliere la voce ESC."""
    esiti = []

    def nucleo():
        esiti.append(enter_escape("Vuoi vedere come hai usato il tempo? "))
        esiti.append(enter_escape("Desideri salvare i tempi? "))

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: finestra.attesa.tipo == "sino")
    finestra.vai_alla_plancia()
    # Il cursore resta sulla voce INVIO, la prima: Esc risponde lo stesso.
    evento = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    evento.SetKeyCode(wx.WXK_ESCAPE)
    finestra._tasto_della_plancia(evento)
    assert pompa(lambda: esiti == [False] and finestra.attesa.tipo == "sino")
    # E nell'area, alla pressione: Esc li' non diventa mai un carattere
    # (diario dei tasti, 23 novembre 2026).
    evento = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    evento.SetKeyCode(wx.WXK_ESCAPE)
    finestra._tasto_giu(evento)
    assert pompa(lambda: esiti == [False, False] and not finestra.nucleo.is_alive())


# I suoni della navigazione, quelli di MeTeOra (Gabriele, 25 dicembre 2026).


def test_l_altezza_del_livello():
    """Do 4 al primo livello, tre semitoni a livello, fino al do 8."""
    assert plancia.frequenza_del_livello(1) == pytest.approx(261.63, abs=0.01)
    assert plancia.frequenza_del_livello(5) == pytest.approx(523.25, abs=0.01)
    assert plancia.frequenza_del_livello(17) == plancia.frequenza_del_livello(40) == pytest.approx(4186.01, abs=0.01)


def test_le_voci_col_loro_tema_non_hanno_il_fruscio():
    principale = ("C:\\o\\orologic.py", "Main", 1)
    assert plancia.ha_il_suo_suono(principale, "lichess") and not plancia.ha_il_suo_suono(principale, "boh")
    # La stessa chiave in un altro menu non ha tema.
    assert not plancia.ha_il_suo_suono(("C:\\o\\lichess_app.py", "menu_gioca", 1), "gioca")
    assert not plancia.ha_il_suo_suono(None, "lichess")
    # Due rami piu' giu' suonano gia' da se', e sono davvero rami.
    for sito, chiavi in plancia.COL_LORO_SUONO.items():
        assert chiavi <= plancia.RAMI[sito]
        assert all(plancia.ha_il_suo_suono(("C:\\o\\" + sito[0], sito[1], 1), chiave) for chiave in chiavi)
    # Le voci principali che sono rami il tema ce l'hanno tutte.
    assert all(plancia.ha_il_suo_suono(principale, chiave) for chiave in plancia.RAMI["orologic.py", "Main"])


def _coi_menu(finestra, monkeypatch, senza_orologi=False, lentezza=0):
    """Un nucleo col ramo orologi, e dentro il ramo elimina; il fuoco nella
    plancia, e i registri dei suoni vuoti. lentezza sono i secondi che il
    ramo ci mette ad aprirsi e a chiudersi."""
    monkeypatch.setitem(plancia.RAMI, ("test_plancia.py", "nucleo"), {"orologi"})
    monkeypatch.setitem(plancia.RAMI, ("test_plancia.py", "orologi"), {"elimina"})

    def orologi():
        while True:
            scelta = menu(OROLOGI)
            if scelta == "elimina":
                while menu({"lampo": "Lampo", ".": "Indietro"}) == "lampo":
                    pass
            elif scelta in (".", None):
                return

    def nucleo():
        while (scelta := menu(PRINCIPALE)) != ".":
            if scelta == "orologi" and not senza_orologi:
                time.sleep(lentezza)
                orologi()
                time.sleep(lentezza)

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: finestra.attesa.tipo == "menu")
    finestra.vai_alla_plancia()
    assert pompa(lambda: wx.Window.FindFocus() is finestra.plancia)
    pompa(lambda: False, 0.1)
    # Arrivare nella plancia non e' cambiare livello.
    assert finestra.livelli_suonati == []
    finestra.suonati.clear()


def _esc(finestra):
    evento = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    evento.SetKeyCode(wx.WXK_ESCAPE)
    finestra._tasto_della_plancia(evento)


def test_i_suoni_della_navigazione(finestra, monkeypatch):
    _coi_menu(finestra, monkeypatch)
    # Il ramo si apre: il fruscio, una volta sola, e nessun beep, perche' il
    # cursore resta sulla voce del ramo.
    _apri(finestra, "orologi: Orologi")
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 5)
    pompa(lambda: False, 0.1)
    assert (finestra.suonati, finestra.livelli_suonati) == (["carta_pescata"], [])
    # Giu' e su dentro lo stesso livello si tace; entrando e uscendo no.
    for voce in ("crea: Nuovo orologio", "elimina: Elimina orologio"):
        finestra.plancia.SelectItem(voce_della_plancia(finestra, voce))
        pompa(lambda: False, 0.05)
    assert finestra.livelli_suonati == [2]
    _apri(finestra, "elimina: Elimina orologio")
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 6)
    finestra.plancia.SelectItem(voce_della_plancia(finestra, "lampo: Lampo"))
    assert pompa(lambda: finestra.livelli_suonati == [2, 3])
    assert finestra.suonati == ["carta_pescata"] * 2
    # Esc chiude il ramo, e il cursore sale di un livello.
    _esc(finestra)
    assert pompa(lambda: finestra.livelli_suonati == [2, 3, 2])
    assert finestra.suonati == ["carta_pescata"] * 2 + ["meteora_ramo_chiuso"]
    # Una voce del menu in cima: Orologic risale e la sceglie, e si sente
    # soltanto il livello d'arrivo.
    attiva(finestra, "analizza: Analisi")
    assert pompa(lambda: finestra.livelli_suonati == [2, 3, 2, 1])
    pompa(lambda: False, 0.1)
    assert finestra.livelli_suonati == [2, 3, 2, 1] and len(finestra.suonati) == 3


def test_freccia_sinistra_sul_ramo_aperto_ha_il_fruscio_e_nessun_beep(finestra, monkeypatch):
    _coi_menu(finestra, monkeypatch)
    _apri(finestra, "orologi: Orologi")
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 5)
    _chiudi(finestra, "orologi: Orologi")
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 3 and finestra.attesa.tipo == "menu")
    pompa(lambda: False, 0.1)
    assert (finestra.suonati, finestra.livelli_suonati) == (["carta_pescata", "meteora_ramo_chiuso"], [])


def test_un_tasto_ripetuto_non_toglie_il_fruscio(finestra, monkeypatch):
    """Il ramo che aspetta la rete, come i tornei: la seconda freccia arriva
    prima del menu."""
    _coi_menu(finestra, monkeypatch, lentezza=0.3)
    for muovi, quante, attesi in ((_apri, 5, ["carta_pescata"]), (_chiudi, 3, ["carta_pescata", "meteora_ramo_chiuso"])):
        for _volta in range(3):
            muovi(finestra, "orologi: Orologi")
            pompa(lambda: False, 0.05)
        assert pompa(lambda q=quante: len(rami_della_plancia(finestra)) == q and finestra.attesa.tipo == "menu")
        pompa(lambda: False, 0.1)
        assert finestra.suonati == attesi


def test_chi_ha_il_suo_suono_non_ha_il_fruscio_aprendosi(finestra, monkeypatch):
    monkeypatch.setitem(plancia.COL_LORO_SUONO, ("test_plancia.py", "nucleo"), {"orologi"})
    _coi_menu(finestra, monkeypatch)
    _apri(finestra, "orologi: Orologi")
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 5)
    assert finestra.suonati == []
    _chiudi(finestra, "orologi: Orologi")
    assert pompa(lambda: finestra.suonati == ["meteora_ramo_chiuso"])


def test_la_domanda_invio_o_esc_si_chiude_col_fruscio(finestra):
    """La domanda, e la voce che l'ha portata, le chiude il controllo."""

    def nucleo():
        if menu(PRINCIPALE) == "analizza":
            enter_escape("Procedo? ")

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: finestra.attesa.tipo == "menu")
    attiva(finestra, "analizza: Analisi")
    assert pompa(lambda: finestra.attesa.tipo == "sino")
    finestra.suonati.clear()
    for voce in ("Procedo?", "analizza: Analisi"):
        _chiudi(finestra, voce)
    assert finestra.suonati == ["meteora_ramo_chiuso"] * 2


def test_un_ramo_che_non_si_apre_tace(finestra, monkeypatch):
    """Come arbitra senza orologi salvati."""
    _coi_menu(finestra, monkeypatch, senza_orologi=True)
    _apri(finestra, "orologi: Orologi")
    assert pompa(lambda: finestra.meta is None and finestra.attesa.tipo == "menu")
    pompa(lambda: False, 0.1)
    assert (finestra.suonati, finestra.livelli_suonati, finestra.ramo_in_moto) == ([], [], None)


def test_senza_il_fuoco_nella_plancia_il_livello_aspetta(finestra, monkeypatch):
    _coi_menu(finestra, monkeypatch)
    _apri(finestra, "orologi: Orologi")
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 5)
    finestra.vai_all_area()
    assert pompa(lambda: wx.Window.FindFocus() is finestra.area)
    finestra.plancia.SelectItem(voce_della_plancia(finestra, "crea: Nuovo orologio"))
    finestra.area.SetFocus()
    pompa(lambda: False, 0.1)
    assert finestra.livelli_suonati == []
    # Tornando alla plancia si sente che il livello non e' piu' quello.
    finestra.vai_alla_plancia()
    assert pompa(lambda: finestra.livelli_suonati == [2])


def test_il_beep_aspetta_il_suono_in_corso_e_vale_l_ultimo(finestra, monkeypatch):
    _coi_menu(finestra, monkeypatch)
    _apri(finestra, "orologi: Orologi")
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 5)
    occupato = [True]
    finestra.si_sta_suonando = lambda: occupato[0]
    for voce in ("crea: Nuovo orologio", "analizza: Analisi", "elimina: Elimina orologio"):
        finestra.plancia.SelectItem(voce_della_plancia(finestra, voce))
        pompa(lambda: False, 0.05)
    assert finestra.livelli_suonati == []
    occupato[0] = False
    assert pompa(lambda: finestra.livelli_suonati == [2])
    pompa(lambda: False, 0.15)
    assert finestra.livelli_suonati == [2]
    # Un suono che non finisce mai non lo tiene fermo per sempre.
    from orologic_modules import finestra as modulo

    monkeypatch.setattr(modulo, "ATTESE_DEL_LIVELLO", 3)
    occupato[0] = True
    finestra.plancia.SelectItem(voce_della_plancia(finestra, "analizza: Analisi"))
    assert pompa(lambda: finestra.livelli_suonati == [2, 1], 2)
    # E se il fuoco va all'area mentre aspetta, tace.
    monkeypatch.setattr(modulo, "ATTESE_DEL_LIVELLO", 50)
    finestra.plancia.SelectItem(voce_della_plancia(finestra, "crea: Nuovo orologio"))
    pompa(lambda: False, 0.05)
    finestra.vai_all_area()
    pompa(lambda: False, 0.1)
    occupato[0] = False
    pompa(lambda: False, 0.15)
    assert finestra.livelli_suonati == [2, 1]


def test_i_rami_dei_comandi_in_partita(finestra):
    comandi = {".": "Esci", "/[col]": "Diagonale"}

    def nucleo():
        stato = type("Stato", (), {"flag_fallen": False, "ignore_clock": False, "refresh_interval": 0, "vista_ferma": False})()
        with strato.partita():
            game_flow.async_arbitration_input(stato, lambda: "1. e4 ", comandi)

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: finestra.comandi == comandi and finestra.attesa.tipo == "area")
    finestra.suonati.clear()
    _apri(finestra, "/[col]: Diagonale")
    _chiudi(finestra, "/[col]: Diagonale")
    assert finestra.suonati == ["carta_pescata", "meteora_ramo_chiuso"]
    # Riscrivere l'albero riapre il ramo dell'ultimo comando, e non suona.
    finestra.ultimo_comando = ("/[col]: Diagonale", "/e")
    finestra._riscrivi_la_plancia()
    assert finestra.plancia.IsExpanded(voce_della_plancia(finestra, "/[col]: Diagonale"))
    assert finestra.suonati == ["carta_pescata", "meteora_ramo_chiuso"]
    attiva(finestra, "/e")
    assert pompa(lambda: not finestra.nucleo.is_alive())


def test_il_beep_vero_e_i_due_preset(finestra, monkeypatch):
    """Quello che parte davvero, senza farlo sentire; a volume zero niente."""
    from GBUtils import Acusticator as vero

    from orologic_modules import finestra as modulo

    chiamate = []

    class Finto:
        def __call__(self, *argomenti, **opzioni):
            chiamate.append((argomenti, opzioni))

        def play(self, preset, **opzioni):
            chiamate.append((preset, opzioni))

        def stato(self):
            return {"voci_attive": 1}

    monkeypatch.setattr(modulo, "Acusticator", Finto())
    monkeypatch.setattr(config, "VOLUME", 0.0)
    modulo.Finestra.suona_il_livello(finestra, 3)
    modulo.Finestra.suona(finestra, plancia.RAMO_APERTO)
    assert chiamate == []
    monkeypatch.setattr(config, "VOLUME", 0.4)
    modulo.Finestra.suona(finestra, plancia.RAMO_APERTO)
    assert chiamate.pop() == ("carta_pescata", {"volume": 0.4})
    modulo.Finestra.suona_il_livello(finestra, 3)
    ((note,), opzioni) = chiamate[0]
    assert note == [pytest.approx(369.99, abs=0.01), 0.15, 0, 0.4] and opzioni["kind"] == 1
    assert opzioni["adsr"] == [pytest.approx(100 / 6), 0, 100, pytest.approx(100 / 6)]
    assert modulo.Finestra.si_sta_suonando(finestra)
    # I preset ci sono, e il mixer vero dice quante voci suonano.
    assert all(vero.preset(nome) and vero.preset(nome)[0] for nome in (plancia.RAMO_APERTO, plancia.RAMO_CHIUSO))
    assert isinstance(vero.stato()["voci_attive"], int)


# Dalla prova dal vivo degli svizzeri di Gabriele, 25 dicembre 2026.


def test_le_voci_di_un_menu_aperto_cambiano_dove_sono(finestra, monkeypatch):
    """La riga del torneo, cambiato dalla sua scheda, senza richiudere il ramo
    e senza muovere il cursore."""
    monkeypatch.setitem(plancia.RAMI, ("test_plancia.py", "nucleo"), {"test1, 5 turni", "test1, 7 turni"})
    scelte = []

    def dentro():
        while menu({"modifica": "Cambia", ".": "Indietro"}) == "modifica":
            strato.voci_cambiate({"test1, 5 turni": "test1, 7 turni"})

    def nucleo():
        voci = {"test0, 5 turni": "", "test1, 5 turni": "", ".": "Esci"}
        while (scelta := menu(voci, ordered=False)) != ".":
            scelte.append(scelta)
            dentro()
            voci = {"test0, 5 turni": "", "test1, 7 turni": "", ".": "Esci"}

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: finestra.attesa.tipo == "menu")
    _apri(finestra, "test1, 5 turni")
    assert pompa(lambda: "modifica: Cambia" in [r for _p, r in rami_della_plancia(finestra)])
    attiva(finestra, "modifica: Cambia")
    assert pompa(lambda: "test1, 7 turni" in [r for _p, r in rami_della_plancia(finestra)] and finestra.attesa.tipo == "menu")
    assert rami_della_plancia(finestra) == [(0, "test0, 5 turni"), (0, "test1, 7 turni"), (1, "modifica: Cambia"), (0, ".: Esci")]
    assert finestra.plancia.IsExpanded(voce_della_plancia(finestra, "test1, 7 turni")) and _selezionata(finestra) == "modifica: Cambia"
    # Uscendo dal ramo il cursore torna sulla voce, col nome nuovo.
    _esc(finestra)
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 3 and finestra.attesa.tipo == "menu")
    assert _selezionata(finestra) == "test1, 7 turni" and scelte == ["test1, 5 turni"]


def test_le_voci_cambiano_anche_mentre_si_esce(finestra):
    """Il nome nuovo arriva quando il cursore e' gia' da un'altra parte, o la
    strada passa da li'."""
    from orologic_modules import finestra as modulo

    finestra.albero.menu(("a.py", "a", 1), [("vecchia", ""), ("altra", "")])
    finestra.albero.scelto("vecchia")
    finestra.albero.menu(("b.py", "b", 1), [("vecchia", ""), ("x", "")])
    finestra.ultime_scelte = {("a.py", "a", 1): "vecchia"}
    finestra.da_selezionare = (0, "vecchia")
    finestra.ramo_in_moto = (False, 0, "vecchia")
    finestra.meta = (("vecchia",), "altra")
    finestra._cambia_le_voci({"vecchia": "nuova"})
    assert finestra.albero.livelli[0].voci == [("nuova", ""), ("altra", "")] and finestra.albero.percorso() == ("nuova",)
    assert finestra.ultime_scelte == {("a.py", "a", 1): "nuova"} and finestra.da_selezionare == (0, "nuova")
    assert finestra.ramo_in_moto == (False, 0, "nuova") and finestra.meta == (("nuova",), "altra")
    # Una chiave che non c'e' in nessun menu non cambia niente.
    prima = [list(livello.voci) for livello in finestra.albero.livelli]
    finestra._cambia_le_voci({"mai vista": "boh"})
    assert [livello.voci for livello in finestra.albero.livelli] == prima
    finestra.meta = finestra.da_selezionare = finestra.ramo_in_moto = None
    assert isinstance(modulo.VociCambiate({"a": "b"}).nuove, dict)


INVIO, NUOVO, RIPETUTO = 0x0D, 0x001C0001, 0x401C0001


def _coi_tasti_veri(finestra):
    """Un menu, il cursore sulla prima voce, e una funzione che manda alla
    plancia l'Invio come lo manda Windows: nuovo o ripetuto."""
    import ctypes

    esiti = []

    def nucleo():
        while (scelta := menu({"a": "Prima", "b": "Seconda", ".": "Esci"})) != ".":
            esiti.append(scelta)

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: finestra.attesa.tipo == "menu")
    finestra.vai_alla_plancia()
    assert pompa(lambda: wx.Window.FindFocus() is finestra.plancia)
    finestra.plancia.SelectItem(voce_della_plancia(finestra, "a: Prima"))
    posta = ctypes.WinDLL("user32").PostMessageW
    posta.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]

    def manda(*come):
        for segno in come:
            assert pompa(lambda: finestra.attesa.tipo == "menu")
            posta(finestra.plancia.GetHandle(), 0x0100, INVIO, segno)
            pompa(lambda: False, 0.03)

    return esiti, manda


def test_un_invio_tenuto_giu_sceglie_una_volta_sola(finestra):
    esiti, manda = _coi_tasti_veri(finestra)
    manda(NUOVO, RIPETUTO, RIPETUTO, RIPETUTO)
    assert esiti == ["a"]
    # Due pressioni vere, anche svelte, valgono tutte e due.
    manda(NUOVO, RIPETUTO, NUOVO)
    assert pompa(lambda: esiti == ["a"] * 3, 2)


def test_dopo_un_altro_tasto_l_invio_vale_subito(finestra):
    """Chi e' svelto: risponde nell'area, scende di una voce e sceglie."""
    esiti, manda = _coi_tasti_veri(finestra)
    for svelto in (True, False):
        finestra.ultimo_invio, finestra.invio_dall_area = time.monotonic(), True
        if svelto:
            evento = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
            evento.SetKeyCode(wx.WXK_DOWN)
            finestra._tasto_della_plancia(evento)
        manda(NUOVO)
        pompa(lambda: False, 0.05)
        assert esiti == ["a"]
    # Anche F5 e' un altro tasto.
    evento = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    evento.SetKeyCode(wx.WXK_F5)
    finestra._tasto_della_finestra(evento)
    manda(NUOVO)
    assert pompa(lambda: esiti == ["a", "a"], 2)


def test_l_invio_tenuto_giu_in_una_finestra_chiusa_non_sceglie(finestra):
    """Il pulsante Chiudi delle impostazioni, aperte da un po'."""
    esiti, manda = _coi_tasti_veri(finestra)
    finestra.ultimo_invio = 0.0
    finestra._attivata(wx.ActivateEvent(wx.wxEVT_ACTIVATE, True))
    manda(RIPETUTO, RIPETUTO)
    assert esiti == []
    # Uno nuovo invece vale, anche subito.
    manda(NUOVO)
    assert pompa(lambda: esiti == ["a"], 2)


@pytest.mark.parametrize("con_nvda", [False, True])
def test_l_invio_tenuto_giu_dall_area_non_sceglie(finestra, con_nvda):
    """Alla domanda si risponde nell'area, e il tasto e' ancora giu' quando il
    fuoco arriva alla plancia. Con NVDA il primo che ci arriva sembra nuovo, e
    dopo il rilascio il primo vero sembra ripetuto."""
    esiti, manda = _coi_tasti_veri(finestra)
    finestra.grazia_dell_invio = 0.4
    evento = wx.KeyEvent(wx.wxEVT_CHAR)
    evento.SetUnicodeKey(wx.WXK_RETURN)
    finestra._manda = lambda _testo: None
    finestra._carattere(evento)
    manda(NUOVO if con_nvda else RIPETUTO, RIPETUTO, RIPETUTO)
    assert esiti == []
    pompa(lambda: False, 0.45)
    manda(RIPETUTO if con_nvda else NUOVO)
    assert pompa(lambda: esiti == ["a"], 2)


def test_anche_l_invio_del_tastierino(finestra):
    esiti = []
    finestra._l_invio_vale = lambda evento: esiti.append(evento.GetKeyCode())
    for codice in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER, wx.WXK_DOWN):
        evento = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
        evento.SetKeyCode(codice)
        finestra._tasto_della_plancia(evento)
    assert esiti == [wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER]


def test_chiuso_il_menu_della_voce_si_torna_al_ramo_di_prima(finestra, monkeypatch):
    """L'unico torneo dell'elenco non c'e' piu': il suo menu si chiude da se',
    e il cursore torna su in arrivo, non sulla prima voce."""
    monkeypatch.setitem(plancia.RAMI, ("test_plancia.py", "nucleo"), {"in_corso", "in_arrivo"})
    monkeypatch.setitem(plancia.RAMI, ("test_plancia.py", "elenco"), {"torneo"})

    def elenco():
        menu({"torneo": "", ".": "Indietro"})

    def nucleo():
        while menu({"in_corso": "In corso", "in_arrivo": "In arrivo", ".": "Esci"}, ordered=False) == "in_arrivo":
            elenco()

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: finestra.attesa.tipo == "menu")
    _apri(finestra, "in_arrivo: In arrivo")
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 4)
    _apri(finestra, "torneo")
    assert pompa(lambda: len(rami_della_plancia(finestra)) == 3 and finestra.attesa.tipo == "menu")
    assert _selezionata(finestra) == "in_arrivo: In arrivo"
