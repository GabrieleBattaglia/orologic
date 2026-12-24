# Orologic, prove della ricostruzione delle mosse di una partita su Lichess
# (rilievi R16 e R17 della revisione 2, 26 novembre 2026).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Alla riconnessione Lichess rimanda gameFull con tutte le mosse, e dopo un
ritiro accettato gameState ne ha meno: scacchiera e storia si ricostruiscono
dall'elenco completo, invece di accodare o di tenere le mosse ritirate."""

import sys
import time

import chess

from orologic_modules import lichess_board

MOSSE = ["e2e4", "e7e5", "g1f3", "b8c6"]


def _stato():
    return lichess_board.GamePlayState(chess.Board(), "prova")


def test_la_riconnessione_non_accoda_le_mosse():
    stato = _stato()
    lichess_board.ricostruisci_le_mosse(stato, MOSSE[:2])
    stato.move_times = [3.0, 4.0]
    # La riconnessione: gameFull con tutte le mosse.
    lichess_board.ricostruisci_le_mosse(stato, MOSSE)
    assert stato.move_history == ["e4", "e5", "Nf3", "Nc6"]
    assert len(stato.board.move_stack) == 4
    assert stato.move_times == [3.0, 4.0, 0.0, 0.0]
    assert len(stato.clocks_history) == 4
    # Da qui gameState prolunga l'elenco, e la mossa nuova si gioca.
    assert lichess_board.prolunga(stato, [*MOSSE, "f1b5"])


def test_il_ritiro_accettato_non_prolunga_e_si_ricostruisce():
    stato = _stato()
    lichess_board.ricostruisci_le_mosse(stato, MOSSE)
    assert not lichess_board.prolunga(stato, MOSSE[:2])
    lichess_board.ricostruisci_le_mosse(stato, MOSSE[:2])
    assert stato.move_history == ["e4", "e5"]
    assert stato.board.fen() == chess.Board("rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2").fen()
    # La mossa dopo il ritiro si gioca sulla posizione giusta.
    assert stato.board.parse_uci("d2d4")


def test_un_elenco_diverso_della_stessa_lunghezza_si_ricostruisce():
    stato = _stato()
    lichess_board.ricostruisci_le_mosse(stato, MOSSE)
    assert not lichess_board.prolunga(stato, ["e2e4", "e7e5", "g1f3", "g8f6", "f3e5"])


def test_la_posizione_di_partenza_da_fen():
    stato = _stato()
    stato.initial_fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"
    lichess_board.ricostruisci_le_mosse(stato, ["e2e4"])
    assert stato.board.piece_at(chess.E4) == chess.Piece(chess.PAWN, chess.WHITE)
    assert stato.move_history == ["e4"]


# R18: l'esito degli invii.


def _esito(monkeypatch, riuscito, errore=None, **argomenti):
    import queue

    monkeypatch.setattr(lichess_board.rete, "invia", lambda *a, **k: (riuscito, errore))
    coda = queue.Queue()
    lichess_board.invia_e_riferisci(coda, "abcd1234", "token", "move", "e2e4", **argomenti)
    return coda.get(timeout=5) if (not riuscito or argomenti.get("riuscita")) else coda


def test_la_mossa_che_non_arriva_si_dice(monkeypatch):
    messaggio = _esito(monkeypatch, False, "Lichess ha risposto con l'errore 400.", fallita="La mossa e4 non e' arrivata a Lichess.")
    assert messaggio == {
        "type": "esito_invio",
        "testo": "La mossa e4 non e' arrivata a Lichess. Lichess ha risposto con l'errore 400.",
        "riuscito": False,
        "azione": "move",
    }


def test_la_conferma_arriva_dopo_l_invio(monkeypatch):
    messaggio = _esito(monkeypatch, True, riuscita="Offerta di patta inviata.", fallita="no")
    assert messaggio["riuscito"] and messaggio["testo"] == "Offerta di patta inviata."


def test_la_mossa_riuscita_non_dice_niente(monkeypatch):
    import time

    coda = _esito(monkeypatch, True, fallita="no")
    time.sleep(0.2)
    assert coda.empty()


# Issue 76: la chat dice Tu dici, e ogni conferma a Lichess ha il suo suono.


class _Registro:
    """Acusticator finto: si segnano i preset suonati per nome, e score per
    le chiamate con le note scritte nel codice."""

    def __init__(self):
        self.suoni = []

    def __call__(self, *_argomenti, **_opzioni):
        self.suoni.append("score")

    def play(self, nome, **_opzioni):
        self.suoni.append(nome)

    def prendi(self):
        suoni, self.suoni = self.suoni, []
        return suoni


def test_il_messaggio_inviato_si_ripete_con_tu_dici(monkeypatch):
    """Issue 76: a messaggio arrivato, la riga dice Tu dici e il messaggio,
    come quelli in arrivo dicono chi parla; prima diceva solo Messaggio
    inviato. Il fallimento resta quello di prima."""
    import queue

    monkeypatch.setattr(lichess_board.rete, "invia", lambda *a, **k: (True, None))
    coda = queue.Queue()
    lichess_board.manda_il_messaggio(coda, "abcd1234", "token", "Ciao, buona partita")
    assert coda.get(timeout=5) == {"type": "esito_invio", "testo": "Tu dici: Ciao, buona partita", "riuscito": True, "azione": "chat"}
    monkeypatch.setattr(lichess_board.rete, "invia", lambda *a, **k: (False, None))
    lichess_board.manda_il_messaggio(coda, "abcd1234", "token", "Ciao")
    esito = coda.get(timeout=5)
    assert not esito["riuscito"] and esito["azione"] == "chat"
    assert esito["testo"].startswith("Il messaggio non e' arrivato a Lichess.")


def test_ogni_conferma_a_lichess_ha_il_suo_suono(monkeypatch):
    """Issue 76: la chat suona meteora_dove_sono, quello di Dove sono in
    MeTeOra, scelto da Gabriele; l'offerta di patta, la richiesta di
    ritiro, l'annullamento, i due reclami e, dalla 9.7.1, i due rifiuti
    delle offerte dell'avversario un preset nuovo ciascuno. Il fallimento ha
    sempre il suo tritono, scritto nel codice."""
    registro = _Registro()
    monkeypatch.setattr(lichess_board, "Acusticator", registro)
    attesi = {
        "chat": "meteora_dove_sono",
        "draw/yes": "orologic_patta_offerta",
        "takeback/yes": "orologic_ritiro_chiesto",
        "abort": "orologic_annullamento_chiesto",
        "claim-draw": "orologic_patta_reclamata",
        "claim-victory": "orologic_vittoria_reclamata",
        "draw/no": "orologic_patta_rifiutata",
        "takeback/no": "orologic_ritiro_rifiutato",
    }
    assert attesi == lichess_board.SUONI_DELLE_CONFERME
    for azione, preset in attesi.items():
        lichess_board.suona_l_esito({"type": "esito_invio", "testo": "fatto", "riuscito": True, "azione": azione})
        assert registro.prendi() == [preset], azione
        lichess_board.suona_l_esito({"type": "esito_invio", "testo": "no", "riuscito": False, "azione": azione})
        assert registro.prendi() == ["score"], azione
    # Una mossa arrivata non ha conferma, e non suona.
    lichess_board.suona_l_esito({"type": "esito_invio", "testo": "fatto", "riuscito": True, "azione": "move"})
    assert registro.prendi() == []


def test_i_suoni_delle_conferme_sono_diversi_e_firmati_da_orologic():
    """Issue 76: un preset per conferma, nessuno uguale nelle note a un
    altro di quelli che Orologic usa, e ognuno firmato da Orologic nella
    collezione di GBUtils."""
    from GBUtils import Acusticator

    nomi = list(lichess_board.SUONI_DELLE_CONFERME.values())
    assert len(set(nomi)) == len(nomi)
    impronte = {repr(Acusticator.preset(nome)) for nome in nomi}
    assert len(impronte) == len(nomi)
    altri = {repr(Acusticator.preset(nome)) for nome in Acusticator.usati_da("orologic") if nome not in nomi}
    assert not impronte & altri
    for nome in nomi:
        assert Acusticator.preset(nome)[0] is not None, nome
        assert "orologic" in Acusticator.usato_da(nome), nome


def test_nel_ciclo_la_conferma_si_scrive_e_suona(monkeypatch):
    """Issue 76: il ciclo della partita scrive Tu dici sopra il prompt e
    suona il preset della chat; il messaggio dell'avversario dice chi parla,
    col suono di sempre."""
    registro = _Registro()
    _stato_finale, uscita, _risposta = _gioca_i_messaggi(
        monkeypatch,
        [
            _partita_intera(MOSSE),
            {"type": "esito_invio", "testo": "Tu dici: Ciao", "riuscito": True, "azione": "chat"},
            {"type": "chatLine", "room": "player", "username": "Rossi", "text": "Buona partita"},
        ],
        registro=registro,
    )
    assert "Tu dici: Ciao\n" in uscita
    assert "Rossi dice: Buona partita\n" in uscita
    suoni = registro.prendi()
    assert "meteora_dove_sono" in suoni
    assert suoni[suoni.index("meteora_dove_sono") + 1:].count("score") >= 1


# R19: la riconnessione finche' la partita e' in corso.


class _Flusso:
    def __init__(self, righe):
        self.righe = [r.encode("utf-8") for r in righe]

    def __enter__(self):
        return iter(self.righe)

    def __exit__(self, *errore):
        return False


def _messaggi_del_filo(monkeypatch, risposte, tentativi=lichess_board.TENTATIVI_DI_FILA):
    import queue
    import threading

    risposte = list(risposte)
    monkeypatch.setattr(lichess_board, "PAUSA_INIZIALE", 0)
    monkeypatch.setattr(lichess_board.rete, "apri", lambda *a, **k: risposte.pop(0) if risposte else (None, "senza rete"))
    coda = queue.Queue()
    lichess_board._play_worker("url", "token", coda, threading.Event(), tentativi)
    messaggi = []
    while not coda.empty():
        messaggi.append(coda.get())
    return messaggi


def test_il_conto_dei_tentativi_riparte_dopo_un_collegamento_durato(monkeypatch):
    """R19, con R120: il conto riparte dopo un collegamento durato, qui
    finto con una durata minima di zero secondi."""
    monkeypatch.setattr(lichess_board, "COLLEGAMENTO_DURATO", 0)
    in_corso = '{"type": "gameState", "moves": "e2e4", "status": "started"}\n'
    finita = '{"type": "gameState", "moves": "e2e4 e7e5", "status": "resign"}\n'
    risposte = [(None, "senza rete"), (None, "senza rete"), (_Flusso([in_corso]), None), (None, "senza rete"), (_Flusso([finita]), None)]
    messaggi = _messaggi_del_filo(monkeypatch, risposte, tentativi=3)
    tipi = [m["type"] for m in messaggi]
    # Due cadute, la riga, il flusso chiuso e un'altra caduta: con tre
    # tentativi in tutta la partita, al quarto la partita era persa.
    assert tipi == ["riconnessione", "riconnessione", "gameState", "riconnessione", "riconnessione", "gameState", "eof"]
    assert [m["tentativo"] for m in messaggi if m["type"] == "riconnessione"] == [1, 2, 1, 2]


def test_a_partita_finita_il_flusso_non_si_riprende(monkeypatch):
    finita = '{"type": "gameFull", "state": {"moves": "", "status": "aborted"}}\n'
    messaggi = _messaggi_del_filo(monkeypatch, [(_Flusso([finita]), None)])
    assert [m["type"] for m in messaggi] == ["gameFull", "eof"]


def test_senza_rete_per_troppo_ci_si_arrende(monkeypatch):
    messaggi = _messaggi_del_filo(monkeypatch, [], tentativi=4)
    assert [m["type"] for m in messaggi] == ["riconnessione"] * 3 + ["error", "eof"]


# R72: le offerte dell'avversario.


def test_le_offerte_dell_avversario_si_dicono_una_volta():
    stato = _stato()
    stato.my_color = chess.WHITE
    assert lichess_board.offerte_dell_avversario(stato, {"type": "gameState", "bdraw": True}) == ["L'avversario offre patta: draw accetta, nodraw rifiuta."]
    # La stessa offerta, al gameState dopo, non si ripete.
    assert lichess_board.offerte_dell_avversario(stato, {"type": "gameState", "bdraw": True}) == []
    # La propria offerta non si annuncia come dell'avversario.
    assert lichess_board.offerte_dell_avversario(stato, {"type": "gameState", "wdraw": True}) == []
    righe = lichess_board.offerte_dell_avversario(stato, {"type": "gameState", "btakeback": True, "bdraw": True})
    assert righe == ["L'avversario offre patta: draw accetta, nodraw rifiuta.", "L'avversario chiede di ritirare la mossa: takeback accetta, notakeback rifiuta."]
    assert any(riga.startswith("nodraw :") for riga in lichess_board._righe_del_gioco(stato))


def test_i_secondi_al_reclamo_scendono():
    """R83: claim guardava i secondi iniziali, mentre il prompt mostrava
    gia' RECLAMA."""
    import time

    stato = _stato()
    stato.claim_win_in_seconds = 30
    stato.opponent_gone_time = time.time() - 40
    assert lichess_board.secondi_al_reclamo(stato) == 0
    stato.opponent_gone_time = time.time() - 10
    assert 19 <= lichess_board.secondi_al_reclamo(stato) <= 20
    stato.claim_win_in_seconds = None
    assert lichess_board.secondi_al_reclamo(stato) == 0


def test_gli_orologi_e_la_prima_mossa():
    """R76: l'orologio locale scendeva dal primo istante, e il tempo per la
    prima mossa non si diceva."""
    import time

    stato = _stato()
    stato.my_color = chess.BLACK
    stato.started = True
    stato.white_time = stato.black_time = 60
    stato.last_clock_sync = time.time() - 5
    assert stato.get_clocks() == (60, 60)
    lichess_board.ricostruisci_le_mosse(stato, ["e2e4"])
    avviso = lichess_board.avviso_della_prima_mossa(stato, {"expiration": {"idleMillis": 5000, "millisToMove": 30000}})
    assert avviso == "Hai 25 secondi per la prima mossa: dopo, Lichess annulla la partita."
    assert lichess_board.avviso_della_prima_mossa(stato, {"expiration": {"idleMillis": 6000, "millisToMove": 30000}}) is None
    # In un'arena la partita non si annulla: si perde (issue 57).
    stato.prima_mossa_detta = False
    stato.tournament_id = "t1"
    avviso = lichess_board.avviso_della_prima_mossa(stato, {"expiration": {"idleMillis": 5000, "millisToMove": 30000}})
    assert avviso == "Hai 25 secondi per la prima mossa: dopo, perdi la partita."
    lichess_board.ricostruisci_le_mosse(stato, ["e2e4", "e7e5"])
    bianco, nero = stato.get_clocks()
    assert bianco < 60 and nero == 60



def _partita_di_dodici_semimosse():
    stato = _stato()
    stato.game_id = "abcd1234"
    stato.white_player = "Bianco (1500)"
    stato.black_player = "Nero (1500)"
    for san in ("e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6", "O-O", "Be7", "Re1", "b5"):
        stato.move_history.append(san)
    return stato


def _pgn_nuovi(prima):
    import os

    from orologic_modules import config

    cartella = config.percorso_salvataggio("pgn")
    return [os.path.join(cartella, nome) for nome in sorted(set(os.listdir(cartella)) - prima)] if os.path.isdir(cartella) else []


def _pgn_di_adesso():
    import os

    from orologic_modules import config

    cartella = config.percorso_salvataggio("pgn")
    return set(os.listdir(cartella)) if os.path.isdir(cartella) else set()


def test_la_ricostruzione_locale_si_salva_prima_della_rete(monkeypatch):
    """R107: il salvataggio di fine partita scaricava per primo il PGN
    ufficiale, e chiudendo Orologic durante lo scaricamento non si salvava
    niente. Ora la ricostruzione locale c'e' gia' quando si chiede la rete,
    e il PGN ufficiale, se arriva, ne prende il posto, in un file col suo
    nome (R157)."""
    import os
    import pathlib

    from orologic_modules import rete
    from orologic_modules.easyfish import pgn_handler

    monkeypatch.setattr(pgn_handler.pyperclip, "copy", lambda _testo: None)
    prima = _pgn_di_adesso()
    stato = _partita_di_dodici_semimosse()
    alla_rete = []

    def leggi(_indirizzo, token=None):
        alla_rete.append([pathlib.Path(percorso).read_text(encoding="utf-8") for percorso in _pgn_nuovi(prima)])
        return '[Event "Rated blitz game"]\n[White "Bianco"]\n[Black "Nero"]\n[Result "1-0"]\n\n1. e4 e5 2. Nf3 Nc6 1-0\n', None

    monkeypatch.setattr(rete, "leggi", leggi)
    try:
        lichess_board.save_lichess_game(stato, "white")
        assert len(alla_rete) == 1 and len(alla_rete[0]) == 1
        assert "6. Re1 b5" in alla_rete[0][0]
        nuovi = _pgn_nuovi(prima)
        assert len(nuovi) == 1
        with open(nuovi[0], encoding="utf-8") as file:
            assert '[Event "Rated blitz game"]' in file.read()
    finally:
        for percorso in _pgn_nuovi(prima):
            os.remove(percorso)


def test_un_errore_a_partita_in_corso_salva_la_ricostruzione(monkeypatch):
    """R107: play_game registra il salvataggio d'emergenza; un errore del
    nucleo a partita in corso salva la ricostruzione locale, senza rete."""
    import os

    import pytest

    from orologic_modules import rete
    from orologic_modules.easyfish import pgn_handler

    monkeypatch.setattr(pgn_handler.pyperclip, "copy", lambda _testo: None)
    monkeypatch.setattr(rete, "leggi", lambda *_argomenti, **_opzioni: pytest.fail("la rete non serve"))
    prima = _pgn_di_adesso()

    def gioca(_game_id, _token, _username, aperta=None):
        aperta["stato"] = _partita_di_dodici_semimosse()
        raise RuntimeError("guasto di prova")

    monkeypatch.setattr(lichess_board, "_gioca_partita", gioca)
    try:
        with pytest.raises(RuntimeError):
            lichess_board.play_game("abcd1234", "token", "prova")
        nuovi = _pgn_nuovi(prima)
        assert len(nuovi) == 1
        with open(nuovi[0], encoding="utf-8") as file:
            assert "6. Re1 b5" in file.read()
    finally:
        for percorso in _pgn_nuovi(prima):
            os.remove(percorso)


def test_solo_cio_che_ha_la_forma_di_una_mossa_diventa_premossa():
    """R121: a tratto altrui qualunque testo non riconosciuto diventava
    premossa, e un comando sbagliato come drwa riceveva "Premove impostata"
    senza il suono d'errore."""
    from orologic_modules import board_utils

    forma = board_utils.ha_la_forma_di_una_mossa
    for mossa in ("e4", "exd5", "e8=Q", "e8Q", "Nf3", "Nbd2", "N1f3", "Qh4xe1", "O-O", "O-O-O", "Bb5+", "Qxf7#", "e2e4", "e7e8q", "Nf3!?"):
        assert forma(board_utils.NormalizeMove(mossa)), mossa
    for testo in ("drwa", "takebak", "abort", "e9", "Nz3", "ciao", "", "e4 e5"):
        assert not forma(board_utils.NormalizeMove(testo)), testo
    # Le forme dell'arrocco e i pezzi in minuscolo passano da NormalizeMove.
    assert forma(board_utils.NormalizeMove("oo")) and forma(board_utils.NormalizeMove("nf3"))


def _gioca_i_messaggi(monkeypatch, messaggi, registro=None):
    """Il ciclo vero della partita sui messaggi dati, senza tastiera ne'
    suoni, segnati nel registro se c'e': (stato, uscita, risposta)."""
    import io
    import queue
    import sys

    from orologic_modules import strato

    monkeypatch.setattr(lichess_board, "Acusticator", registro if registro is not None else _Registro())
    monkeypatch.setattr(lichess_board, "suono_dell_offerta", lambda: None)
    monkeypatch.setattr(strato, "kbhit", lambda: False)
    uscita = io.StringIO()
    monkeypatch.setattr(sys, "stdout", uscita)
    coda = queue.Queue()
    for messaggio in [*messaggi, {"type": "eof"}]:
        coda.put(messaggio)
    stato = _stato()
    risposta = lichess_board.async_play_loop(coda, stato)
    return stato, uscita.getvalue(), risposta


def _partita_intera(mosse, **stato):
    return {
        "type": "gameFull",
        "id": "abcd1234",
        "white": {"id": "prova", "name": "Prova", "rating": 1500},
        "black": {"id": "rossi", "name": "Rossi", "rating": 1500},
        "variant": {"key": "standard", "name": "Standard"},
        "clock": {"initial": 600000, "increment": 0},
        "initialFen": "startpos",
        "state": {"type": "gameState", "moves": " ".join(mosse), "wtime": 600000, "btime": 600000, "status": "started", **stato},
    }


def test_alla_riconnessione_le_mosse_a_rete_giu_si_annunciano(monkeypatch):
    """R119: alla riconnessione gameFull ricostruiva la partita in silenzio:
    la mossa giocata dall'avversario a rete giu' non si annunciava, e
    l'offerta di patta dentro lo stato non si leggeva."""
    stato, uscita, _risposta = _gioca_i_messaggi(monkeypatch, [_partita_intera(MOSSE[:2]), _partita_intera(MOSSE[:3], bdraw=True)])
    assert len(stato.move_history) == 3
    assert uscita.count(" gioca: ") == 1
    assert "patta" in uscita.lower()


def test_alla_riconnessione_la_partita_finita_si_dice(monkeypatch):
    """R119: se la partita era finita a rete giu', si sentiva solo
    Connessione al server chiusa, e il PGN di ripiego portava l'asterisco."""
    stato, uscita, risposta = _gioca_i_messaggi(monkeypatch, [_partita_intera(MOSSE[:2]), _partita_intera(MOSSE[:2], status="resign", winner="black")])
    assert risposta is None
    assert "Partita terminata" in uscita
    assert stato.winner == "black"


def test_gli_errori_permanenti_non_si_ritentano(monkeypatch):
    """R120: 401, 403 e 404 si ritentavano 25 volte, dieci minuti di Riprovo
    a collegarmi per una partita che non si sarebbe aperta mai. Il 429 resta
    un errore che passa aspettando."""
    for codice in (401, 403, 404):
        errore = lichess_board.rete.ErroreDiRete("la partita non c'e'", codice)
        messaggi = _messaggi_del_filo(monkeypatch, [(None, errore)] * 3)
        assert [m["type"] for m in messaggi] == ["error", "eof"], codice
    limite = lichess_board.rete.ErroreDiRete("troppe richieste", 429)
    messaggi = _messaggi_del_filo(monkeypatch, [(None, limite)], tentativi=2)
    assert [m["type"] for m in messaggi] == ["riconnessione", "error", "eof"]


def test_un_flusso_che_si_chiude_subito_non_si_riapre_per_sempre(monkeypatch):
    """R120: il conto dei tentativi si azzerava a ogni riga ricevuta, e un
    flusso che mandava una riga e si chiudeva si riapriva ogni secondo senza
    fine. Ora si azzera solo dopo un collegamento durato."""
    in_corso = '{"type": "gameState", "moves": "e2e4", "status": "started"}\n'
    messaggi = _messaggi_del_filo(monkeypatch, [(_Flusso([in_corso]), None)] * 10, tentativi=3)
    assert [m["type"] for m in messaggi] == ["gameState", "riconnessione", "gameState", "riconnessione", "gameState", "error", "eof"]


class _FlussoTagliato(_Flusso):
    def __init__(self, righe, errore):
        super().__init__(righe)
        self.errore = errore

    def __enter__(self):
        def righe():
            yield from self.righe
            raise self.errore

        return righe()


def test_un_flusso_tagliato_a_meta_mette_sempre_eof(monkeypatch):
    """R120: un flusso tagliato a meta' blocco solleva IncompleteRead, che
    l'except non prendeva: il filo moriva senza eof, e la partita restava
    muta col prompt vivo."""
    import http.client
    import queue
    import threading

    import pytest

    in_corso = '{"type": "gameState", "moves": "e2e4", "status": "started"}\n'
    tagliato = _FlussoTagliato([in_corso], http.client.IncompleteRead(b"", 10))
    messaggi = _messaggi_del_filo(monkeypatch, [(tagliato, None)], tentativi=2)
    assert [m["type"] for m in messaggi] == ["gameState", "riconnessione", "error", "eof"]
    # Anche un errore che nessuno aspetta lascia l'eof nella coda.
    monkeypatch.setattr(lichess_board.rete, "apri", lambda *_a, **_k: (_FlussoTagliato([], RuntimeError("imprevisto")), None))
    coda = queue.Queue()
    with pytest.raises(RuntimeError):
        lichess_board._play_worker("url", "token", coda, threading.Event(), 2)
    assert coda.get_nowait() == {"type": "eof"}


def test_il_riepilogo_finale_dell_osservazione_non_e_una_partenza(monkeypatch):
    """R139: il flusso dell'osservazione chiude con il riepilogo della
    partita, che ha il FEN finale e nessuna mossa: era preso per la
    posizione di partenza, e il PGN di ripiego usciva con quel FEN e zero
    mosse."""
    import json
    import queue
    import threading

    righe = [
        {"id": "abcd1234", "variant": {"key": "standard"}, "players": {"white": {"user": {"name": "A"}}, "black": {"user": {"name": "B"}}}, "fen": chess.STARTING_FEN, "status": {"name": "started"}},
        {"fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1", "lm": "e2e4", "wc": 300, "bc": 300},
        {"id": "abcd1234", "variant": {"key": "standard"}, "fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1", "status": {"name": "resign"}, "winner": "white"},
    ]
    monkeypatch.setattr(lichess_board.rete, "apri", lambda *_a, **_k: (_Flusso([json.dumps(riga) + "\n" for riga in righe]), None))
    coda = queue.Queue()
    lichess_board._spectate_worker("url", None, coda, threading.Event())
    messaggi = []
    while not coda.empty():
        messaggi.append(coda.get())
    assert [m["tipo"] for m in messaggi].count("inizio") == 1
    assert next(m for m in messaggi if m["tipo"] == "inizio")["fen"] == chess.STARTING_FEN


def test_il_reclamo_della_vittoria_dice_il_motivo_e_c_e_l_annullamento(monkeypatch):
    """R139: claim non diceva perche' Lichess lo rifiutava; e mancava il
    comando per annullare la partita nelle prime mosse, che la Board API
    ha."""
    righe = lichess_board._righe_del_gioco(_stato())
    assert any(riga.startswith("abort : ") for riga in righe)


# R157: la patta e il PGN ufficiale.


def test_una_patta_di_lichess_ha_il_suo_risultato(monkeypatch):
    """R157: Lichess manda la patta senza vincitore, e la ricostruzione
    locale usciva con l'asterisco."""
    stato, _uscita, _risposta = _gioca_i_messaggi(monkeypatch, [_partita_intera(MOSSE), {"type": "gameState", "moves": " ".join(MOSSE), "wtime": 1, "btime": 1, "status": "draw"}])
    assert stato.winner == "draw"
    assert lichess_board.esito_della_fine("aborted", None) == "*"
    assert lichess_board.esito_della_fine("mate", "black") == "black"


def test_il_pgn_ufficiale_guasto_non_prende_il_posto_della_ricostruzione(monkeypatch):
    """R157: il PGN ufficiale sostituiva la ricostruzione senza guardare se
    era una partita: una pagina d'errore la cambiava in una partita vuota."""
    import os

    from orologic_modules import rete
    from orologic_modules.easyfish import pgn_handler

    monkeypatch.setattr(pgn_handler.pyperclip, "copy", lambda _testo: None)
    monkeypatch.setattr(rete, "leggi", lambda _indirizzo, token=None: ("<html><body>Errore</body></html>", None))
    prima = _pgn_di_adesso()
    try:
        lichess_board.save_lichess_game(_partita_di_dodici_semimosse(), "white")
        nuovi = _pgn_nuovi(prima)
        assert len(nuovi) == 1
        with open(nuovi[0], encoding="utf-8") as file:
            assert "6. Re1 b5" in file.read()
    finally:
        for percorso in _pgn_nuovi(prima):
            os.remove(percorso)


def test_il_pgn_ufficiale_va_nel_file_col_suo_risultato(monkeypatch):
    """R157: il PGN ufficiale prendeva il posto della ricostruzione nel suo
    file, e il nome restava quello col risultato di prima, col trattino
    basso dell'asterisco."""
    import os

    from orologic_modules import rete
    from orologic_modules.easyfish import pgn_handler

    monkeypatch.setattr(pgn_handler.pyperclip, "copy", lambda _testo: None)
    ufficiale = '[Event "Rated rapid game"]\n[White "Bianco"]\n[Black "Nero"]\n[Result "1/2-1/2"]\n\n1. e4 e5 2. Nf3 Nc6 1/2-1/2\n'
    monkeypatch.setattr(rete, "leggi", lambda _indirizzo, token=None: (ufficiale, None))
    prima = _pgn_di_adesso()
    try:
        lichess_board.save_lichess_game(_partita_di_dodici_semimosse(), "*")
        nuovi = _pgn_nuovi(prima)
        assert len(nuovi) == 1 and "1_2-1_2" in os.path.basename(nuovi[0])
        with open(nuovi[0], encoding="utf-8") as file:
            assert '[Event "Rated rapid game"]' in file.read()
    finally:
        for percorso in _pgn_nuovi(prima):
            os.remove(percorso)


# R162: Orolichess, i difetti trovati dalla seconda verifica.


def test_la_premossa_ha_la_forma_del_proprio_turno():
    """R162: la forma della premossa era piu' stretta di quello che il
    proprio turno accetta, e e8q, ed5, e7e8Q e b2-b4 ricevevano Mossa non
    valida. Ora e' quella di python-chess, con l'arrocco e le coordinate."""
    from orologic_modules import board_utils

    forma = board_utils.ha_la_forma_di_una_mossa
    for mossa in ("e8q", "ed5", "e7e8Q", "b2-b4", "Nf3!?", "O-O+", "exd5"):
        assert forma(board_utils.NormalizeMove(mossa)), mossa
    # I segni passano la forma, e la premossa si tiene senza: prima Nf3!?
    # al proprio turno si dichiarava non piu' valida (R177, R179).
    assert board_utils.senza_i_segni(board_utils.NormalizeMove("Nf3!?")) == "Nf3"
    for testo in ("drwa", "takebak", "abort", "e9", "Nz3", "ciao", "", "e4 e5"):
        assert not forma(board_utils.NormalizeMove(testo)), testo


def test_al_proprio_turno_la_mossa_coi_segni_vale():
    """R215: da premossa Nf3! si teneva senza i segni, ma al proprio turno
    la stessa scritta andava a parse_san cosi' com'era, e dava Mossa non
    valida. Il proprio turno toglie i segni come la premossa."""
    import inspect

    import chess

    from orologic_modules import board_utils

    sorgente = inspect.getsource(lichess_board._gioca_partita)
    assert "raw_input = board_utils.senza_i_segni(board_utils.NormalizeMove(user_input))" in sorgente
    board = chess.Board()
    for scritta, attesa in (("Nf3!", "g1f3"), ("e4??", "e2e4"), ("Nf3!?", "g1f3")):
        assert board.parse_san(board_utils.senza_i_segni(board_utils.NormalizeMove(scritta))).uci() == attesa


def test_la_prima_gamefull_dice_le_offerte_e_la_fine(monkeypatch):
    """R162: la prima gameFull non guardava ne' lo stato ne' le offerte: una
    partita gia' finita si apriva come in corso, e una patta offerta prima
    di entrare non si diceva."""
    stato, uscita, risposta = _gioca_i_messaggi(monkeypatch, [_partita_intera(MOSSE, bdraw=True)])
    assert "L'avversario offre patta" in uscita
    stato, uscita, risposta = _gioca_i_messaggi(monkeypatch, [_partita_intera(MOSSE, status="resign", winner="black")])
    assert risposta is None and stato.winner == "black" and "Partita terminata" in uscita


def test_un_elenco_diverso_della_stessa_lunghezza_si_dice(monkeypatch):
    """R162: un elenco di mosse diverso da quello locale ma non piu' corto
    ricostruiva la scacchiera in silenzio, e le mosse nuove non si
    annunciavano."""
    diverse = {"type": "gameState", "moves": "d2d4 d7d5 c2c4 e7e6", "wtime": 600000, "btime": 600000, "status": "started"}
    stato, uscita, _risposta = _gioca_i_messaggi(monkeypatch, [_partita_intera(MOSSE), diverse])
    assert stato.move_history == ["d4", "d5", "c4", "e6"]
    assert "la scacchiera torna alla posizione di Lichess" in uscita


def test_un_collegamento_vivo_azzera_il_conto_anche_se_breve(monkeypatch):
    """R162: il conto e la pausa della riconnessione si azzeravano solo dopo
    trenta secondi di flusso: un collegamento vero, con piu' righe, caduto
    prima, contava come una rete morta. Un flusso con una riga sola e
    chiuso, come in R120, conta ancora come caduto. R177: ogni collegamento
    porta una mossa nuova, come la partita vera; le stesse righe ripetute,
    senza mosse nuove, non azzerano piu' il conto."""
    import json

    uci = ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6"]

    def vivo(fino):
        return _Flusso([json.dumps({"type": "gameState", "moves": " ".join(uci[:quante]), "status": "started"}) + "\n" for quante in (fino, fino + 1)])

    finita = '{"type": "gameState", "moves": "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6", "status": "resign"}\n'
    messaggi = _messaggi_del_filo(monkeypatch, [(vivo(fino), None) for fino in range(1, 5)] + [(_Flusso([finita]), None)], tentativi=3)
    tipi = [messaggio["type"] for messaggio in messaggi]
    assert "error" not in tipi and tipi[-1] == "eof"
    assert {messaggio["tentativo"] for messaggio in messaggi if messaggio["type"] == "riconnessione"} == {1}


def test_il_motivo_della_riconnessione_non_e_l_eccezione_in_inglese(monkeypatch):
    """R162: il testo grezzo dell'eccezione, in inglese, arrivava
    all'utente nella riga della riconnessione."""
    in_corso = '{"type": "gameState", "moves": "e2e4", "status": "started"}\n'
    finita = '{"type": "gameState", "moves": "e2e4 e7e5", "status": "resign"}\n'
    tagliato = _FlussoTagliato([in_corso], ConnectionResetError("[WinError 10054] An existing connection was forcibly closed by the remote host"))
    messaggi = _messaggi_del_filo(monkeypatch, [(tagliato, None), (_Flusso([finita]), None)], tentativi=3)
    motivi = [messaggio["motivo"] for messaggio in messaggi if messaggio["type"] == "riconnessione"]
    assert motivi and all("WinError" not in motivo and "connection" not in motivo for motivo in motivi)


def test_a_fine_partita_tre_righe_e_solo_il_vero_sugli_appunti(monkeypatch, capsys):
    """R162: a ogni fine partita uscivano sei righe invece di tre, con due
    PGN copiato e due PGN salvato, e copiata negli appunti anche quando la
    copia era fallita. Le righe della ricostruzione si dicono solo se il PGN
    ufficiale non arriva."""
    import os

    from orologic_modules import rete
    from orologic_modules.easyfish import pgn_handler

    def appunti_occupati(_testo):
        raise pgn_handler.pyperclip.PyperclipException("appunti occupati")

    monkeypatch.setattr(pgn_handler.pyperclip, "copy", appunti_occupati)
    ufficiale = '[Event "Rated rapid game"]\n[White "Bianco"]\n[Black "Nero"]\n[Result "1-0"]\n\n1. e4 e5 2. Nf3 Nc6 1-0\n'
    monkeypatch.setattr(rete, "leggi", lambda _indirizzo, token=None: (ufficiale, None))
    prima = _pgn_di_adesso()
    try:
        capsys.readouterr()
        lichess_board.save_lichess_game(_partita_di_dodici_semimosse(), "white")
        uscita = capsys.readouterr().out
        assert uscita.count("PGN salvato come") == 1
        assert "appunti" not in uscita
        assert len([riga for riga in uscita.splitlines() if riga.strip()]) <= 3
    finally:
        for percorso in _pgn_nuovi(prima):
            os.remove(percorso)


def test_un_rifiuto_di_lichess_non_dice_che_non_e_arrivato(monkeypatch):
    """R162: l'annullamento rifiutato diceva che non era arrivato a Lichess,
    e subito dopo che Lichess l'aveva rifiutato."""
    import queue

    from orologic_modules import rete

    def rifiutata(*_argomenti, motivo=None, **_opzioni):
        motivo.append(rete.ErroreDiRete("Lichess ha rifiutato la richiesta: This game can no longer be aborted.", 400))
        return False

    monkeypatch.setattr(lichess_board, "send_action", rifiutata)
    coda = queue.Queue()
    lichess_board.invia_e_riferisci(coda, "abcd1234", "token", "abort", fallita="L'annullamento non e' arrivato a Lichess.")
    esito = coda.get(timeout=5)
    assert not esito["riuscito"] and "non e' arrivato" not in esito["testo"] and "rifiutato" in esito["testo"]
    # Senza risposta di Lichess, invece, non e' arrivato davvero.

    def senza_rete(*_argomenti, motivo=None, **_opzioni):
        motivo.append(rete.ErroreDiRete("Senza rete."))
        return False

    monkeypatch.setattr(lichess_board, "send_action", senza_rete)
    lichess_board.invia_e_riferisci(coda, "abcd1234", "token", "abort", fallita="L'annullamento non e' arrivato a Lichess.")
    assert coda.get(timeout=5)["testo"].startswith("L'annullamento non e' arrivato a Lichess.")


def test_l_osservazione_salva_una_volta_sola_e_solo_una_partita_vista(monkeypatch):
    """R78, rimasto senza prova (R165): l'osservazione salvava a fine
    partita e di nuovo all'uscita, anche dopo "Salto il salvataggio", e
    all'uscita anche quando il flusso non si era mai aperto. Col ciclo vero
    dell'osservazione e il suo filo: una partita di dodici semimosse si
    salva una volta, una di sei mai, e un flusso che non si apre neppure."""
    import io
    import json
    import sys

    from orologic_modules import board_utils, strato

    mosse = ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6", "b5a4", "g8f6", "e1g1", "f8e7", "f1e1", "b7b5"]

    def righe(quante):
        board = chess.Board()
        uscita = [{"id": "abcd1234", "variant": {"key": "standard"}, "players": {"white": {"user": {"name": "A"}}, "black": {"user": {"name": "B"}}}, "fen": chess.STARTING_FEN, "status": {"name": "started"}}]
        for uci in mosse[:quante]:
            board.push_uci(uci)
            uscita.append({"fen": board.fen(), "lm": uci, "wc": 300, "bc": 300})
        uscita.append({"id": "abcd1234", "variant": {"key": "standard"}, "fen": board.fen(), "status": {"name": "resign"}, "winner": "white"})
        return [json.dumps(riga) + "\n" for riga in uscita]

    salvate = []
    monkeypatch.setattr(lichess_board, "save_lichess_game", lambda stato, _esito: salvate.append(len(stato.move_history)))
    monkeypatch.setattr(lichess_board, "Acusticator", lambda *_a, **_k: None)
    monkeypatch.setattr(board_utils, "Acusticator", lambda *_a, **_k: None)
    monkeypatch.setattr(strato, "kbhit", lambda: False)
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    for quante, attese in ((12, [12]), (6, [])):
        salvate.clear()
        flusso = righe(quante)
        monkeypatch.setattr(lichess_board.rete, "apri", lambda *_a, flusso=flusso, **_k: (_Flusso(flusso), None))
        lichess_board.spectate_game("abcd1234")
        assert salvate == attese, quante
    monkeypatch.setattr(lichess_board.rete, "apri", lambda *_a, **_k: (None, "senza rete"))
    lichess_board.spectate_game("abcd1234")
    assert salvate == []


# R177: Orolichess, dalla terza verifica.

PGN_UFFICIALE = '[Event "Rated game"]\n[White "Bianco"]\n[Black "Nero"]\n[Result "1-0"]\n\n1. e4 e5 2. Nf3 Nc6 1-0\n'


def _disco_che_rifiuta(monkeypatch, tmp_path, casa=None):
    """La cartella dei PGN dentro un file, che non si crea; e la cartella
    personale uguale, o casa se c'e'. Gli appunti e i suoni non si toccano:
    i suoni d'errore si contano."""
    import os

    from orologic_modules import config, game_flow
    from orologic_modules.easyfish import pgn_handler

    tappo = tmp_path / "tappo"
    tappo.write_text("un file", encoding="utf-8")
    monkeypatch.setattr(config, "percorso_salvataggio", lambda relativo: str(tappo / relativo))
    monkeypatch.setattr(os.path, "expanduser", lambda _percorso: str(casa or (tappo / "casa")))
    monkeypatch.setattr(pgn_handler.pyperclip, "copy", lambda _testo: None)
    monkeypatch.setattr(game_flow.pyperclip, "copy", lambda _testo: None)
    suoni = []
    monkeypatch.setattr(game_flow, "Acusticator", lambda *_a, **_k: suoni.append(True))
    monkeypatch.setattr(lichess_board.rete, "leggi", lambda _indirizzo, token=None: (PGN_UFFICIALE, None))
    return suoni


def test_col_disco_che_rifiuta_un_avviso_solo(monkeypatch, tmp_path, capsys):
    """R177: col PGN ufficiale arrivato e il disco che rifiuta uscivano sei
    righe e due suoni d'errore: quelli della ricostruzione e quelli del PGN
    ufficiale."""
    suoni = _disco_che_rifiuta(monkeypatch, tmp_path)
    capsys.readouterr()
    lichess_board.save_lichess_game(_partita_di_dodici_semimosse(), "white")
    uscita = capsys.readouterr().out
    assert uscita.count("Non sono riuscita a salvare il PGN su disco") == 1
    assert len(suoni) == 1


def test_la_partita_salvata_fuori_dalla_cartella_pgn_non_la_dice_li(monkeypatch, tmp_path, capsys):
    """R177: "salvata nella cartella PGN" si diceva anche quando il file
    andava nella cartella personale."""
    casa = tmp_path / "casa"
    casa.mkdir()
    _disco_che_rifiuta(monkeypatch, tmp_path, casa)
    capsys.readouterr()
    lichess_board.save_lichess_game(_partita_di_dodici_semimosse(), "white")
    uscita = capsys.readouterr().out
    assert "salvata nella cartella PGN" not in uscita
    assert "La partita e' stata scaricata da Lichess." in uscita


def test_la_ricostruzione_fuori_dalla_cartella_pgn_non_la_dice_li(monkeypatch, tmp_path, capsys):
    """R213: la riga gemella della ricostruzione locale diceva la cartella
    PGN anche quando il file andava nella cartella personale."""
    casa = tmp_path / "casa"
    casa.mkdir()
    _disco_che_rifiuta(monkeypatch, tmp_path, casa)
    stato = _partita_di_dodici_semimosse()
    capsys.readouterr()
    percorso = lichess_board.salva_la_ricostruzione(stato, "1-0")
    uscita = capsys.readouterr().out
    assert percorso and "nella cartella PGN" not in uscita
    assert "La partita e' stata salvata (ricostruzione locale)." in uscita


def test_il_429_non_promette_di_riprovare_e_il_5xx_non_e_un_rifiuto(monkeypatch):
    """R217: col 429 la riga diceva che Orologic aspettava e riprovava, ma
    la mossa non la riprovava nessuno; con un 5xx che porta il motivo, la
    riga diceva insieme non arrivata e rifiutata."""
    import email.message
    import io
    import queue
    import urllib.error

    from orologic_modules import rete

    def manda(codice):
        def send_action(*_argomenti, motivo=None, **_opzioni):
            motivo.append(rete.ErroreDiRete("dal server", codice))
            return False

        monkeypatch.setattr(lichess_board, "send_action", send_action)
        coda = queue.Queue()
        lichess_board._invia(coda, "abcd1234", "token", "move", "e2e4", None, None, "La mossa e4 non e' arrivata a Lichess.")
        return coda.get_nowait()["testo"]

    testo = manda(429)
    assert testo.startswith("La mossa e4 non e' arrivata a Lichess. Lichess sta limitando le richieste: riprova fra ")
    assert "Aspetto" not in testo
    corpo = io.BytesIO(b'{"error": "Service unavailable"}')
    errore = urllib.error.HTTPError("https://lichess.org/api/board/game/x/move/e2e4", 503, "x", email.message.Message(), corpo)
    assert "rifiutato" not in rete._messaggio_http(errore)
    assert "problema momentaneo" in rete._messaggio_http(errore)


def test_la_conferma_arrivata_dopo_la_fine_si_dice(monkeypatch, capsys):
    """R214: quando il flusso portava la fine della partita prima della
    risposta a un reclamo o a un annullamento, la conferma e il suo suono si
    perdevano. Ora la fine aspetta per poco gli invii in volo, e dice gli
    esiti rimasti."""
    import queue
    import threading

    via = threading.Event()

    def lenta(*_argomenti, **_opzioni):
        via.wait(2)
        return True

    monkeypatch.setattr(lichess_board, "send_action", lenta)
    suonati = []
    monkeypatch.setattr(lichess_board, "suona_l_esito", suonati.append)
    q = queue.Queue()
    lichess_board.invia_e_riferisci(q, "abcd1234", "token", "claim-victory", riuscita="Vittoria reclamata con successo!")
    threading.Timer(0.3, via.set).start()
    lichess_board.esiti_rimasti(q, attesa=2)
    assert "Vittoria reclamata con successo!" in capsys.readouterr().out
    assert [msg["azione"] for msg in suonati] == ["claim-victory"]


def test_dopo_un_ritiro_le_mosse_nuove_tengono_vivo_il_collegamento(monkeypatch):
    """R216: un collegamento contava come vivo solo se portava piu' mosse
    del massimo visto nella partita; dopo un ritiro le mosse nuove restavano
    sotto, e collegamenti brevi di fila portavano all'errore a partita
    viva. Ora conta ogni numero di mosse diverso dall'ultimo."""
    import http.client
    import json

    def riga(mosse, stato="started"):
        return json.dumps({"type": "gameState", "moves": " ".join(mosse), "wtime": 600000, "btime": 600000, "status": stato}) + "\n"

    mosse = ["e2e4", "e7e5", "g1f3", "b8c6"]
    risposte = [
        (_FlussoTagliato([riga(mosse)], http.client.IncompleteRead(b"", 10)), None),
        (_FlussoTagliato([riga(mosse[:2])], http.client.IncompleteRead(b"", 10)), None),
        (_FlussoTagliato([riga([*mosse[:2], "f1c4"])], http.client.IncompleteRead(b"", 10)), None),
        (_FlussoTagliato([riga([*mosse[:2], "f1c4", "g8f6"])], http.client.IncompleteRead(b"", 10)), None),
        (_Flusso([riga([*mosse[:2], "f1c4", "g8f6"], "resign")]), None),
    ]
    messaggi = _messaggi_del_filo(monkeypatch, risposte, tentativi=3)
    tipi = [messaggio["type"] for messaggio in messaggi]
    assert "error" not in tipi and tipi[-1] == "eof"


def test_due_righe_senza_mosse_nuove_non_azzerano_la_riconnessione(monkeypatch):
    """R177: due righe buone azzeravano il conto della riconnessione: un
    flusso che manda la partita e poi si chiude, senza che la partita si
    muova, si riprendeva per sempre. Conta come durato solo se la partita
    si muove, o dopo trenta secondi."""
    import http.client
    import json

    riga = json.dumps(_partita_intera(["e2e4"])) + "\n"
    stato = json.dumps({"type": "gameState", "moves": "e2e4", "wtime": 600000, "btime": 600000, "status": "started"}) + "\n"
    risposte = [(_FlussoTagliato([riga, stato], http.client.IncompleteRead(b"", 10)), None) for _volta in range(6)]
    messaggi = _messaggi_del_filo(monkeypatch, risposte, tentativi=3)
    tipi = [messaggio["type"] for messaggio in messaggi]
    assert tipi.count("riconnessione") == 2 and tipi[-2:] == ["error", "eof"]


def test_l_osservazione_usa_le_frasi_della_fine_della_partita():
    """R177: l'osservazione teneva la sua copia degli stati e delle frasi
    del vincitore; ora usa quelle della partita."""
    import inspect

    sorgente = inspect.getsource(lichess_board)
    assert sorgente.count('"mate": _("Scacco matto")') == 1
    assert sorgente.count('_("Il Bianco vince")') == 1


def test_l_osservazione_si_riprende_dopo_il_silenzio(monkeypatch):
    """Issue 83: lo stream degli spettatori non manda righe di presenza, e
    trenta secondi senza mosse chiudevano la visione con timed out. Ora ci
    si ricollega: Lichess rimanda la descrizione e tutte le mosse dalla
    prima, che si saltano; le nuove arrivano come le altre."""
    import json
    import queue
    import threading

    dopo_e4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    dopo_e5 = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    dopo_nf3 = "rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2"
    descrizione = {"id": "abcd1234", "variant": {"key": "standard"}, "players": {"white": {"user": {"name": "A"}}, "black": {"user": {"name": "B"}}}}
    partenza = {"fen": chess.STARTING_FEN, "wc": 600, "bc": 600}
    e4 = {"fen": dopo_e4, "lm": "e2e4", "wc": 600, "bc": 600}
    e5 = {"fen": dopo_e5, "lm": "e7e5", "wc": 600, "bc": 590}
    nf3 = {"fen": dopo_nf3, "lm": "g1f3", "wc": 580, "bc": 590}
    fine = {**descrizione, "fen": dopo_nf3, "status": {"name": "resign"}, "winner": "white"}

    def righe(*messaggi):
        return [json.dumps(m) + "\n" for m in messaggi]

    risposte = [
        _FlussoTagliato(righe(descrizione, partenza, e4), TimeoutError("The read operation timed out")),
        _FlussoTagliato(righe(descrizione, partenza, e4, e5), TimeoutError("The read operation timed out")),
        _Flusso(righe(descrizione, partenza, e4, e5, nf3, fine)),
    ]
    monkeypatch.setattr(lichess_board.rete, "apri", lambda *_a, **_k: (risposte.pop(0), None))
    coda = queue.Queue()
    lichess_board._spectate_worker("url", None, coda, threading.Event())
    messaggi = []
    while not coda.empty():
        messaggi.append(coda.get())
    tipi = [m["tipo"] for m in messaggi]
    assert risposte == [] and "errore" not in tipi and tipi[-1] == "fine"
    assert [m["uci"] for m in messaggi if m["tipo"] == "mossa"] == ["e2e4", "e7e5", "g1f3"]
    assert tipi.count("giocatori") == 1 and tipi.count("variante") == 1 and tipi.count("inizio") == 1
    assert "posizione" not in tipi and [m["stato"] for m in messaggi if m["tipo"] == "esito"] == ["resign"]
    # Una partita cambiata durante la ripresa, con un ritiro: la scacchiera
    # torna alla posizione di Lichess.
    ritirata = {"fen": dopo_e4, "lm": "e2e4", "wc": 600, "bc": 600}
    risposte = [
        _FlussoTagliato(righe(descrizione, partenza, e4, e5), TimeoutError("timed out")),
        _Flusso(righe(descrizione, partenza, e4, {**ritirata, "fen": chess.STARTING_FEN})),
    ]
    coda = queue.Queue()
    lichess_board._spectate_worker("url", None, coda, threading.Event())
    messaggi = []
    while not coda.empty():
        messaggi.append(coda.get())
    assert {"tipo": "posizione", "fen": chess.STARTING_FEN} in messaggi
    # Una rete caduta davvero: la ripresa non riesce e l'errore arriva.
    risposte = [_FlussoTagliato(righe(descrizione, partenza), TimeoutError("timed out"))]
    monkeypatch.setattr(lichess_board.rete, "apri", lambda *_a, **_k: (risposte.pop(0), None) if risposte else (None, "Connessione non riuscita"))
    coda = queue.Queue()
    lichess_board._spectate_worker("url", None, coda, threading.Event())
    messaggi = []
    while not coda.empty():
        messaggi.append(coda.get())
    assert messaggi[-2:] == [{"tipo": "errore", "motivo": "Connessione non riuscita"}, {"tipo": "fine"}]


# Le partite di uno svizzero (issue 57, tappa 6).


def _svizzera(semimosse=0):
    stato = _stato()
    stato.svizzero = "s1"
    stato.started = True
    stato.white_time = stato.black_time = 1800
    stato.move_history = ["e4"] * semimosse
    return stato


def test_in_uno_svizzero_l_orologio_parte_da_solo(monkeypatch):
    """Gabriele, 23 dicembre 2026: prima della prima mossa l'orologio restava
    fermo a trenta, e alla mossa saltava a ventotto. Scaduti i trentacinque
    secondi Lichess lo fa partire, e adesso scende anche qui."""
    adesso = [1000.0]
    monkeypatch.setattr(lichess_board.time, "time", lambda: adesso[0])
    stato = _svizzera()
    stato.last_clock_sync = adesso[0]
    lichess_board.segna_la_partenza(stato, {"expiration": {"idleMillis": 5000, "millisToMove": 35000}})
    assert stato.get_clocks() == (1800, 1800)
    adesso[0] += 30
    assert stato.get_clocks() == (1800, 1800)
    adesso[0] += 90
    assert stato.get_clocks() == (1710, 1800)
    # Il Bianco muove a orologio gia' partito: Lichess non manda piu' la
    # scadenza, e quello del Nero corre subito.
    stato.white_time = 1710
    lichess_board.ricostruisci_le_mosse(stato, ["e2e4"])
    lichess_board.segna_la_partenza(stato, {"wtime": 1710000})
    adesso[0] += 10
    assert stato.get_clocks() == (1710, 1790)
    # Dopo la prima mossa di tutti e due conta l'ultimo messaggio, come sempre.
    lichess_board.ricostruisci_le_mosse(stato, ["e2e4", "e7e5"])
    stato.black_time, stato.last_clock_sync = 1785, adesso[0]
    adesso[0] += 5
    assert stato.get_clocks() == (1705, 1785)


def test_fuori_dagli_svizzeri_l_orologio_aspetta_le_prime_mosse(monkeypatch):
    adesso = [1000.0]
    monkeypatch.setattr(lichess_board.time, "time", lambda: adesso[0])
    stato = _svizzera()
    stato.svizzero = None
    lichess_board.segna_la_partenza(stato, {"expiration": {"idleMillis": 0, "millisToMove": 35000}})
    adesso[0] += 500
    assert stato.parte_da_solo is None and stato.get_clocks() == (1800, 1800)


def test_il_ciclo_segna_la_partenza_a_ogni_messaggio(monkeypatch):
    """Dal gameFull e dal gameState, col tempo della prima mossa detto per
    quello che e': dopo, la partita non si annulla."""
    nuovo = _stato

    def dello_svizzero():
        stato = nuovo()
        stato.svizzero = "s1"
        return stato

    monkeypatch.setattr(sys.modules[__name__], "_stato", dello_svizzero)
    primo = _partita_intera([], expiration={"idleMillis": 1000, "millisToMove": 36000})
    stato, uscita, _risposta = _gioca_i_messaggi(monkeypatch, [primo])
    assert "Hai 35 secondi per la prima mossa: dopo, parte il tuo orologio." in uscita
    assert 30 < stato.parte_da_solo - time.time() <= 35
    secondo = {"type": "gameState", "moves": "e2e4", "wtime": 600000, "btime": 600000, "status": "started"}
    stato, _uscita, _risposta = _gioca_i_messaggi(monkeypatch, [primo, secondo])
    assert abs(stato.parte_da_solo - time.time()) < 5


def test_in_uno_svizzero_i_comandi_che_non_valgono_non_si_propongono():
    """Lichess risponde che e' andata bene anche a una patta o a un ritiro che
    non valgono: Orologic lo dice prima (piano del 22 dicembre 2026)."""

    def comandi(stato):
        return [chiave for chiave, _riga in lichess_board._comandi_delle_righe(lichess_board._righe_del_gioco(stato))]

    vietati = {"takeback", "notakeback", "claim", "claimdraw", "abort"}
    presto, tardi = _svizzera(59), _svizzera(60)
    assert not vietati & set(comandi(presto)) and not {"draw", "nodraw", ".berserk"} & set(comandi(presto))
    assert {"draw", "nodraw", "resign"} <= set(comandi(tardi)) and not vietati & set(comandi(tardi))
    assert "trenta mosse per parte" in lichess_board.rifiuto_dello_svizzero("draw", presto)
    assert lichess_board.rifiuto_dello_svizzero("draw", tardi) is None
    for comando in vietati:
        assert "svizzero" in lichess_board.rifiuto_dello_svizzero(comando, tardi)
    for comando in ("resign", "nodraw", "e4", ".1"):
        assert lichess_board.rifiuto_dello_svizzero(comando, presto) is None
    normale = _svizzera()
    normale.svizzero = None
    assert vietati | {"draw"} <= set(comandi(normale)) and lichess_board.rifiuto_dello_svizzero("abort", normale) is None


def _gioca_fino_alla_fine(monkeypatch, tasti, mosse, **opzioni):
    """play_game vero, col flusso e l'attesa dei tasti finti: (stato, invii,
    domande, salvate)."""
    from orologic_modules import lichess_eventi

    invii, domande, salvate = [], [], []

    def ciclo(_coda, stato):
        stato.started = True
        if tasti:
            return tasti.pop(0)
        stato.move_history[:] = mosse
        stato.winner = "white"
        return None

    monkeypatch.setattr(lichess_board, "Acusticator", _Registro())
    monkeypatch.setattr(lichess_board, "_play_worker", lambda *_argomenti: None)
    monkeypatch.setattr(lichess_board, "async_play_loop", ciclo)
    monkeypatch.setattr(lichess_board, "invia_e_riferisci", lambda _q, _g, _t, azione, *_a, **_o: invii.append(azione))
    monkeypatch.setattr(lichess_board, "domande_di_fine_partita", lambda *_argomenti: domande.append(True))
    monkeypatch.setattr(lichess_board, "save_lichess_game", lambda stato, esito: salvate.append((len(stato.move_history), esito)))
    monkeypatch.setattr(lichess_eventi, "_stato", dict(lichess_eventi._stato))
    stato = lichess_board.play_game("abcd1234", "token", "prova", **opzioni)
    return stato, invii, domande, salvate


def test_riaprendo_dopo_la_trentesima_mossa_la_patta_e_nella_plancia(monkeypatch):
    """I comandi si davano prima di contare le mosse, e la patta mancava."""
    from orologic_modules import strato

    nuovo, forniti = _stato, []

    def dello_svizzero():
        stato = nuovo()
        stato.svizzero = "s1"
        return stato

    monkeypatch.setattr(sys.modules[__name__], "_stato", dello_svizzero)
    monkeypatch.setattr(strato, "fornisci", lambda _fornitore, comandi=None, esc=None: forniti.append([chiave for chiave, _riga in comandi]))
    avanti = ["g1f3", "g8f6", "f3g1", "f6g8"] * 16
    _gioca_i_messaggi(monkeypatch, [_partita_intera(avanti[:58])])
    assert "draw" not in forniti[-1]
    forniti.clear()
    _gioca_i_messaggi(monkeypatch, [_partita_intera(avanti)])
    assert "draw" in forniti[-1] and "abort" not in forniti[-1]
    # E mentre si gioca arriva alla sessantesima semimossa.
    forniti.clear()
    seguito = {"type": "gameState", "moves": " ".join(avanti[:60]), "wtime": 600000, "btime": 600000, "status": "started"}
    _gioca_i_messaggi(monkeypatch, [_partita_intera(avanti[:59]), seguito])
    assert "draw" not in forniti[-2] and "draw" in forniti[-1]


def test_perso_il_collegamento_la_partita_di_torneo_non_e_finita(monkeypatch, capsys):
    """Senza mosse si leggeva che era terminata, a partita in corso."""

    def cade(_coda, _stato_di_gioco):
        return None

    _gioca_fino_alla_fine(monkeypatch, [], [], svizzero="s1")
    monkeypatch.setattr(lichess_board, "async_play_loop", cade)
    capsys.readouterr()
    stato = lichess_board.play_game("abcd1234", "token", "prova", svizzero="s1", domande=False)
    assert "Partita terminata" not in capsys.readouterr().out
    assert not hasattr(stato, "winner") and not hasattr(stato, "lasciata")


def test_i_comandi_vietati_non_partono(monkeypatch, capsys):
    tasti = ["draw", "takeback", "claim", "abort", "nodraw"]
    stato, invii, _domande, _salvate = _gioca_fino_alla_fine(monkeypatch, tasti, ["e4"] * 20, svizzero="s1", domande=False)
    assert invii == ["draw/no"] and stato.svizzero == "s1"
    assert capsys.readouterr().out.count("In uno svizzero di Lichess") == 4


def test_nei_tornei_si_salvano_anche_le_partite_corte(monkeypatch, capsys):
    """Gabriele, 24 dicembre 2026: una vittoria di sette semimosse nello
    svizzero era andata persa. Fuori dai tornei resta com'era."""
    _stato_finale, _invii, domande, salvate = _gioca_fino_alla_fine(monkeypatch, [], ["e4"] * 7, svizzero="s1", domande=False)
    assert salvate == [(7, "white")] and not domande
    # Le domande sui tempi si rimandano, anche per una partita lunga.
    assert _gioca_fino_alla_fine(monkeypatch, [], ["e4"] * 40, svizzero="s1", domande=False)[2:] == ([], [(40, "white")])
    # Riaperta da sola, le fa come le altre.
    assert _gioca_fino_alla_fine(monkeypatch, [], ["e4"] * 40, svizzero="s1")[2:] == ([True], [(40, "white")])
    capsys.readouterr()
    assert _gioca_fino_alla_fine(monkeypatch, [], ["e4"] * 7)[2:] == ([], [])
    assert _gioca_fino_alla_fine(monkeypatch, [], [], svizzero="s1")[2:] == ([], [])
    assert capsys.readouterr().out.count("Partita terminata con 5 o meno mosse.") == 2
    arena = _svizzera(7)
    arena.svizzero, arena.tournament_id = None, "t1"
    assert lichess_board.si_salva(arena)


def test_i_tempi_vanno_nel_pgn_gia_salvato(monkeypatch):
    """A torneo finito la partita e' gia' salvata: il file si riscrive, non se
    ne aggiunge un altro. Senza rete ci vanno quelli di Orologic."""
    import os

    from orologic_modules import rete
    from orologic_modules.easyfish import pgn_handler

    monkeypatch.setattr(pgn_handler.pyperclip, "copy", lambda _testo: None)
    chieste = []
    pgn = '[Event "Classical swiss"]\n[White "Bianco"]\n[Black "Nero"]\n[WhiteElo "1645"]\n[Result "1-0"]\n\n1. e4 {commento} e5 2. Nf3 Nc6 1-0\n'

    def leggi(indirizzo, token=None):
        chieste.append(indirizzo)
        return pgn.replace("commento", "[%clk 0:29:50]" if "clocks=true" in indirizzo else "prima"), None

    monkeypatch.setattr(rete, "leggi", leggi)
    prima = _pgn_di_adesso()
    stato = _partita_di_dodici_semimosse()
    try:
        lichess_board.save_lichess_game(stato, "white")
        nuovi = _pgn_nuovi(prima)
        assert len(nuovi) == 1 and os.path.samefile(nuovi[0], stato.percorso_pgn)
        assert lichess_board.riscrivi_coi_tempi(stato) == stato.percorso_pgn
        assert _pgn_nuovi(prima) == nuovi and "clocks=false" in chieste[0] and "clocks=true" in chieste[1]
        with open(nuovi[0], encoding="utf-8") as file:
            assert "0:29:50" in file.read()
        monkeypatch.setattr(rete, "leggi", lambda *_a, **_o: (None, "senza rete"))
        # La prima semimossa era di prima di riaprire la partita, e il suo
        # tempo non si sa.
        with open(nuovi[0], "w", encoding="utf-8") as file:
            file.write(pgn.replace("{commento} ", ""))
        stato.move_times, stato.clocks_history = [0.0, *[5.0] * 3], [0.0, *[1795.0] * 3]
        lichess_board.riscrivi_coi_tempi(stato)
        assert _pgn_nuovi(prima) == nuovi
        with open(nuovi[0], encoding="utf-8") as file:
            testo = file.read()
        # I tag di Lichess restano, e la mossa senza tempo non ne ha uno falso.
        assert "Classical swiss" in testo and '[WhiteElo "1645"]' in testo
        assert testo.count("0:29:55") == 3 and "0:00:00" not in testo
        # Senza il file si torna alla ricostruzione.
        os.remove(nuovi[0])
        lichess_board.riscrivi_coi_tempi(stato)
        with open(nuovi[0], encoding="utf-8") as file:
            assert "6. Re1" in file.read()
    finally:
        for percorso in _pgn_nuovi(prima):
            os.remove(percorso)


def test_un_rifiuto_di_lichess_si_distingue_dalla_rete_caduta(monkeypatch):
    """L'attesa di uno svizzero riapre da sola la seconda, e non la prima."""
    from orologic_modules import rete

    for errore, atteso in ((rete.ErroreDiRete("no", 400), True), (rete.ErroreDiRete("giu'", 503), False), ("senza rete", False)):
        stato, _uscita, _risposta = _gioca_i_messaggi(monkeypatch, [{"type": "error", "error": errore}])
        assert stato.rifiutata is atteso
