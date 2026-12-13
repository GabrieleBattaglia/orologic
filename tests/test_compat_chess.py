# Orologic, prove del ponte fra python-chess 1.11 e python-chess 2.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Fable 5.2, modalita' auto).

"""Orologic gira con python-chess 1.11.2 e con python-chess 2.0.0 (issue 87).

Queste prove passano con tutte e due le versioni, e dicono la stessa cosa:
quello che Orologic legge e scrive non dipende dalla libreria che ha sotto.
La prima e' una guardia sui sorgenti: l'attributo del commento dei nodi si
tocca solo in compat_chess, perche' con la 2 una scrittura dimenticata non
da' errore e perde il commento al salvataggio.
"""

import io
import os
import re

import chess
import chess.engine
import chess.pgn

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
    # Riscritto, il commento e' uno solo, con tutte e due le versioni.
    compat_chess.scrivi_commento(e4, compat_chess.leggi_commento(e4))
    assert "{ primo secondo }" in str(partita)


def test_il_commento_nel_costruttore_della_variante_si_legge():
    partita = chess.pgn.Game()
    nodo = partita.add_variation(chess.Move.from_uci("d2d4"), comment="dal costruttore")
    assert compat_chess.leggi_commento(nodo) == "dal costruttore"


def test_i_motivi_della_posizione_illegale_uno_per_uno():
    """I flag di python-chess 1.11 che la 2 non ha piu' li conta Orologic:
    ogni posizione da' il suo motivo, e solo quello, con le due versioni."""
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


def test_il_materiale_irraggiungibile_si_accetta_come_prima():
    """Tre donne con otto pedoni non si raggiungono con le promozioni:
    python-chess 2 le rifiuta, Orologic le accetta con tutte e due le
    versioni (decisione di Gabriele del 13 dicembre 2026)."""
    fen = "4k3/8/8/8/8/8/PPPPPPPP/QQQ1K3 w - - 0 1"
    assert interaction.errori_della_posizione(chess.Board(fen)) == []
    scacchiera, correzioni, errori = interaction.posizione_dal_fen(fen)
    assert scacchiera.fen() == fen and correzioni == [] and errori == []


def test_il_doppio_scacco_di_cavalli_e_la_sola_differenza_fra_le_versioni():
    """Due pezzi che non scivolano non possono dare scacco insieme: la 2 lo
    sa, la 1.11 no. Il messaggio e' quello di sempre."""
    righe = interaction.errori_della_posizione(chess.Board("4k3/8/3N1N2/8/8/8/8/4K3 b - - 0 1"))
    assert righe == (["- Posizione di scacco impossibile."] if compat_chess.CHESS_2 else [])


def test_la_linea_che_comincia_col_nero_ha_lo_spazio_dopo_i_puntini():
    bianco = chess.Board()
    mosse = [chess.Move.from_uci(mossa) for mossa in ("e2e4", "e7e5", "g1f3")]
    assert compat_chess.linea_san(bianco, mosse) == "1. e4 e5 2. Nf3"
    nero = chess.Board()
    nero.push(mosse[0])
    assert compat_chess.linea_san(nero, mosse[1:]) == "1... e5 2. Nf3"
    # Dalla mossa 37, come nell'esempio della libreria.
    lontano = chess.Board("6k1/5ppp/8/8/8/8/5PPP/6K1 b - - 0 37")
    assert compat_chess.linea_san(lontano, [chess.Move.from_uci("g8f8")]) == "37... Kf8"
    assert compat_chess.linea_san(bianco, []) == ""


def test_la_freccia_si_legge_dal_codice_del_pgn():
    freccia = compat_chess.Freccia.from_pgn("Ge2e4")
    assert (freccia.tail, freccia.head, freccia.color) == (chess.E2, chess.E4, "green")
    cerchio = compat_chess.Freccia.from_pgn("Rd5")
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
    # Il materiale conta solo per il modello della 2: mezzo pedone in piu'
    # in un finale non vale come in apertura. Un pedone intero no, che per
    # quel modello e' sempre meta' delle vittorie.
    finale = chess.Board("4k3/8/8/8/8/8/4P3/4K2R w K - 0 1")
    meglio = chess.engine.PovScore(chess.engine.Cp(50), chess.WHITE)
    in_apertura = compat_chess.probabilita_dal_modello(meglio, inizio).white()
    nel_finale = compat_chess.probabilita_dal_modello(meglio, finale).white()
    assert (in_apertura.wins != nel_finale.wins) == compat_chess.CHESS_2
