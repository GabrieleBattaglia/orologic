# Orologic, scacchiera: descrizione delle mosse, materiale, aperture.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

import dataclasses
import io
import os
import re

import chess
import chess.pgn
from GBUtils import Acusticator

from . import (
    compat_chess,
    config,
    localizzazione,
    modello_prompt,
    orologio,
    tempo,
    varianti,
)
from .config import _
from .lettura_pgn import LettoreRipulito, RighePGN, matto

LARGHEZZA_BRAILLE = 40


def stampa_elenco(voci, intestazione=None, larghezza=LARGHEZZA_BRAILLE):
    """Stampa un elenco in righe di circa quaranta caratteri.

    Il display braille di Gabriele mostra quaranta celle per volta: una riga
    unica lunga duecento caratteri costringe a scorrere avanti e indietro per
    ricostruire l'informazione, mentre righe brevi si leggono di seguito. Le
    singole voci non vengono mai spezzate a meta'.
    """
    riga = intestazione or ""
    for voce in voci:
        unione = ", " if riga and not riga.endswith(":") else " "
        pezzo = voce if not riga else f"{riga}{unione}{voce}"
        if riga and len(pezzo) > larghezza:
            print(riga if riga.endswith(":") else riga + ",")
            riga = voce
        else:
            riga = pezzo
    if riga:
        print(riga)


def risultato_per_tempo(board, bianco_scaduto):
    """Il risultato della bandierina caduta, per l'articolo 6.9 del
    Regolamento FIDE: perde chi ha finito il tempo, ma la partita e' patta
    se l'avversario non puo' dare matto con nessuna serie di mosse legali,
    qui come su Lichess col materiale insufficiente del colore che
    vincerebbe. Prima la patta mancava, in arbitraggio e contro il motore
    (R44)."""
    vincitore = chess.BLACK if bianco_scaduto else chess.WHITE
    if board.has_insufficient_material(vincitore):
        return "1/2-1/2"
    return "0-1" if bianco_scaduto else "1-0"


def CalculateMaterial(board):
    """Il materiale del Bianco e del Nero. In Crazyhouse contano anche i
    pezzi in tasca, che tornano in gioco quando si vuole (issue 77)."""
    w, b = (
        sum(config.PIECE_VALUES.get(chess.piece_symbol(tipo).upper(), 0) * quanti for tipo, quanti in varianti.tasca(board, colore))
        for colore in (chess.WHITE, chess.BLACK)
    )
    for sq in chess.SQUARES:
        p = board.piece_at(sq)
        if p:
            v = config.PIECE_VALUES.get(p.symbol().upper(), 0)
            if p.color == chess.WHITE:
                w += v
            else:
                b += v
    return w, b


def _valore(pezzo):
    return config.PIECE_VALUES.get(pezzo.symbol().upper(), 0)


def inchiodatura(board, casa):
    """Dice se il pezzo nella casa e' inchiodato, e da chi.

    Restituisce la casa del pezzo che inchioda e quella del pezzo che sta
    dietro, oppure None. Assoluta quando dietro c'e' il re: il pezzo non puo'
    lasciare la linea. Relativa quando dietro c'e' una donna o una torre che
    vale piu' del pezzo inchiodato e piu' di chi lo inchioda: muovendosi, il
    pezzo la scoprirebbe a una cattura che guadagna materiale. Le assolute
    vengono prima, perche' sono una regola e non una minaccia. Dove uno
    scacco non conta, come in Antichess, il re non inchioda nessuno, e in
    Antichess chi si fa prendere ci guadagna: niente inchiodature.
    """
    pezzo = board.piece_at(casa)
    if pezzo is None or pezzo.piece_type == chess.KING or varianti.senza_scacco(board):
        return None
    trovate = []
    for attaccante in board.attackers(not pezzo.color, casa):
        if board.piece_type_at(attaccante) not in (chess.BISHOP, chess.ROOK, chess.QUEEN):
            continue
        # Si prosegue oltre la casa, nella direzione da cui arriva l'attacco,
        # fino al primo pezzo: e' quello che il pezzo inchiodato copre.
        passo_colonna = (chess.square_file(casa) > chess.square_file(attaccante)) - (
            chess.square_file(casa) < chess.square_file(attaccante)
        )
        passo_traversa = (chess.square_rank(casa) > chess.square_rank(attaccante)) - (
            chess.square_rank(casa) < chess.square_rank(attaccante)
        )
        colonna = chess.square_file(casa) + passo_colonna
        traversa = chess.square_rank(casa) + passo_traversa
        while 0 <= colonna < 8 and 0 <= traversa < 8:
            dietro = chess.square(colonna, traversa)
            coperto = board.piece_at(dietro)
            if coperto:
                if coperto.color == pezzo.color:
                    if coperto.piece_type == chess.KING:
                        return attaccante, dietro
                    if (
                        coperto.piece_type in (chess.ROOK, chess.QUEEN)
                        and _valore(coperto) > _valore(pezzo)
                        and _valore(coperto) > _valore(board.piece_at(attaccante))
                    ):
                        trovate.append((attaccante, dietro))
                break
            colonna += passo_colonna
            traversa += passo_traversa
    return trovate[0] if trovate else None


def bloccato_da_inchiodatura(board, casa, verso):
    """Vero se il pezzo nella casa e' inchiodato e l'inchiodatura gli impedisce
    di raggiungere la casa verso: lungo la linea dell'inchiodatura, compresa
    la cattura di chi inchioda, puo' ancora muovere. In Atomic puo' anche
    prendere, se l'esplosione toglie lo scacco."""
    trovata = inchiodatura(board, casa)
    if trovata is None:
        return False
    attaccante, dietro = trovata
    if verso in chess.SquareSet.ray(attaccante, dietro):
        return False
    return board.piece_type_at(dietro) != chess.KING or not varianti.presa_che_libera(board, casa, verso)


# L'arrocco come lo scrive la gente: due o tre segni fra o, O e zero, con o
# senza trattini. Nessuna mossa legittima comincia con una o o con uno zero,
# quindi il riconoscimento non toglie niente al resto della notazione.
_ARROCCO = re.compile(r"^[oO0]-?[oO0](-?[oO0])?")


def NormalizeMove(m):
    """Riporta la mossa scritta dall'utente alla forma che python-chess accetta.

    python-chess riconosce l'arrocco solo come O-O oppure 0-0: qui si accettano
    anche oo, OO, 00, ooo e le forme miste, con qualunque combinazione di
    trattini, come fanno altri programmi. Il suffisso di annotazione resta
    attaccato. Le lettere minuscole dei pezzi diventano maiuscole.
    """
    m = m.strip()
    arrocco = _ARROCCO.match(m)
    if arrocco:
        forma = "O-O-O" if arrocco.group(1) else "O-O"
        return forma + m[arrocco.end() :]
    if m and m[0] in "rnkq" and m[0].islower():
        return m[0].upper() + m[1:]
    # I lanci di Crazyhouse, n@f3 o p@e4: con la chiocciola anche b e p sono
    # l'alfiere e il pedone, e non la colonna.
    if m[1:2] == "@":
        return m[0].upper() + m[1:]
    return m


# La forma di una mossa dopo NormalizeMove: la SAN di python-chess, larga
# quanto quello che il proprio turno accetta, l'arrocco e le coordinate
# (R121, R162).
_FORMA_ARROCCO = re.compile(r"^O-O(?:-O)?[+#]?$")
_FORMA_UCI = re.compile(r"^[a-h][1-8][a-h][1-8][nbrqkNBRQK]?$")
# Il lancio di Crazyhouse: N@f3, e @e4 o P@e4 per il pedone (issue 77).
_FORMA_LANCIO = re.compile(r"^[PNBRQ]?@[a-h][1-8][+#]?$")
_SEGNI = re.compile(r"[!?]{1,2}$")


def ha_la_forma_di_una_mossa(testo):
    """Vero se il testo, gia' passato da NormalizeMove, ha la forma di una
    mossa in SAN o in UCI, coi segni ! e ? in fondo. Serve alle premosse,
    che non si possono controllare sulla posizione di adesso: prima a
    tratto altrui qualunque testo diventava premossa, anche un comando
    sbagliato (R121); poi la forma era piu' stretta di quello che il proprio
    turno accetta, e e8q, ed5, e7e8Q e b2-b4 ricevevano Mossa non valida
    (R162)."""
    mossa = senza_i_segni(testo)
    return bool(chess.SAN_REGEX.match(mossa) or _FORMA_ARROCCO.match(mossa) or _FORMA_UCI.match(mossa) or _FORMA_LANCIO.match(mossa))


def senza_i_segni(testo):
    """La mossa senza i segni ! e ? in fondo: la premossa li accettava, e
    poi al proprio turno si dichiarava non piu' valida (R177)."""
    return _SEGNI.sub("", testo)


def _disambiguazione(board, move, tipo_pezzo):
    """La parte di notazione che distingue due pezzi uguali sulla stessa casa.

    Restituisce la colonna, la traversa o la casa intera di partenza,
    oppure una stringa vuota se non serve distinguere niente.
    """
    origini = [
        legale.from_square
        for legale in board.legal_moves
        if legale.to_square == move.to_square
        and (pezzo := board.piece_at(legale.from_square))
        and pezzo.piece_type == tipo_pezzo
    ]
    if len(origini) <= 1:
        return ""
    partenza = chess.square_name(move.from_square)
    stessa_colonna = any(
        sq != move.from_square
        and chess.square_file(sq) == chess.square_file(move.from_square)
        for sq in origini
    )
    if not stessa_colonna:
        return partenza[0]
    stessa_traversa = any(
        sq != move.from_square
        and chess.square_rank(sq) == chess.square_rank(move.from_square)
        for sq in origini
    )
    return partenza[1] if not stessa_traversa else partenza


def _pezzo_catturato(board, move):
    """Il pezzo che la mossa porta via, tenendo conto della presa al varco."""
    if board.is_en_passant(move):
        colonna = chess.square_file(move.to_square)
        traversa = chess.square_rank(move.from_square)
        return board.piece_at(chess.square(colonna, traversa))
    return board.piece_at(move.to_square)


def _nome_pezzo(tipo):
    """Il nome del pezzo nella lingua e nei termini scelti dall'utente."""
    return localizzazione.L10N["pieces"][chess.PIECE_NAMES[tipo].lower()]["name"]


def DescribeMove(move, board, annotation=None):
    """Descrive a parole una mossa, come va detta a voce.

    La descrizione si costruisce dai dati della mossa e della posizione.
    Prima passava per la notazione algebrica, ricostruita a mano e poi
    riletta con due espressioni regolari: centosessanta righe per tornare
    ai dati che si avevano gia' in partenza.
    """
    L10N = localizzazione.L10N
    if move.drop:
        # Il lancio di Crazyhouse, dalla tasca alla casa (issue 77).
        arrivo = chess.square_name(move.to_square)
        base_descr = _("lancia {pezzo} in {colonna} {traversa}").format(
            pezzo=_nome_pezzo(move.drop), colonna=L10N["columns"].get(arrivo[0], arrivo[0]), traversa=arrivo[1]
        )
    elif board.is_castling(move):
        corto = chess.square_file(move.to_square) > chess.square_file(move.from_square)
        base_descr = L10N["moves"]["short_castle" if corto else "long_castle"]
    else:
        mosso = board.piece_at(move.from_square)
        if mosso is None:
            base_descr = _("Mossa da {from_sq} a {to_sq}").format(
                from_sq=chess.square_name(move.from_square),
                to_sq=chess.square_name(move.to_square),
            )
        else:
            e_pedone = mosso.piece_type == chess.PAWN
            cattura = board.is_capture(move) or board.is_en_passant(move)
            arrivo = chess.square_name(move.to_square)
            descr = _nome_pezzo(mosso.piece_type)

            if e_pedone:
                # Del pedone si dice la colonna di partenza solo quando
                # mangia, perche' e' li' che serve a capire da dove viene.
                if cattura:
                    partenza = chess.square_name(move.from_square)[0]
                    descr += " {col}".format(
                        col=L10N["columns"].get(partenza, partenza)
                    )
            else:
                distinzione = _disambiguazione(board, move, mosso.piece_type)
                if distinzione:
                    parti = [
                        L10N["columns"].get(c, c) if c.isalpha() else c
                        for c in distinzione
                    ]
                    descr += _(" di ") + "".join(parti)

            if cattura:
                descr += " {capture_verb}".format(capture_verb=L10N["moves"]["capture"])
                catturato = _pezzo_catturato(board, move)
                if catturato:
                    descr += f" {_nome_pezzo(catturato.piece_type)}"
                    if varianti.e_un_pedone_promosso(board, move.to_square):
                        descr += " " + _("(pedone promosso)")
                if board.is_en_passant(move):
                    descr += " {ep}".format(ep=L10N["moves"]["en_passant"])
                preposizione = L10N["moves"]["capture_on"]
            else:
                preposizione = L10N["moves"]["move_to"]

            descr += " {prep} {file} {rank}".format(
                prep=preposizione,
                file=L10N["columns"].get(arrivo[0], arrivo[0]),
                rank=arrivo[1],
            )

            if move.promotion is not None:
                descr += " {promo_verb} {promo_name}".format(
                    promo_verb=L10N["moves"]["promotes_to"],
                    promo_name=_nome_pezzo(move.promotion),
                )
            base_descr = descr

    dopo = board.copy()
    dopo.push(move)
    # In Atomic chi esplode viene prima dello scacco: e' quello che la mossa
    # ha fatto; lo scacco dei tre e il re arrivato dopo (issue 77).
    esplosi = varianti.esplosione(board, move)
    finale = base_descr + esplosi
    # Dopo l'elenco di chi esplode ci vuole una pausa: Donna bianca in Como 3
    # scacco si capirebbe come lo scacco di una donna che non c'e' piu'.
    stacco = ", " if esplosi else " "
    if matto(dopo):
        finale += stacco + L10N["moves"]["checkmate"]
    elif dopo.is_check():
        finale += stacco + L10N["moves"]["check"]
    finale += varianti.coda(board, move, dopo)
    if annotation and annotation in L10N["annotations"]:
        finale += " ({a})".format(a=L10N["annotations"][annotation])
    return finale


@dataclasses.dataclass(frozen=True)
class FinePartita:
    """Come si chiude la partita nella posizione: il risultato del PGN, il
    motivo, e se la partita finisce da sola. In arbitraggio la triplice
    ripetizione e le cinquanta mosse non chiudono: chiude e' falso, e la
    patta la assegna l'arbitro (R9)."""

    risultato: str
    motivo: str
    chiude: bool = True

    def frase(self, vincitore=None):
        """La frase dell'esito; per il matto col vincitore, se c'e'."""
        if self.motivo == "matto":
            return _("Scacco matto! Vince {winner}.").format(winner=vincitore) if vincitore else _("Scacco matto!")
        if not self.chiude:
            if self.motivo == "triplice":
                return _("Patta richiedibile per triplice ripetizione: la partita continua finche' l'arbitro non la assegna, con .1/2.")
            return _("Patta richiedibile per la regola delle 50 mosse: la partita continua finche' l'arbitro non la assegna, con .1/2.")
        return {
            "stallo": _("Patta per stallo!"),
            "materiale": _("Patta per materiale insufficiente!"),
            "75": _("Patta per la regola delle 75 mosse!"),
            "quintupla": _("Patta per ripetizione della posizione (5 volte)!"),
            "50": _("Patta per la regola delle 50 mosse!"),
            "triplice": _("Patta per triplice ripetizione della posizione!"),
        }[self.motivo]


def fine_della_partita(board, arbitrata=False):
    """La FinePartita della posizione, o None se si gioca ancora.

    Chiudono da sole, dovunque: matto, stallo, materiale insufficiente, 75
    mosse e quintupla ripetizione. La triplice ripetizione e le cinquanta
    mosse contano solo a fatto avvenuto, is_repetition(3) e is_fifty_moves():
    contro il motore e in Easyfish chiudono la partita; in arbitraggio no,
    perche' sono patte da richiedere, e le assegna l'arbitro (FIDE, articoli
    9.2 e 9.3). Prima can_claim_threefold_repetition e can_claim_fifty_moves
    chiudevano la partita anche quando la ripetizione sarebbe arrivata solo
    con una mossa di chi ha il tratto (R9, scelta di Gabriele del 26
    novembre 2026). E' l'unico riconoscimento della fine partita: prima ce
    n'erano quattro copie diverse, in game_flow, easyfish_app e due in
    game_mode (R94)."""
    if board.is_checkmate():
        return FinePartita("0-1" if board.turn == chess.WHITE else "1-0", "matto")
    automatiche = (
        ("stallo", board.is_stalemate),
        ("materiale", board.is_insufficient_material),
        ("75", board.is_seventyfive_moves),
        ("quintupla", board.is_fivefold_repetition),
    )
    for motivo, avvenuta in automatiche:
        if avvenuta():
            return FinePartita("1/2-1/2", motivo)
    if board.is_repetition(3):
        return FinePartita("1/2-1/2", "triplice", not arbitrata)
    if board.is_fifty_moves():
        return FinePartita("1/2-1/2", "50", not arbitrata)
    return None


def suona_la_fine():
    """Il suono della partita finita, uguale per tutti gli esiti."""
    Acusticator(
        ["c5", 0.1, -0.5, config.VOLUME, "e5", 0.1, 0, config.VOLUME, "g5", 0.1, 0.5, config.VOLUME, "c6", 0.2, 0, config.VOLUME],
        kind=1,
        adsr=[2, 8, 90, 0],
    )


def mosse_al_controllo(game_state):
    """Le mosse che mancano al prossimo controllo del tempo per chi ha il
    tratto, o None se la sua fase non ne ha uno, come l'ultima."""
    fasi = game_state.clock_config.get("phases", [])
    bianco = game_state.active_color == "white"
    giocate = game_state.white_moves if bianco else game_state.black_moves
    indice = game_state.fase_per_mosse(giocate)
    if not 0 <= indice < len(fasi) or not fasi[indice].get("moves", 0):
        return None
    soglia = sum(fase.get("moves", 0) for fase in fasi[: indice + 1])
    # Anche l'ultima fase puo' avere le sue mosse: passata la sua soglia,
    # un altro controllo non c'e'.
    if giocate >= soglia:
        return None
    return soglia - giocate


def prompt_partita(game_state):
    """Testo del prompt durante la partita, dal modello dell'utente.

    Uguale per l'arbitraggio e per la modalita' Tempo, che prima ne tenevano
    due copie identiche. Dalla 8.34.0 lo compone modello_prompt.
    """
    bianco, nero = modello_prompt.tempi_visibili(
        getattr(game_state, "refresh_interval", 0),
        game_state.white_remaining,
        game_state.black_remaining,
        game_state.ignore_clock,
    )
    # In Tempo la scacchiera non segue le note: materiale, tratto e numero
    # di mossa dalla scacchiera sarebbero falsi, e il tratto arriva a parte.
    senza_scacchiera = getattr(game_state, "senza_scacchiera", False)
    dati = {
        "bianco": bianco,
        "nero": nero,
        "mio": None,
        "board": None if senza_scacchiera else game_state.board,
        "tratto": chess.WHITE if game_state.active_color == "white" else chess.BLACK,
        "mosse": game_state.move_history,
        "mossa": modello_prompt.mossa_classica(game_state.move_history),
        "pausa": game_state.paused,
        "senza_orologio": game_state.ignore_clock and not game_state.paused,
        "altri_stati": [],
        "mosse_al_controllo": mosse_al_controllo(game_state),
        "inizio": getattr(game_state, "inizio_partita", None),
        "avversario": "",
        "iniziale_bianco": game_state._tempo_fase(game_state.white_phase, "white"),
        "iniziale_nero": game_state._tempo_fase(game_state.black_phase, "black"),
    }
    return modello_prompt.prompt_per_input(dati)


def GenerateMoveSummary(game_state):
    """Riepilogo discorsivo delle mosse di una partita in corso."""
    return riepilogo_mosse(game_state.move_history, scacchiera_iniziale(game_state.board, game_state.move_history))


def descrizioni_della_partita(partita):
    """Le mosse della linea principale del PGN descritte a parole, coi loro
    segni: per il riepilogo di fine partita. Prima si usava l'elenco tenuto
    durante il gioco, che non viaggia nel salvataggio automatico, e il
    riepilogo di una partita ripresa elencava solo le mosse dopo la
    ripresa, numerate da 1 (R46)."""
    scacchiera = partita.board()
    descrizioni = []
    for nodo in partita.mainline():
        segno = next((config.NAG_REVERSE_MAP[nag] for nag in sorted(nodo.nags) if nag in config.NAG_REVERSE_MAP), None)
        if segno is None and _("proposta di patta") in compat_chess.leggi_commento(nodo):
            segno = "="
        descrizioni.append(DescribeMove(nodo.move, scacchiera, annotation=segno))
        scacchiera.push(nodo.move)
    return descrizioni


def scacchiera_iniziale(scacchiera, mosse):
    """La posizione da cui partono le mosse dell'elenco: quella in fondo
    alla pila della scacchiera, se la pila e' quella delle mosse; altrimenti
    None, e il riepilogo parte dalla posizione standard (R45)."""
    pila = getattr(scacchiera, "move_stack", None)
    if pila is not None and len(pila) == len(mosse):
        return scacchiera.root()
    # In una variante la partenza standard non e' quella degli scacchi.
    if varianti.nome(scacchiera):
        return type(scacchiera)()
    return None


def mosse_fino_al_nodo(nodo):
    """Mosse che portano dall'inizio della partita a questo nodo.

    Serve dove le mosse non stanno in uno stato di partita ma solo
    nell'albero del PGN, come in Easyfish. Si risale di padre in padre,
    cosi' l'elenco e' giusto anche dentro una variante.
    """
    catena = []
    corrente = nodo
    while corrente is not None and corrente.parent is not None:
        catena.append(corrente)
        corrente = corrente.parent
    catena.reverse()
    return [passo.parent.board().san(passo.move) for passo in catena]


def _descrivi_e_gioca(scacchiera, san, errore):
    """La descrizione della mossa, giocata sulla scacchiera; se non si
    legge, l'errore, e una mossa nulla perche' il tratto passi lo stesso."""
    try:
        mossa = scacchiera.parse_san(san)
        descrizione = DescribeMove(mossa, scacchiera)
        scacchiera.push(mossa)
    except (ValueError, AssertionError) as e:
        scacchiera.push(chess.Move.null())
        return errore.format(e=e)
    return descrizione


def riepilogo_mosse(mosse, iniziale=None):
    """Riepilogo discorsivo a partire dal solo elenco delle mosse.

    Easyfish ricostruisce l'elenco dal PGN e non da uno stato di partita:
    con questa forma tutte le modalita' usano lo stesso riepilogo.
    iniziale e' la scacchiera da cui partono: prima si ripartiva sempre
    dalla posizione standard, e in una partita Fischer Random, o nata da un
    FEN, uscivano righe d'errore in inglese (R45). Coi numeri della
    posizione, e la prima mossa del Nero coi tre puntini.
    """
    summary = []
    board_copy = CustomBoard() if iniziale is None else iniziale.copy(stack=False)
    i = 0
    while i < len(mosse):
        numero = board_copy.fullmove_number
        if board_copy.turn == chess.BLACK:
            summary.append(f"{numero}... " + _descrivi_e_gioca(board_copy, mosse[i], _("Errore nero: {e}")))
            i += 1
            continue
        white_move_desc = _descrivi_e_gioca(board_copy, mosse[i], _("Errore bianco: {e}"))
        i += 1
        if i < len(mosse):
            black_move_desc = _descrivi_e_gioca(board_copy, mosse[i], _("Errore nero: {e}"))
            i += 1
            summary.append(f"{numero}. {white_move_desc}, {black_move_desc}")
        else:
            summary.append(f"{numero}. {white_move_desc}")
    return summary


def accoda_commento(nodo, testo):
    """Aggiunge un'annotazione in fondo al commento del nodo, con uno spazio
    in mezzo e senza spazi ai bordi.

    Le annotazioni di Orologic stanno fra quadre, [Val: +0.35]: una graffa
    chiuderebbe il commento del PGN, e al salvataggio python-chess la toglie.
    """
    compat_chess.scrivi_commento(nodo, f"{compat_chess.leggi_commento(nodo).strip()} {testo}".strip())


def testo_del_matto(mosse):
    """M3 per il matto dato in tre mosse, -M3 per quello subito (R55)."""
    return ("-" if mosse < 0 else "") + _("M{m}").format(m=abs(mosse))


def testo_valutazione(score):
    """La valutazione dal punto di vista del Bianco, nella forma dei commenti:
    +0.35, oppure M3 e -M3 quando il matto e' del Bianco o del Nero. Prima il
    matto usciva come +300.00, un numero che non dice niente."""
    bianco = score.white()
    if bianco.is_mate():
        # Il segno dal confronto e non da mate(), che vale zero sia per il
        # matto gia' dato dal Bianco sia per quello dato dal Nero: prima
        # tutti e due uscivano M0 (R196, Gabriele, 1 dicembre 2026). Il
        # matto del Nero e' sotto lo zero anche in zero mosse.
        mosse = abs(bianco.mate())
        return ("-" if bianco.score(mate_score=100000) < 0 else "") + _("M{m}").format(m=mosse)
    return f"{bianco.score() / 100:+.2f}"


def matto_a_parole(score):
    """Il matto della posizione a parole, dal lato del Bianco come ogni
    valutazione: il Bianco da' matto in 3, il Nero da' matto in 2, o None se
    non c'e' matto. Sono le frasi dell'analisi automatica, che pero' conta
    dopo la mossa giocata; qui si conta dalla posizione, come M3 e -M3
    (Gabriele, collaudo del 30 novembre 2026)."""
    bianco = score.pov(chess.WHITE)
    if not bianco.is_mate():
        return None
    mosse = bianco.mate()
    if mosse == 0:
        return _("scacco matto")
    if mosse > 0:
        return _("il Bianco dà matto in {m}").format(m=mosse)
    return _("il Nero dà matto in {m}").format(m=-mosse)


def format_pgn_comments(pgn_str):
    """Ogni commento fra graffe su righe sue. Le righe delle intestazioni
    restano come sono: prima l'espressione passava anche su quelle, e una
    graffa nel valore di un tag spezzava la riga e rompeva il file, fino al
    commento dopo (R182)."""

    def repl(match):
        return "{\n" + match.group(1).strip() + "\n}"

    def mosse(righe):
        return re.sub(r"\{(.*?)\}", repl, "\n".join(righe), flags=re.DOTALL)

    pezzi, righe, dentro = [], [], False
    for riga in pgn_str.split("\n"):
        if not dentro and _RIGA_DEL_TAG.match(riga):
            if righe:
                pezzi.append(mosse(righe))
                righe = []
            pezzi.append(riga)
            continue
        righe.append(riga)
        for carattere in riga:
            if carattere == "{" and not dentro:
                dentro = True
            elif carattere == "}" and dentro:
                dentro = False
    if righe:
        pezzi.append(mosse(righe))
    return "\n".join(pezzi)


# Una riga d'intestazione del PGN, anche col valore scritto senza le barre
# davanti alle virgolette, come lo scrive python-chess.
_RIGA_DEL_TAG = re.compile(r'^\[[A-Za-z0-9_]+\s+".*"\]\s*$')


def disegno(board):
    """La scacchiera a caratteri di .s, dal lato di chi ha il tratto: vale
    per ogni variante, che il FEN di Crazyhouse e di Three-check la
    CustomBoard non lo legge (issue 77)."""
    dal_nero = varianti.dal_lato_del_nero(board, board.turn == chess.BLACK)
    res = ""
    rs = range(1, 9) if dal_nero else range(8, 0, -1)
    fs = range(7, -1, -1) if dal_nero else range(8)
    for r in rs:
        res += str(r)
        for f in fs:
            p = board.piece_at(chess.square(f, r - 1))
            if p:
                res += p.symbol()
            else:
                res += "-" if (r + f) % 2 == 0 else "+"
        res += "\n"
    res += " hgfedcba" if dal_nero else " abcdefgh"
    return res


class CustomBoard(chess.Board):
    def __str__(self):
        return disegno(self)

    def copy(self, stack=True):
        nb = super().copy(stack=stack)
        nb.__class__ = CustomBoard
        return nb


def CopyPgnGame(pgn_game):
    """Copia sicura di un oggetto chess.pgn.Game via serializzazione PGN.
    Evita copy.deepcopy che causa RecursionError su partite lunghe
    a causa dei riferimenti circolari parent/child nell'albero PGN."""
    return chess.pgn.read_game(io.StringIO(compat_chess.testo_pgn(pgn_game)))


class GameState:
    def __init__(self, clock_config):
        self.board = CustomBoard()
        self.clock_config = clock_config
        self.white_remaining = clock_config["phases"][0]["white_time"]
        self.black_remaining = clock_config["phases"][0]["black_time"]
        self.white_phase = 0
        self.black_phase = 0
        self.white_moves = 0
        self.black_moves = 0
        self.active_color = "white"
        # Le tipologie del controllo del tempo: lo stato di ogni colore e
        # il registro di ogni mossa, per annullarla (controlli.py).
        self.controllo = {}
        self.rettifiche = []
        self.paused = False
        # Istante in cui gli orologi sono stati fermati: serve al
        # comando punto cinque per dire da quanto sono in pausa.
        self.paused_time_start = None
        # Vero solo dove c'e' un arbitro che puo' fermare gli orologi e
        # correggere i tempi a mano: partita arbitrata e modalita' Tempo.
        # Contro il motore e su Lichess non ha senso.
        self.arbitro_presente = False
        self.game_over = False
        self.descriptive_move_history = []
        self.move_history = []
        self.pgn_game = chess.pgn.Game.from_board(CustomBoard())
        self.pgn_game.headers["Event"] = "Orologic Game"
        self.pgn_node = self.pgn_game
        self.white_player = ""
        self.black_player = ""
        self.ignore_clock = False
        self.flag_fallen = False
        # Secondi che l'orologio ha corso davvero in questa partita, bianco
        # piu' nero: li accumula il thread di orologio e a fine partita
        # finiscono nel tachimetro dell'orologio salvato.
        self.tempo_corso = 0.0
        # L'aggiornamento automatico con cui comincia la partita lo decide il
        # modello del prompt: un numero lo rende dinamico.
        self.refresh_interval = modello_prompt.intervallo()
        # La scacchiera di .s ferma il prompt solo dove il prompt si
        # riscrive da solo: arbitraggio e partite, non il menu di Easyfish.
        self.vista_fermabile = False
        self.vista_ferma = False
        self.move_times = []
        self.clocks_history = []
        # Mosse annullate con il comando punto q, pronte da rigiocare.
        self.cancelled_san_moves = []

    def fase_per_mosse(self, mosse_giocate):
        """Indice della fase corrispondente al numero di mosse gia' giocate.

        Le mosse richieste dalle fasi si sommano: con un controllo di 40 mosse
        seguito da uno di 20, la seconda fase finisce alla mossa 60. Prima il
        confronto avveniva sul solo numero della fase corrente, cosi' la
        seconda fase durava una mossa sola.
        """
        fasi = self.clock_config.get("phases", [])
        soglia = 0
        for indice, fase in enumerate(fasi):
            mosse_fase = fase.get("moves", 0)
            if not mosse_fase:
                return indice
            soglia += mosse_fase
            if mosse_giocate < soglia:
                return indice
        return max(0, len(fasi) - 1)

    def _tempo_fase(self, indice, colore):
        """Tempo assegnato dalla fase indicata al colore indicato."""
        fasi = self.clock_config.get("phases", [])
        if not 0 <= indice < len(fasi):
            return 0
        return fasi[indice].get(f"{colore}_time", 0)

    def _annuncia_fase(self, giocatore, indice, residuo):
        Acusticator(
            [
                "d2",
                0.8,
                0,
                config.VOLUME,
                "d7",
                0.03,
                0,
                config.VOLUME,
                "a#6",
                0.03,
                0,
                config.VOLUME,
            ],
            kind=3,
            adsr=[20, 10, 75, 20],
        )
        print(
            _("{giocatore} entra in fase {numero}, ha ora {tempo}").format(
                giocatore=giocatore, numero=indice + 1, tempo=FormatTime(residuo)
            )
        )

    def switch_turn(self):
        """Conclude il turno: conta la mossa, cambia fase se serve, passa il tratto."""
        if self.active_color == "white":
            self.white_moves += 1
            nuova_fase = self.fase_per_mosse(self.white_moves)
            if nuova_fase > self.white_phase:
                self.white_phase = nuova_fase
                # Il tempo del nuovo controllo si aggiunge al residuo, come
                # vogliono le regole: chi ha risparmiato tempo se lo tiene.
                with orologio.blocco():
                    self.white_remaining += self._tempo_fase(nuova_fase, "white")
                self._annuncia_fase(self.white_player, nuova_fase, self.white_remaining)
        else:
            self.black_moves += 1
            nuova_fase = self.fase_per_mosse(self.black_moves)
            if nuova_fase > self.black_phase:
                self.black_phase = nuova_fase
                with orologio.blocco():
                    self.black_remaining += self._tempo_fase(nuova_fase, "black")
                self._annuncia_fase(self.black_player, nuova_fase, self.black_remaining)
        self.active_color = "black" if self.active_color == "white" else "white"

    def annulla_mossa(self):
        """Riporta indietro contatori e fase dopo l'annullamento di una mossa.

        Restituisce il tempo da togliere al giocatore se l'annullamento fa
        rientrare in una fase precedente, cosi' il tempo aggiunto al cambio
        non resta regalato.
        """
        colore = "white" if self.active_color == "white" else "black"
        if colore == "white":
            self.white_moves = max(0, self.white_moves - 1)
            nuova_fase = self.fase_per_mosse(self.white_moves)
            da_togliere = 0
            if nuova_fase < self.white_phase:
                da_togliere = self._tempo_fase(self.white_phase, "white")
                self.white_phase = nuova_fase
            return da_togliere
        self.black_moves = max(0, self.black_moves - 1)
        nuova_fase = self.fase_per_mosse(self.black_moves)
        da_togliere = 0
        if nuova_fase < self.black_phase:
            da_togliere = self._tempo_fase(self.black_phase, "black")
            self.black_phase = nuova_fase
        return da_togliere


_eco_database_cache = {}

# Le intestazioni e le mosse di eco.pgn, per leggerlo senza chess.pgn.
_TAG_DI_ECO_PGN = re.compile(r'^\[(\w+)\s+"((?:[^"\\]|\\.)*)"\]$')
_NUMERO_DI_MOSSA = re.compile(r"^\d+\.+")
_RISULTATI = frozenset({"*", "1-0", "0-1", "1/2-1/2"})


def percorso_del_pacchetto():
    """L'eco.pgn del pacchetto, in resources: lo rigenera a ogni release
    strumenti/rigenera_eco.py, dalle aperture di Lichess (issue 78)."""
    return config.resource_path(os.path.join("resources", "eco.pgn"))


def percorso_scaricato():
    """L'eco.pgn che scrive il controllo mensile delle aperture di Lichess,
    in settings, accanto al programma (issue 78)."""
    return config.percorso_salvataggio(os.path.join("settings", "eco.pgn"))


def percorso_eco():
    """L'eco.pgn in uso: quello scaricato, se c'e' ed e' convertito non
    prima di quello del pacchetto, altrimenti quello del pacchetto. Lo usa
    anche pgn-extract, che lo riceve col percorso (Gabriele, 25 novembre
    2026). eco.db era il suo nome in Orologic fino alla 9.0.0."""
    from . import aperture_lichess

    pacchetto = percorso_del_pacchetto()
    scaricato = percorso_scaricato()
    if not os.path.isfile(scaricato):
        return pacchetto
    _impronte, dello_scaricato = aperture_lichess.intestazione(scaricato)
    _impronte, del_pacchetto = aperture_lichess.intestazione(pacchetto)
    if dello_scaricato is None:
        return pacchetto
    if (del_pacchetto is None or dello_scaricato >= del_pacchetto) and _scaricato_buono(scaricato):
        return scaricato
    return pacchetto


def _chiave_del_file(percorso):
    try:
        stato = os.stat(percorso)
    except OSError:
        return (percorso, None, None)
    return (percorso, stato.st_mtime, stato.st_size)


# Per ogni eco.pgn scaricato, per percorso, data e dimensione: se si legge e
# ha le linee che dichiara (R185).
_scaricati_buoni = {}


def _scaricato_buono(percorso):
    """Vero se l'eco.pgn scaricato si legge e ha almeno una linea, e tutte
    quelle che l'intestazione dichiara. Uno guasto, per esempio vuoto o
    troncato dopo una mancanza di corrente, lasciava Orologic senza
    aperture, mentre quello del pacchetto era buono (R185). Si legge una
    volta per data e dimensione, e le voci lette vanno nella memoria di
    LoadEcoDatabaseWithFEN."""
    from . import aperture_lichess

    chiave = _chiave_del_file(percorso)
    if chiave not in _scaricati_buoni:
        try:
            voci = leggi_eco(percorso)
        except (OSError, UnicodeDecodeError):
            voci = {}
        linee = sum(len(v) for v in voci.values())
        dichiarate = aperture_lichess.linee_dichiarate(percorso)
        buono = linee > 0 and (dichiarate is None or linee == dichiarate)
        _scaricati_buoni[chiave] = buono
        if buono:
            _eco_database_cache[(percorso, chiave[1])] = voci
    return _scaricati_buoni[chiave]


def _aggiungi_la_linea(voci, tag, parole):
    """La linea delle parole, con le sue intestazioni, in voci; una linea
    senza mosse, o con una mossa che non si gioca, resta fuori."""
    board = chess.Board()
    giocate = []
    try:
        for parola in parole:
            parola = _NUMERO_DI_MOSSA.sub("", parola)
            if not parola or parola in _RISULTATI:
                continue
            board.push_san(parola)
            giocate.append(parola)
    except ValueError:
        return
    if not giocate:
        return
    posizione = board.epd()
    voci.setdefault(posizione, []).append({
        "eco": tag.get("ECO", ""),
        "opening": tag.get("Opening", ""),
        "variation": tag.get("Variation", ""),
        "subvariation": tag.get("SubVariation", ""),
        "moves": giocate,
        "fen": posizione,
        "ply": len(giocate),
    })


def leggi_eco(percorso):
    """Le linee di un eco.pgn, {posizione EPD: [voci]}: ogni voce ha eco,
    opening, variation, subvariation, moves (le mosse SAN), fen (la
    posizione finale, in EPD) e ply. Il formato e' quello che scrive
    aperture_lichess, uguale a quello di pgn-extract: un commento in testa,
    poi intestazioni e mosse. Si legge senza chess.pgn, che con le 3.865
    linee di Lichess chiedeva quasi due secondi. Solleva OSError e
    UnicodeDecodeError per un file che non si legge."""
    with open(percorso, encoding="utf-8") as file:
        testo = file.read()
    voci = {}
    tag, parole = {}, []
    # I commenti si tolgono fuori dalle righe dei tag: prima si toglievano
    # da tutto il testo, e una graffa nel nome di un'apertura faceva sparire
    # le linee fino alla graffa dopo (R201).
    dentro = False
    for riga in testo.splitlines():
        riga = riga.strip()
        if (dentro or "{" in riga) and not (not dentro and _TAG_DI_ECO_PGN.match(riga)):
            riga, dentro = _senza_commenti(riga, dentro)
            riga = riga.strip()
        if riga.startswith("["):
            if parole:
                _aggiungi_la_linea(voci, tag, parole)
                tag, parole = {}, []
            trovato = _TAG_DI_ECO_PGN.match(riga)
            if trovato:
                tag[trovato.group(1)] = re.sub(r"\\(.)", r"\1", trovato.group(2))
        elif riga:
            parole.extend(riga.split())
    if parole:
        _aggiungi_la_linea(voci, tag, parole)
    return voci


def _senza_commenti(riga, dentro):
    """La riga senza i commenti fra graffe, e se alla fine si e' ancora
    dentro un commento; dentro dice se la riga comincia in un commento."""
    pezzi = []
    for carattere in riga:
        if dentro:
            dentro = carattere != "}"
        elif carattere == "{":
            dentro = True
        else:
            pezzi.append(carattere)
    return "".join(pezzi), dentro


def LoadEcoDatabaseWithFEN(filename="eco.pgn"):
    """Le aperture dell'eco.pgn in uso, {posizione EPD: [voci]}, come le da'
    leggi_eco; filename resta per i chiamanti di sempre, ma l'eco.pgn e'
    uno, quello di percorso_eco. Una volta per file e per data: un eco.pgn
    cambiato si rilegge senza riavviare."""
    db_path = percorso_eco()
    try:
        chiave = (db_path, os.path.getmtime(db_path))
    except OSError:
        chiave = (db_path, None)
    if chiave in _eco_database_cache:
        return _eco_database_cache[chiave]
    if not os.path.exists(db_path):
        print(_("File {filename} non trovato.").format(filename=db_path))
        return {}
    try:
        eco_entries = leggi_eco(db_path)
    except (OSError, UnicodeDecodeError) as e:
        print(
            _("Errore durante la lettura di {filename}: {error}").format(
                filename=db_path, error=e
            )
        )
        return {}
    num_entries = sum(len(v) for v in eco_entries.values())
    if num_entries:
        print(
            _("Caricate {num_entries} linee di apertura ECO.").format(
                num_entries=num_entries
            )
        )
    _eco_database_cache[chiave] = eco_entries
    return eco_entries


def format_pv_descriptively(board, pv):
    if not pv:
        return ""
    temp_board = board.copy()
    output_lines = []
    i = 0
    while i < len(pv):
        move_num = temp_board.fullmove_number
        if temp_board.turn == chess.WHITE:
            white_move = pv[i]
            white_desc = DescribeMove(white_move, temp_board)
            line_str = f"{move_num}. {white_desc}"
            temp_board.push(white_move)
            i += 1
            if i < len(pv):
                black_move = pv[i]
                black_desc = DescribeMove(black_move, temp_board)
                line_str += f", {black_desc}"
                temp_board.push(black_move)
                i += 1
            output_lines.append(line_str)
        else:
            black_move = pv[i]
            black_desc = DescribeMove(black_move, temp_board)
            line_str = f"{move_num}... {black_desc}"
            output_lines.append(line_str)
            temp_board.push(black_move)
            i += 1
    return "\n".join(output_lines)


def _profondita_massima_eco(eco_db):
    """Semimosse della linea piu' lunga presente nel database."""
    if not isinstance(eco_db, dict):
        return max((e.get("ply", 0) for e in eco_db), default=0)
    return max((e.get("ply", 0) for v in eco_db.values() for e in v), default=0)


def rileva_apertura(mosse, eco_db, tolleranza=6):
    """Riconosce l'apertura di una partita e dice dove finisce la teoria.

    Restituisce la voce del database e il numero di semimosse a cui
    l'apertura si chiude, oppure nulla e zero se non si riconosce niente.

    Il metodo e' quello di pgn-extract, che classifica con lo stesso
    eco.pgn: si cercano le posizioni della partita nella tabella delle
    linee catalogate, e vince l'ultima posizione trovata. Non ci si ferma
    alla prima posizione che manca, perche' le linee catalogate non formano
    una catena continua: una posizione a meta' apertura puo' non esserci
    mentre quella successiva c'e'.

    Una corrispondenza vale solo se la linea catalogata non e' piu' lunga
    delle mosse giocate fin li', e se la partita non e' molto piu' avanti
    della linea: piu' lunga e' una trasposizione con mosse in piu', molto
    piu' avanti sono ripetizioni o rientri, non l'apertura giocata. Prima
    vinceva la linea piu' lunga, anche oltre le mosse giocate, e la
    Catalana chiusa diventava una Bogo-Indiana, diversa da pgn-extract e
    dall'albero delle aperture (R198, Gabriele, 1 dicembre 2026). Fra due
    voci della stessa posizione vince la piu' lunga.
    """
    if not eco_db or not mosse:
        return None, 0
    limite = min(len(mosse), _profondita_massima_eco(eco_db) + tolleranza)
    board = CustomBoard()
    migliore, semimosse = None, 0
    for numero, mossa in enumerate(mosse[:limite], start=1):
        try:
            board.push(mossa)
        except (ValueError, AssertionError):
            break
        valide = [voce for voce in _voci_per_posizione(board, eco_db) if 0 <= numero - voce.get("ply", 0) <= tolleranza]
        if valide:
            migliore, semimosse = max(valide, key=lambda voce: voce.get("ply", 0)), numero
    return migliore, semimosse


def _voci_per_posizione(board, eco_db):
    """Voci del database che corrispondono alla posizione data."""
    posizione = board.epd()
    if isinstance(eco_db, dict):
        return eco_db.get(posizione, [])
    return [e for e in eco_db if e.get("fen") == posizione]


def DetectOpeningByFEN(current_board, eco_db):
    current_epd = current_board.epd()
    if isinstance(eco_db, dict):
        possible_matches = eco_db.get(current_epd, [])
    else:
        possible_matches = [e for e in eco_db if e.get("fen") == current_epd]
    if not possible_matches:
        return None
    return max(possible_matches, key=lambda x: len(x.get("moves", [])))


# Il nome e le intestazioni dell'apertura, uguali in tutto Orologic. Dalla
# issue 78 le voci hanno anche la sottovariante, SubVariation nel PGN.
TAG_DELL_APERTURA = ("ECO", "Opening", "Variation", "SubVariation")


def dettagli_dell_apertura(voce):
    """Variante e sottovariante di una voce, separate da una virgola:
    Najdorf Variation, English Attack; vuoto se non ne ha."""
    return ", ".join(parte for parte in (voce.get("variation"), voce.get("subvariation")) if parte)


def nome_senza_codice(voce):
    """Sicilian Defense (Najdorf Variation, English Attack)."""
    dettagli = dettagli_dell_apertura(voce)
    apertura = voce.get("opening", "")
    return f"{apertura} ({dettagli})" if dettagli else apertura


def nome_dell_apertura(voce):
    """Il nome negli annunci della partita, nel riepilogo e nell'analisi:
    B90 - Sicilian Defense (Najdorf Variation, English Attack), con la
    sottovariante nella parentesi, dopo una virgola (Gabriele, 30 novembre
    2026)."""
    return "{eco} - {nome}".format(eco=voce.get("eco", ""), nome=nome_senza_codice(voce))


def intestazioni_dell_apertura(voce):
    """I tag del PGN di una voce, quelli che ha: ECO, Opening, Variation e
    SubVariation."""
    valori = {
        "ECO": voce.get("eco") or "?",
        "Opening": voce.get("opening"),
        "Variation": voce.get("variation"),
        "SubVariation": voce.get("subvariation"),
    }
    return {tag: valore for tag, valore in valori.items() if valore}


def annuncio_dell_apertura(board, eco_db, detti):
    """Il nome da annunciare dopo una mossa: quello della posizione, se
    eco.pgn ce l'ha e non e' fra i nomi gia' detti nella partita, l'insieme
    detti; altrimenti None. Un nome gia' annunciato non si ripete, anche
    quando nel frattempo se n'e' sentito un altro (Gabriele, 30 novembre e 1
    dicembre 2026): prima si confrontava solo con l'ultimo, e con 1. e4 e6
    2. d4 d5 la Difesa Francese tornava dopo la sua variante (R197)."""
    voce = DetectOpeningByFEN(board, eco_db)
    if voce is None:
        return None
    nome = nome_dell_apertura(voce)
    return None if nome in detti else nome


def apertura_della_partita(partita, eco_db=None):
    """La voce di eco.pgn dell'apertura di una partita, col criterio di
    pgn-extract di rileva_apertura; None nel Chess960, nelle partite da una
    posizione diversa da quella iniziale e quando nessuna posizione si
    trova. Lo stesso criterio per l'arbitraggio, la partita col motore,
    l'analisi e Classifica (issue 78): prima arbitraggio e partita col
    motore tenevano l'ultima posizione con un nome."""
    board = partita.board()
    if board.chess960 or board.fen() != chess.STARTING_FEN:
        return None
    if eco_db is None:
        eco_db = LoadEcoDatabaseWithFEN("eco.pgn")
    voce, _semimosse = rileva_apertura(list(partita.mainline_moves()), eco_db)
    return voce


def metti_l_apertura(partita, eco_db=None):
    """Le intestazioni ECO, Opening, Variation e SubVariation della partita
    dalle aperture di eco.pgn; quelle che la voce non ha si tolgono. Una
    partita che non si riconosce, o da una posizione diversa da quella
    iniziale, resta com'era. Vero se l'apertura c'e'. La usa il salvataggio
    di Easyfish (Gabriele, 30 novembre 2026)."""
    voce = apertura_della_partita(partita, eco_db)
    if voce is None:
        return False
    intestazioni = intestazioni_dell_apertura(voce)
    for tag in TAG_DELL_APERTURA:
        if tag in intestazioni:
            partita.headers[tag] = intestazioni[tag]
        else:
            partita.headers.pop(tag, None)
    # Il codice di New In Chess era dell'apertura di prima, e restava
    # accanto a quella nuova senza poterlo togliere (R194).
    partita.headers.pop("NIC", None)
    return True


# I nomi storici restano come rimando al modulo tempo, che ora e' l'unico
# posto dove si scrivono e si leggono le durate.
FormatTime = tempo.parlato
SecondsToHMS = tempo.orologio
FormatClock = tempo.orologio
seconds_to_mmss = tempo.mmss_parlato
format_time_italian = tempo.parlato
format_pgn_clk = tempo.pgn


def ParseTime(prompt):
    """Chiede una durata e la restituisce in secondi, None se non valida."""
    from GBUtils import dgt

    return tempo.da_testo(dgt(prompt, kind="s"))


def parse_mmss_to_seconds(time_str):
    return tempo.da_mmss(time_str)


def validate_and_clean_pgn(pgn_text):
    """Le partite si leggono col lettore che ripulisce l'intestazione
    Variant: lo usano .pg di Easyfish, Analizza e il comando l."""
    if not pgn_text or not pgn_text.strip():
        return None, True, False, _("Il testo e' vuoto o non contiene dati."), ""

    pgn_io = RighePGN(pgn_text)
    games = []
    try:
        while True:
            game = chess.pgn.read_game(pgn_io, Visitor=LettoreRipulito)
            if not game:
                break
            games.append(game)

        if not games:
            return (
                None,
                True,
                False,
                _("Impossibile trovare un PGN o una partita nel testo."),
                "",
            )

        if (
            len(games) == 1
            and len(list(games[0].mainline_moves())) == 0
            and "[" not in pgn_text
        ):
            return None, True, False, _("Il testo non contiene un PGN valido."), ""

        all_errors = []
        for idx, game in enumerate(games):
            if game.errors:
                errs = [str(err) for err in game.errors]
                all_errors.append(
                    _("Partita {idx}: ").format(idx=idx + 1) + ", ".join(errs)
                )

        if all_errors:
            error_msg = _(
                "Il PGN e' corrotto o contiene mosse non valide:\n"
            ) + "\n".join(all_errors)
            return games, True, False, error_msg, ""

        cleaned_games = []
        for game in games:
            exporter = compat_chess.Esportatore(
                headers=True, variations=True, comments=True
            )
            game.accept(exporter)
            cleaned_games.append(format_pgn_comments(str(exporter)))

        cleaned_text = "\n\n".join(cleaned_games).strip()

        def normalize_pgn(text):
            return " ".join(text.split())

        orig_norm = normalize_pgn(pgn_text)
        cleaned_norm = normalize_pgn(cleaned_text)
        is_corrected = orig_norm != cleaned_norm

        msg = (
            _(
                "Il PGN presentava lievi imperfezioni di layout ed e' stato corretto e aggiornato automaticamente."
            )
            if is_corrected
            else _("Il PGN e' perfettamente valido.")
        )

        return games, False, is_corrected, msg, cleaned_text

    # Il PGN arriva da fuori, spesso dagli appunti: qui si accetta che
    # possa essere malformato in modi imprevedibili, e si risponde con un
    # messaggio invece di far cadere il programma.
    except Exception as e:  # noqa: BLE001
        return (
            None,
            True,
            False,
            _("Errore imprevisto durante l'analisi del PGN: {error}").format(error=e),
            "",
        )


def format_semimove(index, san):
    num_mossa = (index // 2) + 1
    if index % 2 == 0:
        return f"{num_mossa}. {san}"
    else:
        return f"{num_mossa}... {san}"


def get_quarters(total_len):
    q = total_len // 4
    rem = total_len % 4
    sizes = [q + (1 if i < rem else 0) for i in range(4)]

    quarters = []
    start = 0
    for size in sizes:
        quarters.append((start, start + size))
        start += size
    return quarters


def AggiungiTempiPgn(pgn_game, clocks_history, times_history=None):
    """Scrive i tempi nei commenti del PGN.

    Il tag clk previsto dallo standard indica il tempo che resta
    sull'orologio dopo la mossa, non quello impiegato per giocarla: prima ci
    finiva il tempo speso e ogni visualizzatore mostrava orologi falsi. Il
    tempo impiegato, se disponibile, viene scritto con il suo tag proprio.
    """
    node = pgn_game
    ply = 0
    while node.variations and ply < len(clocks_history):
        next_node = node.variations[0]
        etichette = [f"[%clk {format_pgn_clk(clocks_history[ply])}]"]
        if times_history and ply < len(times_history):
            etichette.append(f"[%emt {format_pgn_clk(times_history[ply])}]")
        aggiunta = " ".join(etichette)
        if compat_chess.leggi_commento(next_node):
            if "[%clk" not in compat_chess.leggi_commento(next_node):
                compat_chess.scrivi_commento(next_node, aggiunta + " " + compat_chess.leggi_commento(next_node))
        else:
            compat_chess.scrivi_commento(next_node, aggiunta)
        node = next_node
        ply += 1


def AnalizzaEStampaStatisticheTempo(game_state, color_filter=None):
    # game_state has move_history (SAN moves) and move_times (float seconds)
    import chess

    colors_to_analyze = []
    if color_filter is not None:
        colors_to_analyze = [color_filter]
    else:
        colors_to_analyze = [chess.WHITE, chess.BLACK]

    for color in colors_to_analyze:
        user_moves = []
        for idx in range(len(game_state.move_history)):
            is_white = idx % 2 == 0
            if (
                (
                    (is_white and color == chess.WHITE)
                    or (not is_white and color == chess.BLACK)
                )
                and hasattr(game_state, "move_times")
                and idx < len(game_state.move_times)
            ):
                user_moves.append(
                    (idx, game_state.move_history[idx], game_state.move_times[idx])
                )

        if not user_moves:
            continue

        color_name = _("Bianco") if color == chess.WHITE else _("Nero")
        if color_filter is None:
            print(_("Statistiche del tempo: {colore}").format(colore=color_name))

        # 1. Classifica delle mosse in base al tempo usato
        sorted_moves = sorted(user_moves, key=lambda x: x[2], reverse=True)
        formatted_sorted = []
        for idx, san, t in sorted_moves:
            formatted_sorted.append(format_semimove(idx, san))

        stampa_elenco(
            formatted_sorted,
            intestazione=_("Mosse dalla piu' lenta alla piu' rapida:"),
        )

        # 2. Suddivisione in quartili
        total_time = sum(m[2] for m in user_moves)
        quarters = get_quarters(len(user_moves))

        print(_("\nSuddivisione della partita in 4 fasi:"))
        for q_idx, (start, end) in enumerate(quarters):
            q_moves = user_moves[start:end]
            if not q_moves:
                print(f"Q{q_idx + 1}: " + _("nessuna mossa."))
                continue

            start_num = (q_moves[0][0] // 2) + 1
            end_num = (q_moves[-1][0] // 2) + 1

            q_time = sum(m[2] for m in q_moves)
            perc = (q_time / total_time * 100) if total_time > 0 else 0.0

            part1 = _(
                "Q{num} da mossa {start_num} a mossa {end_num}: {time_str}, pari al {perc:.1f}"
            ).format(
                num=q_idx + 1,
                start_num=start_num,
                end_num=end_num,
                time_str=format_time_italian(q_time),
                perc=perc,
            )
            print(part1 + "% " + _("del tempo;"))

        # 3. Lenta / Veloce
        print()
        mostra_lenta = sorted_moves[0]
        mostra_veloce = sorted_moves[-1]
        print(
            _("La mossa piu' lenta e' la {move}, {time};").format(
                move=format_semimove(mostra_lenta[0], mostra_lenta[1]),
                time=format_time_italian(mostra_lenta[2]),
            )
        )
        print(
            _("la piu' veloce e' la {move}, {time}.").format(
                move=format_semimove(mostra_veloce[0], mostra_veloce[1]),
                time=format_time_italian(mostra_veloce[2]),
            )
        )
