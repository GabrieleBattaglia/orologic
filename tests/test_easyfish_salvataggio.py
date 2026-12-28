# Orologic, prove del salvataggio all'uscita da Easyfish (rilievo R12 della
# revisione 2, 26 novembre 2026).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""All'uscita la partita modificata si salva guardando la partita, non la
scacchiera del momento: chi tornava all'inizio e poi usciva la perdeva."""

import pytest
from conftest import pompa
from test_easyfish_finestra import _premi, partita

from orologic_modules import compat_chess, finestra_navigatore, finestra_tag
from orologic_modules import engine as orologic_engine
from orologic_modules.easyfish import easyfish_app


def _come_il_ciclo(nodo):
    """Come il ciclo di Easyfish dopo una mossa: Result dalla fine della
    linea principale, poi la fine della partita. Prima CheckGameOver aveva
    il parametro node, che usavano solo le prove (R179)."""
    from orologic_modules.easyfish import posizione

    posizione.segna_il_risultato(nodo.root())
    easyfish_app.CheckGameOver(nodo.board())


def test_chi_torna_all_inizio_e_esce_salva_la_partita(finestra, monkeypatch):
    game = partita()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    salvate = []
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: salvate.append(g) or True)
    # Il navigatore riporta alla posizione iniziale, la radice della partita.
    monkeypatch.setattr(finestra_navigatore, "naviga", lambda _genitore, partita_navigata, _nodo, *_altro: (partita_navigata, False))
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, "_Bella\r")
    assert pompa(lambda: compat_chess.leggi_commento(game.end()) == "Bella")
    _premi(finestra, ".na\r")
    assert pompa(lambda: finestra.fornitore is not None and not finestra.fornitore()["board"].move_stack)
    _premi(finestra, ".\r")
    assert pompa(lambda: not finestra.nucleo.is_alive())
    assert salvate == [game]


def test_il_matto_in_una_variante_non_cambia_il_risultato(monkeypatch):
    """R14: una variante che da' matto col Bianco, in una partita finita
    0-1, scriveva 1-0 nell'intestazione Result."""
    import io

    import chess.pgn

    monkeypatch.setattr(easyfish_app, "Acusticator", lambda *a, **k: None)
    game = chess.pgn.read_game(io.StringIO('[Result "0-1"]\n\n1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Nc3 Bc5 5. d3 0-1'))
    # Dopo 3...Nf6 la linea principale gioca 4.Nc3; la variante il matto.
    nf6 = game.variations[0].variations[0].variations[0].variations[0].variations[0].variations[0]
    matto = nf6.add_variation(chess.Move.from_uci("h5f7"))
    assert matto.board().is_checkmate() and not matto.is_mainline()
    _come_il_ciclo(matto)
    assert game.headers["Result"] == "0-1"


def test_il_matto_alla_fine_della_linea_principale_si_segna(monkeypatch):
    import io

    import chess.pgn

    monkeypatch.setattr(easyfish_app, "Acusticator", lambda *a, **k: None)
    game = chess.pgn.read_game(io.StringIO("1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# *"))
    _come_il_ciclo(game.end())
    assert game.headers["Result"] == "1-0"


def test_la_tripla_ripetizione_che_arriverebbe_non_scrive_il_risultato(monkeypatch):
    """R14, con la regola di R9: la ripetizione che arriverebbe solo con la
    mossa dopo non e' una patta, e Result resta com'era. Quella avvenuta, in
    Easyfish, chiude: la prova e' in test_fine_partita."""
    import io

    import chess.pgn

    from orologic_modules import board_utils

    monkeypatch.setattr(board_utils, "suona_la_fine", lambda: None)
    game = chess.pgn.read_game(io.StringIO("1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 4. Ng1 *"))
    assert game.end().board().can_claim_threefold_repetition()
    _come_il_ciclo(game.end())
    assert game.headers["Result"] == "*"


def test_se_il_salvataggio_fallisce_la_partita_resta(finestra, monkeypatch):
    """R52: SaveGameToFile non diceva se era riuscita, e .n, .pa, .fg e gli
    altri buttavano subito la partita."""
    game = partita()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    tentativi = []
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: tentativi.append(g) and False)
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, "_Bella\r")
    assert pompa(lambda: compat_chess.leggi_commento(game.end()) == "Bella")
    _premi(finestra, ".n\r")
    assert pompa(lambda: "resta aperta" in finestra.area.GetValue())
    assert tentativi == [game]
    assert len(finestra.fornitore()["board"].move_stack) == 5
    # All'uscita la domanda: Invio esce lo stesso.
    _premi(finestra, ".\r")
    assert pompa(lambda: finestra.attesa.tipo == "sino" or "Esco lo stesso" in finestra.area.GetValue())
    _premi(finestra, "\r")
    assert pompa(lambda: not finestra.nucleo.is_alive())


def test_save_game_to_file_dice_se_e_riuscita(monkeypatch):
    import chess.pgn

    from orologic_modules import game_flow
    from orologic_modules.easyfish import pgn_handler

    monkeypatch.setattr(pgn_handler.pyperclip, "copy", lambda testo: None)
    monkeypatch.setattr(game_flow, "salva_pgn_partita", lambda testo, nome, **_opzioni: None)
    assert pgn_handler.SaveGameToFile(chess.pgn.Game()) is False
    monkeypatch.setattr(game_flow, "salva_pgn_partita", lambda testo, nome, **_opzioni: "C:/x.pgn")
    assert pgn_handler.SaveGameToFile(chess.pgn.Game()) is True


def test_gli_appunti_occupati_non_fanno_cadere(monkeypatch, capsys):
    """R53: le letture degli appunti di Easyfish stavano fuori da ogni
    protezione."""
    import pyperclip

    from orologic_modules import ui

    def occupati():
        raise pyperclip.PyperclipException("occupati")

    monkeypatch.setattr(ui.pyperclip, "paste", occupati)
    assert ui.leggi_dagli_appunti() is None
    assert "Impossibile accedere agli appunti" in capsys.readouterr().out


def test_fg_rifiuta_una_posizione_senza_re(finestra, monkeypatch):
    """R54: .fg controllava solo la sintassi del FEN."""
    from orologic_modules import ui

    game = partita()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: True)
    monkeypatch.setattr(ui.pyperclip, "paste", lambda: "8/8/8/8/8/8/8/4k3 w - - 0 1")
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, ".fg\r")
    assert pompa(lambda: "Manca il Re bianco." in finestra.area.GetValue())
    assert len(finestra.fornitore()["board"].move_stack) == 5
    _premi(finestra, ".\r")
    assert pompa(lambda: not finestra.nucleo.is_alive())


def test_chiudere_il_navigatore_non_aspetta_l_analisi(finestra, monkeypatch):
    """R85: chiudendo il navigatore mentre Analizza lavora, il filo della
    finestra aspettava la fine dell'analisi, anche mezz'ora. E l'analisi
    arrivata a navigatore chiuso si scarta: wx distrugge un dialogo solo nel
    primo momento libero, e fino a li' l'analisi apriva lo stesso la sua
    finestra, una modale vera, che qui fermava la prova per sempre
    (22 dicembre 2026)."""
    import threading
    import time

    letture = []
    monkeypatch.setattr(finestra_navigatore.dialoghi, "da_leggere", lambda *dati: letture.append(dati))
    sblocca = threading.Event()
    fili = []

    def analizza_lenta(_board, ferma=None):
        fili.append(threading.current_thread())
        sblocca.wait(10)
        return (["1. +0.30 e5"], None, None)

    monkeypatch.setattr(finestra_navigatore, "analizza", analizza_lenta)

    def modale(dialogo):
        dialogo.analizza()
        return 0

    monkeypatch.setattr(finestra_navigatore.Navigatore, "ShowModal", modale)
    game = partita()
    inizio = time.monotonic()
    finestra_navigatore.naviga(finestra, game, game.end(), lambda *_a: True, lambda *_a, **_k: None, lambda _righe: None)
    assert time.monotonic() - inizio < 2
    sblocca.set()
    assert pompa(lambda: fili and not fili[0].is_alive())
    pompa(lambda: False, 0.1)
    assert letture == []


def test_l_analisi_che_arriva_mentre_il_navigatore_si_chiude_si_scarta(finestra, monkeypatch):
    """Fra la chiusura e il ritorno di ShowModal il ciclo di wx smaltisce
    ancora la coda: l'analisi che arrivava proprio li' apriva la sua finestra
    sopra il navigatore gia' nascosto (22 dicembre 2026)."""
    import wx

    letture = []
    monkeypatch.setattr(finestra_navigatore.dialoghi, "da_leggere", lambda *dati: letture.append(dati))
    arrivi = []
    vera = finestra_navigatore.Navigatore.ShowModal

    def modale(dialogo):
        def arriva():
            arrivi.append((dialogo.IsModal(), dialogo.IsShown()))
            dialogo._analizzata((["1. +0.30 e5"], None, None))

        def chiudi():
            dialogo.EndModal(wx.ID_CANCEL)
            wx.CallAfter(arriva)

        wx.CallLater(20, chiudi)
        return vera(dialogo)

    monkeypatch.setattr(finestra_navigatore.Navigatore, "ShowModal", modale)
    game = partita()
    assert finestra_navigatore.naviga(finestra, game, game.end(), lambda *_a: True, lambda *_a, **_k: None, lambda _righe: None) == (None, False)
    # Arrivata col navigatore ancora modale, e gia' nascosto.
    assert arrivi == [(True, False)]
    assert letture == []


def test_i_comandi_con_lo_spazio_arrivano_al_loro_ramo(finestra, monkeypatch):
    """R95: ".cso on", ".a 5" e ".k 12" tenevano lo spazio e la parola nel
    comando ripulito, e non arrivavano al loro ramo."""
    game = partita()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: True)
    monkeypatch.setattr(easyfish_app, "show_output_on_board", False)
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, ".cso on\r")
    assert pompa(lambda: easyfish_app.show_output_on_board is True)
    _premi(finestra, ".k 2\r")
    assert pompa(lambda: len(finestra.fornitore()["board"].move_stack) == 2)
    _premi(finestra, ".\r")
    assert pompa(lambda: not finestra.nucleo.is_alive())


def test_chiudere_orologic_salva_la_partita_modificata(finestra, monkeypatch):
    """R11: in Easyfish la partita modificata si salvava solo col punto, e
    chiudendo la finestra mosse, varianti e commenti si perdevano."""
    game = partita()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    salvate = []
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: salvate.append(g) or True)
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, "_Bella\r")
    assert pompa(lambda: compat_chess.leggi_commento(game.end()) == "Bella")
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    finestra.faccia.chiudi()
    assert pompa(lambda: not finestra.nucleo.is_alive())
    assert salvate == [game]



def test_il_commento_scritto_nell_esploratore_si_salva_alla_chiusura(finestra, monkeypatch):
    """R107: la bandiera della partita modificata si rinfrescava solo in
    testa al ciclo di Easyfish, e un commento scritto nell'esploratore, in
    una partita fin li' non modificata, non si salvava chiudendo Orologic
    dall'esploratore. Il salvataggio e' quello vero, con gli appunti finti."""
    import os

    from orologic_modules import config
    from orologic_modules.easyfish import pgn_handler

    game = partita()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    copiati = []
    monkeypatch.setattr(pgn_handler.pyperclip, "copy", copiati.append)
    cartella = config.percorso_salvataggio("pgn")
    prima = set(os.listdir(cartella)) if os.path.isdir(cartella) else set()

    def contesto():
        dati = finestra.fornitore() if finestra.fornitore is not None else None
        return dati and dati["contesto"]

    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    try:
        assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
        _premi(finestra, ".e\r")
        assert pompa(lambda: finestra.attesa.tasto and contesto() == "esploratore")
        _premi(finestra, "_")
        assert pompa(lambda: not finestra.attesa.tasto)
        _premi(finestra, "Bella\r")
        assert pompa(lambda: compat_chess.leggi_commento(game.end()) == "Bella")
        assert pompa(lambda: finestra.attesa.tasto and contesto() == "esploratore")
        finestra.faccia.chiudi()
        assert pompa(lambda: not finestra.nucleo.is_alive())
        nuovi = sorted(set(os.listdir(cartella)) - prima)
        assert len(nuovi) == 1
        with open(os.path.join(cartella, nuovi[0]), encoding="utf-8") as file:
            assert "Bella" in file.read()
        assert copiati and "Bella" in copiati[-1]
    finally:
        for nome in sorted(set(os.listdir(cartella)) - prima) if os.path.isdir(cartella) else ():
            os.remove(os.path.join(cartella, nome))


def test_un_errore_in_easyfish_salva_la_partita_modificata(finestra, monkeypatch):
    """R107: in Easyfish il salvataggio d'emergenza scattava solo
    all'interruzione; un errore del nucleo con la partita modificata la
    perdeva."""
    game = partita()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    salvate = []
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: salvate.append(g) or True)

    def guasto(*_argomenti, **_opzioni):
        raise RuntimeError("guasto di prova")

    # .pt nella finestra passa da qui (9.9.0).
    monkeypatch.setattr(easyfish_app, "_tag_della_partita", guasto)
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, "_Bella\r")
    assert pompa(lambda: compat_chess.leggi_commento(game.end()) == "Bella")
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, ".pt\r")
    assert pompa(lambda: not finestra.nucleo.is_alive())
    assert finestra.errori_mostrati and "guasto di prova" in finestra.errori_mostrati[0][0]
    assert salvate == [game]


def _partita_dal_testo(testo):
    import io

    import chess.pgn

    return chess.pgn.read_game(io.StringIO(testo))


def test_la_variante_col_matto_promossa_scrive_il_risultato(finestra, monkeypatch):
    """R112: dopo .vm, che promuove a linea principale una variante finita
    col matto, Result restava quello di prima, perche' la posizione non
    cambiava e il controllo della fine partita non rigirava."""
    game = _partita_dal_testo('[Result "0-1"]\n\n1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. d3 (4. Qxf7#) 0-1\n')
    matto = game.variations[0].variations[0].variations[0].variations[0].variations[0].variations[0].variations[1]
    assert matto.san() == "Qxf7#"
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    salvate = []
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: salvate.append(g) or True)
    monkeypatch.setattr(finestra_navigatore, "naviga", lambda _genitore, _partita, _nodo, *_altro: (matto, False))
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, ".na\r")
    assert pompa(lambda: finestra.fornitore is not None and finestra.fornitore()["board"].is_checkmate())
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, ".vm\r")
    assert pompa(lambda: game.headers["Result"] == "1-0")
    _premi(finestra, ".\r")
    assert pompa(lambda: not finestra.nucleo.is_alive())
    assert salvate == [game] and game.headers["Result"] == "1-0"


def test_tolto_il_matto_il_risultato_torna_l_asterisco(finestra, monkeypatch):
    """R112: dopo .u dal matto alla fine della linea principale Result
    restava quello del matto, scritto da Orologic: la partita salvata e il
    nome del file avevano un esito che la partita non ha piu'."""
    game = _partita_dal_testo("1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# *\n")
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    salvate = []
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: salvate.append(g) or True)
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: game.headers["Result"] == "1-0")
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, ".u\r")
    assert pompa(lambda: game.headers["Result"] == "*")
    _premi(finestra, ".\r")
    assert pompa(lambda: not finestra.nucleo.is_alive())
    assert salvate == [game] and game.headers["Result"] == "*"


def test_il_fen_coi_soli_campi_accessori_sbagliati_si_corregge():
    """R113: dopo R54 .fg rifiutava anche i FEN che hanno sbagliati solo i
    diritti d'arrocco o la casa en passant, rimasti da prima, e la partenza
    degli scacchi 960, che python-chess gioca. I FEN copiati da libri e siti
    si correggono, e lo si dice; il resto si rifiuta ancora."""
    import chess

    from orologic_modules.easyfish import interaction

    board, correzioni, errori = interaction.posizione_dal_fen("4k3/8/8/8/8/8/8/4K3 w KQkq - 0 1")
    assert errori == [] and board.castling_rights == chess.BB_EMPTY and len(correzioni) == 1
    board, correzioni, errori = interaction.posizione_dal_fen("4k3/8/8/8/8/8/8/4K3 w - e3 0 1")
    assert errori == [] and board.ep_square is None and len(correzioni) == 1
    board, correzioni, errori = interaction.posizione_dal_fen("bbqnnrkr/pppppppp/8/8/8/8/PPPPPPPP/BBQNNRKR w HFhf - 0 1")
    assert errori == [] and board.chess960 and board.castling_rights
    assert len(correzioni) == 1
    _board, correzioni, errori = interaction.posizione_dal_fen("8/8/8/8/8/8/8/4k3 w - - 0 1")
    assert errori and not correzioni


def test_fg_accetta_il_fen_con_l_arrocco_rimasto(finestra, monkeypatch):
    """R113, nella finestra: la partita nuova parte dalla posizione corretta."""
    from orologic_modules import ui

    game = partita()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: True)
    monkeypatch.setattr(ui.pyperclip, "paste", lambda: "4k3/8/8/8/8/8/8/4K2R w KQkq - 0 1")
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, ".fg\r")
    assert pompa(lambda: finestra.fornitore()["board"].fen() == "4k3/8/8/8/8/8/8/4K2R w K - 0 1")
    assert "non e' legale" not in finestra.area.GetValue()
    _premi(finestra, ".\r")
    assert pompa(lambda: not finestra.nucleo.is_alive())


def test_il_numero_dei_comandi_di_easyfish():
    """R135: il numero di un comando di Easyfish erano tutte le sue cifre
    messe insieme, e .a 2.5 analizzava per venticinque secondi."""
    numero = easyfish_app.numero_del_comando
    assert numero(".a 2.5") == 2.5 and numero(".a 2,5") == 2.5
    assert numero(".al3") == 3 and numero(".a") == 0 and numero(".k 12") == 12


def test_mezzo_secondo_senza_lo_zero_davanti():
    """R166: ".a .5" leggeva 5 secondi: il numero senza lo zero davanti
    perdeva il suo punto."""
    numero = easyfish_app.numero_del_comando
    # Non ".a.5", che nel programma non arriva: senza lo spazio il comando
    # e' ".a.", e non e' .a (R179).
    assert numero(".a .5") == 0.5 and numero(".a ,5") == 0.5
    assert numero(".a5") == 5 and numero(".a 2.5") == 2.5


def _letta(testo):
    import io

    import chess.pgn

    return chess.pgn.read_game(io.StringIO(testo))


RIPETIZIONE = "1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 4. Ng1 Ng8"
MATTO = "1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7#"


def test_la_ripetizione_non_cambia_un_risultato_deciso(monkeypatch):
    """R145, scelta di Gabriele del 27 novembre 2026: un PGN 1-0 la cui
    ultima posizione e' una terza ripetizione veniva riscritto 1/2-1/2 appena
    aperto. La patta per triplice o per le 50 mosse si scrive solo sopra
    l'asterisco."""
    from orologic_modules import board_utils

    monkeypatch.setattr(board_utils, "suona_la_fine", lambda: None)
    deciso = _letta(f'[Result "1-0"]\n\n{RIPETIZIONE} 1-0')
    _come_il_ciclo(deciso.end())
    assert deciso.headers["Result"] == "1-0"
    aperto = _letta(f'[Result "*"]\n\n{RIPETIZIONE} *')
    _come_il_ciclo(aperto.end())
    assert aperto.headers["Result"] == "1/2-1/2"


def test_la_patta_caricata_resta_dopo_una_mossa_nuova(monkeypatch):
    """R145: una partita caricata come patta, aggiunta una mossa, prendeva
    l'asterisco: Orologic segnava come suo anche un risultato che c'era
    gia'. Si segna solo quando l'intestazione cambia davvero."""
    import chess

    from orologic_modules import board_utils

    monkeypatch.setattr(board_utils, "suona_la_fine", lambda: None)
    game = _letta(f'[Result "1/2-1/2"]\n\n{RIPETIZIONE} 1/2-1/2')
    _come_il_ciclo(game.end())
    nuova = game.end().add_main_variation(chess.Move.from_uci("e2e4"))
    _come_il_ciclo(nuova)
    assert game.headers["Result"] == "1/2-1/2"


def test_tolto_il_matto_torna_il_risultato_di_prima(monkeypatch):
    """R146: tolto il matto che Orologic aveva segnato, tornava l'asterisco
    e non il risultato d'origine del PGN."""
    from orologic_modules import board_utils

    monkeypatch.setattr(board_utils, "suona_la_fine", lambda: None)
    game = _letta(f'[Result "0-1"]\n\n{MATTO} 0-1')
    _come_il_ciclo(game.end())
    assert game.headers["Result"] == "1-0"
    fine = game.end()
    fine.parent.variations.remove(fine)
    _come_il_ciclo(game.end())
    assert game.headers["Result"] == "0-1"


def test_il_risultato_corretto_all_apertura_non_fa_salvare_una_copia(finestra, monkeypatch):
    """R145: alla partita mai toccata, a cui Orologic aveva corretto Result
    aprendola, la chiusura con Alt+F4 salvava una copia nuova come
    modificata: il PGN di confronto si prendeva prima del controllo."""
    game = _letta(f'[Result "*"]\n\n{MATTO} *')
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    salvate = []
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: salvate.append(g) or True)
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    assert game.headers["Result"] == "1-0"
    easyfish_app._salva_la_partita_aperta()
    assert salvate == []
    _premi(finestra, ".\r")
    assert pompa(lambda: not finestra.nucleo.is_alive())
    assert salvate == []


def _con_la_variante_del_matto():
    return _letta("1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Nc3 (4. Qxf7#) *")


def _esci_da_easyfish(finestra):
    """Il punto risale da una variante, e dalla linea principale esce."""
    for _volta in range(4):
        if not pompa(lambda: not finestra.nucleo.is_alive() or (finestra.attesa.tipo == "area" and finestra.attesa.gioco), 5):
            break
        if not finestra.nucleo.is_alive():
            return
        _premi(finestra, ".\r")
        pompa(lambda: not finestra.nucleo.is_alive(), 1)
    assert not finestra.nucleo.is_alive(), (finestra.attesa.tipo, finestra.area.GetValue()[-300:])


def test_promuovi_nel_navigatore_aggiorna_il_risultato(finestra, monkeypatch):
    """R146: Result si ricalcolava solo quando cambiava la posizione: Promuovi
    e Taglia del navigatore cambiano la linea principale senza cambiarla, e
    il PGN e il nome del file tenevano l'esito di prima."""
    game = _con_la_variante_del_matto()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: True)

    def naviga(_genitore, _partita, nodo, *_altro):
        nodo.parent.promote_to_main(nodo.parent.variations[1])
        return nodo, True

    monkeypatch.setattr(finestra_navigatore, "naviga", naviga)
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    assert game.headers["Result"] == "*"
    _premi(finestra, ".na\r")
    assert pompa(lambda: game.headers["Result"] == "1-0", 5)
    _esci_da_easyfish(finestra)


def test_dopo_vm_la_fine_partita_non_si_ripete(finestra, monkeypatch):
    """R146: dopo .vm la frase di fine partita e il suo suono si ripetevano,
    perche' il controllo ripartiva da capo per ricalcolare Result."""
    from orologic_modules import board_utils

    game = _con_la_variante_del_matto()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: True)
    suonate = []
    monkeypatch.setattr(board_utils, "suona_la_fine", lambda: suonate.append(True))
    matto = game.end().parent.variations[1]
    monkeypatch.setattr(finestra_navigatore, "naviga", lambda _genitore, _partita, _nodo, *_altro: (matto, False))
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, ".na\r")
    assert pompa(lambda: len(suonate) == 1, 5)
    _premi(finestra, ".vm\r")
    assert pompa(lambda: "Variante promossa a linea principale!" in finestra.area.GetValue(), 5)
    assert pompa(lambda: game.headers["Result"] == "1-0", 5)
    pompa(lambda: False, 0.5)
    assert suonate == [True]
    _esci_da_easyfish(finestra)


def test_il_fen_normale_col_re_spostato_non_diventa_960():
    """R147: la prova degli scacchi 960 veniva prima della pulizia, e un FEN
    normale coi diritti d'arrocco rimasti dopo una mossa del Re, come il
    gambetto di Re dopo Kf1, si giocava come Chess960, con arrocchi che
    nella partita non esistono e il motore in 960. Il 960 vale coi diritti
    scritti con le lettere delle colonne, o con una partenza del 960 diversa
    da quella normale."""
    import chess

    from orologic_modules.easyfish import interaction

    board, correzioni, errori = interaction.posizione_dal_fen("rnb1kbnr/pppp1ppp/8/8/2B1Pp1q/8/PPPP2PP/RNBQ1KNR b KQkq - 3 4")
    assert errori == [] and not board.chess960 and len(correzioni) == 1
    assert board.castling_rights == chess.BB_A8 | chess.BB_H8
    board, _correzioni, errori = interaction.posizione_dal_fen("bqnbrkrn/pppppppp/8/8/8/8/PPPPPPPP/BQNBRKRN w KQkq - 0 1")
    assert errori == [] and board.chess960 and board.castling_rights


def test_una_partita_960_dopo_le_prime_mosse_resta_960():
    """R169, regressione di R147: una posizione degli scacchi 960 coi
    diritti scritti KQkq si riconosceva solo alla partenza esatta. Dopo la
    prima mossa .fg la prendeva per una partita normale e toglieva gli
    arrocchi, ed e' la forma che scrive python-chess, e Orologic stesso con
    .gf. Ora conta anche la specularita': i due Re sulla stessa colonna, e
    le torri coi diritti sulle stesse colonne."""
    import chess

    from orologic_modules.easyfish import interaction

    for numero, mosse in ((314, ["e2e4"]), (314, ["e2e4", "e7e5", "h1g3"]), (0, ["d2d4"])):
        partita = chess.Board.from_chess960_pos(numero)
        for mossa in mosse:
            partita.push_uci(mossa)
        fen = partita.fen()
        assert " KQkq " in fen, fen
        board, _correzioni, errori = interaction.posizione_dal_fen(fen)
        assert errori == [] and board.chess960, fen
        assert board.castling_rights == partita.castling_rights, fen
    # Il gambetto di Re dopo Kf1 non e' speculare, e resta una partita
    # normale coi diritti puliti (R147).
    board, _correzioni, _errori = interaction.posizione_dal_fen("rnb1kbnr/pppp1ppp/8/8/2B1Pp1q/8/PPPP2PP/RNBQ1KNR b KQkq - 3 4")
    assert not board.chess960 and board.castling_rights == chess.BB_A8 | chess.BB_H8


def test_un_fen_normale_coi_re_sulla_stessa_colonna_resta_normale():
    """R208: coi diritti KQkq rimasti e i due Re spostati sulla stessa
    colonna, come Kf1 e Kf8, la posizione diventava una partita 960, con
    arrocchi che il gioco normale non ha."""
    from orologic_modules.easyfish import interaction

    for fen in (
        "rnbq1knr/pppp1ppp/8/2b1p3/2B1P3/8/PPPP1PPP/RNBQ1KNR w KQkq - 4 4",
        "rnbk1bnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBK1BNR w KQkq - 4 4",
    ):
        board, _correzioni, _errori = interaction.posizione_dal_fen(fen)
        assert not board.chess960, fen
        assert not any(board.is_castling(mossa) for mossa in board.legal_moves), fen


def test_il_fen_copiato_di_una_partita_960_torna_con_gli_arrocchi():
    """R187: .gf copiava il FEN coi diritti KQkq, e dopo un arrocco o una
    mossa di torre .fg la prendeva per una partita normale e toglieva gli
    arrocchi. Ora il FEN di una partita 960 e' nella forma Shredder; quello
    delle partite normali non cambia."""
    import chess

    from orologic_modules.easyfish import easyfish_app, interaction

    rimasti = 0
    for numero in range(0, 960, 7):
        partita = chess.Board.from_chess960_pos(numero)
        for _mossa in range(12):
            arrocchi = [m for m in partita.legal_moves if partita.is_castling(m)]
            mosse = arrocchi or sorted(partita.legal_moves, key=lambda m: m.uci())
            partita.push(mosse[0])
            if partita.is_game_over():
                break
        board, _correzioni, errori = interaction.posizione_dal_fen(easyfish_app._fen_da_copiare(partita))
        assert errori == [] and board.castling_rights == partita.castling_rights, partita.fen()
        # Conta che si possa giocare lo stesso, arrocchi compresi: senza
        # diritti, o con la partenza normale, il 960 non si distingue e non
        # serve.
        assert set(board.legal_moves) == set(partita.legal_moves), partita.fen()
        rimasti += bool(partita.castling_rights) and partita.chess960_pos() != 518
    assert rimasti
    normale = chess.Board()
    normale.push_san("e4")
    assert easyfish_app._fen_da_copiare(normale) == normale.fen()


def test_il_salvataggio_d_emergenza_ricalcola_il_risultato(monkeypatch):
    """R173: Result si ricalcolava solo in testa al ciclo: chiudendo come
    con Alt+F4 da dentro l'esploratore, dopo aver aggiunto il matto, il file
    prendeva il risultato di prima."""
    import chess

    game = _letta("1. f3 e5 2. g4 *")
    salvate = []
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: salvate.append(g.headers["Result"]) or True)
    monkeypatch.setattr(easyfish_app, "_APERTA", {"game": game, "modificata": False, "testo": str(game), "salvata": None})
    game.end().add_main_variation(chess.Move.from_uci("d8h4"))
    easyfish_app._salva_la_partita_aperta()
    assert salvate == ["0-1"]


def _esplora(monkeypatch, game, tasti, risposte):
    """L'esploratore vero, nel terminale, coi tasti e le risposte dati: i
    prompt che passa a key."""
    import contextlib
    import io

    from orologic_modules.easyfish import interaction

    tasti, risposte, visti = list(tasti), list(risposte), []

    def key(prompt="", **_opzioni):
        visti.append(prompt.strip())
        return tasti.pop(0)

    monkeypatch.setattr(interaction, "key", key)
    monkeypatch.setattr(interaction, "dgt", lambda *_argomenti, **_opzioni: risposte.pop(0))
    with contextlib.redirect_stdout(io.StringIO()):
        interaction.ExplorerMode(game, None)
    assert not tasti and not risposte
    return visti


def test_l_esploratore_dice_il_risultato_della_partita_di_adesso(monkeypatch):
    """R173: il prompt dell'esploratore, in fondo alla linea, mostrava
    Result di prima del matto aggiunto o tagliato; ora si ricalcola a ogni
    giro dell'esploratore. La prova di prima chiamava solo
    segna_il_risultato e restava verde togliendo la correzione: ora passa
    dall'esploratore vero, coi due casi (R226)."""
    from orologic_modules.easyfish import posizione

    # Il matto aggiunto: e, poi i con Qh4, poi u per tagliarlo.
    game = _letta("1. f3 e5 2. g4 *")
    posizione.segna_il_risultato(game)
    visti = _esplora(monkeypatch, game, ["e", "i", "u", "."], ["Qh4"])
    assert visti[2].endswith("(Qh4#) 0-1"), visti
    assert visti[3].endswith("(2. g4) *"), visti
    # Il matto che la partita aveva gia', tagliato.
    game = _letta("1. f3 e5 2. g4 Qh4# *")
    posizione.segna_il_risultato(game)
    assert game.headers["Result"] == "0-1"
    visti = _esplora(monkeypatch, game, ["e", "u", "."], [])
    assert visti[2].endswith("(2. g4) *"), visti


def test_l_esploratore_con_bloc_maiusc(monkeypatch):
    """Issue 104: le lettere maiuscole tornavano allo stesso prompt."""
    piccole = _esplora(monkeypatch, _letta("1. e4 e5 2. Nf3 *"), ["d", "d", "a", "e", "q", "."], [])
    grandi = _esplora(monkeypatch, _letta("1. e4 e5 2. Nf3 *"), ["D", "D", "A", "E", "Q", "."], [])
    assert grandi == piccole and len(set(piccole)) == 4


@pytest.mark.parametrize("comandi", [[".i", ".t", "."], ["Qd4", ".v", "qd5", "."], [".i", ".c Kq", "."], [".i", "e2", "Pe4", ".t", ".e", "e3", "."]])
def test_l_editor_di_posizione_con_bloc_maiusc(monkeypatch, comandi):
    """Issue 104: .V e .T si perdevano in silenzio. I pezzi e i diritti di
    arrocco restano come sono scritti."""
    import contextlib
    import io

    from orologic_modules.easyfish import interaction

    def edita(scritti):
        risposte = list(scritti)
        monkeypatch.setattr(interaction, "dgt", lambda *_argomenti, **_opzioni: risposte.pop(0))
        with contextlib.redirect_stdout(io.StringIO()):
            fen = interaction.BoardEditor()
        assert not risposte
        return fen

    grandi = [comando[:2].upper() + comando[2:] if comando.startswith(".") else comando for comando in comandi]
    assert edita(grandi) == edita(comandi) != edita(["."])


def test_il_risultato_confermato_con_pt_resta(finestra, monkeypatch):
    """R173: il risultato confermato a mano con .pt, se era uguale a quello
    scritto da Orologic, restava segnato come suo, e tolto il matto tornava
    l'asterisco."""
    game = _partita_dal_testo("1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# *\n")
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    salvate = []
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: salvate.append(g.headers["Result"]) or True)
    # Nella finestra .pt apre la finestra Tag PGN, dove il risultato si
    # conferma scrivendolo (9.9.0).
    monkeypatch.setattr(finestra_tag, "modifica", lambda *_argomenti: (False, True))
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: game.headers["Result"] == "1-0")
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, ".pt\r")
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, ".u\r")
    assert pompa(lambda: len(list(game.mainline_moves())) == 6)
    _esci_da_easyfish(finestra)
    assert salvate and salvate[-1] == "1-0" and game.headers["Result"] == "1-0"
