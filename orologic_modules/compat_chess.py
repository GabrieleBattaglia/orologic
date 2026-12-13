# Orologic, ponte fra python-chess 1.11 e python-chess 2.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Fable 5.2, modalita' auto).

"""Quello che cambia fra python-chess 1.11.2 e python-chess 2.0.0 sta qui.

Orologic gira con tutte e due le versioni (issue 87, decisioni di Gabriele
del 13 dicembre 2026): le macchine si aggiornano una alla volta, e il resto
del programma non deve sapere quale libreria ha sotto. Quando la 1.11 non
servira' piu', i rami vecchi si tolgono da questo modulo soltanto.

I commenti. Nella 1.11 ogni nodo di una partita ha un commento solo, la
stringa nodo.comment. Nella 2 ha una lista, nodo.comments, e nodo.comment
non esiste piu': leggerlo solleva AttributeError, mentre scriverlo non
solleva niente, crea un attributo qualunque, e il commento non arriva nel
PGN salvato. Per questo nessun altro modulo tocca l'attributo: lo
controlla sui sorgenti una prova di tests/test_compat_chess.py.

Le frecce e i cerchi dei disegni. La classe Arrow e' passata da chess.svg
a chess.pgn.

Il PGN scritto. La 1.11 toglieva spazi e a capo ai bordi dei commenti, e
di piu' commenti di fila ne faceva uno; la 2 li scrive come li trova. Le
partite si esportano da qui, e il testo e' lo stesso con le due versioni.

Le linee di mosse. Quando comincia il Nero la 2 scrive 1... e5, con lo
spazio dopo i puntini, come il resto di Orologic; la 1.11 scriveva 1...e5.

Le percentuali di vittoria, patta e sconfitta dal modello, per i motori che
non le danno da se'. Nella 2 il modello e' quello di Stockfish 19, che
guarda il materiale sulla scacchiera; la 1.11 non lo conosce, e resta al
suo, quello di Stockfish 16.1.
"""

import re

import chess
import chess.pgn
import chess.svg

# La 2 si riconosce dalla lista dei commenti dei nodi.
CHESS_2 = hasattr(chess.pgn.GameNode, "comments")

Freccia = getattr(chess.pgn, "Arrow", None) or chess.svg.Arrow

_PUNTINI_DEL_NERO = re.compile(r"^(\d+)\.\.\.(?=\S)")
# Il materiale come lo conta il modello di Stockfish: pedone 1, cavallo e
# alfiere 3, torre 5, donna 9, per tutti e due i colori; 78 all'inizio.
_VALORI = ((chess.PAWN, 1), (chess.KNIGHT, 3), (chess.BISHOP, 3), (chess.ROOK, 5), (chess.QUEEN, 9))


def leggi_commento(nodo):
    """Il commento del nodo, in una stringa sola; vuota se non c'e'.

    Con la 2 le voci della lista si uniscono con uno spazio: e' quello che
    la 1.11 faceva leggendo da un PGN piu' commenti di fila dopo una mossa.

    Senza spazi e a capo ai bordi. Un commento scritto su righe sue, come
    quelli dei file di Orologic, si legge con gli a capo intorno; la 1.11
    li toglieva scrivendo il PGN, quindi sparivano a ogni copia della
    partita, e la 2 li tiene. Tolti qui, il resto di Orologic vede lo
    stesso commento con le due versioni, prima e dopo una copia.
    """
    if CHESS_2:
        return " ".join(filter(None, nodo.comments)).strip()
    return (nodo.comment or "").strip()


def scrivi_commento(nodo, testo):
    """Mette il testo al posto del commento del nodo; vuoto, lo toglie."""
    if CHESS_2:
        nodo.comments = [testo] if testo else []
    else:
        nodo.comment = testo or ""


class Esportatore(chess.pgn.StringExporter):
    """Il PGN in una stringa, lo stesso testo con le due versioni: Orologic
    esporta le partite con questa classe, e con testo_pgn qui sotto.

    La 2 scrive ogni voce della lista fra graffe sue, e non toglie piu' gli
    spazi e gli a capo ai bordi; qui il commento esce come dalla 1.11, uno
    solo e ripulito. Un commento di soli spazi non si scrive."""

    def visit_comment(self, comment):
        voci = [comment] if isinstance(comment, str) else comment
        testo = " ".join(filter(None, voci)).strip()
        if testo:
            super().visit_comment(testo)


def testo_pgn(partita):
    """La partita in PGN, le mosse su una riga sola: e' str(partita), con
    i commenti scritti dall'Esportatore."""
    return partita.accept(Esportatore(columns=None))


def linea_san(scacchiera, mosse):
    """La linea coi numeri, 1. e4 e5 2. Nf3; se comincia il Nero, 1... e5
    2. Nf3, con lo spazio dopo i puntini con tutte e due le versioni."""
    return _PUNTINI_DEL_NERO.sub(r"\1... ", scacchiera.variation_san(mosse))


def materiale(scacchiera):
    """Il materiale sulla scacchiera, contato come lo vuole il modello."""
    return sum(valore * len(scacchiera.pieces(tipo, colore)) for tipo, valore in _VALORI for colore in chess.COLORS)


def probabilita_dal_modello(punteggio, scacchiera):
    """Vittoria, patta e sconfitta in millesimi secondo il modello di
    python-chess, dal lato del punteggio: la riserva per i motori che non
    le danno. Con la 2, Stockfish 19 col materiale vero della posizione."""
    if CHESS_2:
        return punteggio.wdl(model="sf19", material=materiale(scacchiera))
    return punteggio.wdl()
