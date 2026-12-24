# Orologic, prove del motore che muore durante l'analisi (rilievo R41 della
# revisione 2, 26 novembre 2026).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Motori finti: uno morto, che solleva EngineTerminatedError, e uno buono,
che risponde. interroga riavvia il motore una volta e lo dice."""

import chess
import chess.engine
import pytest

from orologic_modules import engine


class Morto:
    def analyse(self, *a, **k):
        raise chess.engine.EngineTerminatedError("engine process died unexpectedly")

    def quit(self):
        pass


class Buono:
    def __init__(self):
        self.id = {"name": "Buono"}

    def analyse(self, board, limit, **k):
        return [{"score": chess.engine.PovScore(chess.engine.Cp(20), chess.WHITE), "pv": [chess.Move.from_uci("e2e4")]}]

    def quit(self):
        pass


@pytest.fixture
def motore(monkeypatch):
    monkeypatch.setattr(engine, "ENGINE", Morto())
    engine.cache_analysis.clear()
    yield
    engine.cache_analysis.clear()


def test_il_motore_morto_riparte_una_volta(motore, monkeypatch, capsys):
    def riavvia():
        engine.ENGINE = Buono()
        return True

    monkeypatch.setattr(engine, "InitEngine", riavvia)
    risultato = engine.interroga(chess.Board(), chess.engine.Limit(time=0.1), multipv=1)
    assert risultato[0]["pv"] == [chess.Move.from_uci("e2e4")]
    assert "Il motore si e' fermato: lo riavvio." in capsys.readouterr().out
    # Easyfish, col motore vivo, vede il motore nuovo.
    assert engine.MOTORE and engine.MOTORE.id == {"name": "Buono"}


def test_il_motore_che_non_riparte_si_dice_e_non_fa_cadere(motore, monkeypatch, capsys):
    monkeypatch.setattr(engine, "InitEngine", lambda: False)
    assert engine._analizza_con_cache(chess.Board(), 1) is None
    assert engine.ENGINE is None and not engine.MOTORE
    assert "Il motore non riparte: niente analisi." in capsys.readouterr().out
    assert engine.CalculateBest(chess.Board()) is None


# R49: la configurazione del motore.


class Finto:
    def __init__(self):
        self.id = {"name": "Finto"}
        self.chiuso = False

    def quit(self):
        self.chiuso = True


@pytest.fixture
def motore_finto(impostazioni_rimesse, monkeypatch, tmp_path):
    import os

    from orologic_modules import config

    cartella = config.percorso_salvataggio("motore_di_prova")
    os.makedirs(cartella, exist_ok=True)
    open(os.path.join(cartella, "finto.exe"), "wb").close()
    aperti = []
    monkeypatch.setattr(engine.chess.engine.SimpleEngine, "popen_uci", lambda percorso, **k: aperti.append((percorso, Finto())) or aperti[-1][1])
    monkeypatch.setattr(engine, "SearchForEngine", lambda: (cartella, "finto.exe", False))
    monkeypatch.setattr(engine, "ENGINE", None)
    yield aperti
    engine.CloseEngine()


def test_il_motore_spostato_si_dice_e_si_cerca(motore_finto, monkeypatch, capsys):
    from orologic_modules import storage

    monkeypatch.setattr(engine, "_configura_opzioni", lambda cfg: None)
    storage.UpdateEngine({"engine_path": "Z:/non/esiste/stockfish.exe", "engine_is_relative": False})
    assert engine.InitEngine()
    assert "Il motore configurato non si trova piu'" in capsys.readouterr().out
    cfg = storage.LoadEngine()
    # Sta nella cartella di Orologic: si salva relativo.
    assert cfg["engine_is_relative"] is True and cfg["engine_path"].endswith("finto.exe")


def test_il_primo_motore_trovato_si_salva(motore_finto, monkeypatch):
    import os

    from orologic_modules import storage

    monkeypatch.setattr(engine, "_configura_opzioni", lambda cfg: None)
    if os.path.exists(storage.file_del_motore()):
        os.remove(storage.file_del_motore())
    assert storage.LoadEngine() == {}
    assert engine.InitEngine()
    cfg = storage.LoadEngine()
    assert cfg["engine_path"].endswith("finto.exe") and (cfg["hash_size"], cfg["num_cores"]) == (128, 1)


def test_la_configurazione_fallita_chiude_il_motore(motore_finto, monkeypatch):
    def guasta(_cfg):
        raise chess.engine.EngineError("opzione rifiutata")

    monkeypatch.setattr(engine, "_configura_opzioni", guasta)
    assert not engine.InitEngine()
    assert engine.ENGINE is None
    assert motore_finto[-1][1].chiuso


# R55: il segno del matto.


def test_il_matto_subito_ha_il_segno(monkeypatch):
    from orologic_modules import board_utils
    from orologic_modules.easyfish import posizione

    scacchiera = chess.Board()
    linea = [{"score": chess.engine.PovScore(chess.engine.Mate(-3), chess.WHITE), "pv": [chess.Move.from_uci("e2e4")]}]
    assert "-M3" in posizione.righe_dell_analisi(scacchiera, linea)[0]
    linea[0]["score"] = chess.engine.PovScore(chess.engine.Mate(2), chess.WHITE)
    riga = posizione.righe_dell_analisi(scacchiera, linea)[0]
    assert "M2" in riga and "-M2" not in riga
    assert board_utils.testo_del_matto(-1) == "-M1"
    # La linea migliore del motore dice chi da' matto, come l'analisi
    # automatica (9.9.3): prima Matto subito in 3.
    monkeypatch.setattr(engine, "Acusticator", lambda *a, **k: None)
    monkeypatch.setattr(engine, "_analizza_con_cache", lambda board, linee: [{"score": chess.engine.PovScore(chess.engine.Mate(-3), chess.WHITE), "pv": [chess.Move.from_uci("e2e4")]}])
    assert engine.CalculateBest(scacchiera, as_san=True)[0].startswith("Il Nero dà matto in 3")


class MortoInPartita:
    """Un motore morto durante una partita: ping, play e id cadono."""

    def __init__(self):
        self.options = {"UCI_Elo": None}

    def ping(self):
        raise chess.engine.EngineTerminatedError("engine process died unexpectedly")

    def play(self, *a, **k):
        raise chess.engine.EngineTerminatedError("engine process died unexpectedly")

    @property
    def id(self):
        raise chess.engine.EngineTerminatedError("engine process died unexpectedly")

    def quit(self):
        pass


class BuonoInPartita:
    def __init__(self):
        self.id = {"name": "Buono"}
        self.options = {"UCI_Elo": None, "UCI_LimitStrength": None}
        self.configurazioni = []

    def ping(self):
        pass

    def configure(self, opzioni):
        self.configurazioni.append(dict(opzioni))

    def play(self, board, limit, **k):
        return chess.engine.PlayResult(next(iter(board.legal_moves)), None)

    def quit(self):
        pass


def test_la_partita_dopo_una_morte_del_motore_lo_riavvia(monkeypatch):
    """R111: se il motore moriva in partita usciva Errore motore, ma ENGINE
    restava non nullo, e alla partita dopo la proprieta' id faceva cadere il
    nucleo, finche' non si riavviava Orologic."""
    from orologic_modules import gioca

    buono = BuonoInPartita()
    monkeypatch.setattr(engine, "ENGINE", MortoInPartita())
    monkeypatch.setattr(engine, "CloseEngine", lambda: None)

    def avvia():
        engine.ENGINE = buono
        return True

    monkeypatch.setattr(engine, "InitEngine", avvia)
    assert not engine.motore_vivo()
    motore = gioca._motore_pronto()
    assert motore and engine.ENGINE is buono
    assert motore.id == {"name": "Buono"}



class SordoAlQuit:
    """Un motore che non risponde a quit: close lo chiude comunque."""

    def __init__(self):
        self.chiuso = False

    def quit(self):
        raise TimeoutError("il motore non risponde")

    def close(self):
        self.chiuso = True


def test_dopo_un_quit_fallito_il_motore_si_chiude_comunque(monkeypatch):
    """R131: CloseEngine non chiamava close dopo un quit fallito, e un motore
    che non rispondeva teneva il processo e poteva restare orfano."""
    sordo = SordoAlQuit()
    monkeypatch.setattr(engine, "ENGINE", sordo)
    engine.CloseEngine()
    assert sordo.chiuso and engine.ENGINE is None


class Lento(Morto):
    """Un motore vivo che non risponde."""

    def analyse(self, *a, **k):
        raise TimeoutError("nessuna risposta")


def test_il_motore_che_non_risponde_si_riavvia_e_tiene_tempo_e_linee(motore, monkeypatch):
    """R131: il TimeoutError del motore vivo che non risponde non lo
    prendeva nessuno, e il riavvio dentro interroga rimetteva tempo
    d'analisi e linee ai predefiniti."""
    monkeypatch.setattr(engine, "ENGINE", Lento())
    monkeypatch.setattr(engine, "analysis_time", 7)
    monkeypatch.setattr(engine, "multipv", 4)

    def avvia():
        engine.ENGINE = Buono()
        engine.analysis_time, engine.multipv = 2, 1
        return True

    monkeypatch.setattr(engine, "InitEngine", avvia)
    assert engine.interroga(chess.Board(), chess.engine.Limit(time=0.1))
    assert (engine.analysis_time, engine.multipv) == (7, 4)
    # Se non riparte, l'analisi in cache non cade.
    monkeypatch.setattr(engine, "ENGINE", Lento())
    monkeypatch.setattr(engine, "InitEngine", lambda: False)
    engine.cache_analysis.clear()
    assert engine._analizza_con_cache(chess.Board(), 1) is None


def test_il_motore_mancante_si_dice_una_volta(monkeypatch, capsys):
    """R131: se il motore configurato era sparito, le due righe tornavano a
    ogni avvio del motore."""
    from orologic_modules import storage

    monkeypatch.setattr(storage, "LoadEngine", lambda: {"engine_path": "C:/non/c/e/stockfish.exe", "engine_is_relative": False})
    monkeypatch.setattr(engine, "SearchForEngine", lambda: (None, None, None))
    monkeypatch.setattr(engine, "_MOTORI_MANCANTI_DETTI", set())
    monkeypatch.setattr(engine, "ENGINE", None)
    assert not engine.InitEngine()
    assert not engine.InitEngine()
    uscita = capsys.readouterr().out
    assert uscita.count("non si trova piu'") == 1 and uscita.count("Nessun motore trovato") == 1


# R148: la forza della partita dopo il riavvio, con InitEngine vera.


def _motori_che_muoiono(monkeypatch):
    """Motori finti aperti al posto di popen_uci, con le opzioni della
    forza: ognuno segna come lo si configura, e il primo che nasce muore
    alla prima mossa o alla prima analisi. Restituisce l'elenco dei nati."""
    import os

    from orologic_modules import config, storage

    nati = []

    class Motore:
        def __init__(self):
            self.id = {"name": "Finto"}
            self.options = dict.fromkeys(("Hash", "Threads", "Skill Level", "Move Overhead", "UCI_LimitStrength", "UCI_Elo"))
            self.configurazioni = {}
            self.morto = not nati
            nati.append(self)

        def configure(self, opzioni):
            self.configurazioni.update(opzioni)

        def _vivo(self):
            if self.morto:
                raise chess.engine.EngineTerminatedError("engine process died unexpectedly")

        def play(self, _board, _limit, **_opzioni):
            self._vivo()
            return chess.engine.PlayResult(chess.Move.from_uci("e2e4"), None)

        def analyse(self, _board, _limit, **_opzioni):
            self._vivo()
            return [{"score": chess.engine.PovScore(chess.engine.Cp(0), chess.WHITE), "pv": [chess.Move.from_uci("e2e4")]}]

        def analysis(self, _board, _limit, multipv=1):
            # Quella del navigatore: il motore morto la rifiuta subito.
            self._vivo()
            return _CorsaBuona()

        def quit(self):
            pass

        def close(self):
            pass

    cartella = config.percorso_salvataggio("motore_di_prova")
    os.makedirs(cartella, exist_ok=True)
    open(os.path.join(cartella, "finto.exe"), "wb").close()
    monkeypatch.setattr(engine.chess.engine.SimpleEngine, "popen_uci", lambda _percorso, **_opzioni: Motore())
    monkeypatch.setattr(engine, "ENGINE", None)
    monkeypatch.setattr(engine, "forza", dict(engine.forza))
    storage.UpdateEngine({"engine_path": os.path.join(cartella, "finto.exe"), "engine_is_relative": False, "skill_level": 20})
    return nati


@pytest.mark.parametrize("come", ["mossa", "analisi"])
def test_il_motore_riavviato_tiene_la_forza_della_partita(impostazioni_rimesse, monkeypatch, come):
    """R148: il motore riavviato a meta' partita teneva tempo d'analisi e
    linee, ma non la forza: InitEngine la riportava al livello della
    configurazione, e chi doveva rimetterla la leggeva dopo. In carriera a
    Elo 1500 il motore rinato giocava a piena forza senza dirlo. Lo stesso
    per il riavvio dentro interroga. La prova di prima sostituiva InitEngine
    con una funzione che non azzerava."""
    import types

    from orologic_modules.easyfish import game_mode

    nati = _motori_che_muoiono(monkeypatch)
    # Il riavvio rimette la forza solo a partita in corso (R174).
    monkeypatch.setattr(engine, "PARTITA_IN_CORSO", {"stato": types.SimpleNamespace(a_punteggio=True)})
    try:
        assert engine.InitEngine()
        partita = {"tipo": "elo", "valore": 1500, "profondita": None}
        assert game_mode.applica_forza(engine.ENGINE, partita)
        if come == "mossa":
            assert engine.gioca_la_mossa(chess.Board(), chess.engine.Limit(time=0.1)).move == chess.Move.from_uci("e2e4")
        else:
            assert engine.interroga(chess.Board(), chess.engine.Limit(time=0.1), multipv=1)[0]["pv"] == [chess.Move.from_uci("e2e4")]
        assert len(nati) == 2
        assert nati[1].configurazioni.get("UCI_LimitStrength") is True and nati[1].configurazioni.get("UCI_Elo") == 1500
        assert engine.forza == partita
    finally:
        engine.CloseEngine()


# R158: il motore, dalla seconda verifica.


class _CorsaCheMuore:
    """L'analisi di un motore che muore a meta': wait solleva."""

    multipv = ()

    def __enter__(self):
        return self

    def __exit__(self, *_errore):
        return False

    def wait(self):
        raise chess.engine.EngineTerminatedError("engine process died unexpectedly")

    def stop(self):
        pass


class _CorsaBuona(_CorsaCheMuore):
    def __init__(self):
        self.multipv = [{"score": chess.engine.PovScore(chess.engine.Cp(20), chess.WHITE), "pv": [chess.Move.from_uci("e2e4")]}]

    def wait(self):
        pass


def test_l_analisi_vera_del_navigatore_riavvia_il_motore_morto(impostazioni_rimesse, monkeypatch):
    """R158, con R179: la prova qui sotto sostituiva il riavvio del motore
    e chiamava il motore del navigatore da sola. Qui l'analisi del
    navigatore, quella che il dialogo lancia, col riavvio vero e InitEngine
    vera: il primo motore e' morto, il secondo risponde."""
    import threading

    from orologic_modules import finestra_navigatore

    nati = _motori_che_muoiono(monkeypatch)
    try:
        assert engine.InitEngine()
        righe, _verbosa, _inizio = finestra_navigatore.analizza(chess.Board(), ferma=threading.Event())
        assert len(nati) == 2
        assert any("1. e4" in riga or "e4" in riga for riga in righe), righe
        assert not any(riga.startswith("Analisi fallita") for riga in righe)
    finally:
        engine.CloseEngine()


def test_l_analisi_del_navigatore_riavvia_il_motore_morto(monkeypatch):
    """R158: l'analisi del navigatore saltava interroga: col motore morto a
    meta' il filo d'appoggio cadeva in silenzio, e Analisi in corso restava
    appesa. Ora il motore si riavvia una volta, come in interroga."""
    import threading

    from orologic_modules import finestra_navigatore

    class Motore:
        def __init__(self, corsa):
            self.corsa = corsa
            self.id = {"name": "Finto"}
            self.options = {}

        def analysis(self, _board, _limit, multipv=1):
            return self.corsa

    monkeypatch.setattr(engine, "ENGINE", Motore(_CorsaCheMuore()))

    def riavvia():
        engine.ENGINE = Motore(_CorsaBuona())
        return True

    monkeypatch.setattr(engine, "_riavviato", riavvia)
    ferma = threading.Event()
    esiti = []
    filo = threading.Thread(target=lambda: esiti.append(finestra_navigatore.analisi_fermabile(ferma).analyse(chess.Board(), chess.engine.Limit(time=0.1))), daemon=True)
    filo.start()
    filo.join(5)
    ferma.set()
    assert esiti and esiti[0][0]["pv"] == [chess.Move.from_uci("e2e4")]


def test_uscendo_il_motore_non_si_riavvia_e_se_resta_si_termina(monkeypatch, tmp_path):
    """R158: _riavviato non sapeva che Orologic stava chiudendo, e poteva
    far nascere un motore nuovo dopo CloseEngine; e os._exit arrivava subito
    dopo una close che SimpleEngine fa piu' tardi, in un altro filo, cosi' un
    motore che ignora quit restava acceso. Qui il motore e' un processo
    vero, che risponde a uci e isready e ignora quit e la fine dell'ingresso;
    con l'attesa di SimpleEngine, quit lo aspetterebbe dieci secondi."""
    import contextlib
    import sys
    import time

    script = tmp_path / "motore_sordo.py"
    script.write_text(
        "import sys\nimport time\n"
        "for riga in sys.stdin:\n"
        "    comando = riga.strip()\n"
        "    if comando == 'uci':\n"
        "        print('id name Sordo', flush=True)\n"
        "        print('uciok', flush=True)\n"
        "    elif comando == 'isready':\n"
        "        print('readyok', flush=True)\n"
        "time.sleep(30)\n",
        encoding="utf-8",
    )
    motore = chess.engine.SimpleEngine.popen_uci([sys.executable, "-B", str(script)], timeout=20)
    try:
        monkeypatch.setattr(engine, "ENGINE", motore)
        monkeypatch.setattr(engine, "_IN_USCITA", type(engine._IN_USCITA)())
        inizio = time.monotonic()
        engine.chiudi_per_uscire(attesa=0.5)
        assert motore.returncode.done() and time.monotonic() - inizio < 4
        riavvii = []
        monkeypatch.setattr(engine, "InitEngine", lambda: riavvii.append(True) or True)
        assert engine._riavviato() is False and riavvii == []
    finally:
        motore.close()
        with contextlib.suppress(Exception):
            motore.transport.kill()


def test_id_e_opzioni_di_un_motore_morto_non_fanno_cadere(monkeypatch):
    """R158: punti di gioca, engine e game_mode leggevano ancora id e
    opzioni del motore senza protezione, e un motore morto, o assente,
    faceva cadere la partita."""
    from orologic_modules import gioca
    from orologic_modules.easyfish import game_mode

    class Morto:
        @property
        def options(self):
            raise chess.engine.EngineTerminatedError("engine process died unexpectedly")

        @property
        def id(self):
            raise chess.engine.EngineTerminatedError("engine process died unexpectedly")

    morto = Morto()
    assert engine.opzioni_del_motore(morto) == {} and engine.identita_del_motore(morto) == {}
    monkeypatch.setattr(engine, "ENGINE", morto)
    assert gioca._limiti_del_motore() == (1320, 3190)
    assert engine._dati_motore()["name"]
    stato = game_mode.EasyfishGameState()
    stato.human_color = chess.WHITE
    game_mode._nomi_dei_contendenti(stato, chess.pgn.Game(), morto)
    assert stato.black_player


def test_nelle_linee_il_matto_e_i_centesimi_hanno_lo_stesso_segno():
    """R158, con la scelta di Gabriele del 27 novembre 2026: nell'ispezione
    delle linee il matto aveva il segno dal lato di chi muove e i centesimi
    dal lato del Bianco, -M3 accanto a 3.00. Ora tutti e due dal lato del
    Bianco: M3 e' il matto del Bianco, -M3 quello del Nero."""
    nero_da_matto = chess.engine.PovScore(chess.engine.Mate(3), chess.BLACK)
    assert engine._valutazione_della_linea(nero_da_matto) == "-M3"
    assert engine._valutazione_della_linea(chess.engine.PovScore(chess.engine.Cp(300), chess.BLACK)) == "-3.00"
    assert engine._valutazione_della_linea(chess.engine.PovScore(chess.engine.Mate(2), chess.WHITE)) == "M2"
    assert engine._valutazione_della_linea(None) == "0.00"


# R174: il motore, dalla terza verifica.


def test_il_motore_morto_da_fermo_riparte_alla_forza_della_configurazione(impostazioni_rimesse, monkeypatch):
    """R174: se il motore moriva da fermo dopo una partita a forza ridotta,
    il riavvio gli rimetteva la forza della partita, ed Easyfish e le
    analisi lavoravano con un motore indebolito. La forza della partita
    torna solo con una partita in corso."""
    from orologic_modules.easyfish import game_mode

    nati = _motori_che_muoiono(monkeypatch)
    monkeypatch.setattr(engine, "PARTITA_IN_CORSO", {"stato": None})
    try:
        assert engine.InitEngine()
        assert game_mode.applica_forza(engine.ENGINE, {"tipo": "elo", "valore": 1500, "profondita": None})
        assert engine.interroga(chess.Board(), chess.engine.Limit(time=0.1), multipv=1)[0]["pv"] == [chess.Move.from_uci("e2e4")]
        assert len(nati) == 2
        assert "UCI_Elo" not in nati[1].configurazioni and engine.forza["tipo"] == "livello"
    finally:
        engine.CloseEngine()


def test_in_carriera_il_motore_rinato_senza_la_forza_non_fa_contare_la_partita(impostazioni_rimesse, monkeypatch, capsys):
    """R174: se il motore rinato non accettava la forza, la partita di
    carriera continuava e contava lo stesso, contro un motore a piena
    forza."""
    import types

    from orologic_modules.easyfish import game_mode

    nati = _motori_che_muoiono(monkeypatch)
    stato = types.SimpleNamespace(a_punteggio=True)
    monkeypatch.setattr(engine, "PARTITA_IN_CORSO", {"stato": stato})
    try:
        assert engine.InitEngine()
        assert game_mode.applica_forza(engine.ENGINE, {"tipo": "elo", "valore": 1500, "profondita": None})
        monkeypatch.setattr(game_mode, "applica_forza", lambda *_argomenti: False)
        engine.gioca_la_mossa(chess.Board(), chess.engine.Limit(time=0.1))
        assert len(nati) == 2 and stato.a_punteggio is False
        assert "non conta per la carriera" in capsys.readouterr().out
    finally:
        engine.CloseEngine()


def test_il_motore_nato_dopo_l_uscita_si_chiude(monkeypatch):
    """R174: l'uscita aspettava un riavvio in corso cinque secondi, e se
    durava di piu' il motore nasceva dopo, senza che nessuno lo chiudesse.
    Ora il riavvio, finito, guarda l'uscita, e lo chiude lui."""
    import threading

    chiusi = []

    class Nuovo:
        def quit(self):
            pass

        def close(self):
            chiusi.append(True)

    lento = threading.Event()
    partito = threading.Event()

    def avvia():
        partito.set()
        lento.wait(5)
        engine.ENGINE = Nuovo()
        return True

    monkeypatch.setattr(engine, "ENGINE", None)
    monkeypatch.setattr(engine, "InitEngine", avvia)
    monkeypatch.setattr(engine, "ATTESA_DEL_RIAVVIO", 0.1)
    esiti = []
    filo = threading.Thread(target=lambda: esiti.append(engine._riavviato()), daemon=True)
    filo.start()
    # Il riavvio deve essere davvero partito prima dell'uscita: su una
    # macchina carica l'uscita arrivava prima, il riavvio non partiva, e la
    # prova falliva senza difetto (R226).
    assert partito.wait(5)
    engine.chiudi_per_uscire(attesa=0.1)
    lento.set()
    filo.join(5)
    assert esiti == [False] and chiusi == [True] and engine.ENGINE is None


def test_il_controllo_del_960_con_un_motore_morto_non_fa_cadere():
    """R174: chess960_utils leggeva le opzioni del motore senza
    protezione, e con un motore morto una partita arbitrata Fischer Random
    faceva cadere Orologic."""
    from orologic_modules import chess960_utils

    class Morto:
        @property
        def options(self):
            raise chess.engine.EngineTerminatedError("engine process died unexpectedly")

    # Un motore che non dice le sue opzioni non riceve l'avviso.
    assert chess960_utils.verifica_motore_chess960(Morto(), True) is True


def test_la_forza_della_configurazione_con_un_motore_morto_non_fa_cadere(monkeypatch):
    """R186: forza_della_configurazione leggeva le opzioni fuori dalla
    protezione, e col motore morto da fermo Easyfish e le analisi facevano
    cadere Orologic prima che interroga potesse riavviarlo. Un SimpleEngine
    vero gia' spento, come dopo la morte del processo."""
    import threading

    morto = chess.engine.SimpleEngine.__new__(chess.engine.SimpleEngine)
    morto._shutdown_lock = threading.Lock()
    morto._shutdown = True
    with pytest.raises(chess.engine.EngineTerminatedError):
        _opzioni = morto.options
    monkeypatch.setattr(engine, "ENGINE", morto)
    prima = dict(engine.forza)
    engine.forza_della_configurazione()
    assert engine.forza == prima


def test_l_analisi_del_navigatore_col_motore_che_non_risponde_non_resta_appesa(monkeypatch):
    """R174: col motore vivo che non risponde l'analisi del navigatore
    restava appesa finche' non lo si chiudeva. Ora, passato il tempo
    dell'analisi e un margine, il motore si riavvia come se fosse morto."""
    import threading

    from orologic_modules import finestra_navigatore

    class Ferma(_CorsaCheMuore):
        def wait(self):
            threading.Event().wait(30)

    class Motore:
        def __init__(self, corsa):
            self.corsa = corsa

        def analysis(self, _board, _limit, multipv=1):
            return self.corsa

    monkeypatch.setattr(engine, "ENGINE", Motore(Ferma()))
    monkeypatch.setattr(finestra_navigatore, "ATTESA_OLTRE_IL_TEMPO", 0.3)

    def riavvia():
        engine.ENGINE = Motore(_CorsaBuona())
        return True

    monkeypatch.setattr(engine, "_riavviato", riavvia)
    esiti = []
    filo = threading.Thread(target=lambda: esiti.append(finestra_navigatore.analisi_fermabile(threading.Event()).analyse(chess.Board(), chess.engine.Limit(time=0.1))), daemon=True)
    filo.start()
    filo.join(5)
    assert esiti and esiti[0][0]["pv"] == [chess.Move.from_uci("e2e4")]
