# Orologic, lo strato sottile davanti a python-chess 2.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Fable 5.2, modalita' auto).

"""Quello che Orologic vuole un po' diverso da python-chess 2 sta qui.

Il modulo e' nato come ponte fra la 1.11 e la 2 (issue 87, 13 dicembre
2026). Dalla 9.27.15 Orologic vuole la 2, i rami per la 1.11 non ci sono
piu' (issue 94), e il nome e' rimasto.

I commenti. Ogni nodo di una partita ne ha una lista, nodo.comments, e
Orologic ne vuole uno solo, in una stringa. nodo.comment, della 1.11, non
esiste piu': leggerlo solleva AttributeError, mentre scriverlo non solleva
niente, crea un attributo qualunque, e il commento non arriva nel PGN
salvato. Per questo nessun altro modulo lo tocca: lo controlla sui sorgenti
una prova di tests/test_compat_chess.py.

Il PGN scritto. La libreria scrive i commenti come li trova, ognuno fra le
sue graffe, con gli spazi e gli a capo ai bordi. Le partite si esportano da
qui, con un commento solo per mossa, ripulito (decisione di Gabriele del 13
dicembre 2026).

Le percentuali di vittoria, patta e sconfitta dal modello, per i motori che
non le danno da se': Stockfish 19, col materiale vero della posizione.
"""

import chess
import chess.pgn

# Con la 1.11 scrivi_commento non darebbe nessun errore, e i commenti
# mancherebbero nel PGN salvato: meglio fermarsi subito, dicendo perche'.
if int(chess.__version__.split(".")[0]) < 2:
    raise ImportError(
        f"Orologic vuole la libreria chess dalla 2.0.0 in su, e qui c'e' la {chess.__version__}. "
        "Nella cartella di Orologic lancia: python -m pip install -r requirements.txt")

# Il materiale come lo conta il modello di Stockfish: pedone 1, cavallo e
# alfiere 3, torre 5, donna 9, per tutti e due i colori; 78 all'inizio.
_VALORI = ((chess.PAWN, 1), (chess.KNIGHT, 3), (chess.BISHOP, 3), (chess.ROOK, 5), (chess.QUEEN, 9))


def leggi_commento(nodo):
    """Il commento del nodo, in una stringa sola; vuota se non c'e'.

    Piu' commenti di fila dopo una mossa sono piu' voci della lista: si
    uniscono con uno spazio. Senza spazi e a capo ai bordi: un commento
    scritto su righe sue, come quelli dei file di Orologic, si legge con gli
    a capo intorno. Tolti qui, il commento e' lo stesso prima e dopo una
    copia della partita, che passa dal PGN.
    """
    return " ".join(filter(None, nodo.comments)).strip()


def scrivi_commento(nodo, testo):
    """Mette il testo al posto del commento del nodo; vuoto, lo toglie."""
    nodo.comments = [testo] if testo else []


class Esportatore(chess.pgn.StringExporter):
    """Il PGN in una stringa: Orologic esporta le partite con questa classe,
    e con testo_pgn qui sotto.

    La libreria scrive ogni voce della lista fra graffe sue, con gli spazi e
    gli a capo ai bordi; qui il commento e' uno solo e ripulito. Un commento
    di soli spazi non si scrive."""

    def visit_comment(self, comment):
        voci = [comment] if isinstance(comment, str) else comment
        testo = " ".join(filter(None, voci)).strip()
        if testo:
            super().visit_comment(testo)


def testo_pgn(partita):
    """La partita in PGN, le mosse su una riga sola: e' str(partita), con
    i commenti scritti dall'Esportatore."""
    return partita.accept(Esportatore(columns=None))


def materiale(scacchiera):
    """Il materiale sulla scacchiera, contato come lo vuole il modello."""
    return sum(valore * len(scacchiera.pieces(tipo, colore)) for tipo, valore in _VALORI for colore in chess.COLORS)


def probabilita_dal_modello(punteggio, scacchiera):
    """Vittoria, patta e sconfitta in millesimi secondo il modello di
    Stockfish 19 di python-chess, col materiale vero della posizione, dal
    lato del punteggio: la riserva per i motori che non le danno."""
    return punteggio.wdl(model="sf19", material=materiale(scacchiera))
