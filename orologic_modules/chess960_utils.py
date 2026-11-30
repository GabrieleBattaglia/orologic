# Orologic, Fischer Random: posizioni, arrocchi e header PGN.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5, modalita' auto).

"""Modulo centralizzato per la gestione della variante Chess960 (Fischer Random).
Espone funzioni per generare posizioni, configurare il motore e interagire con l'utente.
"""

import random

from GBUtils import Acusticator, dgt

from . import board_utils, config, localizzazione
from .config import _

# Mappa simbolo pezzo → chiave nel dizionario L10N
PIECE_SYMBOL_TO_KEY = {
    "R": "rook",
    "N": "knight",
    "B": "bishop",
    "Q": "queen",
    "K": "king",
    "P": "pawn",
}


def get_random_pos_number():
    """Restituisce un intero casuale tra 0 e 959 (inclusi)."""
    return random.randint(0, 959)


def get_starting_board(pos_num):
    """Crea e restituisce un CustomBoard configurato per Chess960.
    Args:
        pos_num: Numero della posizione (0-959).
    Returns:
        Tupla (board, fen) con il CustomBoard e il FEN della posizione iniziale.
    """
    board = board_utils.CustomBoard.from_chess960_pos(pos_num)
    return board, board.fen()


def verifica_motore_chess960(engine_instance, e_chess960=True):
    """Guarda se il motore sa giocare a Fischer Random, senza toccarlo.

    Non c'e' niente da configurare: UCI_Chess960 e' una delle opzioni che
    python-chess si tiene per se' e imposta a ogni posizione, leggendo il
    flag chess960 della scacchiera. Scriverla a mano sollevava un errore,
    cannot set UCI_Chess960 which is automatically managed, che sembrava
    un rifiuto del motore e spaventava senza motivo: le analisi erano
    invece corrette. Qui si controlla soltanto che il motore dichiari
    quell'opzione, perche' un motore che non ce l'ha la variante non la
    sa giocare davvero.
    Args:
        engine_instance: Istanza del motore chess.engine.
        e_chess960: vero se la partita in corso e' una Fischer Random.
    """
    if engine_instance is None or not e_chess960:
        return False
    from . import engine as orologic_engine

    # Protette: con un motore morto una partita arbitrata Fischer Random
    # faceva cadere Orologic. Un motore che non dice le sue opzioni non
    # riceve l'avviso (R174).
    opzioni = orologic_engine.opzioni_del_motore(engine_instance)
    if opzioni and "UCI_Chess960" not in opzioni:
        print(
            _(
                "Attenzione: il motore non conosce la variante Fischer Random. Le analisi degli arrocchi saranno inattendibili."
            )
        )
        return False
    return True


def describe_960_position(board, pos_number=None):
    """Genera una descrizione testuale della posizione Chess960 iniziale.
    Usa i nomi delle colonne e dei pezzi dal dizionario di localizzazione attivo.
    Args:
        board: CustomBoard con la posizione Chess960.
        pos_number: Numero della posizione (opzionale, per il titolo).
    Returns:
        Stringa descrittiva della posizione.
    """
    L10N = localizzazione.L10N
    pieces_dict = L10N.get("pieces", {})
    columns_dict = L10N.get("columns", {})
    col_letters = "abcdefgh"
    lines = []
    if pos_number is not None:
        lines.append(_("Variante Fischer Random 960, numero {n}:").format(n=pos_number))
    else:
        # Il numero si ricava dalla posizione, ma non tutte le disposizioni ne
        # hanno uno: in quel caso si annuncia la variante e basta.
        num = board.chess960_pos()
        if num is None:
            lines.append(_("Variante Fischer Random 960:"))
        else:
            lines.append(_("Variante Fischer Random 960, numero {n}:").format(n=num))
    # Descrizione pezzo per colonna (prima traversa, da A a H)
    parts = []
    for i, col in enumerate(col_letters):
        piece = board.piece_at(i)
        if piece:
            piece_key = PIECE_SYMBOL_TO_KEY.get(piece.symbol().upper(), "")
            piece_name = pieces_dict.get(piece_key, {}).get(
                "name", piece.symbol().upper()
            )
        else:
            piece_name = "?"
        col_name = columns_dict.get(col, col).upper()
        parts.append(f"{col_name} {piece_name}")
    lines.append(", ".join(parts))
    return "\n".join(lines)


def setup_pgn_headers_chess960(pgn_game, board, starting_fen=None, posizione=None):
    """Configura gli header PGN per una partita Chess960.

    Args:
        pgn_game: Oggetto chess.pgn.Game.
        board: CustomBoard con posizione Chess960.
        starting_fen: FEN iniziale (se None, usa board.fen()).
        posizione: numero della posizione da 0 a 959, se conosciuto. Va
            negli header perche' identifica la partenza meglio del FEN, ed
            e' il modo in cui i giocatori si scambiano le posizioni.
    """
    pgn_game.headers["Variant"] = "Chess960"
    pgn_game.headers["SetUp"] = "1"
    pgn_game.headers["FEN"] = starting_fen if starting_fen else board.fen()
    if posizione is None:
        posizione = getattr(board, "chess960_pos", lambda: None)()
    if posizione is not None:
        pgn_game.headers["Chess960Position"] = str(posizione)
    pgn_game.setup(board)


def setup_fischer_random_board_interactive():
    """Logica interattiva per la configurazione di una posizione Fischer Random.
    Chiede all'utente una sequenza di 8 pezzi, '?' per una casuale, o '.' per annullare.
    Returns:
        Tupla (board, fen, pos_number) oppure (None, None, None) se annullato.
    """
    print(_("Configurazione Fischer Random (Chess960)"))
    while True:
        prompt = _(
            "\nInserisci la sequenza di 8 pezzi, '?' per una casuale, o '.' per annullare: "
        )
        user_input = dgt(prompt, kind="s").upper()
        if user_input == "?":
            pos_number = get_random_pos_number()
            board, starting_fen = get_starting_board(pos_number)
            piece_sequence = "".join(
                [board.piece_at(i).symbol().upper() for i in range(8)]
            )
            Acusticator(
                [
                    "c5",
                    0.1,
                    -0.8,
                    config.VOLUME,
                    "e5",
                    0.1,
                    0,
                    config.VOLUME,
                    "g5",
                    0.2,
                    0.8,
                    config.VOLUME,
                ],
                kind=1,
                adsr=[2, 8, 90, 0],
            )
            print(
                _("Posizione generata: {sequence} (Numero: {number})").format(
                    sequence=piece_sequence, number=pos_number
                )
            )
            print(describe_960_position(board, pos_number))
            return board, starting_fen, pos_number
        elif user_input == ".":
            return None, None, None
        elif len(user_input) != 8:
            print(_("Errore: la sequenza deve contenere 8 caratteri."))
            Acusticator(["b3", 0.2, 0, config.VOLUME], kind=2)
            continue
        else:
            # I diritti di arrocco vanno dichiarati nel FEN: senza, la partita
            # partirebbe con arrocco impossibile per entrambi i colori e la
            # posizione non verrebbe riconosciuta come una delle 960.
            fen_to_try = f"{user_input.lower()}/pppppppp/8/8/8/8/PPPPPPPP/{user_input} w KQkq - 0 1"
            try:
                board = board_utils.CustomBoard(fen_to_try, chess960=True)
            except ValueError:
                print(
                    _(
                        "Sequenza non valida: usa le lettere dei pezzi R N B Q K, una per colonna."
                    )
                )
                Acusticator(["a3", 0.3, 0, config.VOLUME], kind=2)
                continue
            pos_number = board.chess960_pos()
            if pos_number is None:
                print(
                    _(
                        "Questa disposizione non e' una posizione Fischer Random valida: servono due torri con il re in mezzo e gli alfieri su case di colore diverso."
                    )
                )
                Acusticator(["a3", 0.3, 0, config.VOLUME], kind=2)
                continue
            Acusticator(
                [
                    "c5",
                    0.1,
                    -0.8,
                    config.VOLUME,
                    "e5",
                    0.1,
                    0,
                    config.VOLUME,
                    "g5",
                    0.2,
                    0.8,
                    config.VOLUME,
                ],
                kind=1,
                adsr=[2, 8, 90, 0],
            )
            print(
                _("Posizione valida! Numero Chess960: {number}").format(
                    number=pos_number
                )
            )
            print(describe_960_position(board, pos_number))
            return board, fen_to_try, pos_number
