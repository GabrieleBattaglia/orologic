# Orologic, prove di .g e .o in Easyfish (issue 82).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""La partita libera contro il motore dalla posizione di Easyfish, persa con
il menu gioca della 9.0.0 e tornata nella 9.10.4, e l'analisi automatica
della partita aperta. Motore, salvataggi, appunti e analisi sono finti."""

import chess
import chess.pgn
from conftest import pompa
from test_easyfish_finestra import _premi, partita

from orologic_modules import engine as orologic_engine
from orologic_modules import game_flow, gioca
from orologic_modules.easyfish import easyfish_app, game_mode

FINALE = "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"


def _prepara(monkeypatch, giocata=True, mosse=("e2e4", "e5d5")):
    """gioca.libero_da col motore finto: StartEngineGame gioca due mosse,
    o annulla se giocata e' falso. Restituisce le note di quello che e'
    successo."""
    note = {"domande": [], "salvate": [], "960": []}
    monkeypatch.setattr(gioca, "_motore_pronto", object)
    monkeypatch.setattr(gioca, "nome_utente", lambda chiedi=True: "Prova")
    monkeypatch.setattr(gioca, "enter_escape", lambda domanda: note["domande"].append(domanda) or True)
    monkeypatch.setattr(gioca.chess960_utils, "verifica_motore_chess960", lambda _motore, si: note["960"].append(si))
    monkeypatch.setattr(gioca, "_classifica_apertura", lambda _partita: None)
    monkeypatch.setattr(gioca.ui, "svuota_tastiera", lambda: None)
    monkeypatch.setattr(gioca.pyperclip, "copy", lambda _testo: None)
    monkeypatch.setattr(game_flow, "salva_pgn_partita", lambda testo, nome, **_opzioni: note["salvate"].append(testo))
    monkeypatch.setattr(orologic_engine, "ENGINE_NAME", "Finto 1")

    def gioca_due_mosse(partita, _motore, sharing_window=None, carriera=False, al_via=None):
        note["partenza"] = partita.board().fen()
        note["carriera"] = carriera
        if not giocata:
            return partita, None
        stato = game_mode.EasyfishGameState()
        stato.human_color = chess.WHITE
        stato.modalita = "3"
        stato.move_history = ["e4", "Kd5", "Kf2", "Ke5", "Kf3", "Kf5"]
        nodo = partita.add_line([chess.Move.from_uci(mossa) for mossa in mosse])
        partita.headers["Result"] = "*"
        return nodo, stato

    monkeypatch.setattr(game_mode, "StartEngineGame", gioca_due_mosse)
    return note


def test_la_partita_libera_parte_dalla_posizione(monkeypatch):
    """La partita comincia dalla posizione data, col FEN nel PGN, fuori dalla
    carriera; si salva, e le due domande sull'analisi non arrivano, perche'
    si torna in Easyfish."""
    note = _prepara(monkeypatch)
    scacchiera = chess.Board(FINALE)
    giocata = gioca.libero_da(scacchiera)
    assert giocata is not None
    assert note["partenza"] == FINALE and note["carriera"] is False
    assert giocata.headers["FEN"] == FINALE and giocata.headers["SetUp"] == "1"
    assert giocata.headers["White"] == "Prova" and giocata.headers["Black"] == "Finto 1"
    assert [mossa.uci() for mossa in giocata.mainline_moves()] == ["e2e4", "e5d5"]
    assert len(note["salvate"]) == 1 and FINALE in note["salvate"][0]
    assert note["domande"] == [] and note["960"] == [False]


def test_la_partita_annullata_non_torna(monkeypatch):
    note = _prepara(monkeypatch, giocata=False)
    assert gioca.libero_da(chess.Board(FINALE)) is None
    assert note["salvate"] == []


def test_la_posizione_960_resta_960(monkeypatch):
    note = _prepara(monkeypatch, mosse=("e2e4", "e7e5"))
    scacchiera = chess.Board.from_chess960_pos(0)
    giocata = gioca.libero_da(scacchiera)
    assert giocata.headers["Variant"] == "Chess960" and note["960"] == [True]


def test_g_in_easyfish_apre_la_partita_giocata(finestra, monkeypatch):
    """.g gioca dalla posizione dove si e', non dalla fine della partita; poi
    Easyfish apre la partita giocata, e la partita di prima, modificata, si
    salva."""
    game = partita()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    monkeypatch.setattr(orologic_engine, "forza_della_configurazione", lambda: None)
    salvate = []
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: salvate.append(g) or True)
    date = []
    giocata = chess.pgn.Game()
    giocata.setup(chess.Board(FINALE))
    giocata.add_line([chess.Move.from_uci("e2e4")])

    def libero_da(scacchiera, sharing_window=None):
        date.append(scacchiera.fen())
        return giocata

    monkeypatch.setattr(gioca, "libero_da", libero_da)
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, ".k 2\r")
    assert pompa(lambda: len(finestra.fornitore()["board"].move_stack) == 2)
    _premi(finestra, "_Prima\r")
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    attesa = game.board()
    for mossa in list(game.mainline_moves())[:2]:
        attesa.push(mossa)
    _premi(finestra, ".g\r")
    assert pompa(lambda: date == [attesa.fen()])
    assert pompa(lambda: finestra.fornitore()["board"].fen() == giocata.end().board().fen())
    assert salvate == [game]
    _premi(finestra, ".\r")
    assert pompa(lambda: not finestra.nucleo.is_alive())
    assert salvate == [game]


def test_o_in_easyfish_analizza_una_copia(finestra, monkeypatch):
    """.o manda all'analisi automatica una copia della partita aperta, che
    resta com'e', e la frase finale dice che si torna a Easyfish."""
    game = partita()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    from orologic_modules import chess960_utils

    monkeypatch.setattr(chess960_utils, "verifica_motore_chess960", lambda *_argomenti: None)
    analizzate = []
    monkeypatch.setattr(
        orologic_engine,
        "AnalisiAutomatica",
        lambda copia, ritorno=None: analizzate.append((copia, ritorno)),
    )
    testo = str(game)
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, ".o\r")
    assert pompa(lambda: len(analizzate) == 1)
    copia, ritorno = analizzate[0]
    assert copia is not game and str(copia) == testo
    assert ritorno and "Easyfish" in ritorno
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, ".\r")
    assert pompa(lambda: not finestra.nucleo.is_alive())
    assert str(game) == testo
