# Orologic: le varianti degli scacchi di Lichess.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""Le sette varianti di Lichess oltre agli scacchi e a Chess960 (issue 77).

La scacchiera di ognuna e' quella di chess.variant, con le sue regole: le
mosse legali, la fine e il FEN li sa lei. Qui sta quello che python-chess
non dice, e che chi non vede la scacchiera deve sapere a parole:
  stato      le tasche di Crazyhouse e gli scacchi dati di Three-check;
  regola     come si vince, in poche frasi, per il comando .v;
  esplosione e coda, le aggiunte alla descrizione di una mossa: chi
             sparisce in una presa di Atomic, quale scacco e' dei tre, il re
             arrivato al centro o al traguardo;
  fine       perche' la partita e' finita, quando Lichess dice variantEnd;
  perche_no  perche' una mossa che negli scacchi andrebbe bene qui no.

Il modulo non importa board_utils, che lo usa: solo python-chess, le parole
dei pezzi e la traduzione. Con la scacchiera degli scacchi ogni funzione
risponde niente, cosi' chi la chiama non deve chiedere prima che variante
sia.
"""

import chess
import chess.variant

from . import localizzazione
from .config import _

# Le chiavi di Lichess e le classi di python-chess. Il primo degli alias di
# ogni classe e' il nome che Lichess scrive nell'intestazione Variant.
CLASSI = {
    "crazyhouse": chess.variant.CrazyhouseBoard,
    "antichess": chess.variant.AntichessBoard,
    "atomic": chess.variant.AtomicBoard,
    "horde": chess.variant.HordeBoard,
    "kingOfTheHill": chess.variant.KingOfTheHillBoard,
    "racingKings": chess.variant.RacingKingsBoard,
    "threeCheck": chess.variant.ThreeCheckBoard,
}
# Dal piu' importante, come nel riepilogo dei pezzi di un colore.
DAL_RE_AL_PEDONE = (chess.KING, chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN)
SCACCHI_PER_VINCERE = 3


def classe(chiave):
    """La classe della variante di Lichess con quella chiave, o None per gli
    scacchi, Chess960 e le chiavi che Orologic non conosce."""
    return CLASSI.get(chiave)


def nome_della_chiave(chiave):
    """Il nome della variante, come Three-check, o None."""
    trovata = classe(chiave)
    return trovata.aliases[0] if trovata else None


def nome(board):
    """Il nome della variante di una scacchiera, o None per gli scacchi."""
    for trovata in CLASSI.values():
        if isinstance(board, trovata):
            return trovata.aliases[0]
    return None


def _e(board, chiave):
    return isinstance(board, CLASSI[chiave])


def dal_lato_del_nero(board, nero):
    """Se la scacchiera si guarda dal lato del Nero: come vuole chi chiama,
    tranne in Racing Kings, dove i due eserciti partono affiancati e corrono
    nello stesso verso, e anche Lichess la mostra sempre dal Bianco."""
    return bool(nero) and not _e(board, "racingKings")


# I pezzi e le case a parole. Le stesse parole di ui, che importa
# board_utils, e che quindi qui non si puo' usare.


def _casa(casa):
    scritta = chess.square_name(casa)
    return f"{localizzazione.colonna(scritta[0])} {scritta[1]}"


def _pezzo_in(board, casa):
    """Il pezzo col suo colore e la casa: Donna nera in Domodossola 8."""
    pezzo = board.piece_at(casa)
    colore = localizzazione.aggettivo_colore(pezzo.color == chess.WHITE, localizzazione.genere_pezzo(pezzo.piece_type))
    return _("{piece_desc} in {col_name} {rank_name}").format(
        piece_desc=f"{localizzazione.nome_pezzo(pezzo.piece_type).capitalize()} {colore}",
        col_name=localizzazione.colonna(chess.square_name(casa)[0]),
        rank_name=chess.square_name(casa)[1],
    )


# Lo stato, che la sola posizione dei pezzi non dice.


def tasca(board, colore):
    """I pezzi in tasca di un colore, in Crazyhouse, come coppie (tipo,
    quanti) dal piu' importante; vuota nelle altre varianti."""
    if not _e(board, "crazyhouse"):
        return []
    pezzi = board.pockets[colore]
    return [(tipo, pezzi.count(tipo)) for tipo in DAL_RE_AL_PEDONE if pezzi.count(tipo)]


def tasca_a_parole(board, colore):
    """La tasca di un colore: donna, cavallo, 2 pedoni; oppure vuota."""
    voci = []
    for tipo, quanti in tasca(board, colore):
        parole = localizzazione.L10N["pieces"][chess.PIECE_NAMES[tipo].lower()]
        voci.append(parole["name"] if quanti == 1 else f"{quanti} {parole.get('pname', parole['name'])}")
    return ", ".join(voci) or _("vuota")


def scacchi_dati(board, colore):
    """Gli scacchi gia' dati da un colore in Three-check, da zero a tre."""
    return SCACCHI_PER_VINCERE - max(0, board.remaining_checks[colore])


def stato(board):
    """Le righe di quello che non si vede dai pezzi sulla scacchiera."""
    if _e(board, "crazyhouse"):
        return [
            _("Tasca del Bianco: {pezzi}.").format(pezzi=tasca_a_parole(board, chess.WHITE)),
            _("Tasca del Nero: {pezzi}.").format(pezzi=tasca_a_parole(board, chess.BLACK)),
        ]
    if _e(board, "threeCheck"):
        return [_("Scacchi dati su tre: Bianco {bianco}, Nero {nero}.").format(bianco=scacchi_dati(board, chess.WHITE), nero=scacchi_dati(board, chess.BLACK))]
    return []


def regola(board):
    """Come si gioca e come si vince, in poche frasi; vuota per gli scacchi."""
    regole = {
        "crazyhouse": _("I pezzi che prendi cambiano colore e vanno nella tua tasca. Al posto di una mossa puoi lanciarne uno su una casa vuota: N@f3 lancia il cavallo, P@e4 il pedone, che non va in prima né in ottava traversa. Vince chi dà matto."),
        "antichess": _("Vince chi resta senza pezzi o senza mosse. Chi può prendere deve prendere. Il re è un pezzo come gli altri: si può prendere, e un pedone può promuovere a re, con e8=K. Non c'è l'arrocco."),
        "atomic": _("Ogni presa esplode: spariscono il pezzo preso, quello che prende e i pezzi nelle case intorno, tranne i pedoni. Vince chi fa esplodere il re avversario, o dà matto. Il re non può prendere."),
        "horde": _("Il Bianco ha trentasei pedoni e niente re, e vince dando matto. Il Nero ha i pezzi di sempre, e vince prendendo tutti quelli bianchi. I pedoni bianchi avanzano di due case anche dalla prima traversa."),
        "kingOfTheHill": _("Come negli scacchi, ma vince anche chi porta il re in una delle quattro case del centro: d4, e4, d5, e5."),
        "racingKings": _("Vince chi porta per primo il re in ottava traversa. Non si può dare scacco. Se il Bianco ci arriva per primo, il Nero ha ancora una mossa: se ci arriva anche lui, è patta."),
        "threeCheck": _("Come negli scacchi, ma vince anche chi dà scacco per la terza volta."),
    }
    for chiave, testo in regole.items():
        if _e(board, chiave):
            return testo
    return ""


# Le mosse.


def esplosione(board, mossa):
    """In Atomic, la coda della descrizione di una presa: chi esplode oltre
    al pezzo che prende e a quello preso, dal re in giu'. Chi non vede la
    scacchiera non ha altro modo di sapere che la donna non c'e' piu'. board
    e' la posizione prima della mossa. Vuota se la mossa non prende."""
    if not _e(board, "atomic") or not board.is_capture(mossa):
        return ""
    intorno = [
        casa
        for casa in chess.SquareSet(chess.BB_KING_ATTACKS[mossa.to_square])
        if casa != mossa.from_square and board.piece_type_at(casa) not in (None, chess.PAWN)
    ]
    if not intorno:
        return ", " + _("ed esplode")
    intorno.sort(key=lambda casa: DAL_RE_AL_PEDONE.index(board.piece_type_at(casa)))
    return ", " + _("ed esplode con: {pezzi}").format(pezzi=", ".join(_pezzo_in(board, casa) for casa in intorno))


def coda(board, mossa, dopo):
    """Quello che la variante aggiunge in fondo alla mossa: quale scacco e',
    in Three-check, e il re arrivato dove si vince, in King of the Hill e in
    Racing Kings. board e' la posizione prima, dopo quella dopo."""
    if _e(board, "threeCheck"):
        if dopo.is_check():
            return ", " + _("{n} su 3").format(n=scacchi_dati(dopo, board.turn))
        return ""
    if board.piece_type_at(mossa.from_square) != chess.KING or mossa.drop:
        return ""
    arrivo = chess.BB_SQUARES[mossa.to_square]
    if _e(board, "kingOfTheHill") and arrivo & chess.BB_CENTER:
        return ", " + _("al centro")
    if _e(board, "racingKings") and arrivo & chess.BB_RANK_8:
        return ", " + _("al traguardo")
    return ""


def e_un_pedone_promosso(board, casa):
    """In Crazyhouse, vero se il pezzo della casa era un pedone: chi lo
    prende mette in tasca un pedone."""
    return _e(board, "crazyhouse") and bool(board.promoted & chess.BB_SQUARES[casa] & ~board.pawns & ~board.kings)


def senza_scacco(board):
    """Vero dove uno scacco ora non conta, e nessun pezzo e' inchiodato al
    suo re: in Antichess sempre, in Atomic coi re vicini, perche' chi prende
    un re farebbe esplodere anche il suo."""
    if _e(board, "antichess"):
        return True
    if not _e(board, "atomic"):
        return False
    bianco, nero = board.king(chess.WHITE), board.king(chess.BLACK)
    return bianco is not None and nero is not None and chess.square_distance(bianco, nero) <= 1


def attaccanti(board, colore, casa):
    """I pezzi di un colore che attaccano la casa. In Atomic il re non prende
    mai, e nessuno prende accanto al proprio re, che esploderebbe: quegli
    attacchi non ci sono."""
    if not _e(board, "atomic"):
        return board.attackers(colore, casa)
    re = board.king(colore)
    if re is not None and chess.square_distance(re, casa) <= 1:
        return chess.SquareSet()
    return board.attackers(colore, casa)


def difensori(board, colore, casa):
    """I pezzi che riprenderebbero nella casa: nessuno in Atomic, dove chi
    prende sparisce con la sua presa."""
    return chess.SquareSet() if _e(board, "atomic") else board.attackers(colore, casa)


def presa_che_libera(board, casa, verso):
    """In Atomic, vero se il pezzo inchiodato al suo re puo' prendere lo
    stesso nella casa verso, perche' l'esplosione porta via chi inchioda, o
    il re avversario. Non guarda il tratto: serve a leggere la scacchiera."""
    colore = board.color_at(casa)
    if not _e(board, "atomic") or board.color_at(verso) != (not colore):
        return False
    dopo = board.copy(stack=False)
    dopo.turn = colore
    dopo.push(chess.Move(casa, verso))
    if dopo.king(colore) is None:
        return False
    return dopo.king(not colore) is None or not dopo.was_into_check()


def non_in_tasca(tipo):
    return _("Non hai questo pezzo in tasca: {pezzo}.").format(pezzo=localizzazione.nome_pezzo(tipo))


def _perche_non_si_lancia(board, mossa):
    if not board.pockets[board.turn].count(mossa.drop):
        return non_in_tasca(mossa.drop)
    if board.piece_at(mossa.to_square) is not None:
        return _("Si lancia solo su una casa vuota, e in {casa} c'è un pezzo.").format(casa=_casa(mossa.to_square))
    if mossa.drop == chess.PAWN and chess.square_rank(mossa.to_square) in (0, 7):
        return _("Un pedone non si lancia in prima né in ottava traversa.")
    return _("Il re è sotto scacco, e questo lancio non lo copre.")


def perche_no(board, mossa):
    """Perche' la variante non permette una mossa che negli scacchi si
    potrebbe muovere, o None se non c'entra la variante: allora valgono i
    motivi di sempre."""
    if mossa in board.legal_moves:
        return None
    if mossa.drop:
        return _perche_non_si_lancia(board, mossa) if _e(board, "crazyhouse") else None
    if not board.is_pseudo_legal(mossa):
        return None
    if _e(board, "antichess"):
        return _("In Antichess chi può prendere deve prendere, e qui una presa c'è.")
    if _e(board, "racingKings") and board.gives_check(mossa):
        return _("In Racing Kings non si può dare scacco.")
    if _e(board, "atomic") and board.is_capture(mossa):
        if board.piece_type_at(mossa.from_square) == chess.KING:
            return _("In Atomic il re non può prendere: esploderebbe.")
        mio = board.king(board.turn)
        if mio is not None and chess.square_distance(mio, mossa.to_square) <= 1:
            return _("Con questa presa esploderebbe anche il tuo re.")
    return None


def mossa_scritta(board, testo):
    """La mossa scritta in notazione o in coordinate, anche se nella variante
    non vale: serve solo a dire perche'. La prima che le somiglia fra quelle
    che i pezzi sanno fare, o None."""
    testo = testo.strip().rstrip("+#")
    if "@" in testo:
        try:
            return chess.Move.from_uci("P" + testo if testo.startswith("@") else testo[:1].upper() + testo[1:])
        except ValueError:
            return None
    candidate = list(board.generate_pseudo_legal_moves())
    # Prima le coordinate: SAN_REGEX riconosce anche g1f3, come un pedone
    # partito da g1, e il cavallo restava senza motivo.
    in_coordinate = next((mossa for mossa in candidate if mossa.uci() == testo.lower()), None)
    trovata = chess.SAN_REGEX.match(testo)
    if in_coordinate or trovata is None:
        return in_coordinate
    pezzo, colonna, traversa, arrivo, _promozione = trovata.groups()
    tipo = chess.PIECE_SYMBOLS.index(pezzo.lower()) if pezzo else chess.PAWN
    for mossa in candidate:
        partenza = chess.square_name(mossa.from_square)
        if (
            chess.square_name(mossa.to_square) == arrivo
            and board.piece_type_at(mossa.from_square) == tipo
            and colonna in (None, partenza[0])
            and traversa in (None, partenza[1])
        ):
            return mossa
    return None


def perche_non_vale(board, testo):
    """Perche' la variante non permette la mossa scritta, o None: sempre
    None negli scacchi, dove valgono i motivi di sempre."""
    mossa = mossa_scritta(board, testo) if nome(board) else None
    return perche_no(board, mossa) if mossa else None


# La fine.


def fine(board):
    """Perche' la partita e' finita per le regole della variante, o None:
    Lichess dice solo variantEnd, o draw, e il motivo si legge dalla
    posizione."""
    if not board.is_variant_end() and not (_e(board, "antichess") and board.is_stalemate()):
        return None
    if _e(board, "threeCheck"):
        return _("terzo scacco")
    if _e(board, "kingOfTheHill"):
        return _("re al centro")
    if _e(board, "racingKings"):
        return _("tutti e due i re al traguardo") if board.is_variant_draw() else _("re al traguardo")
    if _e(board, "atomic"):
        return _("re esploso")
    if _e(board, "horde"):
        return _("il Bianco non ha più pezzi")
    if _e(board, "antichess"):
        if not board.occupied_co[board.turn]:
            return _("il Bianco non ha più pezzi") if board.turn == chess.WHITE else _("il Nero non ha più pezzi")
        return _("il Bianco non ha più mosse") if board.turn == chess.WHITE else _("il Nero non ha più mosse")
    return None
