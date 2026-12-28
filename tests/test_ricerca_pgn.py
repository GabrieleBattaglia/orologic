# Orologic, prove della ricerca PGN nella finestra.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""La ricerca PGN come l'ha descritta Gabriele il 21 novembre 2026 e come
l'ha voluta dopo il collaudo del 22: il file scelto con la finestra di
Windows o gli appunti, il caricamento nel filo, le statistiche, le due
schede, i filtri, l'albero delle mosse un ramo alla volta con le varianti
contate a parte, le non classificate con Classifica, i problemi con Ripara e
la copia di sicurezza, la foglia che mostra la partita, i pulsanti, Alt+1-4,
e il ritorno allo stesso punto dopo Easyfish o l'analisi. Le finestre di
Windows, la vista della partita e l'elenco delle partite sono sostituite, i
suoni e gli annunci si segnano."""

import io
import itertools
import os
import pathlib
import sys

import chess
import pytest
import wx
from conftest import pompa

from orologic_modules import (
    archivio_pgn,
    board_utils,
    compat_chess,
    finestra_ricerca,
    lettura_pgn,
    pgn_search,
)
from orologic_modules.easyfish import pgn_handler

ARCHIVIO = """[Event "Prova"]
[White "Rossi"]
[Black "Bianchi"]
[Result "1-0"]
[Date "2020.01.01"]

1. e4 e5 2. Nf3 Nc6 1-0

[Event "Prova"]
[White "Verdi"]
[Black "Rossi"]
[Result "0-1"]
[Date "2021.01.01"]

1. e4 c5 2. Nf3 0-1

[Event "Torneo"]
[White "Rossi"]
[Black "Neri"]
[Result "1/2-1/2"]

1. d4 d5 1/2-1/2

[Event "Prova"]
[White "Gialli"]
[Black "Rossi"]
[Result "1-0"]

1. e4 e5 2. Nf3 Nf6 {Una variante} (2... d6) 1-0
"""

# Tre partite: la prima gioca 2. Nf3, e 2. Bc4 solo in una variante.
VARIANTI = """[Event "V"]
[White "Uno"]
[Black "Due"]
[Result "1-0"]

1. e4 e5 2. Nf3 (2. Bc4) 1-0

[Event "V"]
[White "Tre"]
[Black "Quattro"]
[Result "0-1"]

1. e4 e5 2. Bc4 0-1

[Event "V"]
[White "Cinque"]
[Black "Sei"]
[Result "1/2-1/2"]

1. e4 e5 2. Bc4 1/2-1/2
"""

# Un problema per tipo: data, Elo e risultato col matto; una mossa
# illegale; intestazioni mancanti, e la stessa partita due volte.
PROBLEMI = """[Event "A"]
[Site "?"]
[Date "2024-05-03"]
[Round "1"]
[White "Primo"]
[Black "Secondo"]
[Result "1-0"]
[WhiteElo "2400a"]

1. f3 e5 2. g4 Qh4# 1-0

[Event "B"]
[Site "?"]
[Date "2024.01.01"]
[Round "1"]
[White "Terzo"]
[Black "Quarto"]
[Result "*"]

1. e4 e5 2. Ke3 Nf6 *

[Event "C"]
[White "Quinto"]
[Black "Sesto"]
[Result "1/2-1/2"]

1. d4 d5 1/2-1/2

[Event "C"]
[White "Quinto"]
[Black "Sesto"]
[Result "1/2-1/2"]

1. d4 d5 1/2-1/2
"""

# Una partita senza ECO, una con, una da una posizione di studio, una
# senza mosse.
NON_CLASSIFICATE = """[Event "N"]
[Site "?"]
[Date "2024.01.01"]
[Round "1"]
[White "Senza"]
[Black "Eco"]
[Result "1-0"]

1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 1-0

[Event "N"]
[Site "?"]
[Date "2024.01.01"]
[Round "1"]
[White "Con"]
[Black "Eco"]
[Result "0-1"]
[ECO "B20"]

1. e4 c5 0-1

[Event "N"]
[Site "?"]
[Date "2024.01.01"]
[Round "1"]
[White "Studio"]
[Black "Finale"]
[Result "1-0"]
[SetUp "1"]
[FEN "8/8/8/8/8/5k2/6p1/4K3 b - - 0 1"]

1... g1=Q+ 1-0

[Event "N"]
[Site "?"]
[Date "2024.01.01"]
[Round "1"]
[White "Senza"]
[Black "Mosse"]
[Result "*"]

*
"""


def archivio(testo=ARCHIVIO):
    caricato, righe = archivio_pgn.carica("testo", testo)
    assert caricato is not None, righe
    return caricato


def codice(uci):
    return archivio_pgn.codice(chess.Move.from_uci(uci))


def test_il_caricamento_dal_testo_e_le_righe():
    caricato, righe = archivio_pgn.carica("testo", ARCHIVIO)
    assert len(caricato) == 4
    assert righe[-1] == "Caricate 4 partite valide."
    assert caricato.giocatore_comune == "Rossi"
    riepilogo = archivio_pgn.righe_dell_archivio(caricato)
    assert riepilogo[:3] == ["Archivio PGN Caricato", "Partite totali: 4", "Statistiche Risultati"]
    assert "Vittorie Bianco: 2 (50.0%)" in riepilogo
    assert "Patte: 1 (25.0%)" in riepilogo
    assert "Rilevato giocatore principale: Rossi (presente in >=90% delle partite)." in riepilogo
    assert riepilogo[-1] == "Attenzione: l'archivio contiene solo 4 partite (minimo consigliato: 20)."
    # Niente righe vuote, e uno spazio solo fra le parole.
    assert all(riga and "  " not in riga for riga in riepilogo)
    # La partita intera si rilegge dal suo pezzo di testo.
    assert caricato.partita_intera(3).headers["White"] == "Gialli"


def test_i_caricamenti_che_non_vanno(tmp_path):
    assert archivio_pgn.carica("testo", "  ")[1] == ["Gli appunti sono vuoti."]
    assert archivio_pgn.carica("testo", "la spesa di domani")[1] == ["Il testo negli appunti non sembra contenere dati PGN validi."]
    caricato, righe = archivio_pgn.carica("file", str(tmp_path / "manca.pgn"))
    assert caricato is None
    assert righe[0].startswith("Rilevato percorso file: ") and righe[1].startswith("Errore nella lettura del file: ")
    # Fermato subito: nessuna partita.
    caricato, righe = archivio_pgn.carica("testo", ARCHIVIO, fermato=lambda: True)
    assert caricato is None and righe == ["Nessuna partita valida trovata nel PGN."]


def test_fermato_a_meta_tiene_le_partite_lette_e_il_resto_del_testo():
    lette = []

    def fermato():
        return len(lette) >= 1

    caricato, righe = archivio_pgn.carica("testo", ARCHIVIO, avanzamento=lette.append, fermato=fermato)
    assert lette == ["Partite caricate: 1..."]
    assert len(caricato) == 1
    assert righe[-2:] == ["Lettura fermata: tengo le partite lette finora.", "Caricate 1 partite valide."]
    # Il testo non letto resta nei pezzi: riscrivendo non si perde.
    assert "".join(caricato.testo[inizio:fine] for inizio, fine, _indice in caricato.pezzi) == caricato.testo


def test_lo_scaricamento_fermato(monkeypatch):
    class Risposta(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_dati):
            return False

    monkeypatch.setattr(pgn_search, "_apri_indirizzo", lambda _indirizzo: Risposta(ARCHIVIO.encode("utf-8")))
    caricato, righe = archivio_pgn.carica("url", "https://lichess.org/api/games/user/prova")
    assert len(caricato) == 4 and caricato.percorso is None
    assert righe[0] == "Rilevato URL: https://lichess.org/api/games/user/prova"
    caricato, righe = archivio_pgn.carica("url", "https://lichess.org/api/games/user/prova", fermato=lambda: True)
    assert caricato is None
    assert righe[1] == "Scaricamento interrotto dall'utente. Elaborazione delle partite caricate finora..."


def test_esc_durante_lo_scaricamento_tiene_le_partite_arrivate(monkeypatch):
    """R183: Esc durante lo scaricamento lasciava acceso il segnale, e la
    lettura si fermava prima della prima partita: delle partite arrivate non
    restava niente. Ora la lettura riparte con un segnale nuovo, che un
    secondo Esc o la chiusura accendono."""
    import threading

    partite = [f'[Event "P{n}"]\n[Result "*"]\n\n1. e4 *\n\n' for n in range(40)]
    esc = threading.Event()

    class Lenta:
        """Una partita per lettura; dopo la decima arriva Esc."""

        def __init__(self):
            self.lette = 0
            self.headers = {}

        def read(self, _quanti=-1):
            if self.lette >= len(partite):
                return b""
            self.lette += 1
            if self.lette == 10:
                esc.set()
            return partite[self.lette - 1].encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *_errore):
            return False

    monkeypatch.setattr(pgn_search, "_apri_indirizzo", lambda _indirizzo: Lenta())
    seconda = threading.Event()
    caricato, righe = archivio_pgn.carica("url", "https://lichess.org/x.pgn", fermato=esc.is_set, lettura_fermata=lambda: seconda.is_set)
    assert "Scaricamento interrotto dall'utente. Elaborazione delle partite caricate finora..." in righe
    assert caricato is not None and 10 <= len(caricato) < 40
    assert "Lettura fermata: tengo le partite lette finora." not in righe
    # Il secondo Esc ferma la lettura e tiene quelle lette.
    esc.clear()
    seconda.set()
    caricato, righe = archivio_pgn.carica("url", "https://lichess.org/x.pgn", fermato=esc.is_set, lettura_fermata=lambda: seconda.is_set)
    assert caricato is None or "Lettura fermata: tengo le partite lette finora." in righe
    # Senza un segnale per la lettura, si legge tutto quello che e' arrivato.
    esc.clear()
    caricato, _righe = archivio_pgn.carica("url", "https://lichess.org/x.pgn", fermato=esc.is_set)
    assert caricato is not None and len(caricato) >= 10


def test_l_albero_un_ramo_alla_volta():
    a = archivio()
    tutte = list(range(4))
    rami, finite, finite_varianti = a.figli(tutte, a.linee_di(tutte), 0)
    assert [(mossa.uci(), partite, varianti) for mossa, partite, _coppie, varianti in rami] == [("e2e4", [0, 1, 3], []), ("d2d4", [2], [])]
    assert finite == [] and finite_varianti == []
    # La variante della quarta partita, 2... d6, ha il suo ramo, contata a parte.
    percorso = [chess.Move.from_uci(uci) for uci in ("e2e4", "e7e5", "g1f3")]
    linee = [(3, 0)]
    rami, _finite, _fv = a.figli([0, 3], linee, 3)
    assert [(mossa.uci(), partite, varianti) for mossa, partite, _coppie, varianti in rami] == [("b8c6", [0], []), ("g8f6", [3], []), ("d7d6", [], [(3, 0)])]
    board = archivio_pgn.scacchiera_del_percorso(percorso)
    d6 = archivio_pgn.voce_del_ramo(a, board, chess.Move.from_uci("d7d6"), [], [(3, 0)], 2, {})
    assert d6.endswith(" (d6): Gialli vs Rossi, 1-0, in una variante")
    # Le partite che finiscono li'.
    rami, finite, _fv = a.figli([0, 1], [], 3)
    assert finite == [1]
    radice = archivio_pgn.voce_della_radice(a, tutte, {})
    assert radice == "(radice) (4 partite), +50% =25% -25%"
    board = chess.Board()
    e4 = archivio_pgn.voce_del_ramo(a, board, chess.Move.from_uci("e2e4"), [0, 1, 3], [], 4, {})
    assert e4.endswith(" (e4) (3 partite) = 75.0%, +67% =0% -33%")
    assert e4.startswith(board_utils.DescribeMove(chess.Move.from_uci("e2e4"), board))
    d4 = archivio_pgn.voce_del_ramo(a, board, chess.Move.from_uci("d2d4"), [2], [], 4, {})
    assert d4.endswith(" (d4): Rossi vs Neri, 1/2-1/2")
    # Col filtro del giocatore le statistiche sono le sue.
    assert archivio_pgn.voce_della_radice(a, [0, 1, 3], {"player": "verdi"}) == "(radice) (3 partite), +0% =0% -33%"
    mosse = tuple(archivio_pgn.mossa(numero) for numero in a.schede[0].mosse)
    assert archivio_pgn.sequenza_del_percorso(mosse) == "1. e4 e5 2. Nf3 Nc6"
    assert archivio_pgn.sequenza_del_percorso(()) == "(radice)"
    assert a.voce_della_lista(board, 0, 0, 1) == "Rossi vs Bianchi (1): 1-0, 1. e4 e5 2. Nf3 Nc6"
    dopo = archivio_pgn.scacchiera_del_percorso(mosse[:1])
    assert a.voce_della_lista(dopo, 1, 1, 2) == "Verdi vs Rossi (2): 0-1, 1... c5 2. Nf3"


def test_le_varianti_contate_a_parte():
    a = archivio(VARIANTI)
    tutte = list(range(3))
    percorso = (chess.Move.from_uci("e2e4"), chess.Move.from_uci("e7e5"))
    rami, _finite, _fv = a.figli(tutte, a.linee_di(tutte), 2)
    assert [(mossa.uci(), partite, varianti) for mossa, partite, _coppie, varianti in rami] == [("f1c4", [1, 2], [(0, 0)]), ("g1f3", [0], [])]
    board = archivio_pgn.scacchiera_del_percorso(percorso)
    bc4 = archivio_pgn.voce_del_ramo(a, board, chess.Move.from_uci("f1c4"), [1, 2], [(0, 0)], 3, {})
    # Statistiche e percentuale delle sole due partite giocate.
    assert bc4.endswith(" (Bc4) (2 partite, piu' 1 dalle varianti) = 66.7%, B:0% P:50% N:50%")
    assert a.voce_della_lista(board, 0, 2, 3, 0) == "Uno vs Due (3): 1-0, variante, 2. Bc4"


def test_la_lettura_tiene_tutto_il_testo_e_la_codifica(tmp_path):
    dati = ("[Event \"C\"]\r\n[White \"Müller\"]\r\n[Black \"Rossi\"]\r\n[Result \"1-0\"]\r\n\r\n1. e4 1-0\r\n\r\n"
            "[Event \"C\"]\r\n[White \"Bianchi\"]\r\n[Black \"Rossi\"]\r\n[Result \"0-1\"]\r\n\r\n1. d4 0-1\r\n").encode("cp1252")
    testo, cattive, a_capo, bom = archivio_pgn.decodifica(dati)
    assert "Müller" in testo and "\r" not in testo and a_capo == "\r\n" and not bom
    assert list(cattive) == [testo.index('[White "M')]
    file = tmp_path / "cp1252.pgn"
    file.write_bytes(dati)
    caricato, _righe = archivio_pgn.carica("file", str(file))
    assert caricato.info[0]["White"] == "Müller"
    assert caricato.schede[0].problemi == {"intestazioni": ("Site", "Date", "Round"), "codifica": True}
    assert caricato.schede[1].problemi == {"intestazioni": ("Site", "Date", "Round")}
    # Senza cambi il testo riscritto e' quello di prima.
    assert archivio_pgn.riscritto(caricato, {}).testo == caricato.testo


# Le righe vuote in mezzo alle mosse, come nell'archivio di Gabriele del 22
# novembre 2026: il commento iniziale staccato dalle mosse, un commento con
# una riga vuota dentro, due righe vuote dopo le intestazioni; poi due
# partite senza intestazioni e una senza segno, che restano separate.
RIGHE_VUOTE = """[Event "A"]
[White "Capablanca"]
[Black "Alekhine"]
[Result "1-0"]

{ https://www.youtube.com/watch?v=prova }

1. d4 { commento } 1... d5 2. c4 1-0

[Event "B"]
[White "Uno"]
[Black "Due"]
[Result "0-1"]

{ prima riga

seconda riga } 1. e4 e5 0-1

[Event "C"]
[White "Tre"]
[Black "Quattro"]
[Result "1/2-1/2"]


1. c4 c5 1/2-1/2

1. e4 e5 1-0

1. d4 d5 0-1

[Event "X"]
[White "Senza"]
[Black "Segno"]

1. e4 e5

[Event "Y"]
[White "Cinque"]
[Black "Sei"]
[Result "*"]

1. Nf3 *
"""


def test_la_riga_vuota_in_mezzo_alle_mosse_non_spezza_la_partita(tmp_path):
    caricato = archivio(RIGHE_VUOTE)
    assert [info.get("Event") for info in caricato.info] == ["A", "B", "C", "?", "?", "X", "Y"]
    assert [len(scheda.mosse) for scheda in caricato.schede] == [3, 2, 2, 2, 2, 2, 1]
    assert caricato.schede[0].problemi == {"intestazioni": ("Site", "Date", "Round")}
    prima = caricato.partita_intera(0)
    assert compat_chess.leggi_commento(prima) == "https://www.youtube.com/watch?v=prova"
    assert len(list(prima.mainline_moves())) == 3
    assert "prima riga\n\nseconda riga" in compat_chess.leggi_commento(caricato.partita_intera(1))
    # Classifica mette le intestazioni in cima, non fra il commento e le mosse.
    nuovo = archivio_pgn.metti_le_intestazioni(caricato.testo_della_partita(0), {"ECO": "D06"})
    assert nuovo.index('[ECO "D06"]') < nuovo.index("{ https")
    assert len(archivio(nuovo)) == 1
    # Il terminale, Easyfish e gli appunti leggono allo stesso modo.
    partite, _escluse = pgn_search.leggi_le_partite(RIGHE_VUOTE)
    assert [len(list(partita.mainline_moves())) for partita in partite] == [3, 2, 2, 2, 2, 2, 1]
    file = tmp_path / "righe_vuote.pgn"
    file.write_text(RIGHE_VUOTE, encoding="utf-8")
    voci = pgn_handler._leggi_intestazioni(str(file))
    assert [voce[1].get("Event", "?") for voce in voci] == ["A", "B", "C", "?", "?", "X", "Y"]
    letta = chess.pgn.read_game(lettura_pgn.RighePGN(pgn_handler._testo_del_file(str(file)), voci[0][0]))
    assert len(list(letta.mainline_moves())) == 3
    giochi = board_utils.validate_and_clean_pgn(RIGHE_VUOTE)[0]
    assert len(giochi) == 7


def test_la_lettura_in_parallelo_da_lo_stesso_archivio(monkeypatch):
    # Pezzi piccoli e nessuna soglia: anche un testo breve va in parallelo,
    # in due processi, che caricano soltanto lettura_pgn e python-chess.
    testo = (ARCHIVIO + "\n" + RIGHE_VUOTE + "\n" + VARIANTI + "\n") * 6
    monkeypatch.setattr(lettura_pgn, "SOGLIA_IN_PARALLELO", 0)
    monkeypatch.setattr(lettura_pgn, "PEZZO", len(testo) // 5)
    tagli = lettura_pgn._tagli(testo)
    assert len(tagli) > 3 and all(testo.startswith("[Event", taglio) for taglio in tagli[1:-1])

    def firma(pezzi, schede, info):
        return pezzi, [(s.inizio, s.fine, s.mosse.tobytes(), [linea.tobytes() for linea in s.linee], s.fuori, s.problemi) for s in schede], info

    in_fila = firma(*lettura_pgn.leggi(testo, processi=1))
    assert firma(*lettura_pgn.leggi(testo, processi=2)) == in_fila
    # I pezzi coprono tutto il testo, senza buchi.
    assert in_fila[0][0][0] == 0 and in_fila[0][-1][1] == len(testo)
    assert all(a[1] == b[0] for a, b in itertools.pairwise(in_fila[0]))
    # Fermata subito, tiene il testo com'e'.
    pezzi, schede, _info = lettura_pgn.leggi(testo, processi=2, fermato=lambda: True)
    assert schede == [] and pezzi == [(0, len(testo), None)]


def test_le_modifiche_al_testo_delle_partite():
    partita = '[Event "A"]\n[White "B"]\n\n1. e4 e5 1-0\n\n'
    assert archivio_pgn.metti_le_intestazioni(partita, {"White": 'Lo "zio"', "Site": "?"}) == '[Event "A"]\n[White "Lo \\"zio\\""]\n[Site "?"]\n\n1. e4 e5 1-0\n\n'
    assert archivio_pgn.metti_le_intestazioni("\n1. e4 *\n\n", {"Event": "?"}) == '\n[Event "?"]\n\n1. e4 *\n\n'
    assert archivio_pgn.metti_il_segno(partita, "0-1") == '[Event "A"]\n[White "B"]\n\n1. e4 e5 0-1\n\n'
    assert archivio_pgn.metti_il_segno('[Event "A"]\n\n1. e4 {fine}\n', "*") == '[Event "A"]\n\n1. e4 {fine} *\n'
    assert archivio_pgn.data_riscritta("2024-05-03") == "2024.05.03"
    assert archivio_pgn.data_riscritta("2024/5/3") == "2024.05.03"
    assert archivio_pgn.data_riscritta("2024") == "2024.??.??"
    assert archivio_pgn.data_riscritta("03.05.2024") is None


def test_i_problemi_e_la_riparazione(tmp_path, monkeypatch):
    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "problemi.pgn"
    file.write_bytes(PROBLEMI.encode("utf-8"))
    a, _righe = archivio_pgn.carica("file", str(file))
    assert a.schede[0].problemi == {"risultato": ("posizione", "0-1"), "data": "2024-05-03", "elo": "WhiteElo 2400a"}
    assert a.schede[1].problemi == {"mosse": "2. Ke3"}
    assert a.schede[2].problemi == {"intestazioni": ("Site", "Date", "Round")}
    assert not a.doppioni_cercati
    archivio_pgn.segna_i_doppioni(a, archivio_pgn.cerca_i_doppioni(a))
    assert a.schede[3].problemi["doppioni"] == 2 and a.doppioni_cercati
    trovati = a.problemi(range(4))
    assert {tipo: indici for tipo, indici in trovati.items()} == {
        "risultato": [0], "data": [0], "elo": [0], "mosse": [1], "intestazioni": [2, 3], "doppioni": [3]}
    assert archivio_pgn.voce_del_problema(a, 1, "mosse") == "Terzo vs Quarto, *: 2. Ke3"
    assert archivio_pgn.voce_del_problema(a, 0, "risultato") == "Primo vs Secondo, 1-0: la posizione dice 0-1"
    assert archivio_pgn.voce_del_problema(a, 3, "doppioni") == "Quinto vs Sesto, 1/2-1/2: uguale alla partita 3"
    tipi = {tipo for tipo, _nome in archivio_pgn.tipi_dei_problemi()}
    cambi, tolte, conti = archivio_pgn.ripara(a, a.con_problemi(range(4)), tipi)
    assert tolte == {3} and set(cambi) == {0, 2}
    assert archivio_pgn.righe_della_riparazione(conti) == [
        "Intestazioni aggiunte: 1 partite.", "Risultati corretti: 1.", "Date riscritte: 1.", "Doppioni tolti: 1.",
        "Mosse illegali, da sistemare a mano: 1 partite.", "Elo non numerici, da sistemare a mano: 1 partite."]
    nuovo, righe = archivio_pgn.applica_le_modifiche(a, cambi, tolte)
    # Il file non cambia finche' non si esce dalla ricerca.
    assert righe == ["Le modifiche vanno nel file quando esci dalla ricerca: te lo chiedo allora."]
    assert nuovo.modificato and not a.modificato
    assert file.read_bytes() == PROBLEMI.encode("utf-8")
    righe = archivio_pgn.salva_nel_file(nuovo, True)
    copia = righe[0].removeprefix("Copia di sicurezza: ")
    assert os.path.dirname(copia) == str(tmp_path / "pgn") and pathlib.Path(copia).read_bytes() == PROBLEMI.encode("utf-8")
    assert righe[1] == "File riscritto: " + str(file) and not nuovo.modificato
    scritto = file.read_text(encoding="utf-8")
    assert scritto.count('[Event "C"]') == 1
    assert '[Date "2024.05.03"]' in scritto and '[Result "0-1"]' in scritto and "Qh4# 0-1" in scritto
    assert '[Result "1/2-1/2"]\n[Site "?"]\n[Date "????.??.??"]\n[Round "?"]\n\n1. d4 d5' in scritto
    # La partita con la mossa illegale resta com'era, con le mosse dopo l'errore.
    assert "1. e4 e5 2. Ke3 Nf6 *" in scritto
    assert len(nuovo) == 3
    assert [scheda.problemi for scheda in nuovo.schede] == [{"elo": "WhiteElo 2400a"}, {"mosse": "2. Ke3"}, None]


def test_le_non_classificate_e_classifica(tmp_path, monkeypatch):
    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "aperture.pgn"
    file.write_bytes(NON_CLASSIFICATE.encode("utf-8"))
    a, _righe = archivio_pgn.carica("file", str(file))
    assert len(a) == 4
    assert a.non_classificate(range(4)) == ([3], [2], [0])
    assert [a.nell_albero(indice) for indice in range(4)] == [True, True, False, False]
    cambi = archivio_pgn.classifica(a, [0], archivio_pgn.carica_le_aperture())
    assert set(cambi) == {0} and '[ECO "C' in cambi[0] and '[Opening "' in cambi[0]
    nuovo, _righe = archivio_pgn.applica_le_modifiche(a, cambi)
    assert nuovo.info[0]["ECO"].startswith("C")
    assert nuovo.non_classificate(range(4)) == ([3], [2], [])
    assert '[ECO "C' not in file.read_text(encoding="utf-8")
    # Senza la copia, solo il file.
    assert archivio_pgn.salva_nel_file(nuovo, False) == ["File riscritto: " + str(file)]
    assert '[ECO "C' in file.read_text(encoding="utf-8") and not (tmp_path / "pgn").exists()


def test_i_filtri_nuovi():
    a = archivio(PROBLEMI + "\n" + VARIANTI)
    # La seconda si ferma alla mossa illegale: una mossa sola.
    assert [info["Mosse"] for info in a.info] == [2, 1, 1, 1, 2, 2, 2]
    assert pgn_search.applica_filtri(a.info, {"matto": True}) == [0]
    assert pgn_search.applica_filtri(a.info, {"result": "*"}) == [1]
    assert pgn_search.applica_filtri(a.info, {"mosse_min": 2}) == [0, 4, 5, 6]
    assert pgn_search.applica_filtri(a.info, {"mosse_max": 2}) == [1, 2, 3]
    promozione = archivio(NON_CLASSIFICATE)
    assert pgn_search.applica_filtri(promozione.info, {"promozione": True}) == [2]


def test_il_terminale_resta_com_era(monkeypatch):
    uscita = io.StringIO()
    monkeypatch.setattr(pgn_search.pyperclip, "paste", lambda: ARCHIVIO)
    monkeypatch.setattr(sys, "stdout", uscita)
    games = pgn_search._carica_archivio()
    assert len(games) == 4
    testo = uscita.getvalue()
    assert "Analisi del PGN in corso...\n" in testo
    assert "\rPartite caricate: 1...\n" in testo
    assert testo.endswith("Caricate 4 partite valide.\n")


def test_la_finestra_passa_a_easyfish_e_all_analisi(monkeypatch):
    """Ogni uscita va a Easyfish o all'analisi, con la partita giusta, e la
    ricerca si riapre con lo stesso stato; Chiudi la finisce."""
    uscite = [("easyfish", 0), ("automatica", 2), ("manuale", 1), None]
    stati = []

    def apri(ricerca):
        stati.append(ricerca)
        ricerca.archivio = ricerca.archivio or archivio()
        return uscite.pop(0)

    passate = []
    monkeypatch.setattr(pgn_search.strato, "ricerca_pgn", apri)
    from orologic_modules.easyfish import easyfish_app

    monkeypatch.setattr(easyfish_app, "run", lambda partita=None: passate.append(("easyfish", partita.headers["White"])))
    monkeypatch.setattr(pgn_search, "_avvia_analisi", lambda game, automatica=None: passate.append((automatica, game.headers["White"])))
    pgn_search._nella_finestra("https://lichess.org/api/games/user/prova")
    assert passate == [("easyfish", "Rossi"), (True, "Rossi"), (False, "Verdi")]
    assert len(set(map(id, stati))) == 1 and stati[0].indirizzo == "https://lichess.org/api/games/user/prova"


def test_la_ricerca_ripulisce_la_variante_per_easyfish_e_per_l_analisi(monkeypatch):
    """Seconda revisione della 9.14.8: con [Variant "Standard "] la
    ripulitura c'era solo verso Easyfish, e le analisi cadevano ancora sulla
    scacchiera. Qui le uscite fanno quello che fanno le vere: la copia della
    partita, che la esporta."""
    caricato = archivio(ARCHIVIO + '\n[Event "Prova"]\n[White "Neri"]\n[Black "Gialli"]\n[Result "*"]\n[Variant "Standard "]\n\n1. e4 e5 2. Nf3 Nc6 *\n')
    indice = len(caricato.schede) - 1
    assert caricato.partita_intera(indice).headers["White"] == "Neri"
    uscite = [("easyfish", indice), ("automatica", indice), ("manuale", indice), None]

    def apri(ricerca):
        ricerca.archivio = caricato
        return uscite.pop(0)

    def mosse(game):
        return len(board_utils.CopyPgnGame(game).end().board().move_stack)

    passate = []
    monkeypatch.setattr(pgn_search.strato, "ricerca_pgn", apri)
    from orologic_modules.easyfish import easyfish_app

    monkeypatch.setattr(easyfish_app, "run", lambda partita=None: passate.append(("easyfish", len(partita.end().board().move_stack))))
    monkeypatch.setattr(pgn_search, "_avvia_analisi", lambda game, automatica=None: passate.append((automatica, mosse(game))))
    pgn_search._nella_finestra("https://lichess.org/api/games/user/prova")
    assert passate == [("easyfish", 4), (True, 4), (False, 4)]
    # La ripulitura tocca la partita letta, non l'archivio.
    assert '[Variant "Standard "]' in caricato.testo_della_partita(indice)


CRAZYHOUSE = "1. e4 d5 2. exd5 Qxd5 3. Nc3 Qa5 4. P@d4 *"


def _scheda_e_partita(variante, mosse="1. e4 e5 2. Nf3 Nc6 *"):
    caricato = archivio(f'[Event "Prova"]\n[White "Rossi"]\n[Black "Blu"]\n[Result "*"]\n[Variant "{variante}"]\n\n{mosse}\n')
    return caricato.schede[0], caricato.partita_intera(0)


@pytest.mark.parametrize(
    ("scritta_male", "scritta_bene", "mosse"),
    [("Standard ", "Standard", None), ("", None, None), (" ", None, None), (" Chess960", "Chess960", None), (" Crazyhouse ", "Crazyhouse", CRAZYHOUSE)],
)
def test_l_archivio_legge_la_variante_scritta_male_come_quella_giusta(caplog, scritta_male, scritta_bene, mosse):
    """Quarta revisione della 9.14.8: nella finestra [Variant "Standard "]
    finiva fra le mosse illegali, con l'errore inglese al posto della
    mossa, e Ripara non la sistemava; con " Crazyhouse " l'analisi perdeva
    le mosse dal primo pezzo calato. Ora la scheda e la partita sono quelle
    della Variant scritta bene, e la lettura non scrive nel registro."""
    mosse = mosse or "1. e4 e5 2. Nf3 Nc6 *"
    with caplog.at_level("DEBUG", logger="chess.pgn"):
        scheda, partita = _scheda_e_partita(scritta_male, mosse)
    bene = _scheda_e_partita(scritta_bene, mosse) if scritta_bene is not None else _scheda_e_partita_senza(mosse)
    assert (scheda.fuori, scheda.problemi, scheda.mosse) == (bene[0].fuori, bene[0].problemi, bene[0].mosse)
    assert "mosse" not in scheda.problemi
    assert partita.errors == [] and partita.headers.get("Variant") == scritta_bene
    assert len(partita.end().board().move_stack) == len(bene[1].end().board().move_stack) == (7 if mosse == CRAZYHOUSE else 4)
    assert [r for r in caplog.records if r.name == "chess.pgn"] == []


def _scheda_e_partita_senza(mosse):
    caricato = archivio(f'[Event "Prova"]\n[White "Rossi"]\n[Black "Blu"]\n[Result "*"]\n\n{mosse}\n')
    return caricato.schede[0], caricato.partita_intera(0)


class Prova:
    def __init__(self, monkeypatch, ricerca, file=None, appunti=""):
        self.suoni = []
        self.domande = []
        self.predefiniti = []
        self.avvisi = []
        self.detti = []
        self.partite = []
        self.scelte = []
        self.file_chiesti = 0
        self.azione = None
        self.correzione = None
        self.risposte_in_fila = []
        self.risposta = True
        self.salva_in = None

        def scegli_il_file(_genitore):
            self.file_chiesti += 1
            return file

        # Gli appunti veri di chi lavora non entrano mai nelle prove.
        monkeypatch.setattr(finestra_ricerca.pyperclip, "paste", lambda: appunti)
        monkeypatch.setattr(finestra_ricerca, "suona", self.suoni.append)
        monkeypatch.setattr(finestra_ricerca, "scegli_il_file", scegli_il_file)
        monkeypatch.setattr(finestra_ricerca, "scegli_dove_salvare", lambda _genitore: self.salva_in)
        monkeypatch.setattr(finestra_ricerca, "mostra_la_partita", self._partita)
        monkeypatch.setattr(finestra_ricerca, "scegli", self._scegli)
        self.dialogo = finestra_ricerca.FinestraRicerca(None, ricerca, self._conferma, lambda _g, testo: self.avvisi.append(testo), self.detti.extend)
        self.dialogo.Show()

    def _conferma(self, _genitore, testo, si=False):
        self.domande.append(testo)
        self.predefiniti.append(si)
        return self.risposte_in_fila.pop(0) if self.risposte_in_fila else self.risposta

    def _partita(self, _genitore, testo, _chiedi_conferma, _avvisa):
        self.partite.append(testo)
        return self.azione, self.correzione

    def _scegli(self, _genitore, titolo, voci, scelta=0):
        self.scelte.append((titolo, list(voci), scelta))
        return self.risposte_della_lista.pop(0)

    def voce(self, *etichette):
        """La voce dell'albero col principio di ogni etichetta, ramo dopo ramo."""
        albero = self.dialogo.albero
        voce = albero.GetRootItem()
        for etichetta in etichette:
            self.dialogo._popola(voce)
            voce = next(figlio for figlio in self.dialogo.figli(voce) if etichetta in albero.GetItemText(figlio))
        return voce

    def testi(self, voce):
        self.dialogo._popola(voce)
        return [self.dialogo.albero.GetItemText(figlio) for figlio in self.dialogo.figli(voce)]

    def invio(self, oggetto):
        evento = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        evento.SetKeyCode(wx.WXK_RETURN)
        evento.SetEventObject(oggetto)
        self.dialogo._tasto(evento)

    def alt(self, cifra):
        evento = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        evento.SetKeyCode(ord(str(cifra)))
        evento.SetAltDown(True)
        evento.SetEventObject(self.dialogo.albero)
        self.dialogo._tasto(evento)

    def finiti_i_doppioni(self):
        return pompa(lambda: self.dialogo.ricerca.archivio is not None and self.dialogo.ricerca.archivio.doppioni_cercati)


@pytest.fixture
def prova(app, monkeypatch):
    aperte = []

    def apri(ricerca, file=None, appunti=""):
        aperta = Prova(monkeypatch, ricerca, file, appunti)
        aperte.append(aperta)
        return aperta

    yield apri
    # Dall'ultima aperta, come nella vita vera, dove la seconda e' modale:
    # GBwx alla distruzione rimette il fuoco nella finestra di prima, e se
    # quella e' gia' distrutta Windows cade con una violazione d'accesso.
    for aperta in reversed(aperte):
        aperta.dialogo._chiudi()
        for filo in (aperta.dialogo.filo, aperta.dialogo.filo_doppioni):
            if filo is not None:
                filo.join(timeout=5)
        pompa(lambda: False, 0.05)
        aperta.dialogo.Destroy()
        pompa(lambda: False, 0.05)


@pytest.fixture
def file_pgn(tmp_path):
    percorso = tmp_path / "prova.pgn"
    percorso.write_text(ARCHIVIO, encoding="utf-8")
    return str(percorso)


def test_si_apre_sul_file_e_lo_carica_nel_filo(prova, file_pgn):
    p = prova(archivio_pgn.Ricerca(), file_pgn)
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    assert d.ricerca.righe[0] == "Rilevato percorso file: " + file_pgn
    assert d.riepilogo.GetValue().split("\n")[-2:] == [
        "Le statistiche dell'albero saranno relative al suo punteggio (+ = -).",
        "Attenzione: l'archivio contiene solo 4 partite (minimo consigliato: 20).",
    ]
    assert d.etichetta_dell_albero.GetLabel() == "Partite corrispondenti: 4 di 4 (100.00%)"
    assert p.detti[0] == "Analisi del PGN in corso..."
    assert p.detti[-1] == "Caricate 4 partite valide."
    radice = d.albero.GetRootItem()
    assert d.albero.GetItemText(radice) == "(radice) (4 partite), +50% =25% -25%"
    assert d.albero.IsExpanded(radice) and d.albero.GetSelection() == radice
    assert p.finiti_i_doppioni()
    testi = p.testi(radice)
    assert len(testi) == 4 and "(e4) (3 partite)" in testi[0] and testi[1].endswith("(d4): Rossi vs Neri, 1/2-1/2")
    # Nessuna ha il codice ECO, e a tutte mancano delle intestazioni.
    assert testi[2:] == ["Non classificate (4 partite)", "Con errori (4 partite)"]
    assert pompa(lambda: wx.Window.FindFocus() is d.albero)
    assert d.schede.GetPageText(0) == "Partite" and d.schede.GetPageText(1) == "Filtri"


def test_all_ingresso_prima_gli_appunti(prova, file_pgn, tmp_path):
    # Il percorso di un file .pgn: lo carica, senza chiedere il file.
    p = prova(archivio_pgn.Ricerca(), appunti=f'"{file_pgn}"')
    assert pompa(lambda: p.dialogo.ricerca.archivio is not None and not p.dialogo.in_corso())
    assert p.file_chiesti == 0 and p.dialogo.ricerca.righe[0] == "Rilevato percorso file: " + file_pgn
    # Un testo PGN, anche senza intestazioni.
    p = prova(archivio_pgn.Ricerca(), appunti="1. e4 e5 2. Nf3 Nc6 1-0")
    assert pompa(lambda: p.dialogo.ricerca.archivio is not None and not p.dialogo.in_corso())
    assert p.file_chiesti == 0 and len(p.dialogo.ricerca.archivio) == 1
    # Il resto chiede il file: un testo qualsiasi, un indirizzo, un file che
    # non e' un PGN, un PGN che non c'e'.
    altro = tmp_path / "appunti.txt"
    altro.write_text("niente", encoding="utf-8")
    for appunti in ("la spesa di domani: 1. pane", "https://lichess.org/api/games/user/prova", str(altro), str(tmp_path / "manca.pgn"), ""):
        p = prova(archivio_pgn.Ricerca(), appunti=appunti)
        assert pompa(lambda p=p: p.file_chiesti == 1), appunti
        assert p.dialogo.ricerca.archivio is None


def test_annullato_il_file_resta_aperta_vuota(prova):
    p = prova(archivio_pgn.Ricerca())
    d = p.dialogo
    pompa(lambda: False, 0.2)
    assert d.ricerca.archivio is None
    assert d.riepilogo.GetValue() == "Nessun archivio caricato."
    d.inizio()
    d.percorso()
    d.applica()
    d.classifica()
    d.ripara()
    assert p.suoni == ["no"] * 5


def test_dagli_appunti(prova, monkeypatch):
    p = prova(archivio_pgn.Ricerca())
    d = p.dialogo
    monkeypatch.setattr(finestra_ricerca.pyperclip, "paste", lambda: "")
    d.dagli_appunti()
    assert p.avvisi == ["Gli appunti sono vuoti."]
    monkeypatch.setattr(finestra_ricerca.pyperclip, "paste", lambda: ARCHIVIO)
    d.dagli_appunti()
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    assert len(d.ricerca.archivio) == 4


def test_un_caricamento_che_non_va_avvisa(prova, tmp_path):
    p = prova(archivio_pgn.Ricerca(), str(tmp_path / "manca.pgn"))
    d = p.dialogo
    assert pompa(lambda: p.avvisi)
    assert p.avvisi[0].split("\n")[1].startswith("Errore nella lettura del file: ")
    assert p.suoni == ["no"] and d.ricerca.archivio is None


def test_invio_apre_i_rami_e_mostra_la_partita(prova):
    ricerca = archivio_pgn.Ricerca()
    ricerca.archivio = archivio()
    p = prova(ricerca)
    d = p.dialogo
    e4 = p.voce("(e4)")
    d.albero.SelectItem(e4)
    assert not d.albero.IsExpanded(e4)
    p.invio(d.albero)
    assert d.albero.IsExpanded(e4)
    assert [testo.split(" (")[1] for testo in p.testi(e4)] == ["e5)", "c5): Verdi vs Rossi, 0-1"]
    p.invio(d.albero)
    assert not d.albero.IsExpanded(e4)
    # La variante 2... d6 ha la sua foglia.
    assert p.testi(p.voce("(e4)", "(e5)", "(Nf3)"))[2].endswith("(d6): Gialli vs Rossi, 1-0, in una variante")
    # La foglia: la vista della partita, e Chiudi non esce.
    nc6 = p.voce("(e4)", "(e5)", "(Nf3)", "(Nc6)")
    d.albero.SelectItem(nc6)
    p.invio(d.albero)
    assert p.partite[0].split("\n") == ['[Event "Prova"]', '[White "Rossi"]', '[Black "Bianchi"]', '[Result "1-0"]', '[Date "2020.01.01"]', "", "1. e4 e5 2. Nf3 Nc6 1-0"]
    assert d.uscita is None and d.IsShown()
    # Passa a Easyfish: l'uscita, e la posizione per il ritorno.
    p.azione = "easyfish"
    p.invio(d.albero)
    assert d.uscita == ("easyfish", 0)
    assert ricerca.posizione == (codice("e2e4"), codice("e7e5"), codice("g1f3"), codice("b8c6"))
    assert not d.IsShown() and d.GetReturnCode() == wx.ID_OK
    # Riaperta, torna sulla stessa foglia.
    di_nuovo = prova(ricerca).dialogo
    selezionata = di_nuovo.albero.GetSelection()
    assert di_nuovo.albero.GetItemData(selezionata).partita == 0
    assert "(Nc6): Rossi vs Bianchi, 1-0" in di_nuovo.albero.GetItemText(selezionata)


def test_i_filtri(prova):
    ricerca = archivio_pgn.Ricerca()
    ricerca.archivio = archivio()
    p = prova(ricerca)
    d = p.dialogo
    nomi = [d.campi[chiave].GetName() for chiave, _domanda, _tipo in finestra_ricerca.domande_dei_filtri()]
    assert nomi[:3] == ["Cerca testo", "Nome giocatore Bianco (vuoto=qualsiasi)", "Nome giocatore Nero (vuoto=qualsiasi)"]
    assert nomi[4] == "Scegli risultato"
    assert nomi[8:10] == ["Anno dal", "Anno al"]
    assert nomi[11:] == ["Con almeno queste mosse (0=nessun limite)", "Con meno di queste mosse (0=nessun limite)", "Terminata con il matto", "Con promozione"]
    assert d.campi["result"].GetString(4) == "Non specificato (*)"
    assert all(campo.GetParent() is d.pagina_filtri for campo in d.campi.values())
    d.campi["event"].ChangeValue("prova")
    d.campi["result"].SetSelection(1)
    p.invio(d.campi["event"])
    assert ricerca.filtri == {"event": "prova", "result": "1-0"}
    assert d.etichetta_dell_albero.GetLabel() == "Partite corrispondenti: 2 di 4 (50.00%)"
    assert p.detti[-1] == "Partite corrispondenti: 2 di 4 (50.00%)"
    d.campi["eco"].ChangeValue("b90")
    d.campi["elo_min"].SetValue(2000)
    d.campi["matto"].SetValue(True)
    assert d.filtri_dei_campi() == {"event": "prova", "result": "1-0", "eco": "B90", "elo_min": 2000, "matto": True}
    d.azzera()
    assert ricerca.filtri == {} and d.campi["event"].GetValue() == "" and d.campi["result"].GetSelection() == 0
    assert not d.campi["matto"].GetValue()
    assert p.detti[-1] == "Tutti i filtri sono stati rimossi (azzerati). Partite corrispondenti: 4 di 4 (100.00%)"
    # Riaperta, i campi tengono i filtri dello stato.
    ricerca.filtri = {"white": "Rossi", "promozione": True}
    di_nuovo = prova(ricerca).dialogo
    assert di_nuovo.campi["white"].GetValue() == "Rossi" and di_nuovo.campi["promozione"].GetValue()
    assert di_nuovo.etichetta_dell_albero.GetLabel() == "Partite corrispondenti: 0 di 4 (0.00%)"


def test_cerca_testo_e_gli_anni(prova):
    """Collaudo del 23 novembre 2026: Cerca testo trova anche nei commenti e
    nelle intestazioni, senza badare alle maiuscole; gli anni sono elenchi
    con gli anni dell'archivio, agli estremi non filtrano, Pagina su e giu'
    saltano dieci anni, quattro cifre scelgono l'anno o il piu' vicino."""
    ricerca = archivio_pgn.Ricerca()
    ricerca.archivio = archivio()
    p = prova(ricerca)
    d = p.dialogo
    d.campi["cerca"].ChangeValue("una VARIANTE")
    p.invio(d.campi["cerca"])
    assert ricerca.filtri == {"cerca": "una VARIANTE"}
    assert d.etichetta_dell_albero.GetLabel() == "Partite corrispondenti: 1 di 4 (25.00%)"
    d.campi["cerca"].ChangeValue("torneo")
    p.invio(d.campi["cerca"])
    assert d.etichetta_dell_albero.GetLabel() == "Partite corrispondenti: 1 di 4 (25.00%)"
    d.azzera()
    dal, al = d.campi["year_from"], d.campi["year_to"]
    assert [dal.GetString(n) for n in range(dal.GetCount())] == ["2020", "2021"]
    assert dal.GetStringSelection() == "2020" and al.GetStringSelection() == "2021"
    # Agli estremi non filtrano: restano anche le due partite senza data.
    assert d.filtri_dei_campi() == {}
    dal.SetSelection(1)
    assert d.filtri_dei_campi() == {"year_from": 2021}
    p.invio(dal)
    assert d.etichetta_dell_albero.GetLabel() == "Partite corrispondenti: 1 di 4 (25.00%)"
    # Pagina su torna indietro, fino al primo; quattro cifre il piu' vicino.
    evento = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    evento.SetKeyCode(wx.WXK_PAGEUP)
    evento.SetEventObject(dal)
    d._tasto_dell_anno(evento)
    assert dal.GetStringSelection() == "2020"
    for cifra in "2099":
        evento = wx.KeyEvent(wx.wxEVT_CHAR)
        evento.SetUnicodeKey(ord(cifra))
        evento.SetEventObject(dal)
        d._cifra_dell_anno(evento)
    assert dal.GetStringSelection() == "2021"
    assert p.detti[-2:] == ["2020", "2021"]


def test_alt_e_una_cifra_portano_alle_sezioni(prova):
    ricerca = archivio_pgn.Ricerca()
    ricerca.archivio = archivio()
    p = prova(ricerca)
    d = p.dialogo
    p.alt(4)
    assert d.schede.GetSelection() == 1
    assert pompa(lambda: wx.Window.FindFocus() is d.campi["cerca"])
    p.alt(1)
    assert d.schede.GetSelection() == 0
    assert pompa(lambda: wx.Window.FindFocus() is d.riepilogo)
    p.alt(3)
    assert pompa(lambda: wx.Window.FindFocus() is d.pulsante_inizio)
    p.alt(2)
    assert pompa(lambda: wx.Window.FindFocus() is d.albero)


def test_i_pulsanti(prova, tmp_path):
    ricerca = archivio_pgn.Ricerca()
    ricerca.archivio = archivio()
    p = prova(ricerca)
    d = p.dialogo
    e5 = p.voce("(e4)", "(e5)")
    d.albero.SelectItem(e5)
    d.percorso()
    assert p.detti[-1] == "1. e4 e5"
    # Partite del ramo: l'elenco, la partita, e chiusa la partita l'elenco di nuovo.
    p.risposte_della_lista = [1, None]
    d.partite_del_ramo()
    assert p.scelte[0][0] == "Partite del ramo"
    assert p.scelte[0][1] == ["Rossi vs Bianchi (1): 1-0, 2. Nf3 Nc6", "Gialli vs Rossi (2): 1-0, 2. Nf3 Nf6"]
    assert p.scelte[1][2] == 1
    assert '[White "Gialli"]' in p.partite[0]
    # Salva il PGN: le partite della voce, com'erano.
    p.salva_in = str(tmp_path / "ramo")
    d.salva()
    with open(p.salva_in + ".pgn", encoding="utf-8") as file:
        salvato = file.read()
    assert salvato.count("[Event ") == 2 and "{Una variante} (2... d6)" in salvato
    assert p.detti[-1] == "Salvate 2 partite in: " + p.salva_in + ".pgn"
    assert p.domande == []
    # Dalla radice senza filtri si chiede prima.
    d.inizio()
    assert d.albero.GetSelection() == d.albero.GetRootItem()
    p.risposta = False
    d.salva()
    assert p.domande == ["Attenzione: non ci sono filtri attivi. Il file salvato sarebbe una copia dell'archivio originale. Salvo lo stesso?"]
    # Classifica e Ripara fuori dai loro rami suonano il no.
    d.classifica()
    d.ripara()
    assert p.suoni == ["no", "no"]


def test_le_varianti_nella_finestra(prova):
    ricerca = archivio_pgn.Ricerca()
    ricerca.archivio = archivio(VARIANTI)
    p = prova(ricerca)
    d = p.dialogo
    bc4 = p.voce("(e4)", "(e5)", "(Bc4)")
    assert "(2 partite, piu' 1 dalle varianti)" in d.albero.GetItemText(bc4)
    d.albero.SelectItem(bc4)
    p.risposte_della_lista = [None]
    d.partite_del_ramo()
    assert p.scelte[0][1] == ["Tre vs Quattro (1): 0-1", "Cinque vs Sei (2): 1/2-1/2", "Uno vs Due (3): 1-0, variante"]


def test_problemi_e_ripara_nella_finestra(prova, tmp_path, monkeypatch):
    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "problemi.pgn"
    file.write_bytes(PROBLEMI.encode("utf-8"))
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    assert p.finiti_i_doppioni()
    problemi = p.voce("Con errori")
    assert d.albero.GetItemText(problemi) == "Con errori (4 partite)"
    assert p.testi(problemi) == [
        "Mosse illegali o illeggibili (1 partite)", "Intestazioni obbligatorie mancanti (2 partite)", "Risultato che non torna (1 partite)",
        "Date malformate (1 partite)", "Elo non numerici (1 partite)", "Partite doppie (1 partite)"]
    data = p.voce("Con errori", "Date malformate", "Primo")
    assert d.albero.GetItemText(data) == "Primo vs Secondo, 1-0: 2024-05-03"
    # Da un tipo, solo quel tipo.
    d.albero.SelectItem(data)
    d.ripara()
    assert pompa(lambda: not d.in_corso() and p.avvisi)
    assert p.avvisi[-1].split("\n")[0] == "Date riscritte: 1."
    assert p.avvisi[-1].split("\n")[-1] == "Le modifiche vanno nel file quando esci dalla ricerca: te lo chiedo allora."
    assert file.read_bytes() == PROBLEMI.encode("utf-8")
    assert p.finiti_i_doppioni()
    # Dal ramo Con errori, tutti: restano Elo e la mossa illegale.
    d.albero.SelectItem(p.voce("Con errori"))
    d.ripara()
    assert pompa(lambda: not d.in_corso() and len(p.avvisi) == 2)
    assert p.avvisi[-1].split("\n")[:3] == ["Intestazioni aggiunte: 1 partite.", "Risultati corretti: 1.", "Doppioni tolti: 1."]
    # Prima di togliere i doppioni, la domanda col numero (R24).
    assert "Tolgo dall'archivio 1 partite doppie?" in p.domande
    assert p.finiti_i_doppioni()
    assert p.testi(p.voce("Con errori")) == ["Mosse illegali o illeggibili (1 partite)", "Elo non numerici (1 partite)"]
    assert not (tmp_path / "pgn").exists() and file.read_bytes() == PROBLEMI.encode("utf-8")
    # Uscendo: si salva, con la copia di sicurezza.
    d._chiudi()
    assert p.domande[-2:] == [
        f"Hai modificato l'archivio. Salvo le modifiche nel file {file}? Se rispondi no, si perdono.",
        "Prima di salvare faccio una copia di sicurezza del file, nella cartella pgn di Orologic?"]
    assert os.listdir(tmp_path / "pgn") and '[Date "2024.05.03"]' in file.read_text(encoding="utf-8")
    assert p.avvisi[-1].split("\n")[1] == f"File riscritto: {file}"
    assert not d.ricerca.archivio.modificato


def test_classifica_nella_finestra(prova, tmp_path, monkeypatch):
    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "aperture.pgn"
    file.write_bytes(NON_CLASSIFICATE.encode("utf-8"))
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    radice = d.albero.GetRootItem()
    assert [testo.split(" (")[0] for testo in p.testi(radice)][-2:] == ["Non classificate", "Con errori"]
    fuori = p.voce("Non classificate")
    assert p.testi(fuori) == ["Senza mosse (1 partite)", "Da una posizione di studio (1 partite)", "Senza codice ECO (1 partite)"]
    assert p.testi(p.voce("Non classificate", "Da una posizione")) == ["Studio vs Finale, 1-0"]
    assert "(e4)" in p.testi(p.voce("Non classificate", "Senza codice ECO"))[0]
    d.albero.SelectItem(fuori)
    d.classifica()
    assert pompa(lambda: not d.in_corso() and p.avvisi)
    assert p.avvisi[-1].split("\n")[:2] == ["Classificata una partita su 1.", "Le partite senza mosse o da una posizione di studio non si classificano."]
    assert p.testi(p.voce("Non classificate")) == ["Senza mosse (1 partite)", "Da una posizione di studio (1 partite)"]
    # Di nuovo: nessuna da classificare.
    d.albero.SelectItem(p.voce("Non classificate"))
    d.classifica()
    assert p.detti[-1] == "Nessuna partita da classificare." and p.suoni == ["no"]


def test_esc_ferma_il_caricamento(prova):
    """Esc durante il caricamento lo ferma, e la finestra resta aperta;
    fuori dal caricamento Chiudi chiude senza uscita."""
    p = prova(archivio_pgn.Ricerca())
    d = p.dialogo
    pompa(lambda: False, 0.1)
    fermato = d._fermato = finestra_ricerca.threading.Event()
    evento = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    evento.SetKeyCode(wx.WXK_ESCAPE)
    evento.SetEventObject(d.riepilogo)
    d._tasto(evento)
    assert fermato.is_set() and d.IsShown()
    d._fermato = None
    d._chiudi()
    assert not d.IsShown() and d.GetReturnCode() == wx.ID_CANCEL and d.uscita is None


def test_la_vista_della_partita(app):
    """Collaudo del 23 novembre 2026: la partita nel suo PGN, da correggere
    a mano; uscendo, una partita valida si salva se lo si vuole, una che non
    lo e' si torna a correggere o si lascia."""
    testo = archivio().testo_della_partita(0).strip("\n")
    domande, avvisi, risposte = [], [], []

    def chiedi(_genitore, domanda):
        domande.append(domanda)
        return risposte.pop(0)

    def vista_nuova():
        vista = finestra_ricerca.VistaDellaPartita(None, testo, chiedi, lambda _genitore, avviso: avvisi.append(avviso))
        vista.Show()
        return vista

    vista = vista_nuova()
    try:
        assert vista.testo.GetValue().split("\n")[0] == '[Event "Prova"]'
        assert [p.GetLabel() for p in vista.pulsanti.values()] == ["Passa a &Easyfish", "Analisi &automatica", "Analisi &manuale"]
        vista.scegli("manuale")
        assert (vista.azione, vista.nuovo, domande) == ("manuale", None, [])
    finally:
        vista.Destroy()
    # Corretta e valida: si salva.
    vista = vista_nuova()
    try:
        vista.testo.SetValue(testo.replace('[White "Rossi"]', '[White "Rossini"]'))
        risposte.append(True)
        vista.scegli(None)
        assert domande == ["La partita e' cambiata. La salvo nell'archivio?"]
        assert vista.azione is None and '[White "Rossini"]' in vista.nuovo
    finally:
        vista.Destroy()
    # Non valida: si torna a correggere, poi si lascia.
    vista = vista_nuova()
    try:
        vista.testo.SetValue(testo.replace("2. Nf3", "2. Ke3"))
        risposte.extend([True, False])
        vista.scegli("easyfish")
        assert avvisi == ["La partita corretta non e' valida: la mossa 2. Ke3 non e' legale o non si legge."]
        assert vista.IsShown() and vista.azione is None
        vista.scegli("easyfish")
        assert domande[-1] == "Torno alla partita per correggerla? Se rispondi no, le correzioni si perdono."
        assert vista.azione == "easyfish" and vista.nuovo is None
    finally:
        vista.Destroy()


def test_la_partita_corretta_va_nell_archivio_e_nel_file_all_uscita(prova, tmp_path, monkeypatch):
    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "prova.pgn"
    file.write_text(ARCHIVIO, encoding="utf-8")
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    originale = d.ricerca.archivio.testo_della_partita(0)
    p.correzione = originale.strip("\n").replace('[White "Rossi"]', '[White "Rossini"]')
    d.mostra_partita(0)
    assert p.partite == [originale.strip("\n")]
    assert d.ricerca.archivio.info[0]["White"] == "Rossini" and d.ricerca.archivio.modificato
    assert p.detti[-2:] == ["Partita salvata nell'archivio.", "Le modifiche vanno nel file quando esci dalla ricerca: te lo chiedo allora."]
    assert file.read_text(encoding="utf-8") == ARCHIVIO
    # Uscendo: si salva, senza la copia.
    p.risposte_in_fila.extend([True, False])
    d._chiudi()
    assert not (tmp_path / "pgn").exists()
    assert file.read_text(encoding="utf-8") == ARCHIVIO.replace('[White "Rossi"]\n[Black "Bianchi"]', '[White "Rossini"]\n[Black "Bianchi"]')


def test_la_partita_corretta_si_perde_se_non_la_salvi(prova, tmp_path):
    file = tmp_path / "prova.pgn"
    file.write_text(ARCHIVIO, encoding="utf-8")
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    p.correzione = d.ricerca.archivio.testo_della_partita(1).strip("\n").replace("0-1", "1-0")
    d.mostra_partita(1)
    p.risposte_in_fila.append(False)
    d._chiudi()
    assert file.read_text(encoding="utf-8") == ARCHIVIO and not d.ricerca.archivio.modificato


def test_una_partita_di_variante_non_lascia_la_ricerca_per_easyfish(prova, tmp_path):
    """Revisione della 9.14.8: la ricerca si chiudeva, Easyfish diceva di
    no, e la ricerca riaperta subito copriva l'avviso. Ora l'avviso arriva
    nella ricerca, che resta aperta; gli scacchi passano come prima."""
    file = tmp_path / "varianti.pgn"
    file.write_text(ARCHIVIO + '\n[Event "Varianti"]\n[White "Rossi"]\n[Black "Blu"]\n[Result "1-0"]\n[Variant "Crazyhouse"]\n\n1. e4 e5 1-0\n', encoding="utf-8")
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    assert d.ricerca.archivio.partita_intera(4).headers["Variant"] == "Crazyhouse"
    p.azione = "easyfish"
    assert d.mostra_partita(4) is False
    assert p.avvisi == ["Questa partita e' di Crazyhouse. Easyfish apre solo partite di scacchi e di Chess960: non la apro."]
    assert p.suoni == ["no"] and d.uscita is None and d.IsShown()
    assert d.mostra_partita(0) is True
    assert d.uscita == ("easyfish", 0) and len(p.avvisi) == 1


@pytest.mark.parametrize("azione", ["automatica", "manuale"])
def test_una_partita_di_variante_non_lascia_la_ricerca_per_l_analisi(prova, tmp_path, azione):
    """Issue 92: i due pulsanti dell'analisi mandavano al motore una partita
    di Crazyhouse, che non la sapeva analizzare. Ora l'avviso arriva nella
    ricerca, che resta aperta; gli scacchi passano come prima."""
    file = tmp_path / "varianti.pgn"
    file.write_text(ARCHIVIO + '\n[Event "Varianti"]\n[White "Rossi"]\n[Black "Blu"]\n[Result "1-0"]\n[Variant "Crazyhouse"]\n\n1. e4 e5 1-0\n', encoding="utf-8")
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    p.azione = azione
    assert d.mostra_partita(4) is False
    assert p.avvisi == ["Questa partita e' di Crazyhouse. L'analisi apre solo partite di scacchi e di Chess960: non la apro."]
    assert p.suoni == ["no"] and d.uscita is None and d.IsShown()
    assert d.mostra_partita(0) is True
    assert d.uscita == (azione, 0) and len(p.avvisi) == 1


@pytest.mark.parametrize("azione", ["easyfish", "automatica", "manuale"])
def test_una_partita_con_la_fen_sbagliata_non_lascia_la_ricerca(prova, tmp_path, azione):
    """Issue 93: l'archivio carica la partita con la FEN che non si legge,
    fuori dall'albero, e mandarla a Easyfish la faceva cadere nella copia.
    Ora l'avviso arriva nella ricerca, che resta aperta."""
    file = tmp_path / "fen.pgn"
    sbagliata = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNX w KQkq - 0 1"
    file.write_text(ARCHIVIO + f'\n[Event "Fen"]\n[White "Rossi"]\n[Black "Blu"]\n[Result "1-0"]\n[SetUp "1"]\n[FEN "{sbagliata}"]\n\n1. e4 e5 1-0\n', encoding="utf-8")
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    assert d.ricerca.archivio.partita_intera(4).headers["FEN"] == sbagliata
    p.azione = azione
    assert d.mostra_partita(4) is False
    assert p.avvisi == ["L'intestazione FEN di questa partita non si legge: non la apro."]
    assert p.suoni == ["no"] and d.uscita is None and d.IsShown()
    assert d.mostra_partita(0) is True
    assert d.uscita == (azione, 0) and len(p.avvisi) == 1


@pytest.mark.parametrize("azione", ["easyfish", "automatica", "manuale"])
@pytest.mark.parametrize("indice", [4, 5])
def test_la_fen_giusta_e_la_variant_scritta_male_lasciano_la_ricerca(prova, tmp_path, azione, indice):
    """Revisione della 9.14.21: le guardie lasciano passare una partita con
    la FEN giusta e una con [Variant "Standard "], che la lettura ripulisce,
    con tutti e tre i pulsanti."""
    file = tmp_path / "buone.pgn"
    giusta = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    file.write_text(
        ARCHIVIO
        + f'\n[Event "Fen"]\n[White "Rossi"]\n[Black "Blu"]\n[Result "0-1"]\n[SetUp "1"]\n[FEN "{giusta}"]\n\n1... e5 2. Nf3 Nc6 0-1\n'
        + '\n[Event "Scritta male"]\n[White "Verdi"]\n[Black "Neri"]\n[Result "1-0"]\n[Variant "Standard "]\n\n1. e4 e5 1-0\n',
        encoding="utf-8",
    )
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    letta = d.ricerca.archivio.partita_intera(indice)
    assert letta.errors == []
    assert (letta.headers.get("FEN"), letta.headers.get("Variant")) == ((giusta, None) if indice == 4 else (None, "Standard"))
    p.azione = azione
    assert d.mostra_partita(indice) is True
    assert d.uscita == (azione, indice) and p.avvisi == [] and p.suoni == []


def test_dal_nucleo_alla_finestra_e_ritorno(finestra, monkeypatch):
    """Il nucleo chiede la ricerca, la finestra la apre col suo stato, e la
    partita scelta torna al nucleo come uscita."""
    from orologic_modules import strato

    ricerca = archivio_pgn.Ricerca()
    ricerca.archivio = archivio()
    monkeypatch.setattr(finestra_ricerca, "mostra_la_partita", lambda _genitore, _testo, *_resto: ("automatica", None))
    uscite = []

    def nucleo():
        uscite.append(strato.ricerca_pgn(ricerca))

    def scegli_la_foglia():
        dialogo = finestra.dialogo_ricerca
        if dialogo is not None and dialogo.IsModal():
            radice = dialogo.albero.GetRootItem()
            d4 = next(figlio for figlio in dialogo.figli(radice) if "(d4)" in dialogo.albero.GetItemText(figlio))
            dialogo.albero.SelectItem(d4)
            dialogo.attiva(d4)
            return
        wx.CallLater(30, scegli_la_foglia)

    wx.CallLater(30, scegli_la_foglia)
    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: uscite == [("automatica", 2)])
    assert finestra.dialogo_ricerca is None
    assert ricerca.posizione == (codice("d2d4"),)


def test_apri_file_chiede_delle_modifiche_dell_archivio_aperto(prova, tmp_path, monkeypatch):
    """R25: dopo una riparazione, Apri file caricava un altro archivio e le
    modifiche sparivano in silenzio."""
    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "problemi.pgn"
    file.write_bytes(PROBLEMI.encode("utf-8"))
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    assert p.finiti_i_doppioni()
    d.albero.SelectItem(p.voce("Con errori", "Date malformate", "Primo"))
    d.ripara()
    assert pompa(lambda: not d.in_corso() and p.avvisi)
    assert d.ricerca.archivio.modificato
    p.risposte_in_fila = [False]
    d.apri_file()
    assert p.domande[-1] == f"Hai modificato l'archivio. Salvo le modifiche nel file {file}? Se rispondi no, si perdono."
    assert pompa(lambda: not d.in_corso() and not d.ricerca.archivio.modificato)
    assert file.read_bytes() == PROBLEMI.encode("utf-8")


def test_se_il_salvataggio_all_uscita_fallisce_la_finestra_resta(prova, tmp_path, monkeypatch):
    """R61: la finestra si chiudeva lo stesso, e le modifiche se ne
    andavano."""
    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "problemi.pgn"
    file.write_bytes(PROBLEMI.encode("utf-8"))
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    assert p.finiti_i_doppioni()
    d.albero.SelectItem(p.voce("Con errori", "Date malformate", "Primo"))
    d.ripara()
    assert pompa(lambda: not d.in_corso() and p.avvisi)

    def guasto(_archivio, _con_la_copia):
        raise OSError("disco pieno")

    monkeypatch.setattr(archivio_pgn, "salva_nel_file", guasto)
    d._chiudi()
    assert d.IsShown() and d.ricerca.archivio.modificato
    assert p.avvisi[-1].endswith("Le modifiche restano: puoi riprovare.")


def test_i_rami_grandi_dei_problemi_vanno_a_blocchi(prova, tmp_path, monkeypatch):
    """R66: una voce per partita senza limite; con un'intestazione mancante
    in tutte nascevano decine di migliaia di voci. Ripara da un blocco
    ripara ancora tutto il ramo."""
    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "senza_sede.pgn"
    partita = '[Event "E"]\n[Date "2024.01.01"]\n[Round "{n}"]\n[White "A{n}"]\n[Black "B"]\n[Result "*"]\n\n1. e4 *\n\n'
    file.write_text("".join(partita.format(n=n) for n in range(1200)), encoding="utf-8")
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso(), 20)
    assert p.finiti_i_doppioni()
    ramo = p.voce("Con errori", "Intestazioni obbligatorie mancanti")
    assert p.testi(ramo) == ["Partite da 1 a 500", "Partite da 501 a 1000", "Partite da 1001 a 1200"]
    blocco = p.voce("Con errori", "Intestazioni obbligatorie mancanti", "Partite da 1001")
    assert len(p.testi(blocco)) == 200
    d.albero.SelectItem(next(iter(d.figli(blocco))))
    d.ripara()
    assert pompa(lambda: not d.in_corso() and p.avvisi, 20)
    assert p.avvisi[-1].split("\n")[0] == "Intestazioni aggiunte: 1200 partite."


def test_esc_durante_classifica_tiene_quello_che_e_fatto(prova, tmp_path, monkeypatch):
    """R116: Classifica passava lo stesso segnale di fermata alla
    classificazione e alla rilettura delle partite cambiate, e Esc durante
    la classificazione faceva annullare tutto. Il manuale dice che Esc tiene
    quello che e' fatto, e Gabriele l'ha confermato il 26 novembre 2026."""
    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "aperture.pgn"
    file.write_bytes(NON_CLASSIFICATE.encode("utf-8"))
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    vera = archivio_pgn.classifica

    def con_esc(*argomenti, **opzioni):
        cambi = vera(*argomenti, **opzioni)
        # Esc arriva mentre la classificazione finisce.
        d._fermato.set()
        return cambi

    monkeypatch.setattr(archivio_pgn, "classifica", con_esc)
    d.albero.SelectItem(p.voce("Non classificate"))
    d.classifica()
    assert pompa(lambda: not d.in_corso() and p.avvisi)
    assert p.avvisi[-1].split("\n")[0] == "Classificata una partita su 1."
    assert p.testi(p.voce("Non classificate")) == ["Senza mosse (1 partite)", "Da una posizione di studio (1 partite)"]


def _decodifica_riga_per_riga(dati):
    """La decodifica di prima, riga per riga, per il confronto."""
    parti, cattive, posizione = [], [], 0
    for riga in dati.splitlines(keepends=True):
        try:
            pezzo = riga.decode("utf-8")
        except UnicodeDecodeError:
            pezzo = riga.decode("cp1252", errors="replace")
            cattive.append(posizione)
        pezzo = pezzo.replace("\r\n", "\n")
        parti.append(pezzo)
        posizione += len(pezzo)
    return "".join(parti), cattive


@pytest.mark.parametrize("a_capo", ["\n", "\r\n"])
def test_la_decodifica_a_blocchi_da_lo_stesso_testo(monkeypatch, a_capo):
    """R118: la decodifica a blocchi da' lo stesso testo e le stesse righe
    cattive di quella riga per riga, anche a cavallo dei blocchi."""
    monkeypatch.setattr(archivio_pgn, "BLOCCO_DELLA_DECODIFICA", 50)
    righe = ['[Event "Müller"]', '[White "Groß"]', "1. e4 e5 *", '[Site "Città"]', "", "1. d4 *"]
    dati = b"".join((riga + a_capo).encode("cp1252" if indice % 2 == 0 else "utf-8") for indice, riga in enumerate(righe * 7))
    testo, cattive, letto_a_capo, bom = archivio_pgn.decodifica(dati)
    vecchio_testo, vecchie_cattive = _decodifica_riga_per_riga(dati)
    assert (testo, list(cattive), letto_a_capo, bom) == (vecchio_testo, vecchie_cattive, a_capo, False)
    assert archivio_pgn.decodifica("tutto è UTF-8\r\n".encode())[0] == "tutto è UTF-8\n"


def test_la_decodifica_di_un_archivio_latin1_non_moltiplica_la_memoria(monkeypatch):
    """R118: bastava una riga non UTF-8 perche' il file si decodificasse riga
    per riga, con cinque o sette volte la sua dimensione in memoria: un
    archivio Latin-1 da un giga chiedeva sei giga. Ora meno di tre volte."""
    import tracemalloc

    monkeypatch.setattr(archivio_pgn, "BLOCCO_DELLA_DECODIFICA", 256 * 1024)
    partita = '[Event "Müller Open"]\n[White "Müller, Jürgen"]\n[Black "Groß, Søren"]\n[Result "1-0"]\n\n1. e4 e5 2. Nf3 Nc6 1-0\n\n'
    dati = (partita * 30000).encode("cp1252")
    tracemalloc.start()
    try:
        testo, cattive, _a_capo, _bom = archivio_pgn.decodifica(dati)
        _attuale, picco = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(cattive) == 90000 and testo.startswith('[Event "Müller Open"]')
    assert picco < 3 * len(dati), picco / len(dati)


# R138: PGN e ricerca.


def _archivio_dal_testo(tmp_path, testo):
    file = tmp_path / "archivio.pgn"
    file.write_text(testo, encoding="utf-8")
    caricato, _righe = archivio_pgn.carica("file", str(file))
    return caricato


def test_il_risultato_non_si_prende_dalla_coda_di_un_commento(tmp_path):
    """R138: Ripara prendeva il Result dalla coda di un commento col punto e
    virgola, come se fosse il segno in fondo alle mosse (effetto di R70)."""
    caricato = _archivio_dal_testo(tmp_path, '[Event "E"]\n[White "A"]\n[Black "B"]\n\n1. e4 e5 ; il Bianco vince 1-0\n\n')
    cambi, _tolte, _conti = archivio_pgn.ripara(caricato, [0], {"intestazioni"})
    assert '[Result "*"]' in cambi[0] and '[Result "1-0"]' not in cambi[0]


def test_i_doppioni_non_si_fermano_a_una_mossa_illeggibile_e_tengono_l_annotata(tmp_path):
    """R138: due partite uguali fino a una mossa illeggibile erano date per
    doppie; e della stessa linea si toglieva la copia annotata."""
    testa = '[Event "E"]\n[White "A"]\n[Black "B"]\n[Date "2026.01.01"]\n[Round "1"]\n[Result "*"]\n\n'
    diverse = _archivio_dal_testo(tmp_path, testa + "1. e4 e5 2. Ke3 Nc6 *\n\n" + testa + "1. e4 e5 2. Ke3 d6 *\n\n")
    assert archivio_pgn.cerca_i_doppioni(diverse) == {}
    annotata = _archivio_dal_testo(tmp_path, testa + "1. e4 e5 2. Nf3 Nc6 *\n\n" + testa + "1. e4 { Bella } e5 2. Nf3 Nc6 *\n\n")
    assert archivio_pgn.cerca_i_doppioni(annotata) == {0: 1}


@pytest.mark.parametrize("variante", ["Classical", "Illegal", "Standard", "From Position"])
def test_le_varianti_della_scacchiera_standard_restano_nell_albero(variante):
    """R138: le varianti classical e illegal, che python-chess legge con la
    scacchiera standard, uscivano dall'albero."""
    from orologic_modules import lettura_pgn

    partita = chess.pgn.read_game(io.StringIO(f'[Event "E"]\n[White "A"]\n[Black "B"]\n[Variant "{variante}"]\n\n1. e4 e5 *\n'))
    assert lettura_pgn._partita_da_tenere(partita) == "buona"


def test_le_partite_del_ramo_hanno_un_tetto(prova, monkeypatch):
    """R138: Partite del ramo metteva una voce per partita senza limite,
    residuo di R66."""
    monkeypatch.setattr(finestra_ricerca, "MASSIMO_DEL_RAMO", 1)
    ricerca = archivio_pgn.Ricerca()
    ricerca.archivio = archivio()
    p = prova(ricerca)
    d = p.dialogo
    d.albero.SelectItem(p.voce("(e4)", "(e5)"))
    p.risposte_della_lista = [None]
    d.partite_del_ramo()
    assert p.scelte[0][0] == "Partite del ramo, le prime 1 di 2"
    assert len(p.scelte[0][1]) == 1


def test_rispondere_no_prima_di_caricare_tiene_il_segno_di_modificato():
    """R138: rispondendo no, il segno di modificato si spegneva prima del
    caricamento, che puo' fallire, e le modifiche restavano senza domanda."""
    ricerca = archivio_pgn.Ricerca()
    ricerca.archivio = archivio()
    ricerca.archivio.percorso = "C:/archivio.pgn"
    ricerca.archivio.modificato = True
    assert finestra_ricerca.salva_all_uscita(None, ricerca, lambda *_a: False, lambda *_a: None, scarta=False)
    assert ricerca.archivio.modificato
    assert finestra_ricerca.salva_all_uscita(None, ricerca, lambda *_a: False, lambda *_a: None)
    assert not ricerca.archivio.modificato


def test_il_nome_col_carattere_vietato_non_fa_cadere_il_salvataggio(monkeypatch, capsys):
    """R138: nel terminale os.makedirs stava fuori dal try, e un nome col
    carattere sbagliato faceva cadere il salvataggio dei filtrati."""
    salvati = []
    monkeypatch.setattr(pgn_search, "dgt", lambda *_a, **_k: "cartella/che:non va")
    monkeypatch.setattr(pgn_search, "enter_escape", lambda *_a, **_k: True)
    monkeypatch.setattr(pgn_search, "scrivi_pgn", lambda percorso, _partite, _indici: salvati.append(percorso))
    pgn_search._salva_pgn_filtrato([object()], [0], {})
    assert len(salvati) == 1 and os.path.dirname(salvati[0]).endswith("pgn")
    assert ":" not in os.path.basename(salvati[0])


def _da_classificare(quante):
    """Partite senza ECO, tutte riconoscibili da eco.pgn."""
    return "".join(
        f'[Event "N"]\n[Site "?"]\n[Date "2024.01.01"]\n[Round "{numero}"]\n[White "Senza{numero}"]\n[Black "Eco"]\n[Result "1-0"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 1-0\n\n'
        for numero in range(1, quante + 1)
    )


def test_esc_durante_classifica_dice_quante_partite_non_ha_guardato(prova, tmp_path, monkeypatch):
    """R153, scelta di Gabriele del 27 novembre 2026: dopo Esc durante
    Classifica usciva la riga delle partite che non si trovano in eco.pgn,
    falsa: le altre non erano state guardate."""
    from orologic_modules import board_utils

    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "tre.pgn"
    file.write_bytes(_da_classificare(3).encode("utf-8"))
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    vera = board_utils.rileva_apertura

    def con_esc(*argomenti, **opzioni):
        # Esc arriva mentre si guarda la prima partita.
        d._fermato.set()
        return vera(*argomenti, **opzioni)

    monkeypatch.setattr(board_utils, "rileva_apertura", con_esc)
    d.albero.SelectItem(p.voce("Non classificate"))
    d.classifica()
    assert pompa(lambda: not d.in_corso() and p.avvisi)
    assert p.avvisi[-1].split("\n")[:2] == ["Classificata una partita su 3.", "Classificazione fermata: 2 partite non sono state guardate."]


def test_esc_durante_ripara_applica_tutte_le_riparazioni(prova, tmp_path, monkeypatch):
    """R153, scelta di Gabriele del 27 novembre 2026: Ripara passava il
    segnale di fermata alla rilettura finale, e Esc annullava tutto. Ora si
    applica tutta, come Classifica."""
    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "problemi.pgn"
    file.write_bytes(PROBLEMI.encode("utf-8"))
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    assert p.finiti_i_doppioni()
    vera = archivio_pgn.ripara

    def con_esc(*argomenti, **opzioni):
        riparata = vera(*argomenti, **opzioni)
        # Esc arriva mentre le riparazioni finiscono.
        d._fermato.set()
        return riparata

    monkeypatch.setattr(archivio_pgn, "ripara", con_esc)
    d.albero.SelectItem(p.voce("Con errori", "Date malformate", "Primo"))
    d.ripara()
    assert pompa(lambda: not d.in_corso() and p.avvisi)
    assert p.avvisi[-1].split("\n")[0] == "Date riscritte: 1."
    assert d.ricerca.archivio.modificato


def test_chiudere_durante_classifica_ferma_la_rilettura(prova, tmp_path, monkeypatch):
    """R153: chiudendo la finestra durante Classifica la rilettura non si
    fermava piu', dieci secondi su 40000 partite per un risultato da
    buttare. La ferma un segnale a parte, che accende solo la chiusura."""
    import threading

    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "aperture.pgn"
    file.write_bytes(NON_CLASSIFICATE.encode("utf-8"))
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    chiusa = threading.Event()
    vera_finisci = finestra_ricerca.finisci

    def finisci(dialogo, codice):
        vera_finisci(dialogo, codice)
        chiusa.set()

    monkeypatch.setattr(finestra_ricerca, "finisci", finisci)
    vera = archivio_pgn.applica_le_modifiche
    riletture = []

    def chiusa_durante(*argomenti, **opzioni):
        # La finestra si chiude mentre la rilettura comincia.
        wx.CallAfter(d._chiudi)
        assert chiusa.wait(5)
        riletture.append(vera(*argomenti, **opzioni))
        return riletture[-1]

    monkeypatch.setattr(archivio_pgn, "applica_le_modifiche", chiusa_durante)
    d.albero.SelectItem(p.voce("Non classificate"))
    d.classifica()
    assert pompa(lambda: riletture, 10)
    assert riletture[0][0] is None


def test_la_decodifica_di_un_archivio_utf8_non_raddoppia_la_memoria():
    """R151: dopo R118 la decodifica andava sempre a blocchi e poi li univa,
    e un archivio tutto UTF-8 con a capo semplice, il formato di Lichess,
    costava due volte il file invece di una. Ora i blocchi si provano prima
    senza tenerli, e se sono tutti UTF-8 il file si decodifica intero, come
    prima. Il testo e' lo stesso, anche con gli a capo di Windows."""
    import tracemalloc

    partita = '[Event "Rated Blitz game"]\n[White "Müller"]\n[Black "Groß"]\n[Result "1-0"]\n\n1. e4 e5 2. Nf3 Nc6 1-0\n\n'
    dati = (partita * 30000).encode("utf-8")
    tracemalloc.start()
    try:
        testo, cattive, a_capo, _bom = archivio_pgn.decodifica(dati)
        _attuale, picco = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(cattive) == 0 and a_capo == "\n" and testo == partita * 30000
    assert picco < 1.5 * len(dati), picco / len(dati)
    con_windows, cattive, a_capo, _bom = archivio_pgn.decodifica(dati.replace(b"\n", b"\r\n"))
    assert con_windows == testo and a_capo == "\r\n" and len(cattive) == 0


def test_classifica_fermata_su_una_partita_dice_il_singolare(prova, tmp_path, monkeypatch):
    """R178, con la scelta di Gabriele del 30 novembre 2026: la riga di
    Classifica fermata prende la forma per uno, "Classificazione fermata:
    una partita non e' stata guardata.", e cosi' quella delle classificate."""
    from orologic_modules import board_utils

    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "due.pgn"
    file.write_bytes(_da_classificare(2).encode("utf-8"))
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    vera = board_utils.rileva_apertura

    def con_esc(*argomenti, **opzioni):
        d._fermato.set()
        return vera(*argomenti, **opzioni)

    monkeypatch.setattr(board_utils, "rileva_apertura", con_esc)
    d.albero.SelectItem(p.voce("Non classificate"))
    d.classifica()
    assert pompa(lambda: not d.in_corso() and p.avvisi)
    assert p.avvisi[-1].split("\n")[:2] == ["Classificata una partita su 2.", "Classificazione fermata: una partita non e' stata guardata."]


def test_chiudendo_durante_classifica_l_avviso_non_copre_la_domanda(prova, tmp_path, monkeypatch):
    """R176: chiudendo la finestra durante Classifica la rilettura si
    fermava, e "Modifiche annullate: l'archivio resta com'era." usciva
    sopra la domanda di salvataggio, mentre la domanda aspettava. Ora
    l'avviso resta da parte: se la finestra si chiude non serve, se resta
    aperta arriva dopo."""
    import threading
    import time

    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "tre.pgn"
    file.write_bytes(_da_classificare(3).encode("utf-8"))
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    d.ricerca.archivio.modificato = True
    dentro = threading.Event()

    def rilettura_lenta(_archivio, _cambi, _tolte, _avanzamento, fermato):
        dentro.set()
        while not fermato():
            time.sleep(0.01)

    monkeypatch.setattr(archivio_pgn, "riscritto", rilettura_lenta)
    avvisi_durante_la_domanda = []

    def domanda(_genitore, testo):
        # Come il dialogo vero, la domanda fa girare gli eventi.
        pompa(lambda: not d.in_corso(), 3)
        avvisi_durante_la_domanda.extend(p.avvisi)
        p.domande.append(testo)
        return False

    d._chiedi_conferma = domanda
    d.albero.SelectItem(p.voce("Non classificate"))
    d.classifica()
    assert dentro.wait(10)
    p.avvisi.clear()
    d._chiudi()
    assert p.domande and not any("Modifiche annullate" in avviso for avviso in avvisi_durante_la_domanda + p.avvisi)


def test_se_la_finestra_resta_aperta_l_esito_si_dice_dopo(prova, tmp_path, monkeypatch):
    """R226: il ramo dell'esito tenuto da parte e detto quando la chiusura
    non va avanti e la finestra resta aperta non lo provava nessuno (R176)."""
    import threading
    import time

    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "tre.pgn"
    file.write_bytes(_da_classificare(3).encode("utf-8"))
    p = prova(archivio_pgn.Ricerca(), str(file))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    d.ricerca.archivio.modificato = True
    dentro = threading.Event()

    def rilettura_lenta(_archivio, _cambi, _tolte, _avanzamento, fermato):
        dentro.set()
        while not fermato():
            time.sleep(0.01)

    monkeypatch.setattr(archivio_pgn, "riscritto", rilettura_lenta)

    def resta_aperta(*_argomenti, **_opzioni):
        # Come la domanda vera, fa girare gli eventi; poi la finestra resta.
        pompa(lambda: not d.in_corso(), 3)
        return False

    monkeypatch.setattr(finestra_ricerca, "salva_all_uscita", resta_aperta)
    d.albero.SelectItem(p.voce("Non classificate"))
    d.classifica()
    assert dentro.wait(10)
    p.avvisi.clear()
    d._chiudi()
    assert not d.chiusura.is_set()
    assert any("Modifiche annullate" in avviso for avviso in p.avvisi)


def test_crea_report_del_pgn(prova, tmp_path, monkeypatch):
    # Il report della 9.11.0: acceso con almeno cento partite, scritto in
    # txt, e aperto nel browser solo con il si', che e' la risposta di Invio.
    from orologic_modules import rapporto_pgn

    aperti = []
    monkeypatch.setattr(finestra_ricerca.config, "apri_col_programma", aperti.append)
    monkeypatch.setattr(rapporto_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    piccolo = tmp_path / "piccolo.pgn"
    piccolo.write_text(ARCHIVIO, encoding="utf-8")
    p = prova(archivio_pgn.Ricerca(), str(piccolo))
    d = p.dialogo
    assert pompa(lambda: d.ricerca.archivio is not None and not d.in_corso())
    assert not d.pulsante_report.IsEnabled()
    d.report()
    assert p.suoni == ["no"] and p.domande == []
    grande = tmp_path / "Grande.pgn"
    grande.write_text("\n\n".join(f'[Event "Prova"]\n[White "G{i}"]\n[Black "H{i}"]\n[Result "1-0"]\n\n1. e4 e5 1-0' for i in range(100)) + "\n", encoding="utf-8")
    d.carica("file", str(grande))
    assert pompa(lambda: d.ricerca.archivio is not None and len(d.ricerca.archivio) == 100 and not d.in_corso())
    assert d.pulsante_report.IsEnabled() and d.ricerca.sorgente == ("file", str(grande))
    p.risposta = False
    d.report()
    assert pompa(lambda: not d.in_corso() and p.domande)
    cartella = tmp_path / "txt"
    report = [nome for nome in os.listdir(cartella) if nome.endswith(".html")]
    assert len(report) == 1 and report[0].startswith("GRANDE Indice e statistiche - ")
    assert (cartella / "GRANDE PGNIndex.json").exists()
    percorso = str(cartella / report[0])
    assert p.domande == [f"Report salvato in {percorso}\nVuoi aprirlo nel browser?"] and p.predefiniti == [True]
    assert aperti == [] and "Report del PGN in corso..." in p.detti
    p.risposta = True
    d.report()
    assert pompa(lambda: not d.in_corso() and len(p.domande) == 2)
    assert len(aperti) == 1 and aperti[0].endswith(".html") and os.path.dirname(aperti[0]) == str(cartella)


@pytest.mark.parametrize("tasti", ["ds.", "DS.", "xdas.", "XDAS."])
def test_l_albero_nel_terminale_con_bloc_maiusc(monkeypatch, tasti):
    """Issue 104: le lettere maiuscole erano ignorate in silenzio."""
    games = [chess.pgn.read_game(io.StringIO(f"{mosse} *")) for mosse in ("1. e4 e5", "1. e4 c5", "1. e4 e6", "1. d4 d5", "1. d4 Nf6")]
    rimasti, salvati = list(tasti), []
    monkeypatch.setattr(pgn_search, "key", lambda *_argomenti, **_opzioni: rimasti.pop(0))
    monkeypatch.setattr(pgn_search, "_salva_pgn_filtrato", lambda _games, indici, _filtri: salvati.append(sorted(indici)))
    monkeypatch.setattr(pgn_search, "_avvia_analisi", lambda _game: pytest.fail("niente analisi"))
    pgn_search._albero_aperture(games, pgn_search.estrai_info(games), [0, 1, 2, 3, 4], {}, len(games))
    # d scende nella mossa piu' giocata; x cambia ramo, e a risale.
    assert salvati == [[0, 1, 2] if len(tasti) == 3 else [0, 1, 2, 3, 4]] and not rimasti
