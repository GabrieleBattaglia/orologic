# Orologic, prove del salvataggio d'emergenza delle partite (rilievo R107
# della verifica della revisione 2).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Le partite aperte si salvano chiudendo Orologic, su un errore del nucleo,
e quando la finestra esce col nucleo fermo: qui la partita contro il motore
e il registro dello strato. Le altre partite hanno le loro prove in
test_arbitraggio, test_easyfish_salvataggio e test_lichess_mosse. I PGN si
scrivono davvero, nella cartella pgn delle prove, e si tolgono."""

import os

import chess
import pytest

from orologic_modules import config, gioca, strato
from orologic_modules.easyfish import game_mode


def _pgn_di_adesso():
    cartella = config.percorso_salvataggio("pgn")
    return set(os.listdir(cartella)) if os.path.isdir(cartella) else set()


def _pgn_nuovi(prima):
    cartella = config.percorso_salvataggio("pgn")
    return [os.path.join(cartella, nome) for nome in sorted(_pgn_di_adesso() - prima)]


@pytest.mark.parametrize("guasto", [KeyboardInterrupt, RuntimeError])
def test_la_partita_contro_il_motore_interrotta_si_salva(monkeypatch, guasto):
    """La partita contro il motore, chiusa a meta' o caduta per un errore,
    si perdeva."""
    monkeypatch.setattr(gioca, "_motore_pronto", object)
    monkeypatch.setattr(gioca, "nome_utente", lambda chiedi=True: "Prova")
    monkeypatch.setattr(gioca, "enter_escape", lambda _domanda: True)
    monkeypatch.setattr(gioca.chess960_utils, "verifica_motore_chess960", lambda *_argomenti: None)

    def interrotta(partita, _motore, sharing_window=None, carriera=False, al_via=None):
        partita.add_line([chess.Move.from_uci(mossa) for mossa in ("e2e4", "e7e5")])
        raise guasto

    monkeypatch.setattr(game_mode, "StartEngineGame", interrotta)
    prima = _pgn_di_adesso()
    try:
        with pytest.raises(guasto):
            gioca.libero()
        nuovi = _pgn_nuovi(prima)
        assert len(nuovi) == 1 and "interrotta" in os.path.basename(nuovi[0])
        with open(nuovi[0], encoding="utf-8") as file:
            assert "1. e4 e5" in file.read()
    finally:
        for percorso in _pgn_nuovi(prima):
            os.remove(percorso)


def test_il_registro_chiama_le_partite_aperte_una_volta():
    """Il registro dello strato: la finestra chiama i salvataggi delle
    partite aperte, dall'ultima; uscite dalla zona non ci sono piu', e un
    salvataggio che cade non ferma gli altri."""
    chiamati = []

    def guasto():
        chiamati.append("guasto")
        raise OSError("disco pieno")

    with strato.salvataggio_d_emergenza(lambda: chiamati.append("prima")), strato.salvataggio_d_emergenza(guasto):
        strato.salva_le_partite_aperte()
    assert chiamati == ["guasto", "prima"]
    strato.salva_le_partite_aperte()
    assert chiamati == ["guasto", "prima"]


# R157: i difetti del salvataggio d'emergenza trovati dalla seconda verifica.


def _gioca_a_meta(monkeypatch, guasto=KeyboardInterrupt):
    """La partita contro il motore di gioca.libero, col motore finto e una
    StartEngineGame che dice il colore come quella vera, poi si interrompe."""
    from orologic_modules import engine

    monkeypatch.setattr(gioca, "_motore_pronto", object)
    monkeypatch.setattr(gioca, "nome_utente", lambda chiedi=True: "Prova")
    monkeypatch.setattr(gioca, "enter_escape", lambda _domanda: True)
    monkeypatch.setattr(gioca.chess960_utils, "verifica_motore_chess960", lambda *_argomenti: None)
    monkeypatch.setattr(engine, "ENGINE_NAME", "Finto 1")

    def interrotta(partita, _motore, sharing_window=None, carriera=False, al_via=None):
        stato = game_mode.EasyfishGameState()
        stato.human_color = chess.BLACK
        if al_via is not None:
            al_via(stato)
        partita.add_line([chess.Move.from_uci(mossa) for mossa in ("e2e4", "e7e5")])
        raise guasto

    monkeypatch.setattr(game_mode, "StartEngineGame", interrotta)


def test_il_file_d_emergenza_contro_il_motore_ha_i_nomi_dei_due_lati(monkeypatch):
    """R157: finche' la partita contro il motore non era finita, White e
    Black portavano tutti e due il nome dell'utente, e il file d'emergenza
    usciva senza il nome del motore e senza i colori."""
    _gioca_a_meta(monkeypatch)
    prima = _pgn_di_adesso()
    try:
        with pytest.raises(KeyboardInterrupt):
            gioca.libero()
        nuovi = _pgn_nuovi(prima)
        assert len(nuovi) == 1 and os.path.basename(nuovi[0]).startswith("Finto 1-Prova-interrotta")
        with open(nuovi[0], encoding="utf-8") as file:
            testo = file.read()
        assert '[White "Finto 1"]' in testo and '[Black "Prova"]' in testo
    finally:
        for percorso in _pgn_nuovi(prima):
            os.remove(percorso)


def test_alt_f4_al_prompt_della_partita_contro_il_motore_sale(monkeypatch):
    """R157: Alt+F4 al prompt dell'umano, cioe' l'interruzione, finiva la
    partita come le altre, e si salvava col nome normale, senza interrotta,
    contro il manuale. Ora StartEngineGame dice il colore appena scelto e
    lascia salire l'interruzione al salvataggio d'emergenza."""

    class Motore:
        def __init__(self):
            self.id = {"name": "Finto"}

        def configure(self, _opzioni):
            pass

    def prompt(*_argomenti, **_opzioni):
        raise KeyboardInterrupt

    monkeypatch.setattr(game_mode, "menu", lambda *_argomenti, **_opzioni: "3")
    monkeypatch.setattr(game_mode, "dgt", lambda *_argomenti, **_opzioni: 2.0)
    monkeypatch.setattr(game_mode, "enter_escape", lambda *_argomenti: True)
    monkeypatch.setattr(game_mode, "_prepara_la_forza", lambda *_argomenti: None)
    monkeypatch.setattr(game_mode.orologio, "avvia", lambda _stato: None)
    monkeypatch.setattr(game_mode, "_attendi_mossa", prompt)
    visti = []
    import chess.pgn

    with pytest.raises(KeyboardInterrupt):
        game_mode.StartEngineGame(chess.pgn.Game(), Motore(), al_via=visti.append)
    assert len(visti) == 1 and visti[0].human_color == chess.WHITE


def _partita_abbandonata(monkeypatch, carriera, declassa):
    """Una partita contro un motore finto, abbandonata alla prima mossa;
    declassa toglie a_punteggio come fa _riavviato col motore rinato senza
    l'Elo. Restituisce le forze ricordate per le partite libere e lo stato
    di engine.PARTITA_IN_CORSO durante e dopo la partita."""
    import chess.pgn

    from orologic_modules import engine
    from orologic_modules.easyfish import punteggio_motore

    class Motore:
        def __init__(self):
            self.id = {"name": "Finto"}

        def configure(self, _opzioni):
            pass

    durante = []

    def prompt(game_state, *_argomenti, **_opzioni):
        durante.append(engine.PARTITA_IN_CORSO.get("stato") is game_state)
        if declassa:
            game_state.a_punteggio = False
        return "."

    ricordate = []
    monkeypatch.setattr(game_mode, "menu", lambda *_argomenti, **_opzioni: "3")
    monkeypatch.setattr(game_mode, "dgt", lambda *_argomenti, **_opzioni: 2.0)
    monkeypatch.setattr(game_mode, "enter_escape", lambda *_argomenti: True)
    monkeypatch.setattr(game_mode, "_prepara_la_forza", lambda *_argomenti: None)
    monkeypatch.setattr(game_mode.orologio, "avvia", lambda _stato: None)
    monkeypatch.setattr(game_mode, "_attendi_mossa", prompt)
    monkeypatch.setattr(game_mode, "_aggiorna_punteggio", lambda *_argomenti: None)
    monkeypatch.setattr(game_mode.statistiche_motore, "registra", lambda *_argomenti, **_opzioni: None)
    monkeypatch.setattr(punteggio_motore, "ricorda_forza", ricordate.append)
    game_mode.StartEngineGame(chess.pgn.Game(), Motore(), carriera=carriera)
    return ricordate, durante, engine.PARTITA_IN_CORSO.get("stato")


def test_la_partita_di_carriera_declassata_non_cambia_la_forza_libera(monkeypatch):
    """R210: una partita nata in carriera, declassata dal motore rinato
    senza l'Elo, salvava a fine partita la forza della configurazione come
    forza dell'ultima partita libera. Le partite libere la ricordano come
    prima. E StartEngineGame si registra per il riavvio durante la partita,
    e si toglie dopo (R174, R226)."""
    ricordate, durante, dopo = _partita_abbandonata(monkeypatch, carriera=True, declassa=True)
    assert ricordate == []
    assert durante == [True] and dopo is None
    ricordate, _durante, _dopo = _partita_abbandonata(monkeypatch, carriera=False, declassa=False)
    assert len(ricordate) == 1


def test_easyfish_non_salva_due_volte_la_stessa_partita(monkeypatch):
    """R157: il salvataggio d'emergenza di Easyfish poteva scrivere due
    volte, se il nucleo tornava in testa al ciclo dopo il primo."""
    import chess.pgn

    from orologic_modules.easyfish import easyfish_app

    salvate = []
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda game: salvate.append(game) or True)
    monkeypatch.setattr(easyfish_app, "_APERTA", {"game": None, "modificata": False, "testo": None, "salvata": None})
    partita = chess.pgn.Game()
    partita.add_line([chess.Move.from_uci("e2e4")])
    easyfish_app._ricorda_la_partita_aperta(partita, True)
    easyfish_app._salva_la_partita_aperta()
    easyfish_app._ricorda_la_partita_aperta(partita, True)
    easyfish_app._salva_la_partita_aperta()
    assert salvate == [partita]


def test_la_bandiera_del_salvato_si_mette_solo_a_salvataggio_riuscito(monkeypatch):
    """R157: la bandiera di salvato si metteva prima di scrivere: se la
    scrittura falliva, la volta dopo non si riprovava piu'."""
    import types

    import chess.pgn

    from orologic_modules import game_flow

    esiti = [None, "C:/salvata.pgn"]
    tentativi = []
    monkeypatch.setattr(game_flow, "salva_la_partita_interrotta", lambda partita: tentativi.append(partita) or esiti.pop(0))
    stato = types.SimpleNamespace(move_history=["e4"], pgn_game=chess.pgn.Game())
    game_flow._salvataggio_d_emergenza(stato)
    game_flow._salvataggio_d_emergenza(stato)
    game_flow._salvataggio_d_emergenza(stato)
    assert len(tentativi) == 2
    esiti[:] = [None, "C:/salvata.pgn"]
    tentativi.clear()
    partita = chess.pgn.Game()
    partita.add_line([chess.Move.from_uci("e2e4")])
    emergenza = gioca._Emergenza(partita, lambda _stato: None)
    emergenza()
    emergenza()
    emergenza()
    assert len(tentativi) == 2


def test_un_salvataggio_interrotto_non_ferma_gli_altri(capsys):
    """R157: il registro dello strato prendeva solo Exception: una seconda
    interruzione durante un salvataggio fermava anche gli altri."""
    chiamati = []

    def interrotto():
        chiamati.append("interrotto")
        raise KeyboardInterrupt

    with strato.salvataggio_d_emergenza(lambda: chiamati.append("prima")), strato.salvataggio_d_emergenza(interrotto):
        strato.salva_le_partite_aperte()
    assert chiamati == ["interrotto", "prima"]


def test_l_uscita_col_nucleo_fermo_non_aspetta_per_sempre(monkeypatch):
    """R157: uscendo col nucleo fermo non c'era un limite di tempo prima di
    os._exit: un salvataggio fermo, per esempio su un disco di rete, teneva
    vivo il processo."""
    import threading
    import time

    from orologic_modules import finestra

    uscite = []
    monkeypatch.setattr(finestra.os, "_exit", uscite.append)
    monkeypatch.setattr(finestra, "TEMPO_DEI_SALVATAGGI", 0.3)
    libero = threading.Event()
    with strato.salvataggio_d_emergenza(lambda: libero.wait(3)):
        inizio = time.monotonic()
        finestra.Finestra._esci_col_nucleo_fermo()
        durata = time.monotonic() - inizio
    libero.set()
    # Il filo dei salvataggi finisce qui, e non nella prova dopo: chiude il
    # motore per l'uscita, e da li' il motore non si riavvia piu' (R158).
    for filo in threading.enumerate():
        if filo.name == "salvataggi dell'uscita":
            filo.join(5)
    assert uscite == [0] and durata < 1.5, durata


def test_alla_fine_della_sessione_di_windows_le_partite_si_salvano():
    """R157: la finestra non guardava la chiusura della sessione di Windows,
    e li', col nucleo fermo, le partite aperte non si salvavano."""
    from orologic_modules import finestra

    chiamati = []

    class Evento:
        def Skip(self):
            chiamati.append("skip")

    with strato.salvataggio_d_emergenza(lambda: chiamati.append("salvata")):
        finestra._fine_della_sessione(Evento())
    assert chiamati == ["salvata", "skip"]


def test_un_salvataggio_fermo_all_uscita_non_ferma_gli_altri_ne_il_motore(monkeypatch):
    """R174: all'uscita col nucleo fermo, i salvataggi d'emergenza e la
    chiusura del motore stavano in fila in un filo solo, e se il primo si
    fermava si usciva senza gli altri. Ora ognuno ha il suo filo, e tutti
    hanno lo stesso tempo."""
    import threading

    from orologic_modules import engine, finestra

    uscite = []
    chiusure = []
    salvate = []
    # Lo stato al momento dell'uscita: dopo, il salvataggio fermo si libera.
    monkeypatch.setattr(finestra.os, "_exit", lambda codice: uscite.append((codice, list(salvate), list(chiusure))))
    monkeypatch.setattr(finestra, "TEMPO_DEI_SALVATAGGI", 0.5)
    monkeypatch.setattr(engine, "chiudi_per_uscire", lambda: chiusure.append(True))
    libero = threading.Event()
    with strato.salvataggio_d_emergenza(lambda: salvate.append("seconda")), strato.salvataggio_d_emergenza(lambda: libero.wait(3)):
        finestra.Finestra._esci_col_nucleo_fermo()
    libero.set()
    for filo in threading.enumerate():
        if filo.name == "salvataggi dell'uscita":
            filo.join(5)
    assert uscite == [(0, ["seconda"], [True])]


def test_la_fine_della_sessione_e_legata_all_applicazione(finestra):
    """R157, con R179: la prova di prima chiamava a mano la funzione della
    fine della sessione, e non provava il legame. Qui il legame che prepara
    mette sull'applicazione: Unbind dice se c'era, e lo si rimette. L'evento
    vero non si manda: dopo il gestore wx chiuderebbe le finestre della
    prova, e Orologic uscirebbe portandosi via le prove."""
    import wx

    from orologic_modules import finestra as modulo_finestra

    applicazione = wx.GetApp()
    try:
        assert applicazione.Unbind(wx.EVT_END_SESSION, handler=modulo_finestra._fine_della_sessione)
    finally:
        applicazione.Bind(wx.EVT_END_SESSION, modulo_finestra._fine_della_sessione)
