# Orologic, Easyfish: menu e costanti.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5, modalita' auto).

import os
import platform

import chess

from ..config import _


def _nome_computer():
    """Nome della macchina, con ripieghi: su sistemi senza la variabile
    COMPUTERNAME la vecchia concatenazione diretta faceva fallire l'import
    dell'intero sottopacchetto, e con esso l'avvio di Orologic."""
    for nome in (os.getenv("COMPUTERNAME"), os.getenv("HOSTNAME"), platform.node()):
        if nome:
            return nome
    return "PC"


# Defaults
DEFAULT_EVENT = _("Orologic's Game")
DEFAULT_SITE = f"{_nome_computer()}'s PC"
DEFAULT_ROUND = "-"
DEFAULT_WHITE_SURENAME = _("Bianco")
DEFAULT_WHITE_FIRSTNAME = ""
DEFAULT_BLACK_SURENAME = _("Nero")
DEFAULT_BLACK_FIRSTNAME = ""

# Chess conversion maps
PIECE_VALUES = {
    "R": 5,
    "r": 5,
    "N": 3,
    "n": 3,
    "B": 3,
    "b": 3,
    "Q": 9,
    "q": 9,
    "P": 1,
    "p": 1,
    "K": 0,
    "k": 0,
}

SAN_CHESSPIECES = {
    "P": chess.PAWN,
    "N": chess.KNIGHT,
    "B": chess.BISHOP,
    "R": chess.ROOK,
    "Q": chess.QUEEN,
    "K": chess.KING,
    "p": chess.PAWN,
    "n": chess.KNIGHT,
    "b": chess.BISHOP,
    "r": chess.ROOK,
    "q": chess.QUEEN,
    "k": chess.KING,
}

# Menus
MNMAIN = {
    ".": _("Indietro"),
    ".?": _("Mostra questo menu"),
    "_[commento]": _("Aggiungi un commento alla mossa corrente"),
    ".a#": _("Analizza la posizione per # secondi"),
    ".al#": _("Analizza la posizione con # linee"),
    ".ac#": _(
        "Scrivi nel commento valutazione, mossa migliore e linea; con # nuova analisi"
    ),
    ".b": _("Mostra scacchiera mini"),
    ".be": _("Editor della scacchiera"),
    ".bm": _("Bilancio materiale"),
    ".d": _("Menu per disegnare frecce e cerchi"),
    ".e": _("Modalità esplorazione"),
    ".na": _("Navigatore della partita: le mosse e le varianti in un albero, nella finestra"),
    ".fg": _("FEN in Partita. Incolla dagli appunti"),
    ".g": _("Gioca contro il motore da questa posizione"),
    ".gf": _("Partita in FEN. Copia negli appunti"),
    ".gp": _("Partita in PGN. Copia negli appunti"),
    ".gb": _("Scacchiera in caratteri, con tratto e FEN. Copia negli appunti"),
    ".i": _("Salva immagine della scacchiera corrente in PDF"),
    ".ii": _("Impostazioni grafica immagine (colori, dimensioni, ecc.)"),
    ".cs": _(
        "Attiva/Disattiva condivisione scacchiera (finestra grafica per didattica)"
    ),
    ".csb": _("Fissa orientamento scacchiera condivisa sul Bianco"),
    ".csn": _("Fissa orientamento scacchiera condivisa sul Nero"),
    ".cst": _("Ripristina orientamento scacchiera condivisa in base al turno"),
    ".cso": _("Attiva/Disattiva visualizzazione output di testo sotto la scacchiera"),
    ".k#": _("Vai alla mossa numero #"),
    ".pa": _("Apri una partita salvata nella cartella pgn"),
    ".pg": _("PGN in Partita. Incolla dagli appunti"),
    ".l": _("Visualizza la lista delle mosse giocate"),
    ".n": _("Nuova partita da zero"),
    ".o": _("Analisi automatica OAA della partita"),
    ".pt": _("Imposta i Tag PGN per la partita corrente"),
    ".u": _("Annulla ultima semimossa (Undo)"),
    ".v": _("Inizia una nuova variante (al prossimo inserimento mossa)"),
    ".vm": _("Promuovi la variante corrente a linea principale"),
    ",[pezzo]": _("Nome di un pezzo per localizzarlo"),
    # Funzionavano gia', da handle_exploration_command, ma non stavano ne'
    # nell'aiuto ne' nel menu della finestra (issue 86).
    "-": _("Riepilogo dei pezzi Bianchi"),
    "+": _("Riepilogo dei pezzi Neri"),
    "/[col]": _("Esplora diagonale alto-destra"),
    "\\[col]": _("Esplora diagonale alto-sinistra"),
    "-[pezzo_casa]": _("Pezzo e casa per vederne le mosse"),
    "-[colonna]": _("Colonna da A a H per vedere i pezzi presenti"),
    "-[riga]": _("Riga da 1 a 8 per vedere i pezzi presenti"),
    "[mossa]": _("Qualsiasi mossa legale in formato SAN, es. d4"),
}

MNEXPLORER = {
    "a": _("Vai alla mossa precedente"),
    "d": _("Vai alla mossa successiva"),
    "w": _("Su (selezione variante)"),
    "x": _("Giù (selezione variante)"),
    "u": _("Elimina (taglia) la mossa/variante corrente"),
    "i": _("Aggiungi una mossa alla partita o alla variante"),
    "_": _("Scrivi il commento della mossa"),
    "q": _("Salta alla prima mossa"),
    "e": _("Salta all'ultima mossa"),
    "z": _("Esci dalla variante corrente"),
    "b": _("Mostra la scacchiera corrente"),
    "c": _("Mostra di nuovo il commento"),
    "s": _("Esegui analisi"),
    "r": _("Imposta i secondi per l'analisi"),
    "t": _("Imposta numero di linee di analisi"),
    "?": _("Vedi questo aiuto"),
    ".": _("Torna al menu principale"),
}

MNEDITOR = {
    ".": _("Fine editing e salva posizione"),
    ".v": _("Svuota la scacchiera (lascia solo i Re)"),
    ".i": _("Imposta scacchiera alla posizione iniziale standard"),
    ".t": _("Cambia il turno (Bianco/Nero)"),
    ".c": _("Imposta diritti di arrocco (es. KQkq)"),
    ".e": _("Imposta casa en passant (es. e3)"),
    ".n": _("Imposta numero mossa"),
    ".h": _("Imposta orologio semimosse (halfmove)"),
    ".s": _("Mostra la scacchiera corrente"),
    ".?": _("Mostra questo menu"),
    "Ke4": _("Sposta il Re in e4 (stessa cosa per il nero k)"),
    "Pe4": _("Piazza un pedone in e4"),
    "e4": _("Svuota la casa e4 (se non contiene un Re)"),
}

MNGAME = {
    ".": _("Abbandona la partita"),
    ".1": _("Mostra il tempo del Bianco"),
    ".2": _("Mostra il tempo del Nero"),
    ".3": _("Mostra entrambe gli orologi"),
    ".4": _("Confronta i tempi rimanenti e indica il vantaggio"),
    ".5": _("Stato orologi/pausa"),
    ".l": _("Visualizza la lista mosse giocate"),
    ".a": _("Visualizza analisi posizione (CP, BestLine, WDL)"),
    ".b": _("Mostra scacchiera mini"),
    ".u": _("Annulla ultima semimossa (Undo)"),
    ".v": _("Aggiunge variante suggerita dal motore all'albero"),
    ".s#": _("Imposta il livello di forza del motore da 0 a 20 (es. .s10)"),
    ".e#": _("Imposta la forza del motore tramite Rating Elo (es. .e1500)"),
    ".f#": _("Imposta uno degli otto livelli di Lichess, da 1 a 8 (es. .f3)"),
    ".p#": _("Limita la profondita' della ricerca del motore (es. .p5, .p0 toglie)"),
    ".?": _("Mostra questo menu"),
}
