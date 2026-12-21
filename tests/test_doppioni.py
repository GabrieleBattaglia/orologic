# Orologic, prove della chiave dei doppioni dell'archivio PGN (rilievo R24
# della revisione 2, 26 novembre 2026).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Due partite con le stesse mosse e le stesse intestazioni generiche, ma
una posizione di partenza o un turno diversi, non sono doppioni."""

import pytest

from orologic_modules import archivio_pgn

STUDIO = '[Event "Studi"]\n[White "?"]\n[Black "?"]\n[Date "????.??.??"]\n[Round "{turno}"]\n[Result "*"]\n{fen}\n1. Kd2 *\n\n'
FEN_UNO = '[SetUp "1"]\n[FEN "4k3/8/8/8/8/8/8/4K3 w - - 0 1"]'
FEN_DUE = '[SetUp "1"]\n[FEN "4k3/8/8/8/8/8/3P4/4K3 w - - 0 1"]'


def _doppioni(tmp_path, testo):
    file = tmp_path / "studi.pgn"
    file.write_text(testo, encoding="utf-8")
    archivio, _righe = archivio_pgn.carica("file", str(file))
    return archivio_pgn.cerca_i_doppioni(archivio)


def test_posizioni_di_partenza_diverse_non_sono_doppioni(tmp_path):
    testo = STUDIO.format(turno="1", fen=FEN_UNO) + STUDIO.format(turno="1", fen=FEN_DUE)
    assert _doppioni(tmp_path, testo) == {}


def test_turni_diversi_non_sono_doppioni(tmp_path):
    testo = STUDIO.format(turno="1", fen=FEN_UNO) + STUDIO.format(turno="2", fen=FEN_UNO)
    assert _doppioni(tmp_path, testo) == {}


def test_la_stessa_partita_due_volte_e_un_doppione(tmp_path):
    testo = STUDIO.format(turno="1", fen=FEN_UNO) * 2
    assert _doppioni(tmp_path, testo) == {1: 0}


# R26: le partite che non partono dalla scacchiera standard restano fuori.


def _archivio(tmp_path, testo):
    file = tmp_path / "varianti.pgn"
    file.write_text(testo, encoding="utf-8")
    archivio, _righe = archivio_pgn.carica("file", str(file))
    return archivio


def test_crazyhouse_e_fen_senza_setup_restano_fuori(tmp_path):
    crazyhouse = '[Event "Z"]\n[Variant "Crazyhouse"]\n[Result "*"]\n\n1. e4 d5 2. exd5 Qxd5 3. Nc3 Qa5 4. P@d4 *\n\n'
    senza_setup = '[Event "F"]\n[FEN "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"]\n[Result "*"]\n\n1. Kd2 *\n\n'
    normale = '[Event "N"]\n[Result "*"]\n\n1. e4 e5 *\n\n'
    archivio = _archivio(tmp_path, crazyhouse + senza_setup + normale)
    assert [scheda.fuori for scheda in archivio.schede] == [True, True, False]


def test_la_continuazione_si_ferma_su_una_mossa_impossibile(tmp_path):
    import array

    import chess

    from orologic_modules import lettura_pgn

    archivio = _archivio(tmp_path, '[Event "N"]\n[Result "*"]\n\n1. e4 e5 *\n\n')
    # e4, e5, e poi una mossa da una casa vuota.
    mosse = array.array("H", [lettura_pgn.codice(chess.Move.from_uci(u)) for u in ("e2e4", "e7e5", "d3d4")])
    assert archivio.continuazione(chess.Board(), mosse, 0) == "1. e4 e5"
    voce = archivio_pgn.voce_del_ramo(archivio, chess.Board(), chess.Move.from_uci("d3d4"), [0], [], 1, {})
    assert "d3d4" in voce


# R27: la rilettura delle partite cambiate.


def _molte(tmp_path, quante):
    testo = "".join(f'[Event "E{n}"]\n[White "B{n}"]\n[Black "N{n}"]\n[Result "*"]\n\n1. e4 e5 2. Nf3 *\n\n' for n in range(quante))
    return _archivio(tmp_path, testo)


def test_la_rilettura_tiene_le_posizioni(tmp_path):
    archivio = _molte(tmp_path, 300)
    cambi = {n: archivio.testo_della_partita(n).replace(f'[Event "E{n}"]', f'[Event "Nuovo {n}"]') for n in range(0, 300, 3)}
    nuovo = archivio_pgn.riscritto(archivio, cambi, tolte={1})
    assert len(nuovo) == 299
    for inizio, fine, indice in nuovo.pezzi:
        if indice is not None:
            assert (nuovo.schede[indice].inizio, nuovo.schede[indice].fine) == (inizio, fine)
    assert nuovo.info[0]["Event"] == "Nuovo 0" and nuovo.info[2]["Event"] == "Nuovo 3"
    assert nuovo.testo_della_partita(2).startswith('[Event "Nuovo 3"]')


def test_la_rilettura_si_ferma(tmp_path):
    archivio = _molte(tmp_path, 50)
    cambi = {n: archivio.testo_della_partita(n) for n in range(50)}
    nuovo, righe = archivio_pgn.applica_le_modifiche(archivio, cambi, fermato=lambda: True)
    assert nuovo is None and righe == ["Modifiche annullate: l'archivio resta com'era."]


# R69: il giocatore principale; R70: il Result dal segno in fondo.


def test_il_giocatore_principale_degli_archivi_piccoli():
    from orologic_modules import pgn_search

    trova = pgn_search._trova_giocatore_comune
    assert trova([{"White": "Rossi", "Black": "Bianchi"}]) is None
    assert trova([{"White": "?", "Black": "?"}] * 3) is None
    partite = [{"White": "Gabry", "Black": f"N{n}"} for n in range(9)] + [{"White": "X", "Black": "Y"}]
    assert trova(partite) == "Gabry"
    assert trova([{"White": "Gabry", "Black": "A"}, {"White": "B", "Black": "Gabry"}]) == "Gabry"


def test_ripara_prende_il_result_dal_segno_in_fondo(tmp_path):
    testo = '[Event "E"]\n[Site "S"]\n[Date "2024.01.01"]\n[Round "1"]\n[White "A"]\n[Black "B"]\n\n1. e4 e5 1-0\n\n'
    archivio = _archivio(tmp_path, testo)
    assert "Result" in archivio.schede[0].problemi["intestazioni"]
    cambi, _tolte, _conti = archivio_pgn.ripara(archivio, [0], {"intestazioni"})
    assert '[Result "1-0"]' in cambi[0]


def test_un_errore_di_rete_a_meta_tiene_le_partite_arrivate(monkeypatch):
    """R64: un errore di rete a meta' scaricamento buttava tutti i blocchi
    arrivati, mentre Esc li teneva."""
    import contextlib
    import http.client

    from orologic_modules import pgn_search

    class Risposta:
        def __init__(self):
            self.blocchi = [b'[Event "A"]\n[Result "*"]\n\n1. e4 *\n\n']

        def read(self, _quanto):
            if self.blocchi:
                return self.blocchi.pop()
            raise http.client.IncompleteRead(b"")

    monkeypatch.setattr(pgn_search, "_apri_indirizzo", lambda indirizzo: contextlib.nullcontext(Risposta()))
    righe = []
    dati = archivio_pgn._scarica("https://lichess.org/x.pgn", righe)
    assert dati.startswith(b'[Event "A"]')
    assert righe[-1].startswith("Scaricamento interrotto dalla rete")


# R104: il terminale della ricerca PGN.


def test_il_terminale_legge_un_archivio_latin1_e_non_sovrascrive(tmp_path, monkeypatch):
    import chess.pgn

    from orologic_modules import config, pgn_search

    file = tmp_path / "latino.pgn"
    file.write_bytes('[Event "Città"]\n[White "Müller"]\n[Black "B"]\n[Result "*"]\n\n1. e4 *\n\n'.encode("latin-1"))
    monkeypatch.setattr(pgn_search.pyperclip, "paste", lambda: str(file))
    partite = pgn_search._carica_archivio()
    assert partite and partite[0].headers["White"] == "Müller"
    # Il salvataggio va nella cartella pgn di Orologic, e chiede prima di
    # sostituire un file che c'e'.
    monkeypatch.setattr(config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    monkeypatch.setattr(pgn_search, "dgt", lambda *a, **k: "filtrato")
    domande = []
    monkeypatch.setattr(pgn_search, "enter_escape", lambda testo: domande.append(testo) or False)
    (tmp_path / "pgn").mkdir()
    (tmp_path / "pgn" / "filtrato.pgn").write_text("vecchio", encoding="utf-8")
    pgn_search._salva_pgn_filtrato([chess.pgn.Game()], [0], {"White": "Müller"})
    assert (tmp_path / "pgn" / "filtrato.pgn").read_text(encoding="utf-8") == "vecchio"
    assert domande and "c'e' gia'" in domande[-1]


def test_i_doppioni_con_la_copia_lunga_dopo_si_cercano_in_una_passata():
    """R152: quando la copia piu' lunga di una partita arrivava dopo, si
    scorreva tutto il dizionario dei doppioni, e il tempo cresceva col
    quadrato: 11 secondi per 20000 coppie, minuti per un archivio unito alla
    sua copia annotata. Ora gli indici si raccolgono per chiave, e il piu'
    lungo si sceglie alla fine; a parita' resta il primo."""
    import array
    import time
    import types

    coppie = 20000
    schede, info = [], []
    for numero in range(2 * coppie):
        partita = numero % coppie
        lunga = numero >= coppie
        schede.append(types.SimpleNamespace(mosse=array.array("H", [partita % 65536, partita // 65536]), fuori=False, problemi=None, inizio=0, fine=200 if lunga else 100))
        info.append({"White": "A", "Black": "B", "Event": "E", "Date": "?", "Result": "*"})
    # Una terza copia lunga quanto la seconda: resta la seconda, la prima
    # delle piu' lunghe.
    schede.append(types.SimpleNamespace(mosse=array.array("H", [0, 0]), fuori=False, problemi=None, inizio=0, fine=200))
    info.append(dict(info[0]))

    class Archivio:
        def __init__(self):
            self.schede, self.info = schede, info

        def __len__(self):
            return len(self.schede)

    inizio = time.perf_counter()
    doppioni = archivio_pgn.cerca_i_doppioni(Archivio())
    durata = time.perf_counter() - inizio
    attesi = {numero: numero + coppie for numero in range(coppie)}
    attesi[2 * coppie] = coppie
    assert doppioni == attesi
    assert durata < 3, durata


def test_il_segno_del_risultato_non_taglia_il_commento_che_lo_segue():
    """R161: mettendo il segno del risultato, Ripara tagliava il commento
    scritto dopo il segno di prima: col commento coperto da spazi il segno
    arrivava fino in fondo, e la sostituzione toglieva tutto."""
    testo = '[Result "*"]\n\n1. e4 e5 * {la fine vera}\n'
    assert archivio_pgn.metti_il_segno(testo, "1-0") == '[Result "*"]\n\n1. e4 e5 1-0 {la fine vera}\n'


def test_due_copie_identiche_con_una_mossa_illeggibile_sono_doppie(tmp_path):
    """R161: dopo R138 una partita con una mossa illeggibile non si
    confrontava piu', e due sue copie identiche non erano doppie. Ora si
    confrontano testo per testo; due partite diverse dopo la mossa
    illeggibile restano due."""
    partita = '[Event "E"]\n[Site "?"]\n[Date "2024.01.01"]\n[Round "1"]\n[White "A"]\n[Black "B"]\n[Result "*"]\n\n1. e4 e5 2. Ke3 Nc6 {seguito} *\n\n'
    diversa = partita.replace("{seguito}", "{un altro seguito}")
    archivio = _archivio(tmp_path, partita + partita + diversa)
    assert all("mosse" in (scheda.problemi or {}) for scheda in archivio.schede)
    assert archivio_pgn.cerca_i_doppioni(archivio) == {1: 0}


# Revisioni della 9.14.8: dalla 9.14.14 una Variant scritta male si legge
# come quella scritta bene, e fra le due copie Ripara sui doppioni teneva a
# volte quella rotta, a volte toglieva quella annotata, secondo gli a capo
# intorno alla partita. Ora non sono doppie, come fino alla 9.14.13.
CON_LA_VARIANT = '[Event "E"]\n[Site "?"]\n[Date "2026.12.21"]\n[Round "1"]\n[White "A"]\n[Black "B"]\n[Result "*"]\n{variante}\n1. e4 e5 2. Nf3 Nc6 *\n\n'
ANNOTATE = "1. e4 {Bene} e5 2. Nf3 Nc6"


def _con(variante, mosse=None):
    """La partita con la riga della Variant, o senza, e sempre la riga
    vuota prima delle mosse, come nei file veri."""
    testo = CON_LA_VARIANT.format(variante=f"{variante}\n" if variante else "")
    return testo if mosse is None else testo.replace("1. e4 e5 2. Nf3 Nc6", mosse)


@pytest.mark.parametrize(
    ("bene", "male"),
    [
        ('[Variant "Standard"]', '[Variant "Standard "]'),
        ("", '[Variant ""]'),
        ("", '[Variant " "]'),
        ("", '[Variant "Standard "]'),
        ("", '[Variant " Chess"]'),
        ('[Variant "Standard"]', '[Variant ""]'),
        ('[Variant "Atomic"]', '[Variant " Atomic "]'),
    ],
)
@pytest.mark.parametrize("annotata", [None, "bene", "male"])
@pytest.mark.parametrize("fondo", ["\n\n", "\n", "\n\n\n"])
def test_la_copia_con_la_variant_scritta_male_non_e_doppia(tmp_path, bene, male, annotata, fondo):
    """In tutti e due gli ordini, con una copia annotata o nessuna, e con il
    file chiuso da uno, due o tre a capo: Ripara non toglie niente."""
    for copie in ([(bene, "bene"), (male, "male")], [(male, "male"), (bene, "bene")]):
        testo = "".join(_con(variante, ANNOTATE if annotata == quale else None) for variante, quale in copie)
        assert _doppioni(tmp_path, testo.rstrip("\n") + fondo) == {}


def test_la_variant_scritta_male_negli_appunti_non_e_doppia(tmp_path):
    """Dagli appunti carica chiude il testo con un solo a capo."""
    testo = _con('[Variant "Standard "]') + _con("")
    archivio, _righe = archivio_pgn.carica("appunti", testo.rstrip("\n"))
    assert len(archivio) == 2 and archivio_pgn.cerca_i_doppioni(archivio) == {}


@pytest.mark.parametrize("male", ['[Variant "Standard "]', '[Variant ""]', '[Variant " Atomic "]'])
def test_le_copie_con_la_variant_scritta_male_sono_doppie_fra_loro(tmp_path, male):
    """Due copie con la Variant scritta male restano doppie, e resta la piu'
    annotata, poi la prima, come per tutte le altre."""
    assert _doppioni(tmp_path, _con(male) * 2) == {1: 0}
    assert _doppioni(tmp_path, _con(male) + _con(male, ANNOTATE)) == {0: 1}
    assert _doppioni(tmp_path, _con(male, ANNOTATE) + _con(male)) == {1: 0}


def test_le_copie_scritte_male_di_varianti_diverse_non_sono_doppie(tmp_path):
    """Nella chiave c'e' il nome ripulito: Atomic e Crazyhouse scritte male
    non sono doppie, due Atomic scritte male in modi diversi si'."""
    assert _doppioni(tmp_path, _con('[Variant " Atomic "]') + _con('[Variant " Crazyhouse "]')) == {}
    assert _doppioni(tmp_path, _con('[Variant " Atomic "]') + _con('[Variant "Crazyhouse "]')) == {}
    assert _doppioni(tmp_path, _con('[Variant " Atomic "]') + _con('[Variant "Atomic "]')) == {1: 0}
    # Le maiuscole non contano, come fra le copie scritte bene.
    assert _doppioni(tmp_path, _con('[Variant "Atomic "]') + _con('[Variant " atomic"]')) == {1: 0}
    assert _doppioni(tmp_path, _con('[Variant "Standard "]') + _con('[Variant "standard "]')) == {1: 0}


def test_la_variant_conta_come_la_legge_python_chess(tmp_path):
    """La Variant scritta male si riconosce dalla lettura, non da una riga
    del testo: un'altra intestazione sulla stessa riga, due righe Variant
    con l'ultima rotta, che python-chess tiene, e una riga [Variant ""]
    dentro un commento, che non e' un'intestazione."""
    stessa_riga = _con("").replace('[Result "*"]\n', '[Result "*"] [Variant "Standard "]\n')
    due_righe = _con('[Variant "Standard"]\n[Variant "Standard "]')
    assert _doppioni(tmp_path, _con("") + stessa_riga) == {}
    assert _doppioni(tmp_path, _con("") + due_righe) == {}
    nel_commento = _con("", '1. e4 {\n[Variant ""]\n} e5 2. Nf3 Nc6')
    assert _doppioni(tmp_path, _con("") + nel_commento) == {0: 1}
    assert _doppioni(tmp_path, nel_commento + _con("")) == {1: 0}


@pytest.mark.parametrize(("prima", "seconda", "attesi"), [("", '[Variant "Standard"]', {0: 1}), ('[Variant "Standard"]', "", {1: 0}), ('[Variant "Chess960"]', '[Variant "chess960"]', {1: 0})])
def test_fra_i_doppioni_scritti_bene_resta_la_regola_di_sempre(tmp_path, prima, seconda, attesi):
    """Senza Variant scritte male resta la copia piu' lunga, a parita' la
    prima: com'era prima della 9.14.15."""
    assert _doppioni(tmp_path, _con(prima) + _con(seconda)) == attesi
