# Orologic, prove delle sette varianti di Lichess (issue 77).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""Crazyhouse, Antichess, Atomic, Horde, King of the Hill, Racing Kings e
Three-check, giocate e guardate su Lichess.

varianti_lichess.json tiene dieci partite vere come le manda Lichess a chi
guarda, prese il 22 dicembre 2026, senza i nomi ne' gli identificativi, e
con le mosse nella notazione di Lichess: la posizione di ogni riga e la
notazione fanno da controprova a scacchiera e descrizioni. La rete non si
tocca."""

import io
import json
import os
import queue
import sys
import time
import types

import chess
import chess.pgn
import pytest

from orologic_modules import (
    board_utils,
    cruscotto,
    lettura_pgn,
    lichess_app,
    lichess_board,
    lichess_tornei,
    localizzazione,
    strato,
    ui,
    varianti,
)

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "varianti_lichess.json"), encoding="utf-8") as _file:
    PARTITE = json.load(_file)

FINI = {
    "antichess_variantEnd": "il Nero non ha più pezzi",
    "atomic_mate": None,
    "atomic_variantEnd": "re esploso",
    "crazyhouse_mate": None,
    "horde_mate": None,
    "horde_variantEnd": "il Bianco non ha più pezzi",
    "kingOfTheHill_variantEnd": "re al centro",
    "racingKings_draw": "tutti e due i re al traguardo",
    "racingKings_variantEnd": "re al traguardo",
    "threeCheck_variantEnd": "terzo scacco",
}


def _notazione(nome):
    """Le mosse della partita; Lichess scrive P@h6 il lancio di un pedone,
    python-chess @h6."""
    return PARTITE[nome]["san"].replace("P@", "@").split()


def _ciclo(monkeypatch, funzione, coda, stato):
    """Un ciclo vero di lichess_board sulla coda, senza tastiera, suoni e
    attese fra un messaggio e l'altro."""
    monkeypatch.setattr(lichess_board, "time", types.SimpleNamespace(time=time.time, sleep=lambda _secondi: None))
    monkeypatch.setattr(lichess_board, "Acusticator", lambda *_a, **_k: None)
    monkeypatch.setattr(board_utils, "suona_la_fine", lambda: None)
    monkeypatch.setattr(strato, "kbhit", lambda: False)
    uscita = io.StringIO()
    monkeypatch.setattr(sys, "stdout", uscita)
    risposta = funzione(coda, stato)
    monkeypatch.undo()
    return uscita.getvalue(), risposta


def _guardata(monkeypatch, nome):
    """La partita guardata per intero, dalle righe di Lichess all'uscita."""
    coda = queue.Queue()
    data = False
    for riga in PARTITE[nome]["righe"]:
        data = lichess_board._messaggi_della_riga(riga, coda, data)
    coda.put({"tipo": "fine"})
    stato = lichess_board.SpectatorGameState(board_utils.CustomBoard())
    monkeypatch.setattr(lichess_board, "save_lichess_game", lambda *_a, **_k: None)
    uscita, _risposta = _ciclo(monkeypatch, lichess_board.async_spectator_loop, coda, stato)
    return stato, uscita


def _uci_della_board_api(nome):
    """Le mosse come le manda la Board API: i lanci hanno il pezzo, P@h6,
    che nel flusso di chi guarda manca."""
    chiave = nome.split("_")[0]
    board = varianti.classe(chiave)()
    mosse = []
    for san in PARTITE[nome]["san"].split():
        mosse.append(board.push_san(san).uci())
    return mosse


@pytest.mark.parametrize("nome", PARTITE)
def test_la_partita_guardata_arriva_alla_posizione_di_lichess(monkeypatch, nome):
    stato, uscita = _guardata(monkeypatch, nome)
    ultima = [riga for riga in PARTITE[nome]["righe"] if "fen" in riga][-1]["fen"]
    assert "non riconosciuta" not in uscita
    assert stato.move_history == _notazione(nome)
    chiave = nome.split("_")[0]
    assert isinstance(stato.board, varianti.classe(chiave))
    assert stato.board.fen().split()[:3] == varianti.classe(chiave)(ultima).fen().split()[:3]
    # Lichess ridice la variante nel riepilogo finale: prima la scacchiera
    # tornava alla partenza, e la fine non aveva il suo perche'.
    assert uscita.count("Variante: ") == 1
    if FINI[nome]:
        assert f", {FINI[nome]}. " in uscita


@pytest.mark.parametrize("nome", PARTITE)
def test_la_partita_giocata_si_ricostruisce_e_si_salva(monkeypatch, tmp_path, nome):
    """gameFull con tutte le mosse, come alla riconnessione, poi il PGN."""
    from orologic_modules.easyfish import pgn_handler

    chiave = nome.split("_")[0]
    mosse = _uci_della_board_api(nome)
    coda = queue.Queue()
    coda.put(
        {
            "type": "gameFull",
            "id": "abcd1234",
            "white": {"id": "prova", "name": "Prova", "rating": 1500},
            "black": {"id": "rossi", "name": "Rossi", "rating": 1500},
            "variant": {"key": chiave, "name": varianti.nome_della_chiave(chiave)},
            "clock": {"initial": 600000, "increment": 0},
            "initialFen": "startpos",
            "state": {"type": "gameState", "moves": " ".join(mosse), "wtime": 600000, "btime": 600000, "status": "started"},
        }
    )
    coda.put({"type": "eof"})
    stato = lichess_board.GamePlayState(board_utils.CustomBoard(), "prova")
    uscita, _risposta = _ciclo(monkeypatch, lichess_board.async_play_loop, coda, stato)
    assert stato.move_history == _notazione(nome)
    assert f"Variante: {varianti.nome_della_chiave(chiave)}." in uscita
    assert lichess_board.mie_mosse(stato) == (len(mosse) + 1) // 2
    # Il PGN si rilegge con le regole della variante, senza errori.
    scritte = []
    monkeypatch.setattr(pgn_handler, "salva_la_partita", lambda game, *_a, **_k: scritte.append(str(game)) or str(tmp_path / "p.pgn"))
    lichess_board._salva_la_ricostruzione(stato, "1-0", pgn_handler, suona=False)
    (testo,) = scritte
    riletta = chess.pgn.read_game(io.StringIO(testo))
    assert not riletta.errors
    assert riletta.headers["Variant"] == varianti.nome_della_chiave(chiave)
    assert ("FEN" in riletta.headers) == (chiave in ("horde", "racingKings"))
    fine = riletta.end().board()
    assert isinstance(fine, varianti.classe(chiave))
    assert fine.fen() == stato.board.fen()


def test_i_lanci_del_flusso_ritrovano_il_pezzo():
    """Nel flusso di chi guarda il lancio e' h6h6, senza il pezzo."""
    board = chess.variant.CrazyhouseBoard("rnbqkbnr/pppp1ppp/8/8/8/8/PPPP1PPP/RNBQKBNR[Pn] w KQkq - 0 3")
    dopo = board.copy()
    dopo.push_san("P@a3")
    assert lichess_board.mossa_dallo_stream(board, "a3a3", dopo.fen()) == chess.Move.from_uci("P@a3")
    # In a1, a1a1 per python-chess e' la mossa nulla.
    board = chess.variant.CrazyhouseBoard("4k3/8/8/8/8/8/8/4K3[NR] w - - 0 30")
    dopo = board.copy()
    dopo.push_san("N@a1")
    lichess = dopo.fen().replace("[R]", "/R")
    assert lichess_board.mossa_dallo_stream(board, "a1a1", lichess) == chess.Move.from_uci("N@a1")


# La voce.


def _descrivi(chiave, fen, san):
    board = varianti.classe(chiave)(fen)
    return board_utils.DescribeMove(board.parse_san(san), board)


def test_le_mosse_dette():
    assert _descrivi("crazyhouse", "4k3/8/8/8/8/8/8/4K3[NP] w - - 0 30", "N@f5") == "lancia cavallo in Firenze 5"
    assert _descrivi("crazyhouse", "4k3/8/8/8/8/8/8/4K3[NP] w - - 0 30", "@e4") == "lancia pedone in Empoli 4"
    assert _descrivi("crazyhouse", "4k3/8/8/8/8/8/4q~3/4K3[] w - - 0 30", "Kxe2") == "re prende donna (pedone promosso) in Empoli 2"
    # Chi esplode, dal piu' importante; i pedoni intorno restano.
    esplosa = _descrivi("atomic", "rnbqkbnr/pppppppp/8/6N1/8/8/PPPPPPPP/RNBQKB1R w KQkq - 0 3", "Nxf7#")
    assert esplosa.startswith("cavallo prende pedone in Firenze 7, ed esplode con: Re nero in Empoli 8, Alfiere nero in Firenze 8, Cavallo nero in Genova 8")
    assert "pedone nero" not in esplosa.lower().split("esplode")[1]
    assert _descrivi("atomic", "4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 30", "exd5") == "pedone Empoli prende pedone in Domodossola 5, ed esplode"
    # Quale scacco e': il terzo vince.
    assert _descrivi("threeCheck", "4k3/8/8/8/8/8/8/3QK3 w - - 2+3 0 30", "Qa4").endswith("scacco, 2 su 3")
    assert "su 3" not in _descrivi("threeCheck", "4k3/8/8/8/8/8/8/3QK3 w - - 2+3 0 30", "Qd2")
    assert _descrivi("kingOfTheHill", "4k3/8/8/8/8/4K3/8/8 w - - 0 30", "Ke4") == "re in Empoli 4, al centro"
    assert _descrivi("racingKings", "8/4K3/8/8/k7/8/8/8 w - - 0 30", "Kf8") == "re in Firenze 8, al traguardo"


def test_negli_scacchi_non_cambia_niente():
    board = board_utils.CustomBoard("rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2")
    mossa = board.parse_san("exd5")
    dopo = board.copy()
    dopo.push(mossa)
    assert board_utils.DescribeMove(mossa, board) == "pedone Empoli prende pedone in Domodossola 5"
    assert varianti.nome(board) is None and varianti.regola(board) == "" and varianti.stato(board) == []
    assert varianti.esplosione(board, mossa) == varianti.coda(board, mossa, dopo) == ""
    assert varianti.tasca(board, chess.WHITE) == [] and varianti.fine(board) is None
    assert varianti.perche_no(board, chess.Move.from_uci("e1e2")) is None
    assert not varianti.senza_scacco(board)


def test_i_pezzi_inchiodati():
    """In Antichess nessun pezzo e' inchiodato al re, che si puo' prendere."""
    fen = "4k3/8/8/4r3/8/4N3/8/4K3 w - - 0 30"
    assert board_utils.inchiodatura(chess.Board(fen), chess.E3) is not None
    assert board_utils.inchiodatura(varianti.classe("antichess")(fen), chess.E3) is None
    assert board_utils.inchiodatura(varianti.classe("kingOfTheHill")(fen), chess.E3) is not None


@pytest.mark.parametrize(
    ("fen", "casa", "verso", "altra"),
    [
        # Il cavallo prende in c2 e fa esplodere il re avversario.
        ("6b1/2r1k3/2p4p/1p1ppp1P/1n1P1P2/B1N3PN/2P5/3K3R b - - 3 31", chess.B4, chess.C2, chess.D3),
        # exd5 fa esplodere la torre in e6, che inchioda; il tratto non conta.
        ("1nbq1k1r/1ppp1p2/4r2p/p2n2p1/2P1P1P1/NP6/P2P3P/1RBQKBNR w K - 3 11", chess.E4, chess.D5, chess.F5),
        ("1nbq1k1r/1ppp1p2/4r2p/p2n2p1/2P1P1P1/NP6/P2P3P/1RBQKBNR b K - 3 11", chess.E4, chess.D5, chess.F5),
    ],
)
def test_in_atomic_un_pezzo_inchiodato_puo_prendere(fen, casa, verso, altra):
    """Se l'esplosione toglie lo scacco: la casa non dice piu' inchiodato, e
    chi non vede la scacchiera non scarta la mossa che vince."""
    board = varianti.classe("atomic")(fen)
    assert board_utils.inchiodatura(board, casa) is not None
    assert not board_utils.bloccato_da_inchiodatura(board, casa, verso)
    assert board_utils.bloccato_da_inchiodatura(board, casa, altra)
    assert board_utils.bloccato_da_inchiodatura(chess.Board(fen), casa, verso)


def test_in_atomic_gli_attacchi_sono_quelli_veri(capsys):
    """Il re non prende, nessuno prende accanto al proprio re, e nessuno
    riprende dove tutto e' esploso."""
    fen = "r1b1kb1r/pp1Np1pp/2np1p1n/qB6/1P1PP3/8/P1P2PPP/R1BQK2R b KQkq - 1 9"
    board = varianti.classe("atomic")(fen)
    ui.read_square(board, "d7")
    detto = capsys.readouterr().out
    assert "Cavallo bianco" in detto
    assert "attaccata" not in detto and "difesa" not in detto
    ui.read_square(chess.Board(fen), "d7")
    assert "attaccata da: Alfiere nero in Como 8, Re nero in Empoli 8" in capsys.readouterr().out
    ui.read_square(varianti.classe("atomic")("4k3/3N4/8/1B6/8/8/8/4K3 b - - 0 30"), "d7")
    ui.read_square(chess.Board("4k3/3N4/8/1B6/8/8/8/4K3 b - - 0 30"), "d7")
    atomic, scacchi = capsys.readouterr().out.splitlines()
    assert "difesa" not in atomic and "difesa da: Alfiere bianco in Bologna 5" in scacchi
    # Con Bloc Maiusc e' la stessa casa (issue 104).
    ui.read_square(chess.Board(fen), "d7")
    ui.read_square(chess.Board(fen), "D7")
    piccola, grande = capsys.readouterr().out.splitlines()
    assert piccola == grande
    # Una presa vera resta detta.
    ui.read_square(board, "a5")
    assert "attaccata da: Pedone bianco in Bologna 4" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("chiave", "fen", "san", "attesa"),
    [
        # Il terzo scacco vince, ma il re puo' muovere: non e' matto.
        ("threeCheck", "4k3/8/8/8/8/8/8/3QK3 w - - 1+3 0 30", "Qa4", "donna in Ancona 4 scacco, 3 su 3"),
        ("threeCheck", "6k1/5ppp/8/8/8/8/8/3QK3 w - - 1+3 0 30", "Qd8", "donna in Domodossola 8 scacco matto!, 3 su 3"),
        ("kingOfTheHill", "4k3/8/8/8/8/4K3/8/4R3 w - - 0 30", "Kd4", "re in Domodossola 4 scacco, al centro"),
        # Dopo chi esplode, una pausa prima dello scacco.
        ("atomic", "rn1qk2r/p2pppb1/b4npp/1pp5/P1P4P/2Q1P2R/1P1PKPP1/RNB2BN1 b kq - 1 9", "bxc4", "pedone Bologna prende pedone in Como 4, ed esplode con: Donna bianca in Como 3, scacco"),
    ],
)
def test_lo_scacco_e_il_matto_nelle_varianti(chiave, fen, san, attesa):
    assert _descrivi(chiave, fen, san) == attesa


def _partita_scritta(variante, fen, mosse, risultato):
    return (
        f'[Event "a"]\n[Site "?"]\n[Date "2026.12.22"]\n[Round "?"]\n[White "A"]\n[Black "B"]\n[Result "{risultato}"]\n'
        f'[Variant "{variante}"]\n[SetUp "1"]\n[FEN "{fen}"]\n\n{mosse} {risultato}\n\n'
    )


def test_il_risultato_delle_varianti_nell_archivio():
    """In Antichess chi non ha mosse ha vinto: fino alla 9.14 la ricerca PGN
    lo contava fra gli stalli, e la riparazione scriveva patta. Il terzo
    scacco non e' un matto."""
    testo = (
        _partita_scritta("Antichess", "8/8/8/8/p7/8/P7/8 w - - 0 1", "1. a3", "0-1")
        + _partita_scritta("Three-check", "4k3/8/8/8/8/8/8/3QK3 w - - 1+3 0 30", "30. Qa4+", "1-0")
        + _partita_scritta("Standard", "7k/8/6K1/8/8/8/8/5Q2 w - - 0 1", "1. Qf7", "1/2-1/2")
    )
    _pezzi, schede, info = lettura_pgn.leggi(testo)
    assert [scheda.problemi for scheda in schede] == [None, None, None]
    assert [(una["Matto"], una["Stallo"]) for una in info] == [(False, False), (False, False), (False, True)]


# Lo stato della variante: cruscotto, .s e .v.


def _giocata(chiave, fen=None):
    stato = lichess_board.GamePlayState(board_utils.CustomBoard(), "prova")
    lichess_board.prepara_la_variante(stato, chiave)
    lichess_board.prepara_la_partenza(stato, fen or "startpos")
    stato.started = True
    return stato


def test_le_tasche_e_gli_scacchi_dati(capsys):
    stato = _giocata("crazyhouse", "4k3/8/8/8/8/8/8/4K3/QPPn w - - 0 30")
    assert varianti.stato(stato.board) == ["Tasca del Bianco: donna, 2 pedoni.", "Tasca del Nero: cavallo."]
    # Le tasche contano nel materiale.
    assert board_utils.CalculateMaterial(stato.board) == (11, 3)
    info = [testo for _stile, testo in cruscotto._righe_delle_informazioni(cruscotto.dati_di(stato))]
    assert info[-3:] == ["Variante: Crazyhouse.", "Tasca del Bianco: donna, 2 pedoni.", "Tasca del Nero: cavallo."]
    assert ui.comandi_lettura(".s", stato)
    scritto = capsys.readouterr().out
    assert "8----" not in scritto and " abcdefgh\n" in scritto and "Tasca del Nero: cavallo." in scritto
    # Gli scacchi dati, dalla forma di Lichess, +2+0 in fondo al FEN.
    stato = _giocata("threeCheck", "4k3/8/8/8/8/8/8/3QK3 w - - 0 30 +2+0")
    assert varianti.stato(stato.board) == ["Scacchi dati su tre: Bianco 2, Nero 0."]
    assert ui.comandi_lettura(".s", stato)
    assert "Bianco 2, Nero 0" in capsys.readouterr().out


@pytest.mark.parametrize("chiave", varianti.CLASSI)
def test_il_comando_v(chiave, capsys):
    stato = _giocata(chiave)
    righe = lichess_board._righe_del_gioco(stato)
    assert [riga for riga in righe if riga.startswith(".v")]
    assert [comando for comando, _riga in lichess_board._comandi_delle_righe(righe) if comando == ".v"]
    assert lichess_board.comando_della_variante(".v", stato)
    detto = capsys.readouterr().out
    assert f"Variante: {varianti.nome_della_chiave(chiave)}." in detto
    assert varianti.regola(stato.board) and varianti.regola(stato.board) in detto


def test_senza_variante_il_comando_v_non_c_e():
    stato = lichess_board.GamePlayState(board_utils.CustomBoard(), "prova")
    lichess_board.prepara_la_variante(stato, "standard")
    assert not lichess_board.comando_della_variante(".v", stato)
    assert not [riga for riga in lichess_board._righe_del_gioco(stato) if riga.startswith(".v")]
    assert not [riga for riga in lichess_board._righe_dell_osservazione(stato) if riga.startswith(".v")]
    lichess_board.prepara_la_variante(stato, "chess960")
    assert stato.board.chess960 and not lichess_board.comando_della_variante(".v", stato)


def test_racing_kings_si_guarda_dal_bianco():
    board = varianti.classe("racingKings")()
    assert not varianti.dal_lato_del_nero(board, True)
    assert varianti.dal_lato_del_nero(board_utils.CustomBoard(), True)
    board.push_san("Kh3")
    assert board_utils.disegno(board).endswith(" abcdefgh")


# Le mosse scritte.


def test_i_lanci_si_scrivono_come_viene():
    board = varianti.classe("crazyhouse")("4k3/8/8/8/8/8/8/4K3[BNP] w - - 0 30")
    for scritta, uci in (("n@f3", "N@f3"), ("b@f3", "B@f3"), ("p@e4", "P@e4"), ("@e4", "P@e4"), ("N@f3", "N@f3")):
        normale = board_utils.NormalizeMove(scritta)
        assert board_utils.ha_la_forma_di_una_mossa(normale)
        assert board.parse_san(normale).uci() == uci
    assert not board_utils.ha_la_forma_di_una_mossa("k@f3")
    assert not board_utils.ha_la_forma_di_una_mossa("N@f9")
    # La promozione a re di Antichess, anche in coordinate.
    assert board_utils.ha_la_forma_di_una_mossa("e8=K") and board_utils.ha_la_forma_di_una_mossa("e7e8k")
    # Fuori da Crazyhouse b resta la colonna.
    assert board_utils.NormalizeMove("bxc3") == "bxc3"


@pytest.mark.parametrize(
    ("chiave", "fen", "scritta", "motivo"),
    [
        ("antichess", "rnbqkbnr/p1pppppp/8/1p6/8/4P3/PPPP1PPP/RNBQKBNR w - - 0 2", "Nf3", "deve prendere"),
        ("racingKings", "8/8/8/8/8/k7/1r6/7K b - - 0 5", "Rb1", "non si può dare scacco"),
        ("atomic", "4k3/8/8/8/8/8/3p4/4K3 w - - 0 5", "Kxd2", "il re non può prendere"),
        ("atomic", "4k3/8/8/8/8/5N2/3p4/4K3 w - - 0 5", "Nxd2", "anche il tuo re"),
        # In coordinate, che assomigliano alla mossa di un pedone.
        ("antichess", "rnbqkbnr/p1pppppp/8/1p6/8/4P3/PPPP1PPP/RNBQKBNR w - - 0 2", "g1f3", "deve prendere"),
        ("racingKings", "8/8/8/8/8/k7/1r6/7K b - - 0 5", "b2b1", "non si può dare scacco"),
        ("atomic", "4k3/8/8/8/8/8/3p4/4K3 w - - 0 5", "e1d2", "il re non può prendere"),
        ("crazyhouse", "4k3/8/8/8/8/8/8/4K3[P] w - - 0 5", "N@f3", "in tasca: cavallo"),
        ("crazyhouse", "4k3/8/8/8/8/5N2/8/4K3[P] w - - 0 5", "P@f3", "in Firenze 3 c'è un pezzo"),
        ("crazyhouse", "4k3/8/8/8/8/8/8/4K3[P] w - - 0 5", "@a8", "ottava traversa"),
        ("crazyhouse", "4k3/4r3/8/8/8/8/8/4K3[P] w - - 0 5", "@a4", "sotto scacco"),
    ],
)
def test_perche_la_variante_dice_di_no(chiave, fen, scritta, motivo):
    board = varianti.classe(chiave)(fen)
    mossa = varianti.mossa_scritta(board, board_utils.NormalizeMove(scritta))
    assert mossa is not None and mossa not in board.legal_moves
    assert motivo in varianti.perche_no(board, mossa)
    assert varianti.perche_non_vale(board, board_utils.NormalizeMove(scritta)) == varianti.perche_no(board, mossa)
    assert varianti.perche_non_vale(chess.Board(), "e5") is None


def _gioca(monkeypatch, chiave, messaggi, stato=None):
    stato = stato or lichess_board.GamePlayState(board_utils.CustomBoard(), "prova")
    prima = {
        "type": "gameFull",
        "id": "abcd1234",
        "white": {"id": "prova", "name": "Prova", "rating": 1500},
        "black": {"id": "rossi", "name": "Rossi", "rating": 1500},
        "variant": {"key": chiave, "name": chiave},
        "clock": {"initial": 600000, "increment": 0},
        "initialFen": "startpos",
        "state": {"type": "gameState", "moves": "", "wtime": 600000, "btime": 600000, "status": "started"},
    }
    coda = queue.Queue()
    for messaggio in (prima, *messaggi, {"type": "eof"}):
        coda.put(messaggio)
    uscita, _risposta = _ciclo(monkeypatch, lichess_board.async_play_loop, coda, stato)
    return stato, uscita


def test_la_premossa_vietata_dice_il_motivo(monkeypatch):
    """Come la stessa mossa scritta al proprio turno: in Antichess, dopo e3
    e b5, la presa in b5 e' obbligatoria."""
    stato = lichess_board.GamePlayState(board_utils.CustomBoard(), "prova")
    stato.premove = "Nf3"
    monkeypatch.setattr(lichess_board, "invia_e_riferisci", lambda *_a, **_k: pytest.fail("la premossa non vale"))
    # A inizio partita il tratto e' del Bianco: la premossa si guarda dopo b5.
    mosse = {"type": "gameState", "moves": "e2e3 b7b5", "wtime": 600000, "btime": 600000, "status": "started"}
    stato, uscita = _gioca(monkeypatch, "antichess", [mosse], stato)
    assert "La premove (Nf3) non e' piu' valida.\nIn Antichess chi può prendere deve prendere" in uscita
    assert stato.premove is None


def test_una_mossa_che_nessuno_sa_fare_non_ha_un_motivo():
    board = varianti.classe("antichess")()
    assert varianti.mossa_scritta(board, "Qh5") is None
    assert varianti.mossa_scritta(board, "zz") is None
    assert varianti.mossa_scritta(varianti.classe("crazyhouse")(), "X@f3") is None


# La scelta della variante.


@pytest.mark.parametrize("chiave", ("chess960", *varianti.CLASSI))
def test_la_variante_si_sceglie_dal_menu(monkeypatch, chiave, capsys):
    monkeypatch.setattr(lichess_app, "dgt", lambda *_a, **_k: "10+0")
    risposte = iter([False, False])
    monkeypatch.setattr(lichess_app, "enter_escape", lambda *_a, **_k: next(risposte))
    mostrati = []

    def menu(voci, **_opzioni):
        mostrati.append(dict(voci))
        return chiave.lower() if chiave.lower() in voci else "1"

    monkeypatch.setattr(lichess_app, "menu", menu)
    # A Lichess va la chiave con le sue maiuscole, kingOfTheHill.
    assert lichess_app.get_game_params()["variant"] == chiave
    assert set(mostrati[0]) == {"chess960", ".", *(una.lower() for una in varianti.CLASSI)}
    assert "Variante: " in capsys.readouterr().out


@pytest.mark.parametrize("risposta", [None, "."])
def test_dal_menu_delle_varianti_si_torna_alla_domanda(monkeypatch, risposta):
    """Esc, il punto e la freccia sinistra della plancia: la domanda sulla
    partita standard torna, e con Invio si gioca quella."""
    monkeypatch.setattr(lichess_app, "dgt", lambda *_a, **_k: "10+0")
    risposte = [False, True, False]
    domande = []
    monkeypatch.setattr(lichess_app, "enter_escape", lambda domanda, **_k: domande.append(domanda) or risposte.pop(0))
    monkeypatch.setattr(lichess_app, "menu", lambda *_a, **_k: risposta)
    assert lichess_app.scegli_la_variante() is None
    assert lichess_app.get_game_params()["variant"] == "standard"
    assert len([d for d in domande if "Standard" in d]) == 2


def test_i_nomi_delle_varianti_nei_canali_e_nei_tornei(monkeypatch):
    """King of the Hill, e non Kingofthehill: la chiave di Lichess non ha
    spazi, e la sintesi la leggeva come una parola sola."""
    mostrati = []
    # La tv, indietro dai canali, indietro da Guarda; una domanda in piu'
    # ferma la prova invece di farla girare a vuoto.
    risposte = ["tv", ".", "."]

    def menu(voci, **_opzioni):
        mostrati.append(voci)
        return risposte.pop(0)

    in_onda = {chiave: {"user": {"name": "Prova"}, "rating": 2000} for chiave in ("kingOfTheHill", "threeCheck", "blitz")}
    monkeypatch.setattr(lichess_app, "menu", menu)
    monkeypatch.setattr(lichess_app.rete, "leggi_json", lambda *_a, **_k: (in_onda, None))
    lichess_app.menu_guarda({})
    canali = next(voci for voci in mostrati if "blitz" in voci)
    assert [canali[k] for k in in_onda] == ["King of the Hill (Prova - Elo: 2000)", "Three-check (Prova - Elo: 2000)", "Blitz (Prova - Elo: 2000)"]
    assert lichess_tornei._variante({"variant": "racingKings"}) == ("racingKings", "Racing Kings")
    assert lichess_tornei._variante({"variant": "standard"}) == ("standard", "Standard")


def test_il_resoconto_trova_la_categoria_della_variante():
    for nome, chiave in (("King of the Hill", "kingOfTheHill"), ("Three-check", "threeCheck"), ("Racing Kings", "racingKings"), ("Blitz", "blitz")):
        assert lichess_board._stessa_categoria(nome, chiave)
    assert not lichess_board._stessa_categoria("Blitz", "bullet")


def test_la_patta_per_materiale_insufficiente_reclamata_e_in_parole():
    """Lo stato insufficientMaterialClaim, visto su Lichess il 22 dicembre
    2026, usciva com'e'."""
    assert lichess_board._stato_a_parole("insufficientMaterialClaim") == "Patta per materiale insufficiente"


def test_i_nomi_dei_pezzi_sono_quelli_di_localizzazione():
    """varianti prende le parole dei pezzi da localizzazione, come ui, e un
    nome personalizzato vale anche nelle tasche."""
    board = varianti.classe("crazyhouse")("4k3/8/8/8/8/8/8/4K3[QQ] w - - 0 30")
    plurale = localizzazione.nome_pezzo(chess.QUEEN, plurale=True)
    assert varianti.tasca_a_parole(board, chess.WHITE) == f"2 {plurale}"
    assert varianti.tasca_a_parole(board, chess.BLACK) == "vuota"
