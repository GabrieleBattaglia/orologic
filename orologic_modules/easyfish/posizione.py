# Orologic, Easyfish: la posizione per la finestra e le parti comuni.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Le funzioni di Easyfish senza wx che servono alla finestra, come le ha
volute Gabriele il 22 novembre 2026, e quelle che il menu principale e
l'esploratore hanno in comune.

Lo stato del cruscotto: il menu principale e l'esploratore danno al
cruscotto la scacchiera della posizione, i giocatori dalle intestazioni, il
contesto per la scacchiera interattiva e le righe sulla posizione, cioe' la
linea, il seguito e il commento. Le voci del navigatore della partita: la
linea principale in fila, e ogni variante sotto la mossa che sostituisce.
Il commento scritto a mano prende il posto di quello di prima, ma tiene le
analisi e i disegni. La mossa digitata, coi ripieghi di sempre.
"""

import re
import weakref

import chess
import chess.pgn

from .. import board_utils, compat_chess
from ..board_utils import CustomBoard, DescribeMove, NormalizeMove
from ..config import _, e_un_numero
from .drawing import verbalize_drawings

# I comandi fra quadre del PGN, come i disegni e gli orologi: [%cal Ge2e4].
COMANDI_PGN = re.compile(r"\[%[^\]]*\]")
VALUTAZIONE_PGN = re.compile(r"\[%eval\s+([^\]\s]+)[^\]]*\]")
SIMBOLI_DEI_NAG = {
    chess.pgn.NAG_GOOD_MOVE: "!",
    chess.pgn.NAG_MISTAKE: "?",
    chess.pgn.NAG_BRILLIANT_MOVE: "!!",
    chess.pgn.NAG_BLUNDER: "??",
    chess.pgn.NAG_SPECULATIVE_MOVE: "!?",
    chess.pgn.NAG_DUBIOUS_MOVE: "?!",
}


def _annotazioni_di_orologic():
    """Le annotazioni che .ac scrive nel commento, [Val: ...], [BM: ...] e
    [Linea: ...], col principio tradotto come le scrive."""
    principi = [modello.split("{")[0] for modello in (_("[Val: {ev}]"), _("[BM: {bm}]"), _("[Linea: {linea}]"))]
    # Un modello tradotto senza un principio fisso non si riconosce: un
    # principio vuoto troverebbe dappertutto.
    return re.compile("|".join(re.escape(principio) + r"[^\]]*\]" for principio in principi if principio) or r"(?!)")


def testo_del_commento(commento):
    """Il commento da leggere: senza i comandi fra quadre del PGN, con la
    valutazione detta, e uno spazio solo fra le parole."""
    if not commento:
        return ""
    valutazione = VALUTAZIONE_PGN.search(commento)
    testo = " ".join(COMANDI_PGN.sub(" ", commento).split())
    if valutazione:
        testo = " ".join(filter(None, (testo, _("valutazione {v}").format(v=valutazione.group(1)))))
    return testo


def testo_dei_disegni(nodo):
    """Le frecce e i cerchi della mossa, con le frasi del terminale, o la
    stringa vuota: Disegni: Freccia da Empoli 2 ad Empoli 4 (verde). Si
    dicono dovunque ci si muova fra le mosse, perche' testo_del_commento
    toglie i loro comandi fra quadre (Gabriele, 23 novembre 2026)."""
    elenco = verbalize_drawings(nodo)
    return _("Disegni: {elenco}").format(elenco=elenco) if elenco else ""


def testo_libero(commento):
    """Il testo del commento scritto a mano, senza le analisi di .ac e i
    comandi fra quadre: quello che metti_il_testo sostituisce."""
    if not commento:
        return ""
    return " ".join(_annotazioni_di_orologic().sub(" ", COMANDI_PGN.sub(" ", commento)).split())


def metti_il_testo(nodo, testo):
    """Il commento scritto a mano: prende il posto del testo di prima, e
    tiene le analisi di .ac e i comandi fra quadre, come i disegni."""
    commento = compat_chess.leggi_commento(nodo)
    da_tenere = [trovata.group(0) for trovata in re.finditer(f"{COMANDI_PGN.pattern}|{_annotazioni_di_orologic().pattern}", commento)]
    compat_chess.scrivi_commento(nodo, " ".join(filter(None, (testo.strip(), *da_tenere))))


def livello(nodo):
    """Quante volte la strada dall'inizio esce dalla linea principale."""
    conto = 0
    while nodo.parent is not None:
        if nodo.parent.variations[0] is not nodo:
            conto += 1
        nodo = nodo.parent
    return conto


def numero(board):
    """Il numero della mossa che sta per giocarsi: 12. o 12..."""
    return f"{board.fullmove_number}." if board.turn == chess.WHITE else f"{board.fullmove_number}..."


def _descrizione(mossa, board):
    try:
        return DescribeMove(mossa, board)
    # Una descrizione mancata non deve togliere la mossa.
    except Exception:  # noqa: BLE001
        return board.san(mossa)


def scacchiera_del_nodo(game, nodo):
    """La CustomBoard della posizione del nodo, con le mosse dalla partenza
    della partita, anche da una posizione data o negli scacchi 960."""
    partenza = game.board()
    board = CustomBoard(partenza.fen(), chess960=partenza.chess960)
    for mossa in mosse_del_nodo(nodo):
        board.push(mossa)
    return board


def variante_da_non_aprire(game):
    """Il nome della variante, se la partita non e' degli scacchi o degli
    scacchi 960, le sole regole di Easyfish e del motore; None se la
    partita si apre.

    La scacchiera di Easyfish e' quella degli scacchi: una partita di
    Crazyhouse o di Three-check non si costruiva, una di Atomic si apriva
    con le regole sbagliate (issue 91). Il nome lo dice l'intestazione
    Variant, letta da python-chess come per la sua scacchiera, con le stesse
    regole nella 1.11 e nella 2.0, senza gli spazi intorno; un'intestazione
    vuota non dice una variante, e un nome che python-chess non conosce e'
    una variante anche lui."""
    nome = game.headers.get("Variant", "").strip()
    if not nome:
        return None
    try:
        if chess.pgn.Headers({"Variant": nome}).variant() is chess.Board:
            return None
    except ValueError:
        pass
    return nome


def scacchiera_illeggibile(game):
    """Vero se la scacchiera di partenza della partita non si costruisce,
    come con una FEN dal carattere sbagliato: python-chess legge la partita,
    mette l'errore fra i suoi e salta le mosse, ma game.board() solleva
    ValueError. Easyfish cadeva aprendola con .pa, dopo aver salvato la
    partita di prima, e la ricerca nella finestra copiandola (issue 93)."""
    try:
        game.board()
    except ValueError:
        return True
    return False


def avviso_della_partita(game, analisi=False):
    """La frase che dice perche' la partita non si apre, o None se si apre:
    in Easyfish, o nell'analisi col motore se analisi e' vero. La usano
    Easyfish, il profilo di Lichess, la ricerca nella finestra e nel
    terminale, Analizza e il comando l, che controllano prima di lasciare il
    loro elenco. Il motore, come Easyfish, sa solo gli scacchi e Chess960:
    una partita di Atomic finiva in un'analisi vuota, data per fatta, e col
    riepilogo negli appunti al posto del PGN (issue 92). Dopo la variante si
    guarda la FEN: una scacchiera di partenza che non si costruisce non si
    apre ne' qui ne' la' (issue 93)."""
    variante = variante_da_non_aprire(game)
    if variante is None:
        if scacchiera_illeggibile(game):
            return _("L'intestazione FEN di questa partita non si legge: non la apro.")
        return None
    if analisi:
        return _(
            "Questa partita e' di {variante}. L'analisi apre solo partite di scacchi e di Chess960: non la apro."
        ).format(variante=variante)
    return _(
        "Questa partita e' di {variante}. Easyfish apre solo partite di scacchi e di Chess960: non la apro."
    ).format(variante=variante)


def mosse_del_nodo(nodo):
    """Le mosse dalla radice al nodo."""
    mosse = []
    while nodo.parent is not None:
        mosse.append(nodo.move)
        nodo = nodo.parent
    mosse.reverse()
    return mosse


def ancora_nella_partita(nodo):
    """Il nodo, se e' ancora nella partita, altrimenti il piu' vicino dei
    suoi antenati che c'e': dopo un taglio nel navigatore."""
    catena = []
    passo = nodo
    while passo.parent is not None:
        catena.append(passo)
        passo = passo.parent
    valido = passo
    for passo in reversed(catena):
        if passo not in valido.variations:
            break
        valido = passo
    return valido


def semimosse_dopo(nodo):
    """Quante semimosse, varianti comprese, vengono dopo questo nodo."""
    conto = 0
    da_visitare = list(nodo.variations)
    while da_visitare:
        figlio = da_visitare.pop()
        conto += 1
        da_visitare.extend(figlio.variations)
    return conto


def domanda_del_taglio(seguito):
    """La conferma del taglio di una mossa col suo seguito."""
    if seguito == 1:
        return _(
            "La mossa ha un seguito di 1 semimossa, che sparira' "
            "con lei. Confermi? (INVIO per si', ESC per no): "
        )
    return _(
        "La mossa ha un seguito di {n} semimosse, che "
        "spariranno con lei. Confermi? (INVIO per si', "
        "ESC per no): "
    ).format(n=seguito)


def leggi_la_mossa(board, testo):
    """La mossa digitata, o None: la notazione normalizzata, poi i ripieghi
    di sempre, ed5 per exd5 e la b minuscola per l'Alfiere."""
    move_san = NormalizeMove(testo)
    try:
        return board.parse_san(move_san)
    except ValueError:
        pass
    if len(move_san) == 3 and move_san[0].islower() and move_san[1].islower() and e_un_numero(move_san[2]):
        try:
            return board.parse_san(move_san[0] + "x" + move_san[1:])
        except ValueError:
            pass
    if move_san and move_san[0] == "b":
        try:
            return board.parse_san("B" + move_san[1:])
        except ValueError:
            if len(move_san) == 3:
                try:
                    return board.parse_san("Bx" + move_san[1:])
                except ValueError:
                    pass
    return None


# Lo stato del cruscotto.


class Stato:
    """Lo stato che il menu principale e l'esploratore danno al cruscotto
    con cruscotto.dati_di: contesto e' easyfish o esploratore."""

    def __init__(self, contesto):
        self.contesto_della_scacchiera = contesto
        self.white_player = ""
        self.black_player = ""
        self.scacchiera_del_cruscotto = None
        self.righe_in_piu = []

    def aggiorna(self, game, board, nodo, scelta=None):
        intestazioni = game.headers
        self.white_player = intestazioni.get("White", "") if intestazioni.get("White", "?") != "?" else ""
        self.black_player = intestazioni.get("Black", "") if intestazioni.get("Black", "?") != "?" else ""
        self.scacchiera_del_cruscotto = board.copy()
        self.righe_in_piu = righe_della_posizione(nodo, board, scelta)


def righe_della_posizione(nodo, board, scelta=None):
    """Le righe del cruscotto sulla posizione: la linea, il seguito con le
    sue varianti, la variante scelta nell'esploratore e il commento."""
    quale = livello(nodo)
    righe = [_("Linea principale.") if not quale else _("Variante, livello {n}.").format(n=quale)]
    if nodo.variations:
        seguito = nodo.variations[0]
        mossa = f"{numero(board)} {_descrizione(seguito.move, board)}"
        altre = [board.san(variante.move) for variante in nodo.variations[1:]]
        if altre:
            righe.append(_("Seguito: {mossa}; varianti: {altre}.").format(mossa=mossa, altre=", ".join(altre)))
        else:
            righe.append(_("Seguito: {mossa}.").format(mossa=mossa))
        if scelta is not None and len(nodo.variations) > 1:
            righe.append(_("Scelta: {n} di {tot}, {mossa}.").format(
                n=scelta + 1, tot=len(nodo.variations), mossa=board.san(nodo.variations[scelta].move)))
    else:
        righe.append(_("Fine della linea."))
    commento = testo_del_commento(compat_chess.leggi_commento(nodo))
    if commento:
        righe.append(_("Commento: {testo}").format(testo=commento))
    disegni = testo_dei_disegni(nodo)
    if disegni:
        righe.append(disegni)
    return righe


# Il navigatore della partita.


def voce_della_mossa(nodo, board):
    """La voce di una mossa nel navigatore: il numero, la mossa, la sua
    descrizione, i segni, il commento. board e' la posizione prima."""
    voce = _("{numero} {mossa}, {descrizione}").format(numero=numero(board), mossa=board.san(nodo.move), descrizione=_descrizione(nodo.move, board))
    segni = "".join(SIMBOLI_DEI_NAG[nag] for nag in sorted(nodo.nags) if nag in SIMBOLI_DEI_NAG)
    if segni:
        voce += " " + segni
    commento = testo_del_commento(compat_chess.leggi_commento(nodo))
    if commento:
        voce += ". " + _("Commento: {testo}").format(testo=commento)
    disegni = testo_dei_disegni(nodo)
    if disegni:
        voce += ". " + disegni
    return voce


def voce_della_variante(nodo, board):
    return _("Variante: {mossa}").format(mossa=voce_della_mossa(nodo, board))


def voce_della_partita(game):
    intestazioni = game.headers
    voce = _("{bianco} vs {nero}, {risultato}").format(
        bianco=intestazioni.get("White", "?"), nero=intestazioni.get("Black", "?"), risultato=intestazioni.get("Result", "*"))
    commento = testo_del_commento(compat_chess.leggi_commento(game))
    if commento:
        voce += ". " + _("Commento: {testo}").format(testo=commento)
    disegni = testo_dei_disegni(game)
    if disegni:
        voce += ". " + disegni
    return voce


def linea(primo, board):
    """La linea che comincia col nodo primo, board la posizione prima:
    [(nodo, voce, varianti)], dove varianti sono le alternative a quella
    mossa, [(nodo, voce, linea che segue)]. Ricorsiva solo nelle varianti,
    non nelle mosse: le partite lunghe non hanno limiti."""
    passi = []
    board = board.copy()
    nodo = primo
    while nodo is not None:
        varianti = []
        genitore = nodo.parent
        if genitore.variations[0] is nodo:
            for alternativa in genitore.variations[1:]:
                dopo = board.copy()
                dopo.push(alternativa.move)
                seguito = linea(alternativa.variations[0], dopo) if alternativa.variations else []
                varianti.append((alternativa, voce_della_variante(alternativa, board), seguito))
        passi.append((nodo, voce_della_mossa(nodo, board), varianti))
        board.push(nodo.move)
        nodo = nodo.variations[0] if nodo.variations else None
    return passi


def albero(game):
    """Le voci del navigatore: la linea principale dalla prima mossa."""
    if not game.variations:
        return []
    return linea(game.variations[0], game.board())


def inizio_della_variante(nodo):
    """La prima mossa della variante dove sta il nodo, o None se il nodo e'
    sulla linea principale."""
    while nodo.parent is not None:
        if nodo.parent.variations[0] is not nodo:
            return nodo
        nodo = nodo.parent
    return None


def probabilita_del_bianco(wdl):
    """Vittoria, patta e sconfitta del Bianco, in millesimi. Il motore le
    da' dal lato di chi ha il tratto; Orologic, come le valutazioni, dal
    lato del Bianco (Gabriele, collaudo del 30 novembre 2026). Una terna
    semplice si prende com'e'."""
    if hasattr(wdl, "white"):
        wdl = wdl.white()
    if hasattr(wdl, "wins"):
        return wdl.wins, wdl.draws, wdl.losses
    return tuple(wdl[:3])


def righe_dell_analisi(board, analisi):
    """Le righe di un'analisi a piu' linee, come le stampa l'esploratore:
    1. +0.35 (52.0/40.0/8.0) e4 e5 Nf3. Valutazione e probabilita' sono dal
    lato del Bianco, come in tutta Orologic, e il matto ha il suo segno: M3
    lo da' il Bianco, -M3 il Nero (R55). Prima erano dal lato di chi ha il
    tratto, e col Nero a muovere i segni si capovolgevano (Gabriele,
    collaudo del 30 novembre 2026)."""
    righe = []
    for indice, info in enumerate(analisi if isinstance(analisi, list) else [analisi]):
        pv = info.get("pv", [])
        if not pv or info.get("score") is None:
            continue
        valutazione = board_utils.testo_valutazione(info.get("score"))
        wdl = info.get("wdl")
        probabilita = ""
        if wdl:
            vittoria, patta, sconfitta = probabilita_del_bianco(wdl)
            probabilita = f"({vittoria / 10:.1f}/{patta / 10:.1f}/{sconfitta / 10:.1f}) "
        mosse = []
        prova = board.copy()
        for mossa in pv:
            try:
                mosse.append(prova.san(mossa))
            except (ValueError, AssertionError):
                break
            prova.push(mossa)
        righe.append(f"{indice + 1}. {valutazione} {probabilita}{' '.join(mosse)}")
    return righe



# Le partite di cui Result l'ha scritto Orologic, in questa sessione, dalla
# fine della linea principale: il risultato scritto e quello che c'era
# prima, da rimettere se quella fine non e' piu' conclusa, per esempio dopo
# .u dal matto (R112, R146).
RISULTATI_SCRITTI = weakref.WeakKeyDictionary()
# Le patte che si scrivono in Result solo sopra l'asterisco, o sopra un
# risultato scritto da Orologic: chi apre un PGN 1-0 finito su una
# ripetizione tiene il suo 1-0. Matto, stallo e le altre fini che chiudono
# da sole correggono sempre (scelta di Gabriele del 27 novembre 2026, R145).
PATTE_CHE_NON_CORREGGONO = ("triplice", "50")


def segna_il_risultato(game):
    """Result della partita dalla fine della linea principale: l'esito, se
    e' una posizione conclusa; quello di prima, se non lo e' piu' e l'esito
    l'aveva scritto Orologic. Dentro una variante il PGN salvato e il nome
    del file prendevano un risultato che la partita non ha (R14); dopo .vm o
    .u restava quello di prima (R112). La triplice e le 50 mosse non
    toccano un risultato deciso; un risultato che c'era gia' non si segna
    come scritto da Orologic, e tolta la fine torna quello d'origine, non
    l'asterisco (R145, R146). Lo chiamano il ciclo di Easyfish, quello
    dell'esploratore e il salvataggio d'emergenza: prima solo il primo, e
    chiudendo dall'esploratore il file prendeva il risultato di prima
    (R173)."""
    fine = board_utils.fine_della_partita(game.end().board())
    attuale = game.headers.get("Result", "*")
    scritto = RISULTATI_SCRITTI.get(game)
    nostro = scritto is not None and scritto[0] == attuale
    if fine is not None:
        if fine.motivo in PATTE_CHE_NON_CORREGGONO and attuale != "*" and not nostro:
            return
        if attuale != fine.risultato:
            game.headers["Result"] = fine.risultato
            RISULTATI_SCRITTI[game] = (fine.risultato, scritto[1] if nostro else attuale)
    elif nostro:
        game.headers["Result"] = scritto[1]
        RISULTATI_SCRITTI.pop(game, None)


def dimentica_il_risultato(game):
    """Il risultato di game non e' piu' di Orologic: l'ha confermato chi
    usa .pt, e resta anche se la fine cambia. Prima, uguale a quello scritto
    da Orologic, restava segnato come suo, e tolto il matto tornava
    l'asterisco (R173)."""
    RISULTATI_SCRITTI.pop(game, None)
