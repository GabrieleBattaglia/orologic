# Orologic, prove dello strato sottile davanti a python-chess 2.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Fable 5.2, modalita' auto).

"""Quello che Orologic vuole un po' diverso da python-chess 2: i commenti
delle mosse, il PGN scritto, il modello delle percentuali. Nate con la issue
87, quando Orologic andava con la 1.11 e con la 2; dalla issue 94 vuole la 2.

Fra le prime ci sono due guardie sui sorgenti: l'attributo comment dei
nodi, della 1.11, non lo tocca nessuno, perche' una scrittura dimenticata
non da' errore e perde il commento al salvataggio.
"""

import io
import os
import re
import runpy

import chess
import chess.engine
import chess.pgn
import pytest

from orologic_modules import compat_chess
from orologic_modules.easyfish import interaction

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ATTRIBUTO = re.compile(r"\.(starting_)?comment\b")
PERMESSI = {os.path.join("orologic_modules", "compat_chess.py")}


def _sorgenti():
    for cartella in ("orologic_modules", "tests", "strumenti"):
        for dove, _cartelle, nomi in os.walk(os.path.join(RADICE, cartella)):
            for nome in nomi:
                if nome.endswith(".py"):
                    yield os.path.join(dove, nome)
    for nome in os.listdir(RADICE):
        if nome.endswith(".py"):
            yield os.path.join(RADICE, nome)


def _leggi(pgn):
    return chess.pgn.read_game(io.StringIO(pgn))


def test_con_la_libreria_vecchia_orologic_non_parte_e_dice_che_cosa_fare(monkeypatch):
    """Issue 94: con la 1.11 i commenti mancherebbero nel PGN, in silenzio."""
    monkeypatch.setattr(chess, "__version__", "1.11.2")
    with pytest.raises(ImportError) as guasto:
        runpy.run_path(compat_chess.__file__)
    assert "dalla 2.0.0 in su, e qui c'e' la 1.11.2" in str(guasto.value)
    assert str(guasto.value).endswith("python -m pip install -r requirements.txt")
    for buona in ("2.0.0", "2.1.3", "10.0.0"):
        monkeypatch.setattr(chess, "__version__", buona)
        runpy.run_path(compat_chess.__file__)


def test_i_requisiti_chiedono_la_2():
    with open(os.path.join(RADICE, "requirements.txt"), encoding="utf-8") as flusso:
        assert "chess>=2.0.0" in flusso.read().splitlines()


def test_solo_il_ponte_tocca_il_commento_dei_nodi():
    trovati = []
    for percorso in _sorgenti():
        relativo = os.path.relpath(percorso, RADICE)
        if relativo in PERMESSI:
            continue
        with open(percorso, encoding="utf-8") as flusso:
            for numero, riga in enumerate(flusso, 1):
                if ATTRIBUTO.search(riga):
                    trovati.append(f"{relativo}:{numero}")
    assert trovati == []


# Gli altri nomi di python-chess da non usare in giro. StringExporter
# scrive i commenti come li trova, e wdl vuole il modello e il materiale: ci
# pensa compat_chess. svg.Arrow non c'e' piu', e nelle immagini l'errore si
# perderebbe. is_valid() e gli altri flag di stato rifiutano il materiale che
# Orologic accetta.
SOLO_NEL_PONTE = re.compile(
    r"StringExporter|\.wdl\(|svg\.Arrow|\.is_valid\("
    r"|STATUS_(?!OPPOSITE_CHECK\b|IMPOSSIBLE_CHECK\b|INVALID_EP_SQUARE\b)"
)


def test_i_nomi_della_libreria_da_non_usare_in_giro():
    trovati = []
    for percorso in _sorgenti():
        relativo = os.path.relpath(percorso, RADICE)
        if relativo in PERMESSI or relativo.startswith("tests" + os.sep):
            continue
        with open(percorso, encoding="utf-8") as flusso:
            for numero, riga in enumerate(flusso, 1):
                if SOLO_NEL_PONTE.search(riga):
                    trovati.append(f"{relativo}:{numero}")
    assert trovati == []


def test_il_commento_scritto_arriva_nel_pgn_e_torna():
    partita = chess.pgn.Game()
    nodo = partita.add_variation(chess.Move.from_uci("e2e4"))
    assert compat_chess.leggi_commento(nodo) == ""
    compat_chess.scrivi_commento(nodo, "Bella [%cal Ge2e4]")
    assert compat_chess.leggi_commento(nodo) == "Bella [%cal Ge2e4]"
    testo = str(partita)
    assert "{ Bella [%cal Ge2e4] }" in testo
    riletta = _leggi(testo)
    assert compat_chess.leggi_commento(riletta.variations[0]) == "Bella [%cal Ge2e4]"


def test_il_commento_prima_delle_mosse_sta_sulla_partita():
    partita = _leggi("{ Una partita di prova } 1. e4 e5 *")
    assert compat_chess.leggi_commento(partita) == "Una partita di prova"
    compat_chess.scrivi_commento(partita, "Un'altra")
    assert compat_chess.leggi_commento(_leggi(str(partita))) == "Un'altra"


def test_il_commento_vuoto_toglie_le_graffe():
    partita = _leggi("1. e4 { da togliere } e5 *")
    nodo = partita.variations[0]
    compat_chess.scrivi_commento(nodo, "")
    assert compat_chess.leggi_commento(nodo) == ""
    assert "{" not in str(partita)


def test_piu_commenti_di_fila_si_leggono_uniti_da_uno_spazio():
    partita = _leggi("1. e4 { primo } { secondo } e5 { terzo } *")
    e4 = partita.variations[0]
    assert compat_chess.leggi_commento(e4) == "primo secondo"
    assert compat_chess.leggi_commento(e4.variations[0]) == "terzo"
    # Riscritto, il commento e' uno solo.
    compat_chess.scrivi_commento(e4, compat_chess.leggi_commento(e4))
    assert "{ primo secondo }" in str(partita)


def test_il_commento_nel_costruttore_della_variante_si_legge():
    partita = chess.pgn.Game()
    nodo = partita.add_variation(chess.Move.from_uci("d2d4"), comment="dal costruttore")
    assert compat_chess.leggi_commento(nodo) == "dal costruttore"


ARCHIVIO = (
    '[Event "Prova"]\n[Site "?"]\n[Date "2026.12.13"]\n[Round "1"]\n[White "Bianco"]\n[Black "Nero"]\n[Result "1-0"]\n\n'
    "{ prima delle mosse } 1. e4 { uno } { due } e5 $1 (1... c5 { siciliana } 2. Nf3) 2. Nf3 Nc6 1-0\n\n"
    '[Event "Guasta"]\n[White "Uno"]\n[Black "Due"]\n[Result "*"]\n\n'
    "1. e4 e5 2. Ke3 Nf6 *\n"
)


def test_l_archivio_legge_commenti_varianti_e_mosse_illegali():
    """Issue 87: il costruttore dell'archivio rifaceva a mano la pila delle
    varianti, e con python-chess 2 non leggeva piu' nessuna partita, senza
    un errore a schermo."""
    from orologic_modules import lettura_pgn

    pezzi, schede, info = lettura_pgn.leggi(ARCHIVIO, processi=1)
    assert [(inizio, fine) for inizio, fine, _scheda in pezzi] == [(0, 204), (204, 285)]
    buona, guasta = schede
    assert list(buona.mosse) == [1804, 2356, 1350, 2745]
    assert [list(linea) for linea in buona.linee] == [[1804, 2226, 1350]]
    assert buona.problemi is None and not buona.fuori
    assert (info[0]["Event"], info[0]["Mosse"], info[0]["Result"], info[0]["Year"]) == ("Prova", 2, "1-0", 2026)
    # La mossa illegale ferma la linea, e finisce fra i problemi.
    assert list(guasta.mosse) == [1804, 2356]
    assert guasta.problemi == {"mosse": "2. Ke3", "intestazioni": ("Site", "Date", "Round")}
    # La partita che l'archivio apre ha i suoi commenti e solo le sue intestazioni.
    partita, presenti, scacchiera, segno, ripulita = chess.pgn.read_game(io.StringIO(ARCHIVIO), Visitor=lettura_pgn._Costruttore)
    assert presenti == {"Event", "Site", "Date", "Round", "White", "Black", "Result"} and segno == "1-0" and not ripulita
    assert scacchiera.fen() == "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"
    e4 = partita.variations[0]
    assert compat_chess.leggi_commento(partita) == "prima delle mosse"
    assert compat_chess.leggi_commento(e4) == "uno due"
    assert compat_chess.leggi_commento(e4.variations[1]) == "siciliana"
    assert e4.variations[0].nags == {1}
    # Senza le sette d'obbligo: una partita con un'intestazione sola ha
    # quella, e il risultato che la libreria prende dal fondo delle mosse.
    sola, scritte, *_resto = chess.pgn.read_game(io.StringIO('[White "Uno"]\n\n1. e4 *'), Visitor=lettura_pgn._Costruttore)
    assert dict(sola.headers) == {"White": "Uno", "Result": "*"} and scritte == {"White"}


def test_i_motivi_della_posizione_illegale_uno_per_uno():
    """I conti che python-chess non da' per colore li fa Orologic: ogni
    posizione da' il suo motivo, e solo quello."""
    casi = (
        ("8/8/8/8/8/8/8/4k3 w - - 0 1", ["- Manca il Re bianco."]),
        ("8/8/8/8/8/8/8/4K3 w - - 0 1", ["- Manca il Re nero."]),
        ("4k3/8/8/8/8/8/8/K3K3 w - - 0 1", ["- Troppi Re sulla scacchiera."]),
        ("4k3/8/8/8/8/N7/PPPPPPPP/RNBQKBNR w KQ - 0 1", ["- Troppi pezzi bianchi."]),
        ("rnbqkbnr/pppppppp/n7/8/8/8/8/4K3 w kq - 0 1", ["- Troppi pezzi neri."]),
        ("4k3/8/8/8/8/P7/PPPPPPPP/4K3 w - - 0 1", ["- Troppi pedoni bianchi."]),
        ("4k3/pppppppp/p7/8/8/8/8/4K3 w - - 0 1", ["- Troppi pedoni neri."]),
        ("4k2P/8/8/8/8/8/8/4K3 w - - 0 1", ["- Pedoni in prima o ottava traversa."]),
        ("4k3/8/8/8/8/8/4R3/4K3 w - - 0 1", ["- Il giocatore che non ha il turno è sotto scacco."]),
        ("4k3/8/3N1N2/8/8/8/4R3/4K3 b - - 0 1", ["- Troppi scacchi simultanei.", "- Posizione di scacco impossibile."]),
        ("4k3/8/8/8/8/8/8/4K3 w KQ - 0 1", ["- Diritti di arrocco non validi."]),
        ("4k3/8/8/8/8/8/8/4K3 w - e6 0 1", ["- Casa en passant non valida."]),
    )
    for fen, attese in casi:
        assert interaction.errori_della_posizione(chess.Board(fen)) == attese, fen


def test_il_materiale_irraggiungibile_si_accetta():
    """Tre donne con otto pedoni non si raggiungono con le promozioni:
    python-chess le rifiuta, Orologic le accetta (decisione di Gabriele del
    13 dicembre 2026)."""
    fen = "4k3/8/8/8/8/8/PPPPPPPP/QQQ1K3 w - - 0 1"
    assert interaction.errori_della_posizione(chess.Board(fen)) == []
    scacchiera, correzioni, errori = interaction.posizione_dal_fen(fen)
    assert scacchiera.fen() == fen and correzioni == [] and errori == []


def test_il_doppio_scacco_di_cavalli_e_impossibile():
    """Due pezzi che non scivolano non possono dare scacco insieme."""
    righe = interaction.errori_della_posizione(chess.Board("4k3/8/3N1N2/8/8/8/8/4K3 b - - 0 1"))
    assert righe == ["- Posizione di scacco impossibile."]


def test_la_linea_che_comincia_col_nero_ha_lo_spazio_dopo_i_puntini():
    """Orologic le scrive come la libreria: se un giorno cambia, si sa."""
    bianco = chess.Board()
    mosse = [chess.Move.from_uci(mossa) for mossa in ("e2e4", "e7e5", "g1f3")]
    assert bianco.variation_san(mosse) == "1. e4 e5 2. Nf3"
    nero = chess.Board()
    nero.push(mosse[0])
    assert nero.variation_san(mosse[1:]) == "1... e5 2. Nf3"
    # Dalla mossa 37, come nell'esempio della libreria.
    lontano = chess.Board("6k1/5ppp/8/8/8/8/5PPP/6K1 b - - 0 37")
    assert lontano.variation_san([chess.Move.from_uci("g8f8")]) == "37... Kf8"
    assert bianco.variation_san([]) == ""


def test_la_freccia_si_legge_dal_codice_del_pgn():
    freccia = chess.pgn.Arrow.from_pgn("Ge2e4")
    assert (freccia.tail, freccia.head, freccia.color) == (chess.E2, chess.E4, "green")
    cerchio = chess.pgn.Arrow.from_pgn("Rd5")
    assert cerchio.tail == cerchio.head == chess.D5 and cerchio.color == "red"


def test_il_materiale_e_le_probabilita_dal_modello():
    inizio = chess.Board()
    assert compat_chess.materiale(inizio) == 78
    assert compat_chess.materiale(chess.Board("4k3/8/8/8/8/8/4P3/4K2R w K - 0 1")) == 6
    pari = chess.engine.PovScore(chess.engine.Cp(0), chess.WHITE)
    probabilita = compat_chess.probabilita_dal_modello(pari, inizio).white()
    assert probabilita.wins == probabilita.losses
    assert probabilita.wins + probabilita.draws + probabilita.losses == 1000
    # Dal lato del punteggio: il Nero meglio di tre pedoni vince piu' del Bianco.
    nero_meglio = chess.engine.PovScore(chess.engine.Cp(300), chess.BLACK)
    dal_bianco = compat_chess.probabilita_dal_modello(nero_meglio, inizio).white()
    assert dal_bianco.losses > dal_bianco.wins
    # Il materiale conta: mezzo pedone in piu' in un finale non vale come in
    # apertura. Un pedone intero no, che per quel modello e' sempre meta'
    # delle vittorie.
    finale = chess.Board("4k3/8/8/8/8/8/4P3/4K2R w K - 0 1")
    meglio = chess.engine.PovScore(chess.engine.Cp(50), chess.WHITE)
    in_apertura = compat_chess.probabilita_dal_modello(meglio, inizio).white()
    nel_finale = compat_chess.probabilita_dal_modello(meglio, finale).white()
    assert in_apertura.wins != nel_finale.wins


# Commenti su righe loro, come li scrive Orologic; con spazi intorno; due di
# fila dopo una mossa; uno di soli spazi.
BORDI = "1. e4 {\nbella mossa\n} e5 {   con spazi   } 2. Nf3 { uno } { due } Nc6 {   } 3. Bb5 *"


def test_il_commento_si_legge_senza_spazi_e_a_capo_ai_bordi():
    nodi = list(_leggi(BORDI).mainline())
    assert [compat_chess.leggi_commento(nodo) for nodo in nodi] == ["bella mossa", "con spazi", "uno due", "", ""]


def test_il_pgn_esportato_ha_un_commento_solo_e_ripulito():
    """La libreria li scrive come li trova: da qui esce lo stesso testo per
    gli appunti, per i file e per lo stato salvato delle partite."""
    partita = _leggi(BORDI)
    mosse = "1. e4 { bella mossa } 1... e5 { con spazi } 2. Nf3 { uno due } 2... Nc6 3. Bb5 *"
    assert partita.accept(compat_chess.Esportatore(headers=False, columns=None)) == mosse
    assert compat_chess.testo_pgn(partita).endswith("\n\n" + mosse)
    assert compat_chess.testo_pgn(partita).startswith('[Event "?"]\n')
    # Senza commenti e' il testo che da' la libreria.
    liscia = _leggi("1. e4 e5 (1... c5 2. Nf3) 2. Nf3 $1 *")
    assert compat_chess.testo_pgn(liscia) == str(liscia)
    # E su righe da 80, come l'esportatore della libreria.
    assert compat_chess.Esportatore().columns == 80


def test_la_copia_della_partita_ha_gli_stessi_commenti():
    """CopyPgnGame passa dal PGN, e i bordi dei commenti non cambiano quello
    che si legge."""
    from orologic_modules import board_utils

    partita = _leggi(BORDI)
    copia = board_utils.CopyPgnGame(partita)
    letti = [compat_chess.leggi_commento(nodo) for nodo in partita.mainline()]
    assert [compat_chess.leggi_commento(nodo) for nodo in copia.mainline()] == letti
    assert compat_chess.testo_pgn(copia) == compat_chess.testo_pgn(partita)


def test_il_pgn_ripulito_per_il_salvataggio_e_lo_stesso():
    """Il file che Orologic salva: ogni commento su righe sue, uno per mossa."""
    from orologic_modules import board_utils

    testo = board_utils.format_pgn_comments(compat_chess.testo_pgn(_leggi(BORDI)))
    assert testo.endswith("1. e4 {\nbella mossa\n} 1... e5 {\ncon spazi\n} 2. Nf3 {\nuno due\n} 2... Nc6 3. Bb5 *")
    # Riletto e risalvato non cambia piu'.
    assert board_utils.format_pgn_comments(compat_chess.testo_pgn(_leggi(testo))) == testo


def test_di_due_orologi_nello_stesso_commento_vale_l_ultimo():
    """Lo sceglie la libreria; Orologic ne scrive uno solo."""
    nodo = _leggi("1. e4 { [%clk 0:05:00] poi [%clk 0:04:00] } e5 *").variations[0]
    assert nodo.clock() == 240.0
    uno = _leggi("1. e4 { [%clk 0:05:00] } e5 *").variations[0]
    assert uno.clock() == 300.0
