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
