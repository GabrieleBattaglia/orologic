# Orologic, Orolichess: partite giocate e osservate.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

import contextlib
import datetime
import http.client
import json
import os
import queue
import sys
import threading
import time

import chess
from GBUtils import Acusticator

from . import (
    board_utils,
    chiavi_dei_menu,
    config,
    cruscotto,
    modello_prompt,
    rete,
    strato,
    tempo,
    ui,
    varianti,
)
from .config import _


class SpectatorGameState:
    def __init__(self, board):
        self.board = board
        self.white_player = _("Bianco")
        self.black_player = _("Nero")
        self.white_time = 0
        self.black_time = 0
        self.last_clock_sync = time.time()
        self.started = False
        self.is_live = False
        self.move_history = []
        self.refresh_interval = modello_prompt.intervallo()
        self.vista_fermabile = True
        self.vista_ferma = False
        # Nella finestra la scacchiera interattiva qui e' solo da guardare.
        self.solo_da_guardare = True
        self.initial_fen = chess.STARTING_FEN
        self.variant = "standard"

    def get_clocks(self):
        w_time = self.white_time
        b_time = self.black_time
        if self.started:
            elapsed = time.time() - self.last_clock_sync
            if self.board.turn == chess.WHITE:
                w_time = max(0, w_time - elapsed)
            else:
                b_time = max(0, b_time - elapsed)
        return w_time, b_time


format_time = tempo.parlato


def _aggiorna_orologi(game_state, bianco, nero):
    """I tempi che lo stream manda con la mossa. Una partita senza orologio,
    per corrispondenza o senza limite, non li manda: prima il confronto era
    con la stringa "None", e il valore vuoto vero finiva in int(float(None))."""
    if bianco not in (None, "None"):
        game_state.white_time = int(float(bianco))
    if nero not in (None, "None"):
        game_state.black_time = int(float(nero))
    game_state.last_clock_sync = time.time()


def mossa_dallo_stream(board, uci, fen=None):
    """La mossa annunciata dallo stream di una partita osservata.

    Il campo lm di Lichess porta le due case da evidenziare, non la mossa
    intera: in una promozione manca il pezzo, f7f8 invece di f7f8q, e
    python-chess la rifiutava facendo cadere Orologic. Il pezzo si ricava
    dalla posizione che arriva insieme alla mossa, e se manca si prende la
    donna. Restituisce None per una mossa che non si riconosce.

    I lanci di Crazyhouse arrivano allo stesso modo, con la casa ripetuta,
    h6h6, e senza il pezzo: anche lui si ricava dalla posizione. a1a1 non si
    prova nemmeno a leggere, perche' per python-chess e' la mossa nulla
    (issue 77, visto il 22 dicembre 2026 su una partita vera).
    """
    if uci[:2] != uci[2:4]:
        try:
            return board.parse_uci(uci)
        except ValueError:
            pass
    try:
        da, a = chess.parse_square(uci[:2]), chess.parse_square(uci[2:4])
    except (ValueError, TypeError):
        return None
    candidate = [m for m in board.legal_moves if m.from_square == da and m.to_square == a]
    if fen:
        disposizione = _pezzi_del_fen(board, fen)
        for mossa in candidate:
            prova = board.copy(stack=False)
            prova.push(mossa)
            if prova.piece_map() == disposizione:
                return mossa
    for mossa in candidate:
        if mossa.promotion == chess.QUEEN:
            return mossa
    return candidate[0] if candidate else None


def _pezzi_del_fen(board, fen):
    """I pezzi di un FEN di Lichess, letti dalla scacchiera della stessa
    variante: quello di Crazyhouse ha in fondo le tasche, e la tilde sui
    pezzi promossi. None se non si legge."""
    try:
        return type(board)(fen).piece_map()
    except ValueError:
        return None


# Le varianti di Lichess che la scacchiera di Orologic gioca: lo standard,
# anche da una posizione data, Chess960, e dalla 9.15.0 le sette di
# varianti.py, ognuna con la sua scacchiera (issue 77). Prima le sette
# restavano fuori, perche' la scacchiera era sempre quella degli scacchi, e
# la partita cadeva alla prima mossa (R20). Una chiave che non e' qui e' una
# variante nata dopo.
VARIANTI_GIOCABILI = ("standard", "chess960", "fromPosition", *varianti.CLASSI)


def variante_giocabile(chiave):
    """Vero se Orologic sa giocare la variante di Lichess con quella chiave."""
    return (chiave or "standard") in VARIANTI_GIOCABILI


def _variante_non_giocabile(game_state, variante):
    """La partita in una variante che la scacchiera non sa leggere: lo si
    dice, e la partita si lascia al sito (R20)."""
    game_state.variante_non_giocabile = True
    nome = variante.get("name") or variante.get("key")
    sys.stdout.write("\n" + _("Orologic non conosce la variante {variante}: questa partita si segue sul sito.").format(variante=nome) + "\n")


def prepara_la_variante(game_state, chiave):
    """La scacchiera della variante al posto di quella di partenza, che e'
    degli scacchi: la chiave arriva da Lichess solo con la partita (issue
    77). Restituisce vero se la scacchiera e' cambiata: Lichess ridice la
    variante nel riepilogo che chiude il flusso degli spettatori e a ogni
    riconnessione, e rifarla porterebbe la partita alla partenza."""
    game_state.variant = chiave
    classe = varianti.classe(chiave)
    if classe is None:
        if chiave == "chess960":
            game_state.board.chess960 = True
        return False
    if isinstance(game_state.board, classe):
        return False
    game_state.board = classe()
    game_state.initial_fen = game_state.board.fen()
    return True


def prepara_la_partenza(game_state, fen):
    """La posizione di partenza che manda Lichess: il FEN, o start e
    startpos, che vuol dire quella solita della variante."""
    if fen in (None, "start", "startpos"):
        game_state.board.reset()
        game_state.initial_fen = game_state.board.fen()
        return
    game_state.board.set_fen(fen)
    # In una variante si tiene il FEN come lo scrive python-chess: quello di
    # Lichess, per le tasche e gli scacchi dati, ha un'altra forma, e la
    # partenza solita non si riconoscerebbe.
    game_state.initial_fen = game_state.board.fen() if varianti.classe(game_state.variant) else fen


def comando_della_variante(comando, game_state):
    """Il comando .v: il nome della variante, le tasche o gli scacchi dati, e
    la regola. Vero se il comando e' lui e la partita e' di una variante."""
    if comando != ".v" or not varianti.nome(game_state.board):
        return False
    print(_("Variante: {variante}.").format(variante=varianti.nome(game_state.board)))
    for riga in varianti.stato(game_state.board):
        print(riga)
    print(varianti.regola(game_state.board))
    return True


# Le partite piu' corte non si salvano; quelle di un torneo si', purche'
# abbiano almeno una mossa (Gabriele, 24 dicembre 2026: una vittoria di sette
# semimosse in uno svizzero era andata persa).
SEMIMOSSE_NON_SALVATE = 10


def di_torneo(game_state):
    """Vero per una partita di un'arena o di uno svizzero."""
    return bool(getattr(game_state, "tournament_id", None) or getattr(game_state, "svizzero", None))


def si_salva(game_state):
    """Vero se la partita, a com'e' adesso, si salva."""
    return len(game_state.move_history) > (0 if di_torneo(game_state) else SEMIMOSSE_NON_SALVATE)


def _pgn_ufficiale(game_state):
    """Il PGN di Lichess, letto come partita, con (partita, motivo)."""
    import io

    # Lichess, se non gli si dice altro, scrive nei commenti tempi e
    # valutazioni. Si chiede il PGN pulito, con tag, mosse e risultato, e i
    # tempi soltanto se l'utente ha scelto di salvarli.
    tempi = "true" if getattr(game_state, "save_clock_times", False) else "false"
    url = (
        f"https://lichess.org/game/export/{game_state.game_id}"
        f"?clocks={tempi}&evals=false&literate=false"
    )
    pgn_text, errore = rete.leggi(url, token=getattr(game_state, "token", None))
    if errore:
        # Resta la ricostruzione locale, ma l'utente sa perche'.
        return None, _("PGN ufficiale non scaricato. {motivo}").format(motivo=errore)
    try:
        game = chess.pgn.read_game(io.StringIO(pgn_text or ""))
    # La partita online continua anche se un dato secondario non si legge:
    # resta la ricostruzione locale.
    except Exception:  # noqa: BLE001
        game = None
    # Solo una partita vera prende il posto della ricostruzione: una pagina
    # d'errore la cambiava in una partita vuota (R157).
    if game is None or game.errors or game.next() is None:
        return None, _("Il PGN ufficiale non e' una partita: resta la ricostruzione locale.")
    return game, None


def riscrivi_coi_tempi(game_state):
    """Mette i tempi mossa nel PGN gia' salvato, nello stesso file. Nei
    tornei svizzeri le domande sui tempi arrivano a torneo finito, quando la
    partita e' salvata da un pezzo: senza questo ce ne sarebbero due (issue
    57). Se Lichess non risponde, i tempi sono quelli di Orologic, aggiunti
    alla partita del file: la ricostruzione al suo posto perderebbe i tag di
    Lichess, l'Elo e il nome del torneo. Restituisce il percorso, o None."""
    from .easyfish import pgn_handler

    game_state.save_clock_times = True
    percorso = getattr(game_state, "percorso_pgn", None)
    game, motivo = _pgn_ufficiale(game_state)
    if game is None:
        print(motivo)
        game = _dal_file_coi_tempi(game_state, percorso) or _ricostruisci_la_partita(game_state, getattr(game_state, "winner", "*"))
    return pgn_handler.salva_la_partita(game, percorso=percorso)


def _dal_file_coi_tempi(game_state, percorso):
    """La partita del file gia' salvato, coi tempi di Orologic, o None se il
    file non c'e' o non si legge. Delle mosse giocate prima di riaprire la
    partita il tempo non si sa, e non si scrive."""
    if not percorso:
        return None
    try:
        with open(percorso, encoding="utf-8") as file:
            game = chess.pgn.read_game(file)
    except (OSError, ValueError):
        return None
    if game is None or game.errors or game.next() is None:
        return None
    orologi, spesi = list(getattr(game_state, "clocks_history", [])), list(getattr(game_state, "move_times", []))
    ignote = 0
    while ignote < min(len(orologi), len(spesi)) and not orologi[ignote] and not spesi[ignote]:
        ignote += 1
    nodo = game
    for _volta in range(ignote):
        nodo = nodo.next() or nodo
    board_utils.AggiungiTempiPgn(nodo, orologi[ignote:], spesi[ignote:])
    return game


def save_lichess_game(game_state, result_str="*"):
    """Il PGN della partita: subito la ricostruzione locale, che non chiede
    la rete, poi il PGN ufficiale di Lichess al suo posto, nello stesso
    file, se arriva. Prima si scaricava per primo il PGN ufficiale, e
    chiudendo Orologic durante lo scaricamento non si salvava niente
    (R107). Dove e' finito lo dice percorso_pgn."""
    import io

    from .easyfish import pgn_handler

    if getattr(game_state, "saved", False):
        return
    game_state.saved = True
    # Le righe della ricostruzione si dicono solo se il PGN ufficiale non
    # arriva: prima a ogni fine partita uscivano sei righe, con due PGN
    # copiato e due PGN salvato (R162).
    # La ricostruzione si salva in silenzio: se il disco rifiuta, il suono
    # d'errore suona una volta, con le righe che si dicono. Prima, col PGN
    # ufficiale arrivato e il disco che rifiutava, uscivano sei righe e due
    # suoni (R177).
    della_ricostruzione = io.StringIO()
    with strato.raccogli(della_ricostruzione):
        percorso = salva_la_ricostruzione(game_state, result_str, suona=False)
    game_state.percorso_pgn = percorso

    def di_la_ricostruzione():
        testo = della_ricostruzione.getvalue()
        if testo:
            sys.stdout.write(testo)
            sys.stdout.flush()
        if percorso is None:
            from . import game_flow

            game_flow.suona_il_pgn_non_salvato()

    if not getattr(game_state, "game_id", None):
        di_la_ricostruzione()
        return
    game, motivo = _pgn_ufficiale(game_state)
    if game is None:
        print(motivo)
        di_la_ricostruzione()
        return
    # In un file col nome del PGN ufficiale, col suo risultato: la
    # ricostruzione aveva il nome col risultato di prima, e il trattino basso
    # dell'asterisco restava anche dopo (R157).
    ufficiale = pgn_handler.salva_la_partita(game)
    if not ufficiale:
        # Se non si e' salvata nemmeno la ricostruzione, le sue righe
        # direbbero lo stesso errore una seconda volta (R177).
        if percorso:
            della_ricostruzione.seek(0)
            sys.stdout.write(della_ricostruzione.getvalue())
            sys.stdout.flush()
        return
    game_state.percorso_pgn = ufficiale
    if percorso and os.path.normcase(os.path.abspath(percorso)) != os.path.normcase(os.path.abspath(ufficiale)):
        with contextlib.suppress(OSError):
            os.remove(percorso)
    # Gli appunti li dice salva_la_partita, e solo se la copia riesce: prima
    # questa riga li diceva comunque (R162). La cartella PGN solo se il file
    # e' li': prima si diceva anche per la cartella personale, dove va
    # quando la cartella di sempre non si scrive (R177).
    if _nella_cartella_pgn(ufficiale):
        print(_("La partita e' stata scaricata da Lichess e salvata nella cartella PGN."))
    else:
        print(_("La partita e' stata scaricata da Lichess."))


def salva_la_ricostruzione(game_state, result_str="*", suona=True):
    """La partita ricostruita dalle mosse giocate, senza rete, nella
    cartella PGN: il percorso, o None. Una volta sola: la chiamano la fine
    della partita e il salvataggio d'emergenza (R107). suona falso: senza
    il suono d'errore, che dice chi chiama (R177)."""
    from .easyfish import pgn_handler

    # Una volta sola, ma solo a salvataggio riuscito: prima la bandiera
    # veniva prima della scrittura, e un salvataggio fallito non si
    # riprovava; e un salvataggio alla volta, fra il nucleo e la finestra
    # (R157).
    with strato.LUCCHETTO_DEI_SALVATAGGI:
        if getattr(game_state, "ricostruzione_salvata", None):
            return game_state.ricostruzione_salvata
        return _salva_la_ricostruzione(game_state, result_str, pgn_handler, suona)


def _ricostruisci_la_partita(game_state, result_str="*"):
    """La partita del PGN dalle mosse giocate, senza la rete."""
    game = chess.pgn.Game()

    def clean_name(name_str):
        if " (" in name_str:
            return name_str.split(" (")[0]
        return name_str

    game.headers["Event"] = "Lichess Game"
    # La data la metteva il salvataggio al posto di quella sconosciuta, che
    # dalla 9.9.10 resta com'e' (R190): la partita e' di oggi.
    game.headers["Date"] = datetime.datetime.now().strftime("%Y.%m.%d")
    if hasattr(game_state, "game_id") and game_state.game_id:
        game.headers["Site"] = f"https://lichess.org/{game_state.game_id}"
    else:
        game.headers["Site"] = "Lichess"

    game.headers["White"] = clean_name(game_state.white_player)
    game.headers["Black"] = clean_name(game_state.black_player)

    # Mappatura risultato Lichess a PGN standard
    res_map = {"white": "1-0", "black": "0-1", "draw": "1/2-1/2"}
    game.headers["Result"] = res_map.get(result_str, "*")

    # Se la posizione iniziale non è quella standard, impostiamo i tag FEN
    initial_fen = getattr(game_state, "initial_fen", chess.STARTING_FEN)
    variant = getattr(game_state, "variant", "standard")

    if variant == "chess960":
        game.headers["Variant"] = "Chess960"
    elif varianti.classe(variant):
        game.headers["Variant"] = varianti.nome_della_chiave(variant)

    # La partenza di Horde e di Racing Kings si scrive, come fa Lichess, per
    # i programmi che leggono solo il FEN; quella di Crazyhouse, di
    # Three-check e di Antichess la dice gia' il nome della variante.
    classe = varianti.classe(variant) or chess.Board
    solita = classe().fen()
    if initial_fen != solita or variant in ("horde", "racingKings"):
        game.headers["SetUp"] = "1"
        game.headers["FEN"] = initial_fen

    node = game
    temp_board = classe(initial_fen, chess960=(variant == "chess960"))
    for numero, san in enumerate(game_state.move_history, start=1):
        try:
            move = temp_board.parse_san(san)
            node = node.add_variation(move)
            temp_board.push(move)
        except ValueError:
            # Prima il ciclo si fermava in silenzio e il file salvato
            # risultava troncato senza che nulla lo segnalasse.
            print(
                _(
                    "Attenzione: la mossa {san}, numero {n}, non e' interpretabile. "
                    "Il PGN salvato si ferma alla mossa precedente."
                ).format(san=san, n=numero)
            )
            break

    # Before calling SaveGameToFile:
    if getattr(game_state, "save_clock_times", False):
        board_utils.AggiungiTempiPgn(
            game,
            getattr(game_state, "clocks_history", []),
            getattr(game_state, "move_times", []),
        )
    return game


def _salva_la_ricostruzione(game_state, result_str, pgn_handler, suona=True):
    game = _ricostruisci_la_partita(game_state, result_str)
    try:
        percorso = pgn_handler.salva_la_partita(game, suona=suona)
    # La partita online continua anche se un dato secondario non si legge.
    except Exception as e:  # noqa: BLE001
        print(_("Errore nel salvataggio della partita PGN: {e}").format(e=e))
        return None
    game_state.ricostruzione_salvata = percorso
    # La cartella PGN solo se il file e' li', come per il PGN ufficiale:
    # prima si diceva anche per la cartella personale (R213).
    if percorso and _nella_cartella_pgn(percorso):
        print(_("La partita e' stata salvata nella cartella PGN (ricostruzione locale)."))
    elif percorso:
        print(_("La partita e' stata salvata (ricostruzione locale)."))
    return percorso


def _nella_cartella_pgn(percorso):
    """Vero se il file sta nella cartella PGN, e non nella cartella
    personale, dove va quando quella di sempre non si scrive (R177, R213)."""
    return os.path.normcase(os.path.dirname(os.path.abspath(percorso))) == os.path.normcase(os.path.abspath(config.percorso_salvataggio("pgn")))


# Gli stati di fine partita senza vincitore che non sono una patta: la
# partita annullata, mai cominciata, o finita in un modo che Lichess non dice
# (R157).
FINI_SENZA_RISULTATO = ("aborted", "noStart", "unknownFinish")


def esito_della_fine(stato, vincitore):
    """Il vincitore come lo vuole la ricostruzione: white, black, draw per
    una partita finita senza vincitore, l'asterisco se un risultato non
    c'e'. Lichess manda la patta senza vincitore, e la ricostruzione usciva
    con l'asterisco (R157)."""
    if vincitore in ("white", "black"):
        return vincitore
    return "*" if stato in FINI_SENZA_RISULTATO else "draw"


def _salvataggio_d_emergenza(game_state):
    """La ricostruzione locale della partita interrotta, senza rete, se e'
    una di quelle che si salvano a fine partita (R107)."""
    if game_state is not None and si_salva(game_state):
        salva_la_ricostruzione(game_state, getattr(game_state, "winner", "*"))


def _stato_a_parole(stato):
    """Lo stato di fine partita di Lichess, in parole."""
    return {
        "mate": _("Scacco matto"),
        "resign": _("Abbandono"),
        "stalemate": _("Stallo"),
        "timeout": _("Tempo scaduto"),
        "draw": _("Patta"),
        "outoftime": _("Tempo scaduto"),
        "cheat": _("Vittoria a tavolino (Cheat)"),
        "noStart": _("Partita non iniziata"),
        "unknownFinish": _("Fine sconosciuta"),
        "insufficientMaterialClaim": _("Patta per materiale insufficiente"),
        "variantEnd": _("Fine variante"),
        "aborted": _("Partita annullata"),
    }.get(stato, stato)


def _dici_la_fine(stato, vincitore, board=None):
    """La riga della fine della partita, con lo stato e il vincitore in
    parole, e il suono di tutte le fini: la usano la partita e
    l'osservazione, che ne teneva una copia sua (R162, R177). Con la
    scacchiera di una variante, anche il perche': terzo scacco, re al
    centro (issue 77)."""
    if vincitore == "white":
        chi = _("Il Bianco vince")
    elif vincitore == "black":
        chi = _("Il Nero vince")
    else:
        chi = _("Nessun vincitore")
    ui.pulisci_riga()
    parole = _stato_a_parole(stato)
    motivo = varianti.fine(board) if board is not None and stato in ("variantEnd", "draw") else None
    if motivo:
        parole = f"{parole}, {motivo}"
    sys.stdout.write(_("\nPartita terminata: {s}. {w}.\n").format(s=parole, w=chi))
    board_utils.suona_la_fine()


def _annuncia_la_fine(game_state, msg):
    """La fine della partita che Lichess manda in gameState, o gia' nella
    prima gameFull: lo stato, il vincitore e il suono di fine partita; il
    vincitore resta in game_state.winner, anche per la patta (R157, R162)."""
    stato = msg.get("status")
    vincitore = msg.get("winner")
    _dici_la_fine(stato, vincitore, game_state.board)
    game_state.winner = esito_della_fine(stato, vincitore)


def handle_exploration_command(user_input, game_state):
    """Comandi di esplorazione della scacchiera, gestiti da ui."""
    return ui.esplora_scacchiera(user_input, game_state)


def _messaggi_della_riga(d, q, partenza_data, ripresa=False):
    """I messaggi di una riga dello stream degli spettatori; restituisce se
    la partenza e' gia' data. Alla ripresa i giocatori, la variante e il
    tempo iniziale della descrizione che Lichess rimanda non si ridicono."""
    if "players" in d and not ripresa:
        giocatori = d.get("players") or {}
        w = giocatori.get("white") or {}
        b = giocatori.get("black") or {}
        q.put(
            {
                "tipo": "giocatori",
                "bianco": w.get("user", {}).get("name", "Anonimo"),
                "elo_bianco": w.get("rating", "?"),
                "nero": b.get("user", {}).get("name", "Anonimo"),
                "elo_nero": b.get("rating", "?"),
            }
        )
    variant = d.get("variant", {}).get("key")
    if variant and not ripresa:
        q.put({"tipo": "variante", "chiave": variant, "nome": d.get("variant", {}).get("name")})
    # La partenza e' quella della prima riga: il flusso chiude col riepilogo
    # della partita, col FEN finale e nessuna mossa, che era preso per la
    # partenza, e il PGN di ripiego usciva con quel FEN e zero mosse (R139).
    if not partenza_data and "initialFen" in d:
        partenza_data = True
        q.put({"tipo": "inizio", "fen": d["initialFen"]})
    elif not partenza_data and "fen" in d and "lm" not in d:
        partenza_data = True
        q.put({"tipo": "inizio", "fen": d["fen"]})
    if "clock" in d and isinstance(d["clock"], dict) and not ripresa:
        limit = d["clock"].get("limit")
        if limit is not None:
            q.put({"tipo": "tempo_iniziale", "secondi": limit})
    wc = d.get("wc")
    bc = d.get("bc")
    if wc is not None or bc is not None:
        q.put({"tipo": "orologi", "bianco": wc, "nero": bc})
    if "lm" in d:
        q.put(
            {
                "tipo": "mossa",
                "uci": d["lm"],
                "fen": d.get("fen"),
                "bianco": d.get("wc"),
                "nero": d.get("bc"),
            }
        )
    if "status" in d and isinstance(d["status"], dict):
        q.put(
            {
                "tipo": "esito",
                "stato": d["status"].get("name", "unknown"),
                "vincitore": d.get("winner"),
            }
        )
    return partenza_data


def _spectate_worker(url, token, q, stop_event):
    """Lo stream di una partita guardata, nel filo. Lichess vi scrive una
    riga a ogni mossa e nessuna riga di presenza, e la lettura ha il tempo
    massimo degli stream: con trenta secondi senza mosse scadeva, e la
    visione si chiudeva con l'errore timed out, cosi' che una partita a
    cadenza lenta non si vedeva mai fino in fondo (issue 83, Claudio, 2
    dicembre 2026). Ora il silenzio non e' un errore: ci si ricollega
    subito. Lichess rimanda la descrizione della partita e poi tutte le
    mosse dalla prima, provato il 2 dicembre 2026 su una partita di Lichess
    TV: dalla descrizione si tengono solo gli orologi, e le mosse gia' viste
    si saltano; quelle giocate durante la ripresa arrivano dopo, come le
    altre. Se dopo l'ultima saltata la posizione non e' quella vista, la
    partita e' cambiata, per esempio con un ritiro, e la scacchiera torna
    alla posizione di Lichess. Una rete caduta davvero non lascia ricollegare, e
    l'errore arriva come prima."""
    partenza_data = False
    ultima_fen = None
    mosse_viste = 0
    ripresa = False
    while not stop_event.is_set():
        risposta, errore = rete.apri(url, token=token, timeout=rete.TIMEOUT_STREAM)
        if errore:
            q.put({"tipo": "errore", "motivo": errore})
            break
        da_saltare = mosse_viste if ripresa else 0
        try:
            with risposta as resp:
                for line in resp:
                    if stop_event.is_set():
                        break
                    if not line.strip():
                        continue
                    d = json.loads(line.decode("utf-8"))
                    fen = d.get("fen")
                    if "lm" in d and da_saltare:
                        da_saltare -= 1
                        if not da_saltare and fen and ultima_fen and fen.split(" ")[0] != ultima_fen.split(" ")[0]:
                            q.put({"tipo": "posizione", "fen": fen})
                            ultima_fen = fen
                        continue
                    partenza_data = _messaggi_della_riga(d, q, partenza_data, ripresa)
                    # La posizione di riferimento e' quella dell'ultima
                    # mossa: la riga della partenza, rimandata a ogni
                    # ripresa, non conta.
                    if "lm" in d:
                        mosse_viste += 1
                        ultima_fen = fen
        except TimeoutError:
            # Trenta secondi senza mosse: si riprende in silenzio.
            ripresa = True
            continue
        # Come sopra: la partita online continua anche se un dato
        # secondario non si legge.
        except Exception as e:  # noqa: BLE001
            q.put({"tipo": "errore", "motivo": e})
        break
    q.put({"tipo": "fine"})


def _righe_comuni():
    return [
        _(".1 : Tempo Bianco"),
        _(".2 : Tempo Nero"),
        _(".3 : Tempo di entrambi"),
        _(".4 : Confronto tempi"),
        _(".5 : A chi tocca muovere"),
        _(".6 : Modifica timing aggiornamento orologio"),
        _(".m : Materiale in gioco"),
        _(".l : Lista mosse"),
        _(".s oppure .b : Mostra scacchiera"),
        # L'esplorazione funzionava gia', da handle_exploration_command, ma
        # non stava ne' nell'aiuto ne' nel menu della finestra (issue 86).
        _("- : Riepilogo dei pezzi Bianchi"),
        _("+ : Riepilogo dei pezzi Neri"),
        _("-[col|trv|casa] : Esplora colonna, traversa o casa"),
        _("/[col] : Esplora diagonale alto-destra"),
        _("\\[col] : Esplora diagonale alto-sinistra"),
        _(",[P,N,B,R,Q,K] : Posizioni di un pezzo, in minuscolo i neri"),
    ]


def _righe_della_variante(game_state):
    """La riga del comando .v, solo in una partita di variante (issue 77)."""
    nome = varianti.nome(game_state.board) if game_state is not None else None
    if nome is None:
        return []
    if varianti.classe("crazyhouse").aliases[0] == nome:
        return [_(".v : Le tasche e la regola di {variante}").format(variante=nome)]
    if varianti.stato(game_state.board):
        return [_(".v : Gli scacchi dati e la regola di {variante}").format(variante=nome)]
    return [_(".v : La regola di {variante}").format(variante=nome)]


def _righe_dell_osservazione(game_state=None):
    """Le righe dell'aiuto della partita osservata, chiave : descrizione."""
    return [*_righe_comuni(), *_righe_della_variante(game_state), _(".  : Esci")]


# In uno svizzero Lichess non lascia fare patta prima di trenta mosse per
# parte: Game.swissPreventsDraw nel sorgente di Lichess, 24 dicembre 2026.
SEMIMOSSE_PRIMA_DELLA_PATTA = 60


def patta_permessa(game_state):
    """Vero se la patta si puo' offrire: sempre, tranne che nelle prime
    trenta mosse per parte di uno svizzero."""
    return not getattr(game_state, "svizzero", None) or len(game_state.move_history) >= SEMIMOSSE_PRIMA_DELLA_PATTA


def rifiuto_dello_svizzero(comando, game_state):
    """La frase per un comando che in una partita di uno svizzero non vale,
    o None. A un'offerta di patta o a un ritiro della mossa che non valgono
    Lichess risponde che e' andata bene, e non fa niente: la conferma di
    Orologic sarebbe stata falsa (issue 57)."""
    if not getattr(game_state, "svizzero", None):
        return None
    if comando == "draw" and not patta_permessa(game_state):
        return _("In uno svizzero di Lichess la patta non si offre e non si reclama prima di trenta mosse per parte.")
    return {
        "takeback": _("In uno svizzero di Lichess le mosse non si ritirano."),
        "notakeback": _("In uno svizzero di Lichess le mosse non si ritirano."),
        "abort": _("In uno svizzero di Lichess la partita non si annulla."),
        "claim": _("In uno svizzero di Lichess, se l'avversario se ne va, non si reclama: perde a tempo."),
        "claimdraw": _("In uno svizzero di Lichess, se l'avversario se ne va, non si reclama: perde a tempo."),
    }.get(comando)


def _righe_del_gioco(game_state):
    """Le righe dell'aiuto della partita giocata, chiave : descrizione."""
    righe = [*_righe_comuni(), *_righe_della_variante(game_state)]
    # In uno svizzero la patta vale dopo trenta mosse per parte, e gli altri
    # comandi mai: quello che non vale non si propone (issue 57).
    if patta_permessa(game_state):
        righe += [_("draw : Proponi patta"), _("nodraw : Rifiuta la patta offerta dall'avversario")]
    righe.append(_("resign : Abbandona la partita"))
    if not getattr(game_state, "svizzero", None):
        righe += [
            _("takeback : Chiedi di ritirare la mossa"),
            _("notakeback : Rifiuta il ritiro chiesto dall'avversario"),
            _("claim : Reclama vittoria per abbandono avversario"),
            _("claimdraw : Reclama la patta per abbandono avversario"),
            _("abort : Annulla la partita, finche' le prime mosse lo permettono"),
        ]
    if getattr(game_state, "tournament_id", None):
        righe.append(_(".berserk : Dimezza il tuo tempo per un punto in piu', torneo arena"))
    righe.append(_("_[testo] : Invia un messaggio in chat (es. _Ciao)"))
    righe.append(_(".  : Esci dalla visuale (non abbandona la partita)"))
    return righe


def _comandi_delle_righe(righe):
    """Le righe dell'aiuto come coppie (chiave, riga), per la plancia della
    finestra, che le mostra cosi' come sono.

    La chiave finisce ai due punti, con o senza spazio prima: le traduzioni
    scrivono ".3: Tiempo para ambos", e il francese ".3\\xa0: Temps", con lo
    spazio che non va a capo. Prima si cercava solo " : ", e in spagnolo,
    francese e portoghese la voce della plancia mandava al prompt la riga
    intera."""
    import re

    return [(re.split(r"\s*:\s", riga, maxsplit=1)[0].strip(), riga) for riga in righe]


def async_spectator_loop(q, game_state):
    def fornisci():
        strato.fornisci(lambda: cruscotto.dati_di(game_state), _comandi_delle_righe(_righe_dell_osservazione(game_state)))

    fornisci()
    buf = []

    def get_prompt():
        # Il corpo viene dal modello dell'utente; la cornice, a capo davanti
        # e segno di maggiore in fondo, resta quella della partita osservata.
        return _corpo_del_prompt(game_state, None, "", inizio="\n", fine=">")

    memoria = {}

    def refresh_line():
        ui.pulisci_riga()
        # Con la scacchiera ferma gli eventi passano, e sotto di loro torna
        # la riga che chiede un tasto, non il prompt.
        if ui.vista_ferma(game_state):
            sys.stdout.write(ui.riga_vista_ferma())
            sys.stdout.flush()
        else:
            ui.scrivi_prompt(memoria, get_prompt(), buf)

    last_refresh = time.time()
    refresh_line()

    while True:
        refresh_interval = getattr(game_state, "refresh_interval", 1)
        if (
            refresh_interval > 0
            and not ui.vista_ferma(game_state)
            and time.time() - last_refresh >= refresh_interval
        ):
            # Il rinfresco periodico: nella finestra non si annuncia.
            with strato.rinfresco():
                refresh_line()
            last_refresh = time.time()
        try:
            msg = q.get_nowait()
            tipo = msg.get("tipo") if isinstance(msg, dict) else None
            if tipo == "fine":
                sys.stdout.write(
                    "\n" + _("Partita terminata o connessione chiusa.") + "\n"
                )
                return None
            elif tipo == "errore":
                sys.stdout.write(
                    "\n"
                    + _("Errore durante lo streaming: {e}").format(
                        e=msg.get("motivo", "")
                    )
                    + "\n"
                )
                return None
            elif tipo == "tempo_iniziale":
                limit = int(float(msg["secondi"]))
                game_state.white_time = limit
                game_state.black_time = limit
                game_state.last_clock_sync = time.time()
            elif tipo == "orologi":
                if msg.get("bianco") is not None:
                    game_state.white_time = int(float(msg["bianco"]))
                if msg.get("nero") is not None:
                    game_state.black_time = int(float(msg["nero"]))
                game_state.last_clock_sync = time.time()
            elif tipo == "mossa":
                wc = msg.get("bianco")
                bc = msg.get("nero")
                move = mossa_dallo_stream(game_state.board, msg["uci"], msg.get("fen"))
                if move is None:
                    # Una mossa che non si riconosce non deve chiudere la
                    # visuale: la scacchiera torna alla posizione di Lichess.
                    ui.pulisci_riga()
                    sys.stdout.write(
                        _(
                            "Mossa {uci} non riconosciuta: la scacchiera torna alla posizione di Lichess."
                        ).format(uci=msg["uci"])
                        + "\n"
                    )
                    if msg.get("fen"):
                        try:
                            game_state.board.set_fen(msg["fen"])
                        except ValueError:
                            pass
                    _aggiorna_orologi(game_state, wc, bc)
                    refresh_line()
                    continue
                desc = board_utils.DescribeMove(move, game_state.board)
                san_move = game_state.board.san(move)

                is_white_turn = game_state.board.turn == chess.WHITE
                turn_name = (
                    game_state.white_player
                    if is_white_turn
                    else game_state.black_player
                )

                game_state.board.push(move)
                game_state.move_history.append(san_move)
                _aggiorna_orologi(game_state, wc, bc)
                if not game_state.started:
                    game_state.started = True

                if game_state.is_live:
                    ui.pulisci_riga()
                    sys.stdout.write(
                        _("{turn} gioca: {desc}\n").format(turn=turn_name, desc=desc)
                    )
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
                    refresh_line()
            elif tipo == "posizione":
                # Una mossa passata durante la ripresa dello stream (issue
                # 83): la scacchiera torna alla posizione di Lichess.
                try:
                    game_state.board.set_fen(msg["fen"])
                except ValueError:
                    continue
                ui.pulisci_riga()
                sys.stdout.write(_("Collegamento ripreso: la scacchiera torna alla posizione di Lichess.") + "\n")
                refresh_line()
            elif tipo == "variante":
                variant_name = msg["chiave"]
                if not variante_giocabile(variant_name):
                    _variante_non_giocabile(game_state, {"key": variant_name, "name": msg.get("nome")})
                    return None
                if prepara_la_variante(game_state, variant_name):
                    # La plancia prende il comando .v (issue 77).
                    fornisci()
                    ui.pulisci_riga()
                    sys.stdout.write(_("Variante: {variante}.").format(variante=varianti.nome(game_state.board)) + "\n")
                    refresh_line()
            elif tipo == "inizio":
                prepara_la_partenza(game_state, msg["fen"])
                if not game_state.started:
                    game_state.started = True
                game_state.last_clock_sync = time.time()
            elif tipo == "giocatori":
                new_w = f"{msg['bianco']} ({msg['elo_bianco']})"
                new_b = f"{msg['nero']} ({msg['elo_nero']})"
                if game_state.white_player != new_w or game_state.black_player != new_b:
                    game_state.white_player = new_w
                    game_state.black_player = new_b
                    ui.pulisci_riga()
                    sys.stdout.write(
                        _("Partita: {wp} vs {bp}\n").format(
                            wp=game_state.white_player, bp=game_state.black_player
                        )
                    )
                    refresh_line()
            elif tipo == "esito":
                status_name = msg.get("stato", "unknown")
                winner = msg.get("vincitore")
                # Le frasi e il suono della partita: prima l'osservazione ne
                # teneva una copia sua (R167, R177).
                _dici_la_fine(status_name, winner, game_state.board)
                # Una volta sola: all'uscita dall'osservazione non si salva
                # di nuovo, e nemmeno dopo "Salto il salvataggio" (R78).
                game_state.salvataggio_fatto = True
                if len(game_state.move_history) > 10:
                    save_lichess_game(game_state, esito_della_fine(status_name, winner))
                else:
                    sys.stdout.write(
                        "\n"
                        + _(
                            "Partita terminata con 5 o meno mosse. Salto il salvataggio."
                        )
                        + "\n"
                    )
                refresh_line()
        except queue.Empty:
            if not game_state.is_live and game_state.started:
                game_state.is_live = True
                ui.pulisci_riga()
                sys.stdout.write(_("La scacchiera e' pronta!\n"))
                refresh_line()

        if strato.kbhit():
            c = strato.getwch()
            if c in ("\x00", "\xe0"):
                strato.getwch()
                if not ui.vista_ferma(game_state):
                    continue
            if ui.vista_ferma(game_state):
                # Il tasto serve solo a tornare al prompt.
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
            elif c == "\x03" or c == "\x1b":  # Ctrl+C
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


@strato.in_partita
def spectate_game(game_id, token=None):
    url_stream = f"https://lichess.org/api/stream/game/{game_id}"

    q = queue.Queue()
    stop_event = threading.Event()
    t = threading.Thread(
        target=_spectate_worker, args=(url_stream, token, q, stop_event), daemon=True
    )
    t.start()

    print(
        _(
            "\nConnessione al tavolo in corso... (Premi ESC o digita . per interrompere l'osservazione)"
        )
    )

    board = board_utils.CustomBoard()
    game_state = SpectatorGameState(board)
    game_state.game_id = game_id
    game_state.token = token

    while True:
        user_input = async_spectator_loop(q, game_state)

        if user_input is None:
            # Stream ended or error
            if getattr(game_state, "variante_non_giocabile", False):
                stop_event.set()
            break

        user_input = user_input.strip()

        if not user_input:
            continue

        if user_input == "." or user_input.lower() == ".q":
            print(_("\nOsservazione interrotta."))
            stop_event.set()
            break

        if handle_exploration_command(user_input, game_state):
            continue

        cmd = user_input.lower()
        if ui.comandi_orologio(cmd, game_state):
            if cmd == ".6":
                continue
        elif ui.comandi_lettura(cmd, game_state) or comando_della_variante(cmd, game_state):
            pass
        elif cmd == ".?":
            print(_("\nComandi disponibili:"))
            for riga in chiavi_dei_menu.righe_dell_aiuto(_righe_dell_osservazione(game_state)):
                print(riga)
        else:
            print(_("\nComando non riconosciuto. Usa .? per l'aiuto."))

    # All'uscita si salva solo una partita vista davvero, e non gia'
    # salvata o scartata alla sua fine: prima il salvataggio partiva
    # sempre, anche se il flusso non si era mai aperto, con file inutili e
    # appunti sovrascritti (R78).
    if game_state.started and game_state.move_history and not getattr(game_state, "salvataggio_fatto", False):
        save_lichess_game(game_state, getattr(game_state, "winner", "*"))


class GamePlayState:
    def __init__(self, board, my_username):
        self.board = board
        self.my_username = my_username
        self.my_color = chess.WHITE
        self.white_player = _("Bianco")
        self.black_player = _("Nero")
        self.white_time = 0
        self.black_time = 0
        self.last_clock_sync = time.time()
        self.started = False
        self.move_history = []
        self.premove = None
        self.game_id = None
        self.token = None
        self.opponent_gone = False
        self.opponent_gone_announced = False
        self.claim_win_in_seconds = None
        self.refresh_interval = modello_prompt.intervallo()
        self.vista_fermabile = True
        self.vista_ferma = False
        self.initial_fen = chess.STARTING_FEN
        self.variant = "standard"
        self.move_times = []
        self.clocks_history = []
        # Le mosse come le manda Lichess, in UCI: il confronto con l'elenco
        # di gameState si fa su queste (R16, R17).
        self.mosse_uci = []
        self.clock_increment = 0
        # Il torneo arena della partita, se c'e': serve al berserk.
        self.tournament_id = None
        self.berserk = False
        # L'identificativo dello svizzero della partita, se c'e'. Il flusso
        # non lo dice: lo passa chi apre la partita (issue 57).
        self.svizzero = None
        # Quando, in uno svizzero, Lichess fa partire da se' l'orologio di
        # chi non ha ancora fatto la prima mossa.
        self.parte_da_solo = None

    def _da_quando_corre(self):
        """L'istante da cui corre l'orologio di chi deve muovere, o None se
        sta fermo. Come su Lichess, gli orologi corrono dopo la prima mossa
        di tutti e due: prima l'orologio locale scendeva dal primo istante
        (R76). In uno svizzero invece, scaduto il tempo della prima mossa,
        Lichess fa partire l'orologio e non lo dice: restava fermo a trenta
        minuti, e alla mossa saltava a ventotto (issue 57, Gabriele, 23
        dicembre 2026)."""
        if not self.started:
            return None
        if len(self.move_history) >= 2:
            return self.last_clock_sync
        return self.parte_da_solo if self.svizzero else None

    def get_clocks(self):
        w_time = self.white_time
        b_time = self.black_time
        corre_da = self._da_quando_corre()
        if corre_da is not None:
            elapsed = max(0.0, time.time() - corre_da)
            if self.board.turn == chess.WHITE:
                w_time = max(0, w_time - elapsed)
            else:
                b_time = max(0, b_time - elapsed)
        return w_time, b_time


def segna_la_partenza(game_state, stato):
    """Quando corre l'orologio di chi deve fare la prima mossa di uno
    svizzero. Finche' l'orologio e' fermo Lichess manda expiration, col tempo
    concesso e quello gia' passato; quando non la manda piu', prima della
    seconda mossa, l'orologio corre gia', e i tempi del messaggio sono di
    adesso."""
    if not game_state.svizzero:
        return
    scadenza = (stato or {}).get("expiration") or {}
    restano = (scadenza.get("millisToMove", 0) - scadenza.get("idleMillis", 0)) / 1000
    game_state.parte_da_solo = time.time() + max(0.0, restano)


def avviso_della_prima_mossa(game_state, stato):
    """Il tempo per la prima mossa, da dire una volta, se tocca a chi usa
    Orologic e Lichess lo manda nel campo expiration; altrimenti None.
    Prima non si diceva, e la partita poteva essere annullata senza che
    l'utente lo sapesse (R76). In un torneo arena non si annulla: si perde;
    in uno svizzero parte l'orologio (issue 57)."""
    scadenza = (stato or {}).get("expiration") or {}
    if not scadenza or game_state.board.turn != game_state.my_color or len(game_state.move_history) >= 2:
        return None
    if getattr(game_state, "prima_mossa_detta", False):
        return None
    game_state.prima_mossa_detta = True
    secondi = max(0, int((scadenza.get("millisToMove", 0) - scadenza.get("idleMillis", 0)) / 1000))
    if game_state.svizzero:
        return _("Hai {s} secondi per la prima mossa: dopo, parte il tuo orologio.").format(s=secondi)
    if game_state.tournament_id:
        return _("Hai {s} secondi per la prima mossa: dopo, perdi la partita.").format(s=secondi)
    return _("Hai {s} secondi per la prima mossa: dopo, Lichess annulla la partita.").format(s=secondi)


def ricostruisci_le_mosse(game_state, mosse_uci):
    """Scacchiera e storia dall'elenco completo delle mosse di Lichess, dalla
    posizione iniziale. Alla riconnessione Lichess rimanda gameFull con
    tutte le mosse, che prima si accodavano alla storia senza svuotarla, e
    da li' le mosse dell'avversario non si applicavano piu' (R16); dopo un
    ritiro accettato gameState ha meno mosse, e la scacchiera locale teneva
    quelle ritirate (R17). I tempi delle mosse gia' note restano."""
    board = game_state.board
    if game_state.initial_fen == chess.STARTING_FEN:
        board.reset()
    else:
        board.set_fen(game_state.initial_fen)
    game_state.move_history.clear()
    for uci in mosse_uci:
        move = board.parse_uci(uci)
        game_state.move_history.append(board.san(move))
        board.push(move)
    game_state.mosse_uci = list(mosse_uci)
    quante = len(mosse_uci)
    game_state.move_times = (list(game_state.move_times) + [0.0] * quante)[:quante]
    game_state.clocks_history = (list(game_state.clocks_history) + [0.0] * quante)[:quante]


def prolunga(game_state, mosse_uci):
    """Vero se l'elenco di Lichess comincia con le mosse gia' sulla
    scacchiera locale: allora basta giocare quelle nuove."""
    note = game_state.mosse_uci
    return len(note) == len(game_state.move_history) and mosse_uci[: len(note)] == note


def mie_mosse(game_state):
    """Le mosse gia' giocate dall'utente nella partita. Si conta da chi
    aveva il tratto nella posizione di partenza, che in un torneo tematico o
    da FEN puo' essere il Nero."""
    totali = len(game_state.move_history)
    # Il tratto e' il secondo campo del FEN, in ogni variante: chess.Board
    # quello di Crazyhouse non lo legge (issue 77).
    campi = game_state.initial_fen.split()
    primo = chess.BLACK if campi[1:2] == ["b"] else chess.WHITE
    if game_state.my_color == primo:
        return (totali + 1) // 2
    return totali // 2


def berserk(game_id, token, game_state):
    """Il berserk dei tornei arena: dimezza il tempo dell'utente, e una
    vittoria vale un punto in piu'. Solo in una partita di torneo e prima
    della prima mossa dell'utente."""
    if not game_state.started:
        print(_("La partita non e' ancora collegata: riprova fra un attimo."))
        return
    if not game_state.tournament_id:
        print(_("Il berserk vale solo nelle partite dei tornei arena."))
        return
    if game_state.berserk:
        print(_("Sei gia' in berserk."))
        return
    if mie_mosse(game_state) > 0:
        print(_("Il berserk si dichiara prima della tua prima mossa."))
        return
    motivo = []
    if send_action(game_id, token, "berserk", motivo=motivo):
        game_state.berserk = True
        Acusticator.play("orologic_berserk", volume=config.VOLUME)
        print(
            _(
                "Berserk: il tuo tempo e' dimezzato, e se vinci prendi un punto "
                "in piu'."
            )
        )
    else:
        Acusticator([400.0, 0.2, 0, config.VOLUME], kind=1)
        print(
            _("Berserk non riuscito. {motivo}").format(
                motivo=motivo[0] if motivo else ""
            ).strip()
        )


def _corpo_del_prompt(game_state, mio, avversario, stati=(), inizio="", fine=" "):
    """Il corpo del prompt di una partita su Lichess, osservata o giocata,
    dal modello dell'utente. I tempi corrono da soli fra un messaggio e
    l'altro dello stream, e si vedono solo a partita iniziata con .6 acceso."""
    bianco, nero = game_state.get_clocks()
    bianco, nero = modello_prompt.tempi_visibili(
        getattr(game_state, "refresh_interval", 1),
        bianco,
        nero,
        not getattr(game_state, "started", False),
    )
    dati = {
        "bianco": bianco,
        "nero": nero,
        "mio": mio,
        "board": game_state.board,
        "mosse": game_state.move_history,
        "mossa": modello_prompt.mossa_classica(game_state.move_history),
        "pausa": False,
        "senza_orologio": False,
        "altri_stati": list(stati),
        "mosse_al_controllo": None,
        "inizio": getattr(game_state, "inizio_partita", None),
        "avversario": avversario,
    }
    return modello_prompt.prompt_per_input(dati, inizio=inizio, fine=fine)


# Le pause fra un tentativo e l'altro di riprendere il flusso della partita
# crescono, raddoppiando, fino alla massima; i tentativi falliti di fila
# prima di arrendersi, una decina di minuti senza rete (R19).
PAUSA_INIZIALE = 1
PAUSA_MASSIMA = 30
TENTATIVI_DI_FILA = 25
# I secondi di un collegamento che azzera il conto dei tentativi: un flusso
# che mandava una riga e si chiudeva si riapriva ogni secondo senza fine
# (R120).
COLLEGAMENTO_DURATO = 30


def _errore_permanente(errore):
    """Vero per gli errori che riprovando non passano: i 4xx, tranne il
    429 dei limiti, che passa aspettando (R120)."""
    codice = getattr(errore, "codice", None)
    return codice is not None and 400 <= codice < 500 and codice != 429


def _partita_finita(msg):
    """Vero se il messaggio del flusso dice che la partita e' finita."""
    if msg.get("type") == "gameFull":
        stato = (msg.get("state") or {}).get("status")
    elif msg.get("type") == "gameState":
        stato = msg.get("status")
    else:
        return False
    return stato not in (None, "created", "started")


def _play_worker(url, token, q, stop_event, tentativi=TENTATIVI_DI_FILA):
    """Segue la partita e, se la connessione cade, prova a riprenderla
    finche' la partita e' in corso, con pause che crescono; il conto dei
    tentativi riparte dopo un collegamento durato.

    Prima bastava un singhiozzo di rete per abbandonare la partita mentre su
    Lichess il tempo continuava a scorrere; poi i tentativi erano tre in
    tutta la partita, a due secondi l'uno dall'altro, e senza rete finivano
    in pochi secondi, con le domande di fine partita a partita in corso
    (R19). Gli errori che riprovando non passano, come il 404 di una partita
    che non c'e', si dicono subito; un flusso tagliato a meta' blocco e'
    una caduta come le altre; e l'eof arriva sempre, anche dopo un errore
    che nessuno aspetta, perche' la partita non resti muta (R120).
    """
    try:
        falliti = 0
        finita = False
        # Il numero di mosse visto per ultimo, dai collegamenti di prima e
        # da questo: un collegamento conta come vivo se la partita si muove
        # (R177), anche all'indietro, con un ritiro. Prima si teneva il
        # massimo, e dopo un ritiro le mosse nuove restavano sotto e non
        # contavano (R216).
        mosse_viste = None
        while not stop_event.is_set():
            risposta, errore = rete.apri(url, token=token, timeout=rete.TIMEOUT_STREAM)
            if _errore_permanente(errore):
                q.put({"type": "error", "error": errore})
                break
            durato = False
            if not errore:
                inizio = time.monotonic()
                mosso = False
                try:
                    with risposta as resp:
                        for line in resp:
                            if stop_event.is_set():
                                break
                            if line.strip():
                                msg = json.loads(line.decode("utf-8"))
                                quante = _mosse_del_messaggio(msg)
                                if quante is not None:
                                    mosso = mosso or (mosse_viste is not None and quante != mosse_viste)
                                    mosse_viste = quante
                                finita = finita or _partita_finita(msg)
                                q.put(msg)
                    errore = ""
                # Il motivo in parole: prima arrivava all'utente il testo
                # grezzo dell'eccezione, in inglese (R162).
                except ValueError:
                    errore = _("Lichess ha mandato una riga che non si legge.")
                except (OSError, http.client.HTTPException):
                    errore = _("Il collegamento con Lichess si e' interrotto.")
                # Un collegamento vivo azzera il conto: durato, o con la
                # partita che si muove. Prima solo dopo trenta secondi, e un
                # collegamento vero caduto prima contava come una rete morta
                # (R120, R162); poi bastavano due righe, e un flusso che
                # manda la partita e si chiude, senza mosse nuove, si
                # riprendeva per sempre (R177).
                durato = mosso or time.monotonic() - inizio >= COLLEGAMENTO_DURATO
            # A partita finita il flusso si chiude, e non si riprende.
            if stop_event.is_set() or finita:
                break
            falliti = 1 if durato else falliti + 1
            if falliti >= tentativi:
                q.put({"type": "error", "error": errore or _("Lichess ha chiuso il collegamento.")})
                break
            q.put({"type": "riconnessione", "tentativo": falliti, "motivo": errore})
            stop_event.wait(min(PAUSA_MASSIMA, PAUSA_INIZIALE * 2 ** (falliti - 1)))
    finally:
        q.put({"type": "eof"})


def _mosse_del_messaggio(msg):
    """Quante mosse dice un messaggio del flusso della partita, gameFull o
    gameState, o None per gli altri (R177)."""
    if not isinstance(msg, dict):
        return None
    stato = msg.get("state") if msg.get("type") == "gameFull" else msg if msg.get("type") == "gameState" else None
    if not isinstance(stato, dict):
        return None
    return len(str(stato.get("moves") or "").split())


def send_action(game_id, token, action, uci=None, chat_text=None, motivo=None):
    """Invia mossa, resa, patta o messaggio. Restituisce vero o falso e, se
    riceve una lista in motivo, vi lascia la spiegazione del rifiuto."""
    url = f"https://lichess.org/api/board/game/{game_id}/{action}"
    if action == "move":
        url += f"/{uci}"
    dati = (
        {"room": "player", "text": chat_text}
        if action == "chat" and chat_text
        else None
    )
    riuscito, errore = rete.invia(url, token=token, dati=dati)
    if not riuscito and motivo is not None:
        motivo.append(errore)
    return riuscito


def secondi_al_reclamo(game_state):
    """I secondi che restano prima di poter reclamare la vittoria contro un
    avversario che se ne e' andato; zero se si puo' gia' (R83)."""
    claim_in = getattr(game_state, "claim_win_in_seconds", 0) or 0
    if claim_in <= 0:
        return 0
    passati = int(time.time() - getattr(game_state, "opponent_gone_time", time.time()))
    return max(0, claim_in - passati)


def offerte_dell_avversario(game_state, msg):
    """Le righe da dire per le offerte nuove dell'avversario in un
    gameState: la patta e il ritiro della mossa, una volta per offerta.
    Prima wdraw, bdraw, wtakeback e btakeback non si leggevano, e l'utente
    non sapeva dell'offerta (R72)."""
    avversario = "b" if game_state.my_color == chess.WHITE else "w"
    righe = []
    for campo, attributo, testo in (
        (f"{avversario}draw", "patta_offerta", _("L'avversario offre patta: draw accetta, nodraw rifiuta.")),
        (f"{avversario}takeback", "ritiro_chiesto", _("L'avversario chiede di ritirare la mossa: takeback accetta, notakeback rifiuta.")),
    ):
        attiva = bool(msg.get(campo))
        if attiva and not getattr(game_state, attributo, False):
            righe.append(testo)
        setattr(game_state, attributo, attiva)
    return righe


def suono_dell_offerta():
    """Tre note che salgono e tornano, da sinistra a destra: l'avversario
    offre patta o chiede il ritiro (R72)."""
    Acusticator([523.0, 0.06, -0.5, config.VOLUME, 784.0, 0.06, 0.5, config.VOLUME, 523.0, 0.1, 0, config.VOLUME], kind=3, adsr=[2, 10, 80, 10])


def suono_dell_invio_fallito():
    """Tre note che scendono, un tritono: l'invio a Lichess non e' riuscito."""
    Acusticator(["b4", 0.07, 0, config.VOLUME, "f4", 0.07, 0, config.VOLUME, "b3", 0.25, 0, config.VOLUME], kind=2, adsr=[2, 10, 70, 20])


# Il suono di ogni conferma di Lichess, uno per azione e mai lo stesso per
# due, dalla collezione di GBUtils, dove Orologic li firma: prima suonava solo
# il fallimento, e la conferma era una riga muta (issue 76, Gabriele, 30
# novembre 2026). La chat ha meteora_dove_sono, il suono di Dove sono in
# MeTeOra, scelto da lui. I rifiuti delle offerte dell'avversario, nodraw e
# notakeback, hanno il loro dalla 9.7.1.
SUONI_DELLE_CONFERME = {
    "chat": "meteora_dove_sono",
    "draw/yes": "orologic_patta_offerta",
    "takeback/yes": "orologic_ritiro_chiesto",
    "abort": "orologic_annullamento_chiesto",
    "claim-draw": "orologic_patta_reclamata",
    "claim-victory": "orologic_vittoria_reclamata",
    "draw/no": "orologic_patta_rifiutata",
    "takeback/no": "orologic_ritiro_rifiutato",
}


def suona_l_esito(msg):
    """Il suono dell'esito di un invio a Lichess: il fallimento ha il suo
    tritono, la conferma il preset della sua azione, se ne ha uno."""
    if not msg.get("riuscito"):
        suono_dell_invio_fallito()
        return
    preset = SUONI_DELLE_CONFERME.get(msg.get("azione"))
    if preset:
        Acusticator.play(preset, volume=config.VOLUME)


def manda_il_messaggio(q, game_id, token, testo):
    """Il messaggio in chat: a invio fatto la riga lo ripete, Tu dici e il
    messaggio, come quelli in arrivo dicono chi parla. Prima diceva solo
    Messaggio inviato (issue 76)."""
    invia_e_riferisci(
        q, game_id, token, "chat", testo=testo,
        riuscita=_("Tu dici: {testo}").format(testo=testo), fallita=_("Il messaggio non e' arrivato a Lichess."),
    )


def _e_un_rifiuto(codice):
    """Vero per un codice HTTP con cui Lichess rifiuta una richiesta
    arrivata (R177)."""
    return isinstance(codice, int) and 400 <= codice < 500 and codice != 429


def invia_e_riferisci(q, game_id, token, azione, uci=None, testo=None, riuscita=None, fallita=""):
    """Manda l'azione a Lichess in un filo suo e ne mette l'esito nella coda
    dei messaggi della partita: la conferma, riuscita, solo a invio fatto,
    e il fallimento, con il motivo di Lichess, sempre. Prima l'esito si
    ignorava, e le conferme arrivavano prima dell'invio: chi credeva di
    aver mosso aspettava, col suo orologio che correva (R18). Col messaggio
    va l'azione, che sceglie il suono della conferma (issue 76). Gli invii in
    volo si contano, perche' la fine della partita li aspetti (R214)."""

    def filo():
        try:
            _invia(q, game_id, token, azione, uci, testo, riuscita, fallita)
        finally:
            with _IN_VOLO_LUCCHETTO:
                _IN_VOLO[id(q)] = _IN_VOLO.get(id(q), 1) - 1

    with _IN_VOLO_LUCCHETTO:
        _IN_VOLO[id(q)] = _IN_VOLO.get(id(q), 0) + 1
    threading.Thread(target=filo, daemon=True, name="invio a Lichess").start()


# Gli invii a Lichess in volo, per coda della partita (R214).
_IN_VOLO = {}
_IN_VOLO_LUCCHETTO = threading.Lock()
# I secondi che la fine della partita aspetta gli invii in volo.
ATTESA_DEGLI_INVII = 3.0


def esiti_rimasti(q, attesa=ATTESA_DEGLI_INVII):
    """A partita finita: aspetta per poco gli invii ancora in volo, e dice e
    suona gli esiti rimasti in coda. Quando il flusso portava la fine della
    partita prima della risposta a un invio, come succede col reclamo della
    vittoria o con l'annullamento, la conferma e il suo suono si perdevano
    (R214)."""
    limite = time.monotonic() + attesa
    while time.monotonic() < limite:
        with _IN_VOLO_LUCCHETTO:
            if _IN_VOLO.get(id(q), 0) <= 0:
                break
        time.sleep(0.05)
    with _IN_VOLO_LUCCHETTO:
        _IN_VOLO.pop(id(q), None)
    while True:
        try:
            msg = q.get_nowait()
        except queue.Empty:
            return
        if isinstance(msg, dict) and msg.get("type") == "esito_invio":
            sys.stdout.write(msg["testo"] + "\n")
            suona_l_esito(msg)


def _invia(q, game_id, token, azione, uci, testo, riuscita, fallita):
    """Il lavoro del filo di invia_e_riferisci."""
    motivo = []
    if send_action(game_id, token, azione, uci, testo, motivo=motivo):
        if riuscita:
            q.put({"type": "esito_invio", "testo": riuscita, "riuscito": True, "azione": azione})
        return
    # Arrivata e rifiutata, con la risposta di Lichess: si dice solo il suo
    # motivo. Prima la frase del non arrivato veniva prima, e le due si
    # contraddicevano (R162).
    # Rifiutata vuol dire arrivata: i codici 4xx, tranne il 429 del limite
    # di frequenza. Col 429 e coi 5xx la mossa non e' arrivata, e la frase
    # lo dice: prima ogni codice valeva un rifiuto (R177).
    rifiutata = any(_e_un_rifiuto(getattr(parte, "codice", None)) for parte in motivo)
    parti = [parte for parte in motivo if parte] if rifiutata else [fallita, *[parte for parte in motivo if parte]]
    # Col 429 la frase di rete.py diceva che Orologic aspettava e riprovava,
    # ma l'invio non lo riprova nessuno: chi ci credeva aspettava col suo
    # orologio che correva. Si dice quando riprovare, a mano (R217).
    if any(getattr(parte, "codice", None) == 429 for parte in motivo):
        parti = [fallita, _("Lichess sta limitando le richieste: riprova fra {n} secondi.").format(n=int(rete.attesa_residua()) + 1)]
    q.put({"type": "esito_invio", "testo": " ".join(parti).strip(), "riuscito": False, "azione": azione})


def async_play_loop(q, game_state):
    def fornisci():
        strato.fornisci(lambda: cruscotto.dati_di(game_state), _comandi_delle_righe(_righe_del_gioco(game_state)))

    fornisci()
    buf = []

    def get_prompt():
        stati = []
        if getattr(game_state, "premove", None):
            stati.append(f"[{game_state.premove}]")

        if hasattr(game_state, "opponent_gone") and game_state.opponent_gone:
            rem = secondi_al_reclamo(game_state)
            if rem > 0:
                stati.append(_(" [RECLAMA TRA {rem}s] ").format(rem=rem).strip())
            else:
                stati.append(_(" [RECLAMA] ").strip())

        mio = game_state.my_color
        avversario = (
            game_state.black_player if mio == chess.WHITE else game_state.white_player
        )
        return _corpo_del_prompt(game_state, mio, avversario, stati)

    memoria = {}

    def refresh_line():
        ui.pulisci_riga()
        # Con la scacchiera ferma gli eventi passano, e sotto di loro torna
        # la riga che chiede un tasto, non il prompt.
        if ui.vista_ferma(game_state):
            sys.stdout.write(ui.riga_vista_ferma())
            sys.stdout.flush()
        else:
            ui.scrivi_prompt(memoria, get_prompt(), buf)

    last_refresh = time.time()
    refresh_line()

    while True:
        refresh_interval = getattr(game_state, "refresh_interval", 1)
        if (
            refresh_interval > 0
            and not ui.vista_ferma(game_state)
            and time.time() - last_refresh >= refresh_interval
        ):
            # Il rinfresco periodico: nella finestra non si annuncia.
            with strato.rinfresco():
                refresh_line()
            last_refresh = time.time()
        try:
            msg = q.get_nowait()
            # Alla riconnessione gameFull porta lo stato di adesso: passa dal
            # ramo di gameState, che annuncia le mosse giocate a rete giu', le
            # offerte, la premossa e la fine della partita. Prima la partita
            # si ricostruiva in silenzio, e chi aveva il tratto non lo sapeva
            # mentre il suo orologio correva (R119).
            if msg.get("type") == "gameFull" and game_state.started:
                msg = {**(msg.get("state") or {}), "type": "gameState"}
            if msg.get("type") == "eof":
                sys.stdout.write("\n" + _("Connessione al server chiusa.") + "\n")
                return None
            elif msg.get("type") == "esito_invio":
                ui.pulisci_riga()
                sys.stdout.write(msg["testo"] + "\n")
                suona_l_esito(msg)
                refresh_line()
            elif msg.get("type") == "riconnessione":
                motivo = msg.get("motivo") or _("connessione interrotta")
                sys.stdout.write(
                    "\n"
                    + _(
                        "Riprovo a collegarmi alla partita, tentativo {n}. {motivo}"
                    ).format(n=msg.get("tentativo", 1), motivo=motivo)
                    + "\n"
                )
                sys.stdout.flush()
                continue
            elif msg.get("type") == "error":
                # Un rifiuto che riprovando non passa: l'attesa di uno
                # svizzero non deve riaprire la partita di continuo.
                game_state.rifiutata = _errore_permanente(msg.get("error"))
                sys.stdout.write(
                    "\n"
                    + _("Collegamento alla partita perduto. {motivo}").format(
                        motivo=msg.get("error")
                    )
                    + "\n"
                )
                return None
            elif msg.get("type") == "gameFull":
                game_state.game_id = msg.get("id")
                if msg.get("createdAt"):
                    game_state.inizio_partita = msg["createdAt"] / 1000
                game_state.tournament_id = msg.get("tournamentId")
                clock_data = msg.get("clock", {})
                game_state.clock_increment = (
                    int(clock_data.get("increment", 0)) / 1000.0
                )
                w = msg.get("white", {})
                b = msg.get("black", {})

                w_name = w.get("name", w.get("id", _("Anonimo")))
                if "aiLevel" in w:
                    w_name = _("Stockfish livello {level}").format(level=w["aiLevel"])
                w_rat = w.get("rating", "?")

                b_name = b.get("name", b.get("id", _("Anonimo")))
                if "aiLevel" in b:
                    b_name = _("Stockfish livello {level}").format(level=b["aiLevel"])
                b_rat = b.get("rating", "?")

                game_state.white_player = f"{w_name} ({w_rat})"
                game_state.black_player = f"{b_name} ({b_rat})"

                if w.get("id") == game_state.my_username.lower():
                    game_state.my_color = chess.WHITE
                elif b.get("id") == game_state.my_username.lower():
                    game_state.my_color = chess.BLACK
                # Riaprendo una partita, il berserk gia' dichiarato da una
                # parte o dall'altra sta nello stato iniziale.
                stato_iniziale = msg.get("state") or {}
                mio_bianco = game_state.my_color == chess.WHITE
                if stato_iniziale.get("wbrsk" if mio_bianco else "bbrsk"):
                    game_state.berserk = True
                if stato_iniziale.get("bbrsk" if mio_bianco else "wbrsk"):
                    game_state.berserk_avversario = True

                variant = msg.get("variant", {}).get("key", "standard")
                if not variante_giocabile(variant):
                    _variante_non_giocabile(game_state, msg.get("variant", {}))
                    return None
                prepara_la_variante(game_state, variant)
                prepara_la_partenza(game_state, msg.get("initialFen", "startpos"))

                state = msg.get("state", {})
                moves = state.get("moves", "").strip()
                # Anche alla riconnessione: la storia si ricostruisce, non
                # si accoda (R16).
                ricostruisci_le_mosse(game_state, moves.split(" ") if moves else [])
                # La plancia prende i comandi che dipendono dalla partita: .v
                # nelle varianti, e il berserk nei tornei arena, che prima
                # arrivava solo dopo il primo comando (issue 77); a mosse
                # contate, perche' in uno svizzero la patta dipende da quante
                # sono (issue 57).
                fornisci()

                if "wtime" in state and state.get("wtime") is not None:
                    game_state.white_time = int(state.get("wtime")) / 1000.0
                if "btime" in state and state.get("btime") is not None:
                    game_state.black_time = int(state.get("btime")) / 1000.0
                game_state.last_clock_sync = time.time()

                ui.pulisci_riga()
                sys.stdout.write(
                    _("Partita: {wp} vs {bp}\n").format(
                        wp=game_state.white_player, bp=game_state.black_player
                    )
                )
                col_str = (
                    _("Bianco") if game_state.my_color == chess.WHITE else _("Nero")
                )
                sys.stdout.write(_("Tu sei il {c}!\n").format(c=col_str))
                if varianti.nome(game_state.board):
                    sys.stdout.write(_("Variante: {variante}.").format(variante=varianti.nome(game_state.board)) + "\n")
                game_state.started = True
                segna_la_partenza(game_state, state)
                avviso = avviso_della_prima_mossa(game_state, state)
                if avviso:
                    sys.stdout.write(avviso + "\n")
                # Lo stato della prima gameFull vale come quello di
                # gameState: le offerte fatte prima di entrare, e una partita
                # gia' finita. Prima non si guardavano (R162).
                for riga in offerte_dell_avversario(game_state, state):
                    ui.pulisci_riga()
                    sys.stdout.write(riga + "\n")
                    suono_dell_offerta()
                if state.get("status", "started") not in ("created", "started"):
                    _annuncia_la_fine(game_state, state)
                    return None
                refresh_line()

            elif msg.get("type") == "gameState":
                for riga in offerte_dell_avversario(game_state, msg):
                    ui.pulisci_riga()
                    sys.stdout.write(riga + "\n")
                    suono_dell_offerta()
                    refresh_line()
                moves = msg.get("moves", "").strip()
                new_moves = moves.split(" ") if moves else []
                # Un elenco che non prolunga quello locale, dopo un ritiro
                # accettato, ricostruisce la partita (R17).
                if not prolunga(game_state, new_moves):
                    ritirate = len(new_moves) < len(game_state.move_history)
                    ricostruisci_le_mosse(game_state, new_moves)
                    ui.pulisci_riga()
                    if ritirate:
                        sys.stdout.write(_("Mosse ritirate: la scacchiera torna alla posizione di Lichess.") + "\n")
                    else:
                        # Un elenco diverso ma non piu' corto: prima si
                        # ricostruiva in silenzio, e le mosse nuove non si
                        # annunciavano (R162).
                        sys.stdout.write(_("Le mosse di Lichess sono diverse da quelle che avevo: la scacchiera torna alla posizione di Lichess.") + "\n")
                    refresh_line()
                current_ply = len(game_state.move_history)

                if len(new_moves) > current_ply:
                    # Apply new moves
                    for i in range(current_ply, len(new_moves)):
                        uci_move = new_moves[i]
                        move = game_state.board.parse_uci(uci_move)
                        desc = board_utils.DescribeMove(move, game_state.board)
                        san_move = game_state.board.san(move)

                        is_white_turn = game_state.board.turn == chess.WHITE
                        turn_name = (
                            game_state.white_player
                            if is_white_turn
                            else game_state.black_player
                        )

                        # Calculate and store time_spent and clk_time before push
                        if not hasattr(game_state, "move_times"):
                            game_state.move_times = []
                        if not hasattr(game_state, "clocks_history"):
                            game_state.clocks_history = []

                        if i == current_ply:
                            increment = getattr(game_state, "clock_increment", 0)
                            if is_white_turn:
                                time_spent = max(
                                    0.0,
                                    game_state.white_time
                                    - int(msg.get("wtime", 0)) / 1000.0
                                    + increment,
                                )
                                clk_time = int(msg.get("wtime", 0)) / 1000.0
                            else:
                                time_spent = max(
                                    0.0,
                                    game_state.black_time
                                    - int(msg.get("btime", 0)) / 1000.0
                                    + increment,
                                )
                                clk_time = int(msg.get("btime", 0)) / 1000.0
                        else:
                            time_spent = 0.0
                            clk_time = (
                                int(msg.get("wtime", 0)) / 1000.0
                                if is_white_turn
                                else int(msg.get("btime", 0)) / 1000.0
                            )

                        game_state.move_times.append(time_spent)
                        game_state.clocks_history.append(clk_time)

                        game_state.board.push(move)
                        game_state.move_history.append(san_move)
                        game_state.mosse_uci.append(uci_move)

                        ui.pulisci_riga()
                        sys.stdout.write(
                            _("{turn} gioca: {desc}\n").format(
                                turn=turn_name, desc=desc
                            )
                        )
                        if is_white_turn == (game_state.my_color == chess.WHITE):
                            # It was my move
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
                        else:
                            # Opponent played a move, meaning it's now my turn!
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
                            Acusticator(
                                [1000.0, 0.05, 0, config.VOLUME],
                                kind=1,
                                adsr=[0, 0, 100, 0],
                            )  # Extra beep for my turn

                # Alla trentesima mossa per parte la patta di uno svizzero
                # comincia a valere, e i suoi comandi arrivano alla plancia.
                if game_state.svizzero and current_ply < SEMIMOSSE_PRIMA_DELLA_PATTA <= len(game_state.move_history):
                    fornisci()
                # A mosse applicate, quando il tratto e' quello giusto (R76).
                segna_la_partenza(game_state, msg)
                avviso = avviso_della_prima_mossa(game_state, msg)
                if avviso:
                    ui.pulisci_riga()
                    sys.stdout.write(avviso + "\n")
                    refresh_line()
                if "wtime" in msg and msg.get("wtime") is not None:
                    game_state.white_time = int(msg.get("wtime")) / 1000.0
                if "btime" in msg and msg.get("btime") is not None:
                    game_state.black_time = int(msg.get("btime")) / 1000.0
                game_state.last_clock_sync = time.time()
                # Il berserk dell'avversario, nei tornei arena: lo si dice
                # una volta, perche' il suo tempo dimezzato cambia la partita.
                # I campi wbrsk e bbrsk lila li manda, ma la specifica non li
                # documenta: se mancano, semplicemente non si dice nulla.
                chiave = "bbrsk" if game_state.my_color == chess.WHITE else "wbrsk"
                if msg.get(chiave) and not getattr(game_state, "berserk_avversario", False):
                    game_state.berserk_avversario = True
                    ui.pulisci_riga()
                    sys.stdout.write(
                        _("L'avversario e' andato in berserk: il suo tempo e' dimezzato.")
                        + "\n"
                    )
                    refresh_line()

                status = msg.get("status", "started")
                if status not in ("created", "started"):
                    _annuncia_la_fine(game_state, msg)
                    return None

                # Evaluate premove
                if game_state.board.turn == game_state.my_color and game_state.premove:
                    try:
                        # Come la mossa scritta al proprio turno: in SAN, o
                        # in coordinate (R73).
                        try:
                            move = game_state.board.parse_san(game_state.premove)
                        except ValueError:
                            move = game_state.board.parse_uci(game_state.premove)
                        uci = move.uci()
                        ui.pulisci_riga()
                        sys.stdout.write(
                            _("Eseguo premove: {m}...\n").format(m=game_state.premove)
                        )
                        invia_e_riferisci(
                            q, game_state.game_id, game_state.token, "move", uci,
                            fallita=_("La mossa {m} non e' arrivata a Lichess.").format(m=game_state.premove),
                        )
                    # Come sopra: la partita online continua anche se un dato
                    # secondario non si legge.
                    except Exception:  # noqa: BLE001
                        ui.pulisci_riga()
                        sys.stdout.write(
                            _("La premove ({m}) non e' piu' valida.\n").format(
                                m=game_state.premove
                            )
                        )
                        # Il motivo della variante, come al proprio turno.
                        motivo = varianti.perche_non_vale(game_state.board, game_state.premove)
                        if motivo:
                            sys.stdout.write(motivo + "\n")
                    game_state.premove = None

                refresh_line()
            elif msg.get("type") == "chatLine":
                user = msg.get("username", _("Sistema"))
                text = msg.get("text", "")
                if user.lower() != game_state.my_username.lower() and user != "lichess":
                    ui.pulisci_riga()
                    sys.stdout.write(_("{u} dice: {t}\n").format(u=user, t=text))
                    Acusticator(
                        [800.0, 0.1, 0, config.VOLUME, 1200.0, 0.1, 0, config.VOLUME],
                        kind=2,
                    )
                    refresh_line()
            elif msg.get("type") == "opponentGone":
                gone = msg.get("gone")
                claim_in = msg.get("claimWinInSeconds")
                game_state.opponent_gone = gone
                game_state.claim_win_in_seconds = claim_in
                game_state.opponent_gone_time = time.time()
                if gone and not getattr(game_state, "opponent_gone_announced", False):
                    ui.pulisci_riga()
                    sys.stdout.write(
                        _(
                            "L'avversario ha lasciato la partita. Puoi reclamare la vittoria (comando: claim).\n"
                        )
                    )
                    Acusticator(
                        [400.0, 0.2, 0, config.VOLUME, 300.0, 0.2, 0, config.VOLUME],
                        kind=1,
                    )
                    game_state.opponent_gone_announced = True
                    refresh_line()
                elif not gone and game_state.opponent_gone_announced:
                    # Se l'avversario torna
                    game_state.opponent_gone_announced = False
                    ui.pulisci_riga()
                    sys.stdout.write(_("L'avversario e' tornato in partita.\n"))
                    Acusticator(
                        [300.0, 0.2, 0, config.VOLUME, 400.0, 0.2, 0, config.VOLUME],
                        kind=1,
                    )
                    refresh_line()
                elif gone:
                    refresh_line()  # To update the prompt with [CLAIM]
        except queue.Empty:
            pass

        if strato.kbhit():
            c = strato.getwch()
            if c in ("\x00", "\xe0"):
                strato.getwch()
                if not ui.vista_ferma(game_state):
                    continue
            if ui.vista_ferma(game_state):
                # Il tasto serve solo a tornare al prompt.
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
            elif c == "\x03" or c == "\x1b":  # Ctrl+C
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


def _stessa_categoria(nome, chiave):
    """Vero se il nome di una categoria della storia Elo, come King of the
    Hill o Three-check, e' quello della chiave della partita, kingOfTheHill o
    threeCheck: prima si confrontavano com'erano, e in queste varianti il
    resoconto usciva senza le statistiche dell'Elo (issue 77)."""

    def lettere(testo):
        return "".join(carattere for carattere in testo.lower() if carattere.isalnum())

    return lettere(nome) == lettere(chiave)


def show_post_game_report(game_id, token, username):
    print(_("Recupero Report Partita da Lichess (Attendi...)"))
    time.sleep(2)
    data, errore = rete.leggi_json(
        f"https://lichess.org/game/export/{game_id}?evals=true&clocks=true", token=token
    )
    if errore:
        print(_("Report della partita non recuperato. {motivo}").format(motivo=errore))
        return

    w = data.get("players", {}).get("white", {})
    b = data.get("players", {}).get("black", {})
    print(_("\n[Risultato Elo]"))
    rated = data.get("rated", False)
    if rated:

        def format_elo(p):
            name = p.get("user", {}).get("name", _("Anonimo"))
            rating = p.get("rating", "?")
            diff = p.get("ratingDiff")
            diff_str = f"+{diff}" if diff and diff > 0 else str(diff) if diff else "0"
            return f"{name}: {rating} ({diff_str})"

        print(_("Bianco ({b})").format(b=format_elo(w)))
        print(_("Nero ({n})").format(n=format_elo(b)))

        white_user = w.get("user", {}).get("name", "")
        black_user = b.get("user", {}).get("name", "")
        my_player = None
        if white_user.lower() == username.lower():
            my_player = w
        elif black_user.lower() == username.lower():
            my_player = b

        if my_player:
            rating = my_player.get("rating")
            diff = my_player.get("ratingDiff")
            if rating is not None and diff is not None:
                nelo = rating + diff
                from .lichess_stats import fetch_rating_history

                history_data = fetch_rating_history(username, token)
                if history_data:
                    perf_name = data.get("perf")
                    if not perf_name:
                        perf_name = data.get("speed")

                    if perf_name:
                        selected_item = next(
                            (
                                item
                                for item in history_data
                                if _stessa_categoria(item.get("name", ""), perf_name)
                            ),
                            None,
                        )
                        if selected_item:
                            points = selected_item.get("points", [])
                            elo_list = [pt[3] for pt in points]

                            if elo_list and elo_list[-1] == nelo:
                                elo = elo_list[:-1]
                            else:
                                elo = elo_list

                            if elo:
                                import statistics

                                celo = elo.count(nelo)
                                if celo == 0:
                                    print(
                                        _(
                                            "\nL'Elo {nelo} non è mai stato registrato prima in questa lista."
                                        ).format(nelo=nelo)
                                    )
                                else:
                                    print(
                                        _(
                                            "\nL'elo inserito, {nelo}, compare altre {celo} volte, in questa lista."
                                        ).format(nelo=nelo, celo=celo)
                                    )

                                omed = statistics.mean(elo)
                                elorange = max(elo) - min(elo)
                                if len(elo) > 2 and elorange > 0:
                                    pos_pct = (nelo - min(elo)) * 100 / elorange
                                    print(
                                        _(
                                            "Minimo / Valore inserito (posizionamento) / Massimo:\n\t{min_elo} / {nelo}=({pct:.3f}%) / {max_elo}."
                                        ).format(
                                            min_elo=min(elo),
                                            nelo=nelo,
                                            pct=pos_pct,
                                            max_elo=max(elo),
                                        )
                                    )

                                elo_after = elo + [nelo]
                                print(_("Nuovo ELO aggiunto."))
                                nmed = statistics.mean(elo_after)
                                print(
                                    _(
                                        "Variazione della media, prima / dopo / differenza:\n\t{omed:.3f} / {nmed:.3f} / {diff:.3f}"
                                    ).format(omed=omed, nmed=nmed, diff=nmed - omed)
                                )
    else:
        print(_("Partita amichevole (nessuna variazione Elo)."))

    from GBUtils import enter_escape

    enter_escape(_("\nPremi Invio per continuare..."))


def domande_di_fine_partita(game_state, token, username):
    """Dopo la partita: i tempi, se salvarli nel PGN, e il resoconto."""
    from GBUtils import enter_escape

    if enter_escape(
        _(
            "Vuoi vedere come hai usato il tempo a tua disposizione? (INVIO per si', ESC per no): "
        )
    ):
        board_utils.AnalizzaEStampaStatisticheTempo(
            game_state, color_filter=None
        )
        if enter_escape(
            _(
                "Desideri salvare i tempi mossa nel PGN? (INVIO per si', ESC per no): "
            )
        ):
            game_state.save_clock_times = True
    show_post_game_report(game_state.game_id, token, username)


@strato.in_partita
def play_game(game_id, token, username, svizzero=None, domande=True):
    """Gioca una partita su Lichess. Durante la partita gli avvisi delle sfide
    in arrivo sono solo un suono, per non coprire le mosse. svizzero e'
    l'identificativo dello svizzero della partita, che il flusso non dice.
    Con domande falso la partita finita si salva e basta: tempi e resoconto li
    propone chi l'ha aperta, perche' fra due turni il tempo e' poco (issue
    57). Restituisce lo stato della partita."""
    from . import lichess_eventi

    # Chiudendo Orologic, o su un errore, a partita in corso la ricostruzione
    # locale si salva comunque (R107).
    aperta = {"svizzero": svizzero, "domande": domande}
    with lichess_eventi.solo_suono(game_id), strato.salvataggio_d_emergenza(lambda: _salvataggio_d_emergenza(aperta.get("stato"))):
        return _gioca_partita(game_id, token, username, aperta)


def _gioca_partita(game_id, token, username, aperta=None):
    url_partita = f"https://lichess.org/api/board/game/stream/{game_id}"

    q = queue.Queue()
    stop_event = threading.Event()
    t = threading.Thread(
        target=_play_worker, args=(url_partita, token, q, stop_event), daemon=True
    )
    t.start()

    from GBUtils import enter_escape

    print(
        _(
            "\nConnessione al tavolo in corso... (Premi ESC o digita . per abbandonare la visuale)"
        )
    )

    board = board_utils.CustomBoard()
    game_state = GamePlayState(board, username)
    game_state.token = token
    if aperta is not None:
        aperta["stato"] = game_state
        game_state.svizzero = aperta.get("svizzero")

    while True:
        user_input = async_play_loop(q, game_state)

        if user_input is None:
            # Le conferme degli invii che hanno chiuso la partita, arrivate
            # dopo la fine (R214).
            esiti_rimasti(q)
            # Una partita in una variante che la scacchiera non sa giocare:
            # niente da salvare, e il flusso si chiude (R20).
            if getattr(game_state, "variante_non_giocabile", False):
                stop_event.set()
                break
            ui.svuota_tastiera()
            if len(game_state.move_history) > SEMIMOSSE_NON_SALVATE and (aperta or {}).get("domande", True):
                # Il PGN si salva comunque, anche chiudendo Orologic durante
                # le domande o il resoconto: prima si salvava solo alla fine
                # di tutto, e si perdeva (R83).
                try:
                    domande_di_fine_partita(game_state, token, username)
                finally:
                    save_lichess_game(game_state, getattr(game_state, "winner", "*"))
            elif si_salva(game_state):
                # Senza domande, o una partita di torneo troppo corta per
                # analizzarla.
                save_lichess_game(game_state, getattr(game_state, "winner", "*"))
            # Una partita di torneo senza un vincitore non e' finita: si e'
            # perso il collegamento, e lo si e' gia' detto.
            elif not di_torneo(game_state) or getattr(game_state, "winner", None) is not None:
                print(
                    _(
                        "\nPartita terminata con 5 o meno mosse. Salto l'analisi e il salvataggio."
                    )
                )
            break

        user_input = user_input.strip()
        if not user_input:
            if game_state.premove:
                game_state.premove = None
                print(_("Premove annullata."))
            continue

        if user_input == "." or user_input.lower() == ".q":
            if enter_escape(
                _(
                    "Vuoi davvero disconnetterti da questa partita? Non la abbandonerai su Lichess (Invio = Si', Esc = No): "
                )
            ):
                # Lasciata apposta, e non per la rete caduta: l'attesa di uno
                # svizzero non la riapre da sola (issue 57).
                game_state.lasciata = True
                stop_event.set()
                break
            continue

        if user_input.startswith("_"):
            chat_text = user_input[1:].strip()
            if chat_text:
                manda_il_messaggio(q, game_id, token, chat_text)
            continue

        cmd = user_input.lower()
        rifiuto = rifiuto_dello_svizzero(cmd, game_state)
        if rifiuto:
            Acusticator([600.0, 0.6, 0, config.VOLUME], adsr=[5, 0, 35, 90])
            print(rifiuto)
            continue
        if cmd == "resign":
            if enter_escape(
                _("Sei sicuro di voler abbandonare (resign)? (Invio = Si', Esc = No): ")
            ):
                invia_e_riferisci(q, game_id, token, "resign", fallita=_("L'abbandono non e' arrivato a Lichess."))
            continue
        elif cmd == "draw":
            invia_e_riferisci(
                q, game_id, token, "draw/yes",
                riuscita=_("Offerta di patta inviata."), fallita=_("L'offerta di patta non e' arrivata a Lichess."),
            )
            continue
        elif cmd in (".berserk", "berserk"):
            berserk(game_id, token, game_state)
            continue
        elif cmd == "takeback":
            invia_e_riferisci(
                q, game_id, token, "takeback/yes",
                riuscita=_("Richiesta di annullamento mossa inviata."),
                fallita=_("La richiesta di annullamento non e' arrivata a Lichess."),
            )
            continue
        # Rifiutare le offerte dell'avversario e reclamare la patta: prima
        # mancavano (R72).
        elif cmd == "nodraw":
            invia_e_riferisci(q, game_id, token, "draw/no", riuscita=_("Patta rifiutata."), fallita=_("Il rifiuto della patta non e' arrivato a Lichess."))
            continue
        elif cmd == "notakeback":
            invia_e_riferisci(q, game_id, token, "takeback/no", riuscita=_("Ritiro della mossa rifiutato."), fallita=_("Il rifiuto del ritiro non e' arrivato a Lichess."))
            continue
        elif cmd == "claimdraw":
            invia_e_riferisci(q, game_id, token, "claim-draw", riuscita=_("Patta reclamata."), fallita=_("Il reclamo della patta non e' arrivato a Lichess."))
            continue
        elif cmd == "claim":
            # I secondi che restano, come li mostra il prompt: prima si
            # guardavano quelli iniziali, e col prompt gia' a RECLAMA il
            # comando diceva ancora troppo presto (R83).
            if secondi_al_reclamo(game_state) > 0:
                print(
                    _(
                        "Troppo presto. Potrai reclamare la vittoria tra {s} secondi."
                    ).format(s=secondi_al_reclamo(game_state))
                )
            else:
                print(_("Tentativo di reclamare la vittoria (claim victory)..."))
                # Col motivo del rifiuto, come gli altri invii (R139).
                invia_e_riferisci(
                    q, game_id, token, "claim-victory",
                    riuscita=_("Vittoria reclamata con successo!"), fallita=_("Impossibile reclamare la vittoria in questo momento."),
                )
            continue
        elif cmd == "abort":
            # L'annullamento della Board API, finche' Lichess lo permette,
            # nelle prime mosse: prima mancava (R139).
            if enter_escape(_("Vuoi annullare la partita? Lichess lo permette solo nelle prime mosse (Invio = Si', Esc = No): ")):
                invia_e_riferisci(q, game_id, token, "abort", riuscita=_("Richiesta di annullamento inviata."), fallita=_("L'annullamento non e' arrivato a Lichess."))
            continue

        if handle_exploration_command(user_input, game_state):
            continue

        if ui.comandi_orologio(cmd, game_state):
            if cmd == ".6":
                continue
        elif ui.comandi_lettura(cmd, game_state) or comando_della_variante(cmd, game_state):
            pass
        elif cmd == ".?":
            print(_("\nComandi disponibili per giocare:"))
            for riga in chiavi_dei_menu.righe_dell_aiuto(_righe_del_gioco(game_state)):
                print(riga)
        else:
            if not game_state.started:
                print(_("La partita non e' ancora iniziata!"))
                continue

            # A tratto altrui e' una premossa: si controlla al proprio turno,
            # sulla posizione di allora. Convalidata su quella di adesso, come
            # se fosse dell'avversario, quasi ogni premossa vera riceveva
            # "Mossa non valida" (R73).
            # Solo cio' che ha la forma di una mossa: prima anche un comando
            # sbagliato diventava premossa, senza il suono d'errore (R121).
            if game_state.board.turn != game_state.my_color:
                premossa = board_utils.NormalizeMove(user_input)
                # Fuori da Crazyhouse la chiocciola non e' di nessuna mossa.
                fuori_dalla_tasca = "@" in premossa and varianti.nome(game_state.board) != varianti.nome_della_chiave("crazyhouse")
                if fuori_dalla_tasca or not board_utils.ha_la_forma_di_una_mossa(premossa):
                    Acusticator([600.0, 0.6, 0, config.VOLUME], adsr=[5, 0, 35, 90])
                    print(_("Mossa non valida. Digita .? per l'aiuto."))
                    continue
                # Senza i segni: Nf3! passava la forma, e al proprio turno
                # si dichiarava non piu' valida (R177).
                game_state.premove = board_utils.senza_i_segni(premossa)
                print(_("Premove impostata: {m}. Verra' giocata al tuo turno.").format(m=game_state.premove))
                continue

            try:
                # Senza i segni, come la premossa: Nf3! valeva da premossa
                # e al proprio turno era una mossa non valida (R215).
                raw_input = board_utils.senza_i_segni(board_utils.NormalizeMove(user_input))
                move = game_state.board.parse_san(raw_input)
                is_valid = True
            except ValueError:
                try:
                    move = game_state.board.parse_uci(raw_input)
                    is_valid = True
                except ValueError:
                    is_valid = False

            if is_valid:
                invia_e_riferisci(
                    q, game_id, token, "move", move.uci(),
                    fallita=_("La mossa {m} non e' arrivata a Lichess.").format(m=raw_input),
                )
            else:
                Acusticator([600.0, 0.6, 0, config.VOLUME], adsr=[5, 0, 35, 90])
                print(_("Mossa non valida. Digita .? per l'aiuto."))
                # Il perche', quando e' la variante a vietarla (issue 77).
                motivo = varianti.perche_non_vale(game_state.board, raw_input)
                if motivo:
                    print(motivo)
    return game_state
