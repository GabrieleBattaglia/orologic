# Orologic, partita arbitrata: svolgimento e salvataggio.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5, modalita' auto).

import datetime
import io
import os

import chess
import chess.pgn
import pyperclip
from GBUtils import Acusticator, dgt, enter_escape, key, menu

from . import (
    board_utils,
    chess960_utils,
    chiavi_dei_menu,
    clock,
    compat_chess,
    config,
    controlli,
    cruscotto,
    engine,
    orologio,
    storage,
    strato,
    ui,
    version,
)
from .config import _

# Volume ora gestito via config.VOLUME


def scacchiera_ripresa(pgn_game, fen_salvato, chess960=False):
    """La scacchiera della partita ripresa, rigiocando la linea principale
    del PGN salvato: con le mosse nella pila, .q e le ripetizioni valgono
    anche dopo la ripresa (rilievo R4 della revisione 2, 26 novembre 2026:
    nata dal solo FEN, la pila era vuota e il .q sollevava IndexError). Il
    FEN salvato fa da controllo: se la linea non ci arriva, si riparte dal
    FEN, come prima."""
    dal_fen = board_utils.CustomBoard(fen_salvato, chess960=chess960)
    if pgn_game is None:
        return dal_fen
    try:
        board = board_utils.CustomBoard(pgn_game.board().fen(), chess960=chess960)
        for mossa in pgn_game.mainline_moves():
            board.push(mossa)
    except (ValueError, AssertionError):
        return dal_fen
    return board if board.fen() == dal_fen.fen() else dal_fen


def ripresa_coerente(pgn_game, fen_salvato, chess960=False):
    """(scacchiera, partita) della ripresa. Se la linea del PGN non arriva al
    FEN salvato, la scacchiera nasce dal FEN e la partita anche, con le sue
    intestazioni, e lo si dice: prima la scacchiera nasceva dal FEN ma il
    PGN restava quello che non tornava (R132)."""
    board = scacchiera_ripresa(pgn_game, fen_salvato, chess960)
    if pgn_game is None:
        return board, pgn_game
    try:
        arriva = pgn_game.end().board().fen() == board.fen()
    except (ValueError, AssertionError):
        arriva = False
    if arriva:
        return board, pgn_game
    print(_("Il PGN salvato non arriva alla posizione salvata: la partita riprende da quella posizione, senza le mosse di prima."))
    nuova = chess.pgn.Game.from_board(board)
    for chiave, valore in pgn_game.headers.items():
        if chiave not in ("FEN", "SetUp", "Variant"):
            nuova.headers[chiave] = valore
    return board, nuova


def RiprendiPartita(dati_partita):
    """La partita del salvataggio automatico: prima si ricostruisce, poi si
    gioca."""
    gioca_la_ripresa(*prepara_la_ripresa(dati_partita))


def prepara_la_ripresa(dati_partita):
    """Lo stato della partita ripresa, dal salvataggio automatico:
    restituisce (game_state, eco_database, autosave_is_on). Un errore qui
    vuol dire un file di ripresa che non si legge; quelli della partita
    vengono dopo, in gioca_la_ripresa (rilievo R5 della revisione 2)."""
    print(_("Ricostruzione dello stato della partita..."))
    game_state = board_utils.GameState(dati_partita["clock_config"])
    game_state.vista_fermabile = True
    e_chess960 = bool(dati_partita.get("chess960", False))
    game_state.board = board_utils.CustomBoard(
        dati_partita["board_fen"], chess960=e_chess960
    )
    game_state.white_remaining = dati_partita["white_remaining"]
    game_state.black_remaining = dati_partita["black_remaining"]
    game_state.white_phase = dati_partita["white_phase"]
    game_state.black_phase = dati_partita["black_phase"]
    game_state.white_moves = dati_partita["white_moves"]
    game_state.black_moves = dati_partita["black_moves"]
    game_state.active_color = dati_partita["active_color"]
    # Lo stato delle tipologie e il registro delle mosse; i salvataggi
    # di prima non li hanno, e valgono vuoti.
    game_state.controllo = dati_partita.get("controllo") or {}
    game_state.rettifiche = dati_partita.get("rettifiche") or []
    game_state.move_history = dati_partita["move_history"]
    game_state.white_player = dati_partita["white_player"]
    game_state.black_player = dati_partita["black_player"]
    game_state.move_times = dati_partita.get(
        "move_times", [0.0] * len(game_state.move_history)
    )
    game_state.clocks_history = dati_partita.get(
        "clocks_history", [0.0] * len(game_state.move_history)
    )
    # Il tempo gia' corso prima dell'interruzione viaggia nel salvataggio:
    # la sessione caduta non ha potuto scriverlo nel tachimetro, lo fara'
    # questa a fine partita, insieme al proprio.
    # L'istante d'inizio torna con la partita, per la durata di %g.
    if dati_partita.get("inizio_partita"):
        game_state.inizio_partita = dati_partita["inizio_partita"]
    corsa = dati_partita.get("tempo_corso", 0.0)
    if isinstance(corsa, (int, float)) and corsa > 0:
        game_state.tempo_corso = float(corsa)
    try:
        pgn_io = io.StringIO(dati_partita["pgn_string"])
        game_state.pgn_game = chess.pgn.read_game(pgn_io)
        if game_state.pgn_game is None:
            print(
                _(
                    "Attenzione: PGN non valido nel file di salvataggio. Ne creo uno nuovo."
                )
            )
            game_state.pgn_game = chess.pgn.Game.from_board(game_state.board)
        game_state.pgn_node = game_state.pgn_game.end()
    except (ValueError, KeyError, AttributeError) as e:
        print(
            _(
                "Errore nella lettura del PGN salvato: {error}. La partita riprendera' senza cronologia PGN."
            ).format(error=e)
        )
        game_state.pgn_game = chess.pgn.Game.from_board(game_state.board)
        game_state.pgn_node = game_state.pgn_game.end()
    game_state.board, game_state.pgn_game = ripresa_coerente(game_state.pgn_game, dati_partita["board_fen"], e_chess960)
    game_state.pgn_node = game_state.pgn_game.end()
    game_state.paused = True
    chess960_utils.verifica_motore_chess960(engine.ENGINE, e_chess960)
    # La partita ripresa non riceve di nuovo cio' che riceve all'avvio: il
    # suo tempo salvato lo contiene gia'. Il turno di chi ha il tratto si.
    controlli.inizio_turno(game_state, game_state.active_color == "white")
    db = storage.LoadDB()
    autosave_is_on = db.get("autosave_enabled", False)
    eco_database = board_utils.LoadEcoDatabaseWithFEN("eco.pgn")
    print("\n" + _("Riepilogo Partita"))
    print(
        _("Bianco: {player} - Tempo: {time}").format(
            player=game_state.white_player,
            time=board_utils.FormatTime(game_state.white_remaining),
        )
    )
    print(
        _("Nero: {player} - Tempo: {time}").format(
            player=game_state.black_player,
            time=board_utils.FormatTime(game_state.black_remaining),
        )
    )
    if game_state.move_history:
        last_move_san = game_state.move_history[-1]
        if game_state.active_color == "black":
            move_num = (len(game_state.move_history) + 1) // 2
            last_move_str = f"{move_num}. {last_move_san}"
        else:
            move_num = len(game_state.move_history) // 2
            last_move_str = f"{move_num}... {last_move_san}"
        print(_("Ultima mossa: {move}").format(move=last_move_str))
    tocca_a_player = (
        game_state.white_player
        if game_state.active_color == "white"
        else game_state.black_player
    )
    print(_("Tocca a: {player}").format(player=tocca_a_player))
    annuncia_la_patta_alla_ripresa(game_state)
    return game_state, eco_database, autosave_is_on


def gioca_la_ripresa(game_state, eco_database, autosave_is_on):
    """La partita ripresa, dal punto in cui era rimasta, fino alla fine. Il
    filo dell'orologio parte qui, quando la partita si gioca: partiva dentro
    la preparazione, prima dei passi che possono cadere, e restava acceso
    senza partita (R132)."""
    orologio.avvia(game_state)
    _gioca_e_finalizza(game_state, eco_database, autosave_is_on)


def _gioca_e_finalizza(game_state, eco_database, autosave_is_on):
    """Il ciclo della partita e la sua chiusura. Se Orologic si chiude a
    meta', per esempio con Alt+F4, il PGN si scrive comunque: prima si
    scriveva solo dopo le domande di fine partita, e chiudendo per sbaglio,
    col salvataggio automatico spento, si perdeva tutto (R11). Anche su un
    errore del nucleo, e col nucleo fermo alla chiusura (R107)."""
    with strato.salvataggio_d_emergenza(lambda: _salvataggio_d_emergenza(game_state)):
        _loop_principale_partita(game_state, eco_database, autosave_is_on)
        _finalizza_partita(game_state, autosave_is_on)
        # Qui e non in fondo a _finalizza_partita, che ha piu' uscite: la
        # domanda di Tornello arriva comunque finiscano quelle di sempre.
        commissione = getattr(game_state, "commissione", None)
        if commissione is not None:
            commissione.a_partita_finita(game_state)


def _salvataggio_d_emergenza(game_state):
    """Il PGN della partita interrotta, se ha mosse e non e' gia' scritto.
    Scritto si segna solo a salvataggio riuscito: prima la bandiera veniva
    prima della scrittura, e un salvataggio fallito non si riprovava (R157)."""
    if not game_state.move_history or getattr(game_state, "pgn_salvato", False):
        return
    if salva_la_partita_interrotta(game_state.pgn_game):
        game_state.pgn_salvato = True


def salva_la_partita_interrotta(pgn_game):
    """Il PGN di una partita interrotta, con interrotta nel nome del file,
    in arbitraggio e contro il motore (R11, R107): il percorso, o None."""
    print(_("Orologic si chiude a partita in corso: salvo il PGN."))
    base_filename = "{white}-{black}-{segno}-{timestamp}.pgn".format(
        white=pgn_game.headers.get("White"),
        black=pgn_game.headers.get("Black"),
        segno=_("interrotta"),
        timestamp=datetime.datetime.now().strftime("%Y%m%d%H%M%S"),
    )
    return salva_pgn_partita(board_utils.format_pgn_comments(compat_chess.testo_pgn(pgn_game)), config.sanitize_filename(base_filename))


def EseguiAutosave(game_state):
    AUTOSAVE_FILENAME = "autosave.json"
    full_path = config.percorso_salvataggio(os.path.join("settings", AUTOSAVE_FILENAME))
    os.makedirs(os.path.dirname(full_path), exist_ok=True)
    dati_partita = {
        "board_fen": game_state.board.fen(),
        "clock_config": game_state.clock_config,
        "white_remaining": game_state.white_remaining,
        "black_remaining": game_state.black_remaining,
        "white_phase": game_state.white_phase,
        "black_phase": game_state.black_phase,
        "white_moves": game_state.white_moves,
        "black_moves": game_state.black_moves,
        "active_color": game_state.active_color,
        "move_history": game_state.move_history,
        "pgn_string": compat_chess.testo_pgn(game_state.pgn_game),
        "white_player": game_state.white_player,
        "black_player": game_state.black_player,
        "move_times": getattr(game_state, "move_times", []),
        "clocks_history": getattr(game_state, "clocks_history", []),
        "chess960": bool(getattr(game_state.board, "chess960", False)),
        "starting_fen": game_state.pgn_game.headers.get("FEN", ""),
        "tempo_corso": getattr(game_state, "tempo_corso", 0.0),
        "inizio_partita": getattr(game_state, "inizio_partita", None),
        "controllo": getattr(game_state, "controllo", {}),
        "rettifiche": getattr(game_state, "rettifiche", []),
    }
    try:
        # Scrittura atomica: un'interruzione a meta' lasciava un file
        # troncato, e la partita non era piu' recuperabile.
        storage.scrivi_json(full_path, dati_partita, indent="\t")
    except (OSError, TypeError, ValueError) as e:
        print(
            _("\n[Errore durante il salvataggio automatico: {error}]").format(error=e)
        )


def async_arbitration_input(game_state, get_prompt, comandi=None):
    import sys
    import time

    # Il cruscotto della finestra: arbitraggio, Tempo ed Easyfish passano da
    # qui, ognuno con i suoi comandi per la plancia.
    strato.fornisci(lambda: cruscotto.dati_di(game_state), config.DOT_COMMANDS if comandi is None else comandi)
    buf = []
    memoria = {}

    def refresh_line():
        ui.pulisci_riga()
        # Con la scacchiera ferma resta la riga che chiede un tasto.
        if ui.vista_ferma(game_state):
            sys.stdout.write(ui.riga_vista_ferma())
            sys.stdout.flush()
        else:
            ui.scrivi_prompt(memoria, get_prompt(), buf)

    last_refresh = time.time()
    if not ui.vista_ferma(game_state):
        refresh_line()

    while True:
        if game_state.flag_fallen and not game_state.ignore_clock:
            game_state.vista_ferma = False
            return None

        refresh_interval = getattr(game_state, "refresh_interval", 0)
        if (
            refresh_interval > 0
            and not ui.vista_ferma(game_state)
            and time.time() - last_refresh >= refresh_interval
        ):
            # Il rinfresco periodico: nella finestra non si annuncia.
            with strato.rinfresco():
                refresh_line()
            last_refresh = time.time()

        if strato.kbhit():
            c = strato.getwch()
            if c in ("\x00", "\xe0"):
                strato.getwch()
                if not ui.vista_ferma(game_state):
                    continue
            if ui.vista_ferma(game_state):
                # Il tasto serve solo a tornare: non entra nella mossa.
                game_state.vista_ferma = False
                refresh_line()
                last_refresh = time.time()
                continue

            if c == "\r" or c == "\n":
                sys.stdout.write("\n")
                return "".join(buf)
            elif c == "\b":
                if buf:
                    buf.pop()
                    if memoria.get("coda"):
                        # Dopo il cursore c'e' il resto del prompt: si riscrive.
                        refresh_line()
                    else:
                        sys.stdout.write("\b \b")
                        sys.stdout.flush()
            elif c == "\x03" or c == "\x1b":
                sys.stdout.write("\n")
                return "."
            elif c.isprintable():
                buf.append(c)
                if memoria.get("coda"):
                    refresh_line()
                else:
                    sys.stdout.write(c)
                    sys.stdout.flush()

        time.sleep(0.02)


def comandi_di_lettura(cmd, game_state):
    """Comandi che si limitano a leggere o annunciare qualcosa.

    L'aiuto e' proprio della partita, il resto lo fa ui.comandi_lettura,
    uguale per tutte le modalita'. Restituisce vero se il comando e' stato
    riconosciuto.
    """
    if cmd == ".?":
        Acusticator(
            [440.0, 0.3, 0, config.VOLUME, 880.0, 0.3, 0, config.VOLUME],
            kind=1,
            adsr=[10, 0, 100, 20],
        )
        menu(
            chiavi_dei_menu.aiuto(config.DOT_COMMANDS),
            show_only=True,
            p=_("Comandi disponibili:"),
            ordered=False,
        )
        return True

    return ui.comandi_lettura(cmd, game_state)


_COMANDI_RISULTATO = (".1-0", ".0-1", ".1/2", ".*")
# Le forme brevi che altri programmi accettano: senza trattino ne' barra.
_RISULTATI_BREVI = {".10": ".1-0", ".01": ".0-1", ".12": ".1/2"}


def annulla_ultima_mossa(game_state):
    """Toglie dalla partita l'ultima mossa giocata.

    Disfa anche quanto la mossa aveva prodotto: incremento, contatore
    delle mosse ed eventuale passaggio di fase. Restituisce vero se
    c'era davvero una mossa da annullare.

    Quando non si puo' fare, lo dice: prima taceva, e l'arbitro non
    capiva se aveva sbagliato tasto o se non era successo nulla.
    """
    if not game_state.paused:
        Acusticator(["b3", 0.2, 0, config.VOLUME], kind=2)
        print(
            _(
                "Per annullare una mossa bisogna prima fermare gli orologi con il comando punto p."
            )
        )
        return False
    if not game_state.move_history:
        Acusticator(["b3", 0.2, 0, config.VOLUME], kind=2)
        print(_("Non c'e' nessuna mossa da annullare."))
        return False
    # Una partita ripresa senza la sua linea, con la scacchiera nata dal solo
    # FEN, non ha mosse da togliere: lo si dice, invece di cadere.
    if not game_state.board.move_stack:
        Acusticator(["b3", 0.2, 0, config.VOLUME], kind=2)
        print(_("Questa mossa non si puo' annullare: la partita ripresa non ha la sua linea di mosse."))
        return False
    Acusticator(
        [
            "c5",
            0.1,
            1,
            config.VOLUME,
            "g4",
            0.1,
            0.3,
            config.VOLUME,
            "e4",
            0.1,
            -0.3,
            config.VOLUME,
            "c4",
            0.1,
            -1,
            config.VOLUME,
        ],
        kind=1,
        adsr=[2, 8, 80, 10],
    )
    undone_move_san = game_state.move_history.pop()
    game_state.board.pop()
    current_node = game_state.pgn_node
    parent = current_node.parent
    if current_node in parent.variations:
        parent.variations.remove(current_node)
    game_state.pgn_node = parent
    game_state.cancelled_san_moves.insert(0, undone_move_san)
    # Le mosse annullate prima, scritte nel commento di questa mossa, non si
    # perdono con lei: tornano in testa all'elenco (R132).
    game_state.cancelled_san_moves[:0] = _mosse_annullate_nel_commento(compat_chess.leggi_commento(current_node))
    # Il tratto torna a chi aveva mosso, poi si disfa quanto
    # la mossa aveva prodotto: incremento, contatore delle
    # mosse ed eventuale passaggio di fase.
    game_state.active_color = "white" if game_state.active_color == "black" else "black"
    # Via quello che la tipologia aveva dato a mossa fatta: l'incremento,
    # il ritardo, il periodo ripartito; il tempo speso resta speso.
    torna_il_bianco = game_state.active_color == "white"
    controlli.annulla(game_state, torna_il_bianco, riparti=False)
    tempo_di_fase = game_state.annulla_mossa()
    if tempo_di_fase:
        if game_state.active_color == "white":
            orologio.aggiungi(game_state, True, -tempo_di_fase)
        else:
            orologio.aggiungi(game_state, False, -tempo_di_fase)
        print(_("Rientro nella fase precedente, tolto il tempo aggiunto."))
    controlli.inizio_turno(game_state, torna_il_bianco)
    if game_state.move_times:
        game_state.move_times.pop()
    if game_state.clocks_history:
        game_state.clocks_history.pop()
    if game_state.descriptive_move_history:
        # Senza questo, il riepilogo testuale di fine partita
        # conteneva la mossa annullata e sfalsava la numerazione.
        game_state.descriptive_move_history.pop()
    # Il ricordo della patta richiedibile si rifa' dalla posizione a cui si
    # torna: la patta si annuncia di nuovo se la mossa rigiocata la riporta,
    # e prima il ricordo restava (R159); ma non nello stesso tratto, se la
    # posizione lo e' ancora, e prima si azzerava sempre (R175).
    fine = board_utils.fine_della_partita(game_state.board, arbitrata=True)
    game_state.patta_richiedibile = fine.motivo if fine is not None and not fine.chiude else None
    print(_("Ultima mossa annullata: {mossa}").format(mossa=undone_move_san))
    return True


def _mosse_annullate_nel_commento(commento):
    """Le mosse del commento Mosse annullate, che va in fondo al commento
    della mossa giocata dopo un annullamento, o un elenco vuoto. Solo fino
    alla fine della sua riga, e solo le parole con la forma di una mossa: il
    commento dell'arbitro arriva dopo, su una riga nuova, e prima le sue
    parole finivano fra le mosse (R159)."""
    prefisso = _("Mosse annullate: {mosse}").split("{mosse}")[0]
    if not commento or prefisso not in commento:
        return []
    riga = commento.rsplit(prefisso, 1)[1].split("\n", 1)[0]
    return [parola for parola in riga.split() if board_utils.ha_la_forma_di_una_mossa(parola)]


def _tempi_del_pgn(game_state):
    """(orologi, tempi) delle mosse che stanno nel PGN. Quando la ripresa
    rifa' la partita dal FEN, le mosse di prima restano solo nella
    cronologia, coi loro tempi, e quelli andavano alle prime mosse del PGN
    (R159)."""
    nel_pgn = sum(1 for _mossa in game_state.pgn_game.mainline_moves())
    fuori = max(0, len(game_state.move_history) - nel_pgn)
    return game_state.clocks_history[fuori:], game_state.move_times[fuori:]


def assegna_risultato(cmd, game_state):
    """Chiude la partita con il risultato indicato dall'arbitro."""
    # Il suono di tutte le fini (R167).
    board_utils.suona_la_fine()
    if cmd == ".1-0":
        result = "1-0"
    elif cmd == ".0-1":
        result = "0-1"
    elif cmd == ".1/2":
        result = "1/2-1/2"
    else:
        result = "*"
    print(_("Risultato assegnato: {risultato}").format(risultato=result))
    game_state.pgn_game.headers["Result"] = result
    game_state.game_over = True


def commenta_mossa(cmd, game_state):
    """Aggiunge al PGN il commento scritto dopo il comando."""
    new_comment = cmd[2:].strip()
    if new_comment:
        if game_state.move_history:
            if compat_chess.leggi_commento(game_state.pgn_node):
                compat_chess.scrivi_commento(game_state.pgn_node, compat_chess.leggi_commento(game_state.pgn_node) + "\n" + new_comment)
            else:
                compat_chess.scrivi_commento(game_state.pgn_node, new_comment)
            Acusticator(
                [
                    "f5",
                    0.1,
                    0,
                    config.VOLUME,
                    "p",
                    0.04,
                    0,
                    0,
                    "c5",
                    0.02,
                    0,
                    config.VOLUME,
                ],
                kind=1,
                adsr=[3, 7, 88, 2],
            )
            print(
                _("Commento registrato per la mossa {mossa}").format(
                    mossa=game_state.move_history[-1]
                )
            )
        else:
            print(_("Nessuna mossa da commentare."))


def verifica_fine_partita(game_state):
    """Riconosce le posizioni che chiudono la partita, con la regola di
    board_utils.fine_della_partita (R9, R94).

    Restituisce vero quando la partita e' finita, cosi' il ciclo si ferma.
    La triplice ripetizione e le cinquanta mosse non chiudono: Orologic dice
    che la patta si puo' richiedere, una volta, e la partita continua finche'
    l'arbitro non la assegna con .1/2. Prima la partita si chiudeva d'ufficio,
    anche quando la ripetizione sarebbe arrivata solo con la mossa dopo.
    Finche' la patta resta richiedibile, dopo ogni mossa suona un bip
    brevissimo; alle 75 mosse e alla quintupla la partita si chiude da sola,
    col suo annuncio (scelta di Gabriele del 29 novembre 2026).
    """
    fine = board_utils.fine_della_partita(game_state.board, arbitrata=True)
    if fine is None or not fine.chiude:
        _segnala_la_patta(game_state, fine)
        return False
    game_state.patta_richiedibile = None
    game_state.game_over = True
    game_state.pgn_game.headers["Result"] = fine.risultato
    vincitore = None
    if fine.motivo == "matto":
        vincitore = game_state.black_player if fine.risultato == "0-1" else game_state.white_player
    print(fine.frase(vincitore))
    board_utils.suona_la_fine()
    return True


def _segnala_la_patta(game_state, fine):
    """La patta richiedibile della posizione, fine, o None se non c'e': la
    frase una volta per ogni tratto in cui lo resta, e il bip ogni volta, un
    si sette triangolare di 40 millesimi (R9)."""
    detta = getattr(game_state, "patta_richiedibile", None)
    game_state.patta_richiedibile = fine.motivo if fine is not None else None
    if fine is None:
        return
    if fine.motivo != detta:
        print(fine.frase())
    Acusticator(["b7", 0.04, 0, config.VOLUME], kind=3)


def annuncia_la_patta_alla_ripresa(game_state):
    """Alla ripresa di una partita ferma dove la patta e' richiedibile, la
    frase e il bip subito, come dopo una mossa: prima tacevano fino alla
    prima mossa (R175, scelta di Gabriele del 30 novembre 2026)."""
    game_state.patta_richiedibile = None
    fine = board_utils.fine_della_partita(game_state.board, arbitrata=True)
    if fine is not None and not fine.chiude:
        _segnala_la_patta(game_state, fine)


def salva_pgn_partita(pgn_str, nome_file, suona=True):
    """Scrive su disco il PGN della partita appena finita.

    Se la cartella di sempre non si puo' usare, per disco pieno o permessi,
    prova nella cartella personale invece di lasciare cadere il programma
    con un errore: la partita e' appena stata giocata e non si rigioca.
    Restituisce il percorso scritto, oppure nulla se non c'e' stato verso.
    suona falso: senza il suono d'errore, che dice chi chiama (R177).
    """
    percorsi = [config.percorso_salvataggio(os.path.join("pgn", nome_file))]
    percorsi.append(os.path.join(os.path.expanduser("~"), nome_file))
    ultimo_errore = None
    for percorso in percorsi:
        try:
            cartella = os.path.dirname(percorso)
            if cartella:
                os.makedirs(cartella, exist_ok=True)
            with open(percorso, "w", encoding="utf-8") as f:
                f.write(pgn_str)
        except OSError as e:
            ultimo_errore = e
            continue
        if percorso != percorsi[0]:
            print(
                _("La cartella di sempre non era scrivibile: {errore}").format(
                    errore=ultimo_errore
                )
            )
        print(_("PGN salvato come {percorso}.").format(percorso=percorso))
        return percorso
    print(
        _("Non sono riuscita a salvare il PGN su disco: {errore}").format(
            errore=ultimo_errore
        )
    )
    # Negli appunti davvero, e lo si dice solo se c'e' finita: prima lo si
    # diceva anche quando nessuno l'aveva copiata (R135).
    try:
        pyperclip.copy(pgn_str)
        print(_("La partita resta negli appunti, incollala subito da qualche parte."))
    except (pyperclip.PyperclipException, OSError):
        print(_("Non e' finita nemmeno negli appunti: gli appunti di Windows sono occupati."))
    if suona:
        suona_il_pgn_non_salvato()
    return None


def suona_il_pgn_non_salvato():
    """Il suono del PGN che non si e' potuto salvare su disco."""
    Acusticator(
        ["e3", 0.4, 0, config.VOLUME, "a2", 0.6, 0, config.VOLUME],
        kind=3,
        adsr=[1, 7, 100, 92],
    )


@strato.in_partita
def _loop_principale_partita(game_state, eco_database, autosave_is_on):
    # Qui c'e' un arbitro: puo' fermare gli orologi e correggere i tempi.
    game_state.arbitro_presente = True
    # I nomi d'apertura detti in questa partita: ripartono a ogni partita e
    # alla ripresa (R197).
    aperture_dette = set()
    current_turn_clock_before = None
    while not game_state.game_over:
        if current_turn_clock_before is None:
            if game_state.active_color == "white":
                current_turn_clock_before = game_state.white_remaining
            else:
                current_turn_clock_before = game_state.black_remaining
        # --- GESTIONE BANDIERINA CADUTA (Thread-Safe ish) ---
        if game_state.flag_fallen and not game_state.ignore_clock:
            # Il clock_thread ha settato il flag. Ora chiediamo all'utente.
            print(_("\nTempo scaduto!"))
            print(
                _(
                    "Premere INVIO per continuare la partita senza orologio, oppure ESC per terminare e assegnare la vittoria."
                )
            )
            # Usiamo key per un input secco
            choice = key(_("Scegli, INVIO o ESC: "))
            if choice in ("\x1b", "esc"):  # ESC
                game_state.game_over = True
                # Perde chi ha esaurito il tempo come lo ha visto l'orologio,
                # non chi ha il residuo a zero, e con la patta dell'articolo
                # 6.9 se l'altro non puo' dare matto (R44).
                bianco_scaduto = getattr(game_state, "bianco_scaduto", game_state.white_remaining <= 0)
                risultato = board_utils.risultato_per_tempo(game_state.board, bianco_scaduto)
                game_state.pgn_game.headers["Result"] = risultato
                if risultato == "1/2-1/2":
                    print(_("Patta: il tempo e' scaduto, ma l'avversario non puo' dare matto."))
                elif risultato == "0-1":
                    print(_("Vince il Nero per tempo."))
                else:
                    print(_("Vince il Bianco per tempo."))
                break  # Esce dal loop
            else:
                # Continua
                game_state.ignore_clock = True
                game_state.paused = False  # Sblocca (ma il tempo non scenderà più grazie a ignore_clock nel thread)
                print(
                    _(
                        "Partita continuata senza limiti di tempo. Usa i comandi .1-0, .0-1, .1/2, .* per terminare."
                    )
                )
                game_state.flag_fallen = False  # Reset flag per non rientrare qui
                continue  # Riavvia il loop per stampare il prompt corretto

        def get_prompt():
            return board_utils.prompt_partita(game_state)

        user_input = async_arbitration_input(game_state, get_prompt)
        if user_input is None:
            continue

        # Rilevamento bandierina immediato dopo input (nel caso sia caduta mentre scrivevo)
        if game_state.flag_fallen and not game_state.ignore_clock:
            continue  # Torna su a gestire il flag

        if user_input == "/" or user_input == "\\" or user_input == ",":
            user_input = ".?"

        # I comandi di esplorazione sono gli stessi di Orolichess e della
        # partita su Lichess: una sola funzione li gestisce per tutti.
        if ui.esplora_scacchiera(user_input, game_state):
            continue

        if user_input.startswith("."):
            u = user_input.strip()
            cmd = u.rstrip(".").lower()
            cmd = _RISULTATI_BREVI.get(cmd, cmd)

            if (
                ui.comandi_orologio(cmd, game_state)
                or comandi_di_lettura(cmd, game_state)
                or ui.comandi_pausa(cmd, game_state)
            ):
                pass
            elif cmd == ".q":
                if annulla_ultima_mossa(game_state):
                    current_turn_clock_before = None
            elif cmd in _COMANDI_RISULTATO:
                assegna_risultato(cmd, game_state)
            elif cmd.startswith(".c"):
                # Il testo com'e' stato scritto: cmd e' in minuscolo e senza
                # i punti finali, e "Rossi propone patta." entrava nel PGN
                # come "rossi propone patta" (R48).
                commenta_mossa(u, game_state)
            else:
                Acusticator(
                    ["e3", 1, 0, config.VOLUME, "a2", 1, 0, config.VOLUME],
                    kind=3,
                    adsr=[1, 7, 100, 92],
                )
                print(_("Comando non riconosciuto."))
        else:
            if game_state.paused:
                print(
                    _(
                        "Non e' possibile inserire nuove mosse mentre il tempo e' in pausa. Riavvia il tempo con .p"
                    )
                )
                Acusticator(["b3", 0.2, 0, config.VOLUME], kind=2)
                continue
            raw_input = board_utils.NormalizeMove(user_input)
            annotation_suffix = None
            move_san_only = raw_input
            match = config.ANNOTATION_SUFFIX_PATTERN.search(raw_input)
            if match:
                annotation_suffix = match.group(1)
                move_san_only = raw_input[: -len(annotation_suffix)].strip()
            try:
                move = game_state.board.parse_san(move_san_only)
                mosso_bianco = game_state.active_color == "white"
                board_copy = game_state.board.copy()
                description = board_utils.DescribeMove(
                    move, board_copy, annotation=annotation_suffix
                )
                san_move_base = game_state.board.san(move)
                san_move_base = san_move_base.replace("!", "").replace("?", "")
                # La mossa e' accettata: gli orologi si fotografano adesso,
                # in un colpo solo sotto il lucchetto, e il tratto passa
                # subito dopo. Prima il tempo speso si leggeva qui, il
                # residuo dopo la ricerca dell'apertura e le stampe, e
                # l'incremento piu' tardi ancora: i tag clk ed emt del PGN
                # uscivano da tre istanti diversi e non tornavano fra loro.
                # Le due letture si arrotondano con la stessa regola dei
                # tag, cosi' residuo precedente meno tempo speso piu'
                # incremento da' esattamente il residuo scritto.
                # Quello che la tipologia della fase da' a mossa fatta, poi
                # il cambio di tratto e di fase, poi quello che da' per la
                # mossa dopo (controlli.py); il residuo per il tag clk e'
                # quello alla fine, come lo mostra l'orologio.
                with orologio.blocco():
                    dopo = (
                        game_state.white_remaining
                        if mosso_bianco
                        else game_state.black_remaining
                    )
                    prima = (
                        dopo
                        if current_turn_clock_before is None
                        else (current_turn_clock_before)
                    )
                    # Il tempo speso secondo la tipologia: col ritardo e coi
                    # tempi supplementari l'orologio non lo segue.
                    time_spent = controlli.tempo_speso(game_state, mosso_bianco, prima, dopo)
                    registro = controlli.a_mossa_fatta(game_state, mosso_bianco)
                game_state.board.push(move)
                game_state.switch_turn()
                residuo = controlli.a_turno_passato(game_state, registro)
                current_turn_clock_before = None
                game_state.descriptive_move_history.append(description)
                # Fa cinque: due ottave sopra la conferma del salvataggio, fa
                # tre, e due sotto l'apertura trovata, fa sette. I tre suoni
                # possono sovrapporsi e cosi' si distinguono anche insieme.
                Acusticator(["f5", 0.01, 0, config.VOLUME], kind=1, adsr=[0, 0, 100, 0])
                if mosso_bianco:
                    print(game_state.white_player + ": " + description)
                else:
                    print(game_state.black_player + ": " + description)
                game_state.move_history.append(san_move_base)
                game_state.move_times.append(time_spent)
                game_state.clocks_history.append(residuo)
                new_node = game_state.pgn_node.add_variation(move)
                if annotation_suffix:
                    if annotation_suffix == "=":
                        existing_comment = compat_chess.leggi_commento(new_node)
                        if existing_comment:
                            compat_chess.scrivi_commento(new_node, existing_comment + _(" proposta di patta"))
                        else:
                            compat_chess.scrivi_commento(new_node, _("proposta di patta"))
                    elif annotation_suffix in config.NAG_MAP:
                        nag_value = config.NAG_MAP[annotation_suffix][0]
                        new_node.nags.add(nag_value)
                if (
                    hasattr(game_state, "cancelled_san_moves")
                    and game_state.cancelled_san_moves
                ):
                    undo_comment = _("Mosse annullate: {mosse}").format(
                        mosse=" ".join(game_state.cancelled_san_moves)
                    )
                    existing_comment = compat_chess.leggi_commento(new_node)
                    if existing_comment:
                        compat_chess.scrivi_commento(new_node, existing_comment + " " + undo_comment)
                    else:
                        compat_chess.scrivi_commento(new_node, undo_comment)
                    # Si svuota, non si cancella: il .q dopo lo usa ancora
                    # (rilievo R3 della revisione 2: col del il secondo .q
                    # della partita sollevava AttributeError).
                    game_state.cancelled_san_moves = []
                game_state.pgn_node = new_node
                if eco_database:
                    # Un nome si annuncia una volta sola nella partita;
                    # l'apertura del PGN la sceglie la chiusura, sulle mosse
                    # della partita (issue 78, R197).
                    new_eco_msg = board_utils.annuncio_dell_apertura(
                        game_state.board, eco_database, aperture_dette
                    )
                    if new_eco_msg:
                        print(
                            _("Apertura rilevata: {apertura}").format(
                                apertura=new_eco_msg
                            )
                        )
                        Acusticator(["f7", 0.018, 0, config.VOLUME])
                        aperture_dette.add(new_eco_msg)
                if verifica_fine_partita(game_state):
                    break
                if autosave_is_on:
                    EseguiAutosave(game_state)
                    # Senza sync: l'attesa che il suono uscisse dalle casse
                    # bloccava il prompt da un decimo a mezzo secondo per
                    # mossa, secondo la scheda audio. Serviva quando ogni
                    # suono era uno stream a se'; con il mixer i suoni si
                    # sommano da soli.
                    Acusticator(["f3", 0.012, 0, config.VOLUME])
            # Rete di sicurezza del ciclo di gioco: qualunque cosa vada
            # storta nell'elaborazione di una mossa, la partita non deve
            # cadere. Si mostrano le mosse legali e si torna al prompt.
            except Exception:  # noqa: BLE001
                illegal_result = ui.verbose_legal_moves_for_san(
                    game_state.board, move_san_only
                )
                Acusticator([600.0, 0.6, 0, config.VOLUME], adsr=[5, 0, 35, 90])
                print(
                    _("Mossa '{move}' non valida. Alternative:\n{alternatives}").format(
                        move=move_san_only, alternatives=illegal_result
                    )
                )


def _finalizza_partita(game_state, autosave_is_on):
    # I tag WhiteClock e BlackClock non si scrivono piu': per la convenzione
    # Enhanced PGN indicano gli orologi all'inizio del gioco, nelle partite
    # aggiornate, e metterci i residui finali li faceva leggere al contrario.
    # I tempi finali stanno nell'ultimo clk di ciascun colore e nel riepilogo.
    print(_("Partita terminata."))
    ui.svuota_tastiera()

    if len(game_state.move_history) >= 8:
        from GBUtils import enter_escape

        if enter_escape(
            _(
                "Vuoi vedere come hai usato il tempo a tua disposizione? (INVIO per si', ESC per no): "
            )
        ):
            board_utils.AnalizzaEStampaStatisticheTempo(game_state, color_filter=None)
            if enter_escape(
                _(
                    "Desideri salvare i tempi mossa nel PGN? (INVIO per si', ESC per no): "
                )
            ):
                board_utils.AggiungiTempiPgn(game_state.pgn_game, *_tempi_del_pgn(game_state))
    # L'apertura col criterio di pgn-extract, sulle mosse del PGN, anche
    # quelle di prima di una ripresa, con la sottovariante (issue 78).
    apertura = board_utils.apertura_della_partita(game_state.pgn_game)
    if apertura:
        game_state.pgn_game.headers.update(board_utils.intestazioni_dell_apertura(apertura))
    pgn_str = compat_chess.testo_pgn(game_state.pgn_game)
    pgn_str = board_utils.format_pgn_comments(pgn_str)
    # Quello che va a Tornello: l'analisi manuale, dopo, scrive nella partita.
    game_state.testo_del_pgn = pgn_str
    base_filename = "{white}-{black}-{result}-{timestamp}.pgn".format(
        white=game_state.pgn_game.headers.get("White"),
        black=game_state.pgn_game.headers.get("Black"),
        result=game_state.pgn_game.headers.get("Result", "*"),
        timestamp=datetime.datetime.now().strftime("%Y%m%d%H%M%S"),
    )
    sanitized_name = config.sanitize_filename(base_filename)
    salva_pgn_partita(pgn_str, sanitized_name)
    game_state.pgn_salvato = True
    # Dal PGN, che ha anche le mosse di prima di una ripresa (R46).
    ui.save_text_summary(game_state, board_utils.descrizioni_della_partita(game_state.pgn_game), apertura)
    try:
        pyperclip.copy(pgn_str)
        print(_("PGN copiato negli appunti."))
    except (pyperclip.PyperclipException, OSError) as e:
        print(
            _("Errore durante la copia del PGN negli appunti: {error}").format(error=e)
        )
    # Il tachimetro si aggiorna insieme alla cancellazione del salvataggio
    # automatico: finche' quello esiste la partita si puo' riprendere, e il
    # tempo corso viaggia dentro di lui. Scriverlo prima, a chi chiude il
    # programma alle domande qui sopra e poi riprende, lo conterebbe due volte.
    clock.registra_corsa(game_state)
    if autosave_is_on:
        try:
            autosave_file_path = config.percorso_salvataggio(
                os.path.join("settings", "autosave.json")
            )
            if os.path.exists(autosave_file_path):
                os.remove(autosave_file_path)
                print(_("File di salvataggio automatico eliminato."))
        except OSError as e:
            print(
                _(
                    "\n[Attenzione: impossibile eliminare il file di autosave: {error}]"
                ).format(error=e)
            )
    if len(game_state.move_history) >= 8:
        if ui.enter_escape(
            _("Vuoi analizzare la partita? (INVIO per si', ESC per no): ")
        ):
            engine_config = storage.LoadEngine()
            if not engine_config or not engine_config.get("engine_path"):
                if ui.enter_escape(
                    _(
                        "Il motore scacchistico non e' configurato. Vuoi configurarlo ora? (INVIO per si', ESC per no): "
                    )
                ):
                    engine.MenuMotore()
                # MenuMotore salva su disco: rileggo, altrimenti userei la
                # copia caricata prima della configurazione appena fatta.
                engine_config = storage.LoadEngine()
                if not engine_config or not engine_config.get("engine_path"):
                    # Con una partita di Tornello c'e' ancora la sua domanda.
                    print(_("Motore non configurato.") if hasattr(game_state, "commissione") else _("Motore non configurato. Ritorno al menu'."))
                    return
            if engine.ENGINE is None and not engine.InitEngine():
                print(_("Impossibile inizializzare il motore. Analisi annullata."))
                return
            engine.cache_analysis.clear()
            chess960_utils.verifica_motore_chess960(
                engine.ENGINE,
                game_state.pgn_game.headers.get("Variant", "") == "Chess960",
            )
            if ui.enter_escape(
                _("Desideri l'analisi automatica? (INVIO per si', ESC per manuale): ")
            ):
                if hasattr(game_state, "commissione"):
                    engine.AnalisiAutomatica(board_utils.CopyPgnGame(game_state.pgn_game), ritorno=_("Analisi finita."))
                else:
                    engine.AnalisiAutomatica(board_utils.CopyPgnGame(game_state.pgn_game))
            else:
                engine.AnalyzeGame(game_state.pgn_game)
        else:
            Acusticator(
                [880.0, 0.2, 0, config.VOLUME, 440.0, 0.2, 0, config.VOLUME],
                kind=1,
                adsr=[25, 0, 50, 25],
            )
    return


def StartGame(clock_config):
    print(_("\nAvvio partita\n"))
    is_standard = enter_escape(
        _(
            "Vuoi giocare alla variante standard (scacchi standard)? (INVIO per si', ESC per Fischer Random): "
        )
    )
    is_fischer_random = not is_standard
    Acusticator(
        [
            "c4",
            0.05,
            0,
            config.VOLUME,
            "e4",
            0.05,
            0,
            config.VOLUME,
            "g4",
            0.05,
            0,
            config.VOLUME,
        ],
        kind=1,
        adsr=[0, 0, 100, 5],
    )
    starting_board = None
    starting_fen = None
    if is_fischer_random:
        starting_board, starting_fen, numero_posizione = ui.setup_fischer_random_board()
        if starting_board is None:
            return
    db = storage.LoadDB()
    autosave_is_on = db.get("autosave_enabled", False)
    default_pgn = db.get("default_pgn", {})
    white_default = default_pgn.get("White", _("Bianco"))
    black_default = default_pgn.get("Black", _("Nero"))
    white_elo_default = default_pgn.get("WhiteElo", "1399")
    black_elo_default = default_pgn.get("BlackElo", "1399")
    event_default = default_pgn.get("Event", "Orologic Game")
    site_default = default_pgn.get("Site", _("Sede sconosciuta"))
    round_default = default_pgn.get("Round", "Round 1")
    eco_database = board_utils.LoadEcoDatabaseWithFEN("eco.pgn")
    # Le sette voci dell'intestazione si chiedevano con sette blocchi identici
    # di prompt, suono e ripiego sul valore precedente: ora e' un giro solo.
    CAMPI_PGN = (
        ("White", _("Nome del bianco"), white_default, True),
        ("Black", _("Nome del nero"), black_default, True),
        ("WhiteElo", _("Elo del bianco"), white_elo_default, False),
        ("BlackElo", _("Elo del nero"), black_elo_default, False),
        ("Event", _("Evento"), event_default, False),
        ("Site", _("Sede"), site_default, False),
        ("Round", _("Round"), round_default, False),
    )
    intestazione = {}
    for chiave, domanda, predefinito, e_un_nome in CAMPI_PGN:
        risposta = dgt(
            _("{domanda} [{predefinito}]: ").format(
                domanda=domanda, predefinito=predefinito
            ),
            kind="s",
            default=predefinito,
        ).strip()
        if not risposta:
            risposta = predefinito
        elif e_un_nome:
            risposta = config.maiuscole_nomi(risposta)
        intestazione[chiave] = risposta
        Acusticator(
            [
                "c5",
                0.05,
                0,
                config.VOLUME,
                "e5",
                0.05,
                0,
                config.VOLUME,
                "g5",
                0.05,
                0,
                config.VOLUME,
            ],
            kind=1,
            adsr=[0, 0, 100, 5],
        )

    storage.SetValue(
        "default_pgn",
        {chiave: intestazione[chiave] for chiave in ("Event", "Site", "Round", "White", "Black", "WhiteElo", "BlackElo")},
    )
    key(
        _("Premi un tasto qualsiasi per iniziare la partita quando sei pronto..."),
        attesa=7200,
    )
    posizione = (starting_board, starting_fen, numero_posizione) if is_fischer_random else None
    _dal_via(clock_config, intestazione, eco_database, autosave_is_on, posizione)


def gioca_per_un_torneo(clock_config, intestazione, commissione):
    """La partita che arriva da Tornello, dal via: la variante e i tag li ha
    gia' decisi il torneo. I tag non diventano i predefiniti della prossima
    partita, e il salvataggio automatico resta fuori: il suo file e' uno solo,
    e una partita vera in sospeso si perderebbe (issue 115 di Tornello)."""
    eco_database = board_utils.LoadEcoDatabaseWithFEN("eco.pgn")
    _dal_via(clock_config, intestazione, eco_database, False, commissione=commissione)


def _dal_via(clock_config, intestazione, eco_database, autosave_is_on, posizione=None, commissione=None):
    """La partita dal conto alla rovescia alla fine. posizione e' quella di
    partenza di Fischer Random, come (scacchiera, FEN, numero); commissione,
    per la partita di un torneo di Tornello, riceve la fine."""
    Acusticator(
        [
            "c6",
            0.07,
            0,
            config.VOLUME,
            "p",
            0.93,
            0,
            0.5,
            "c6",
            0.07,
            0,
            config.VOLUME,
            "p",
            0.93,
            0,
            0.5,
            "c6",
            0.07,
            0,
            config.VOLUME,
            "p",
            0.93,
            0,
            0.5,
            "c7",
            0.5,
            0,
            config.VOLUME,
        ],
        kind=1,
        sync=True,
    )
    game_state = board_utils.GameState(clock_config)
    game_state.vista_fermabile = True
    if commissione is not None:
        game_state.commissione = commissione
        commissione.comincia(game_state)
    if posizione is not None:
        starting_board, starting_fen, numero_posizione = posizione
        game_state.board = starting_board
        chess960_utils.setup_pgn_headers_chess960(
            game_state.pgn_game, starting_board, starting_fen, numero_posizione
        )
        chess960_utils.verifica_motore_chess960(engine.ENGINE, True)
    else:
        chess960_utils.verifica_motore_chess960(engine.ENGINE, False)
    game_state.white_player = intestazione["White"]
    game_state.black_player = intestazione["Black"]
    for chiave in ("White", "Black", "WhiteElo", "BlackElo", "Event", "Site", "Round"):
        game_state.pgn_game.headers[chiave] = intestazione[chiave]
    game_state.pgn_game.headers["TimeControl"] = clock.generate_time_control_string(
        clock_config
    )
    game_state.pgn_game.headers["Date"] = datetime.datetime.now().strftime("%Y.%m.%d")
    game_state.pgn_game.headers["Annotator"] = (
        f"Orologic V{version.VERSION} by {version.PROGRAMMER}"
    )
    # Quello che la tipologia della prima fase da' prima della prima mossa.
    controlli.inizio_partita(game_state)
    orologio.avvia(game_state)
    _gioca_e_finalizza(game_state, eco_database, autosave_is_on)
