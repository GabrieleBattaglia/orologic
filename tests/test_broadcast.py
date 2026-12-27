# Orologic, prove del Broadcast in locale.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Broadcast in locale, issue 84, parte B: le cadenze dal tag TimeControl
con la regola FIDE, i file zstd a piu' frame letti in flusso, i commenti
tolti, i conteggi, l'elenco e le impronte, lo scaricamento nel file
provvisorio, la ricetta con la stima e l'estrazione, la finestra e il giro
del nucleo. Issue 97: le quattro cadenze della ricetta, e i mesi contati
prima che si ricontano dai file. Su file fatti al volo: la rete vera e il
catalogo vero non si toccano."""

import hashlib
import itertools
import json
import os
import threading

import pytest
import wx
from compression import zstd
from conftest import pompa

from orologic_modules import broadcast, finestra_broadcast


def _partita(bianco, nero, elo_bianco=2400, elo_nero=2350, tempo=None, variante="Standard", commenti=True):
    righe = [f'[Event "Torneo {bianco}"]', f'[White "{bianco}"]', f'[Black "{nero}"]', '[Result "1-0"]']
    if elo_bianco:
        righe.append(f'[WhiteElo "{elo_bianco}"]')
    if elo_nero:
        righe.append(f'[BlackElo "{elo_nero}"]')
    if tempo:
        righe.append(f'[TimeControl "{tempo}"]')
    righe.append(f'[Variant "{variante}"]')
    if commenti:
        mosse = "1. e4 { [%eval 0.3] [%clk 1:30:00] } 1... e5 { [%clk 1:30:00] } 2. Nf3 1-0"
    else:
        mosse = "1. e4 e5 2. Nf3 1-0"
    return "\n".join(righe) + "\n\n" + mosse + "\n"


PARTITE = [
    _partita("Classico", "Uno", tempo="90+30"),
    _partita("Lampo", "Due", tempo="180+2"),
    _partita("Debole", "Tre", elo_nero=2100),
    _partita("SenzaElo", "Quattro", elo_nero=None),
    _partita("Scacchi960", "Cinque", variante="Chess960"),
    _partita("Rapido", "Sei", elo_bianco=2700, elo_nero=2650, tempo="600+5"),
]


# Coi due sopra i 2300 anche una partita che non dichiara la cadenza e una
# che la scrive in un modo che non si legge.
PARTITE_DI_OGNI_CADENZA = [
    *PARTITE,
    _partita("Muto", "Sette"),
    _partita("Oscuro", "Otto", tempo="rapid"),
]


def _mese(cartella, mese, partite=PARTITE):
    """Un mese compresso in due frame, come quelli di Lichess."""
    testo = "\n".join(partite).encode("utf-8")
    meta = len(testo) // 2
    dati = zstd.compress(testo[:meta]) + zstd.compress(testo[meta:])
    nome = f"lichess_db_broadcast_{mese}.pgn.zst"
    percorso = os.path.join(cartella, nome)
    with open(percorso, "wb") as file:
        file.write(dati)
    return percorso, nome, hashlib.sha256(dati).hexdigest()


def _catalogo(tmp_path, monkeypatch, partite=PARTITE):
    """Un catalogo di due mesi, 2024-05 e 2025-01, con lo stato."""
    dove = str(tmp_path / "broadcast")
    os.makedirs(dove)
    monkeypatch.setattr(broadcast, "cartella", lambda: dove)
    monkeypatch.setattr(broadcast, "cartella_dei_pgn", lambda: str(tmp_path / "pgn"))
    stato = {"mesi": {}}
    for mese in ("2024-05", "2025-01"):
        percorso, nome, impronta = _mese(dove, mese, partite)
        stato["mesi"][mese] = {"file": nome, "sha256": impronta, "byte": os.path.getsize(percorso), **broadcast.conta(percorso)}
    broadcast.salva_lo_stato(stato, dove)
    return dove


@pytest.fixture
def catalogo(tmp_path, monkeypatch):
    return _catalogo(tmp_path, monkeypatch)


@pytest.fixture
def catalogo_di_ogni_cadenza(tmp_path, monkeypatch):
    return _catalogo(tmp_path, monkeypatch, PARTITE_DI_OGNI_CADENZA)


def _conteggi_di_prima(dove, mesi=("2024-05", "2025-01")):
    """Lo stato come lo scriveva la 9.26.0: per fascia una lista, partite,
    lampo, byte coi commenti e byte senza, lampo escluse."""
    stato = broadcast.carica_lo_stato(dove)
    for mese in mesi:
        voce = stato["mesi"][mese]
        del voce["forma"]
        voce["fasce"] = {"2100": [1, 0, 300, 200], "2300": [2, 1, 300, 200], "2600": [1, 0, 300, 200]}
    broadcast.salva_lo_stato(stato, dove)


# Le cadenze.


@pytest.mark.parametrize(("tempo", "attesa"), [
    ("600+5", "rapida"),
    ("180+2", "lampo"),
    ("300", "lampo"),
    ("90+30", "classica"),
    ("5400+30", "classica"),
    ("40/5400+30:1800+30", "classica"),
    ("3 mins +2 secs increment", "lampo"),
    ("15 min + 10 sec", "rapida"),
    ("25+5", "rapida"),
    ("10", "lampo"),
    ("G/90", "classica"),
    ("-", None),
    ("?", None),
    ("", None),
    (None, None),
    ("rapid", None),
])
def test_cadenza_con_la_regola_fide(tempo, attesa):
    assert broadcast.cadenza(tempo) == attesa


def test_minuti_della_cadenza():
    assert broadcast.minuti_della_cadenza("600+5") == 15
    assert broadcast.minuti_della_cadenza("90+30") == 120
    assert broadcast.minuti_della_cadenza("3 mins +2 secs increment") == 5


# Il flusso.


def test_partite_del_mese_a_piu_frame_e_a_pezzi_piccoli(tmp_path, monkeypatch):
    percorso, _nome, _impronta = _mese(str(tmp_path), "2024-05")
    monkeypatch.setattr(broadcast, "BLOCCO", 7)
    partite = list(broadcast.partite_del_mese(percorso))
    assert [broadcast.intestazioni(p)["White"] for p in partite] == ["Classico", "Lampo", "Debole", "SenzaElo", "Scacchi960", "Rapido"]
    assert all(p.startswith('[Event "Torneo ') and p.endswith("1-0") for p in partite)
    # La fermata non legge oltre.
    assert list(broadcast.partite_del_mese(percorso, fermato=lambda: True)) == []


def test_intestazioni_elo_e_senza_commenti():
    partita = PARTITE[0].strip()
    campi = broadcast.intestazioni(partita)
    assert campi["WhiteElo"] == "2400" and campi["TimeControl"] == "90+30"
    assert broadcast.elo("2400") == 2400 and broadcast.elo("?") is None and broadcast.elo("0") is None
    pulita = broadcast.senza_commenti(partita)
    assert pulita.endswith("\n\n1. e4 e5 2. Nf3 1-0\n")
    assert "{" not in pulita and pulita.startswith('[Event "Torneo Classico"]')


def test_conta(tmp_path):
    percorso, _nome, _impronta = _mese(str(tmp_path), "2024-05")
    conteggi = broadcast.conta(percorso)
    assert conteggi["partite"] == 6 and broadcast.contato(conteggi)
    fasce = conteggi["fasce"]
    # Fuori: la partita senza Elo e quella di Chess960.
    assert {fascia: {scelta: conto[0] for scelta, conto in conti.items()} for fascia, conti in fasce.items()} == {
        "2100": {"senza": 1}, "2300": {"classica": 1, "lampo": 1}, "2600": {"rapida": 1}}
    # I byte ci sono anche per le lampo.
    assert all(con > senza > 0 for conti in fasce.values() for _n, con, senza in conti.values())


# Il catalogo.


def test_leggi_l_elenco_senza_token():
    chiesti = []
    impronta = "a" * 64

    def leggi(indirizzo, **opzioni):
        chiesti.append((indirizzo, opzioni))
        if indirizzo.endswith("list.txt"):
            return (f"{broadcast.BASE}lichess_db_broadcast_2025-01.pgn.zst\n{broadcast.BASE}lichess_db_broadcast_2024-12.pgn.zst\n"
                    "https://altro.example/lichess_db_broadcast_2024-11.pgn.zst\n"), None
        return f"{impronta}  lichess_db_broadcast_2025-01.pgn.zst\nrovinata lichess_db_broadcast_2024-12.pgn.zst\n", None

    mesi, errore = broadcast.leggi_l_elenco(leggi)
    assert errore is None
    assert mesi == {"2025-01": (f"{broadcast.BASE}lichess_db_broadcast_2025-01.pgn.zst", impronta)}
    assert [indirizzo for indirizzo, _o in chiesti] == [broadcast.ELENCO, broadcast.IMPRONTE]
    assert all(not opzioni for _i, opzioni in chiesti)
    assert broadcast.leggi_l_elenco(lambda _i: (None, "Server non raggiungibile."))[1] == "Server non raggiungibile."
    assert broadcast.leggi_l_elenco(lambda _i: ("", None))[0] is None


def test_da_scaricare(catalogo):
    stato = broadcast.carica_lo_stato()
    impronta = stato["mesi"]["2024-05"]["sha256"]
    elenco = {"2024-05": ("x", impronta), "2025-01": ("y", "cambiata"), "2025-02": ("z", "nuova")}
    assert broadcast.da_scaricare(elenco, stato) == ["2025-01", "2025-02"]
    os.remove(os.path.join(catalogo, stato["mesi"]["2024-05"]["file"]))
    assert broadcast.da_scaricare(elenco, stato) == ["2024-05", "2025-01", "2025-02"]


def test_lo_stato_rovinato_e_vuoto(tmp_path):
    with open(tmp_path / broadcast.FILE_DELLO_STATO, "w", encoding="utf-8") as file:
        file.write("{rotto")
    assert broadcast.carica_lo_stato(str(tmp_path)) == {"mesi": {}}
    assert broadcast.carica_lo_stato(str(tmp_path / "manca")) == {"mesi": {}}


class _Esito:
    def __init__(self, motivo=None, arrivati=0):
        self.motivo = motivo
        self.arrivati = arrivati

    def __bool__(self):
        return self.motivo is None


def _scarica_finto(dati, motivo=None):
    chiamate = []

    def scarica(indirizzo, destinazione, **opzioni):
        chiamate.append((indirizzo, destinazione, opzioni))
        with open(destinazione, "wb") as file:
            file.write(dati)
        return _Esito(motivo, len(dati))

    return scarica, chiamate


def test_scarica_il_mese_controlla_l_impronta(tmp_path, monkeypatch):
    sorgente, nome, impronta = _mese(str(tmp_path), "2025-03")
    with open(sorgente, "rb") as file:
        dati = file.read()
    os.remove(sorgente)
    dove = str(tmp_path / "catalogo")
    scarica, chiamate = _scarica_finto(dati)
    monkeypatch.setattr(broadcast, "scarica", scarica)
    voce, errore = broadcast.scarica_il_mese("2025-03", broadcast.BASE + nome, "b" * 64, dove)
    assert voce is None and "impronta" in errore
    assert os.listdir(dove) == []
    voce, errore = broadcast.scarica_il_mese("2025-03", broadcast.BASE + nome, impronta, dove)
    assert errore is None
    assert voce["file"] == nome and voce["sha256"] == impronta and voce["partite"] == 6 and voce["byte"] == len(dati)
    assert os.listdir(dove) == [nome]
    # Nel provvisorio, e senza token.
    assert chiamate[0][1].endswith(".parziale")
    assert "Authorization" not in chiamate[0][2]["intestazioni"]
    scarica, _chiamate = _scarica_finto(b"", motivo="fermato")
    monkeypatch.setattr(broadcast, "scarica", scarica)
    assert broadcast.scarica_il_mese("2025-04", broadcast.BASE + "x.pgn.zst", impronta, dove) == (None, None)
    scarica, _chiamate = _scarica_finto(b"", motivo="rete")
    monkeypatch.setattr(broadcast, "scarica", scarica)
    assert "non e' arrivato intero" in broadcast.scarica_il_mese("2025-04", broadcast.BASE + "x.pgn.zst", impronta, dove)[1]
    assert os.listdir(dove) == [nome]


def test_aggiorna_salva_dopo_ogni_mese(catalogo, tmp_path, monkeypatch):
    sorgente, nome, impronta = _mese(str(tmp_path), "2025-02")
    with open(sorgente, "rb") as file:
        dati = file.read()
    scarica, _chiamate = _scarica_finto(dati)
    monkeypatch.setattr(broadcast, "scarica", scarica)
    elenco = {"2025-02": (broadcast.BASE + nome, impronta), "2025-03": (broadcast.BASE + "altro.pgn.zst", "c" * 64)}
    passi = []
    fatti, errore = broadcast.aggiorna(["2025-02", "2025-03"], elenco, avanzamento=lambda *a: passi.append(a))
    assert fatti == 1 and "impronta" in errore
    # All'inizio di ogni mese, anche se scende in un attimo.
    assert passi == [("2025-02", 1, 2, 0, None), ("2025-03", 2, 2, 0, None)]
    assert broadcast.mesi_presenti(broadcast.carica_lo_stato()) == ["2024-05", "2025-01", "2025-02"]
    assert broadcast.aggiorna(["2025-03"], elenco, fermato=lambda: True) == (0, None)


# La ricetta.


def test_ricetta_passa():
    ricetta = broadcast.Ricetta()
    campi = [broadcast.intestazioni(p) for p in PARTITE]
    assert [ricetta.passa(c) for c in campi] == [True, False, False, False, False, True]
    assert [broadcast.Ricetta(cadenze=broadcast.CADENZE).passa(c) for c in campi] == [True, True, False, False, False, True]
    assert [broadcast.Ricetta(soglia=2600).passa(c) for c in campi] == [False, False, False, False, False, True]


@pytest.mark.parametrize(("scelte", "passano"), [
    (("classica",), ["Classico"]),
    (("rapida",), ["Rapido"]),
    (("lampo",), ["Lampo"]),
    (("senza",), ["Muto", "Oscuro"]),
    (("classica", "rapida"), ["Classico", "Rapido"]),
    (broadcast.CADENZE_PREIMPOSTATE, ["Classico", "Rapido", "Muto", "Oscuro"]),
    (broadcast.CADENZE, ["Classico", "Lampo", "Rapido", "Muto", "Oscuro"]),
    ((), []),
])
def test_ogni_cadenza_ha_la_sua_scelta(scelte, passano):
    ricetta = broadcast.Ricetta(cadenze=scelte)
    campi = [broadcast.intestazioni(p) for p in PARTITE_DI_OGNI_CADENZA]
    assert [c["White"] for c in campi if ricetta.passa(c)] == passano


def _combinazioni():
    """Le quindici scelte possibili di almeno una cadenza."""
    return [scelte for quante in range(1, 5) for scelte in itertools.combinations(broadcast.CADENZE, quante)]


def test_la_stima_e_l_estrazione_vanno_d_accordo_per_ogni_scelta(catalogo_di_ogni_cadenza):
    stato = broadcast.carica_lo_stato()
    for scelte in _combinazioni():
        for togli_commenti in (True, False):
            ricetta = broadcast.Ricetta(cadenze=scelte, togli_commenti=togli_commenti)
            partite, byte, mancano = broadcast.stima(ricetta, stato)
            percorso, scritte, _fermata = broadcast.estrai(ricetta)
            assert (partite, mancano) == (scritte, 0), scelte
            # Senza a capo in fondo a ogni partita: uno o due byte di scarto.
            assert abs(os.path.getsize(percorso) - byte) <= 2 * partite, scelte


def test_il_nome_del_file_dice_le_cadenze(catalogo):
    stato = broadcast.carica_lo_stato()

    def nome(*scelte, **opzioni):
        return broadcast.nome_del_file(broadcast.Ricetta(cadenze=scelte, **opzioni), stato)

    # Le due ricette di prima tengono il nome: i file estratti valgono ancora.
    assert nome(*broadcast.CADENZE_PREIMPOSTATE) == "Broadcast 2300 2024-2025.pgn"
    assert nome(*broadcast.CADENZE) == "Broadcast 2300 2024-2025 con lampo.pgn"
    assert nome("classica") == "Broadcast 2300 2024-2025 solo classiche.pgn"
    assert nome("rapida", "classica") == "Broadcast 2300 2024-2025 solo classiche e rapide.pgn"
    assert nome("rapida", "lampo", "senza", soglia=2500) == "Broadcast 2500 2024-2025 solo rapide, lampo e senza cadenza.pgn"
    assert nome("lampo", togli_commenti=False) == "Broadcast 2300 2024-2025 solo lampo con commenti.pgn"
    # Il ricordo dei file estratti va per nome: ogni scelta ha il suo.
    assert len({nome(*scelte) for scelte in _combinazioni()}) == 15


def test_senza_cadenze_non_si_estrae(catalogo, tmp_path):
    assert broadcast.estrai(broadcast.Ricetta(cadenze=())) == (None, 0, False)
    assert not (tmp_path / "pgn").exists()


# I mesi contati prima della issue 97.


def test_i_mesi_di_prima_si_ricontano_dai_file(catalogo, monkeypatch):
    nuovo = broadcast.carica_lo_stato()
    assert broadcast.da_ricontare(nuovo) == []
    _conteggi_di_prima(catalogo)
    stato = broadcast.carica_lo_stato()
    assert broadcast.da_ricontare(stato) == ["2024-05", "2025-01"]
    # I contatori leggono anche la forma di prima; la stima no, e lo dice.
    assert broadcast.contatori(stato) == broadcast.contatori(nuovo)
    assert broadcast.stima(broadcast.Ricetta(), stato) == (0, 0, 2)
    monkeypatch.setattr(broadcast, "scarica", lambda *_a, **_o: pytest.fail("il riconteggio non scarica"))
    passi = []
    assert broadcast.riconta(["2024-05", "2025-01"], avanzamento=lambda *a: passi.append(a)) == (2, [], None)
    assert passi == [("2024-05", 1, 2), ("2025-01", 2, 2)]
    # Come appena scaricati, impronta e peso compresi.
    assert broadcast.carica_lo_stato() == nuovo


def test_il_riconteggio_fermato_tiene_i_mesi_finiti(catalogo):
    _conteggi_di_prima(catalogo)
    # Fermato mentre conta il secondo mese.
    mesi = []
    fatti = broadcast.riconta(["2024-05", "2025-01"], avanzamento=lambda mese, *_resto: mesi.append(mese), fermato=lambda: len(mesi) == 2)
    assert fatti == (1, [], None)
    stato = broadcast.carica_lo_stato()
    assert broadcast.da_ricontare(stato) == ["2025-01"]
    partite, byte, mancano = broadcast.stima(broadcast.Ricetta(), stato)
    assert (partite, mancano) == (2, 1) and byte > 0
    # Un mese fuori dal periodo non manca.
    assert broadcast.stima(broadcast.Ricetta(all_anno=2024), stato)[2] == 0


def _rovina(dove, mese, troncato=False):
    """Rovina il file di un mese: tutto, o tagliato a meta', che il
    decompressore non se ne accorge. Restituisce com'era."""
    percorso = os.path.join(dove, broadcast.carica_lo_stato(dove)["mesi"][mese]["file"])
    with open(percorso, "rb") as file:
        dati = file.read()
    with open(percorso, "wb") as file:
        file.write(dati[: len(dati) // 2] if troncato else b"rovinato")
    return dati


@pytest.mark.parametrize("troncato", [False, True])
def test_un_mese_rovinato_si_segna_e_si_riscarica(catalogo, monkeypatch, troncato):
    _conteggi_di_prima(catalogo)
    prima = broadcast.carica_lo_stato()
    dati = _rovina(catalogo, "2024-05", troncato)
    assert broadcast.riconta(["2024-05", "2025-01"]) == (1, ["2024-05"], None)
    stato = broadcast.carica_lo_stato()
    # Coi conteggi di prima, che un pezzo di file avrebbe dimezzato.
    assert stato["mesi"]["2024-05"] == {**prima["mesi"]["2024-05"], "rovinato": True}
    # Non si riconta a ogni apertura, e si ripropone da scaricare.
    assert broadcast.da_ricontare(stato) == []
    elenco = {mese: (broadcast.BASE + voce["file"], voce["sha256"]) for mese, voce in stato["mesi"].items()}
    assert broadcast.da_scaricare(elenco, stato) == ["2024-05"]
    scarica, _chiamate = _scarica_finto(dati)
    monkeypatch.setattr(broadcast, "scarica", scarica)
    assert broadcast.aggiorna(["2024-05"], elenco) == (1, None)
    stato = broadcast.carica_lo_stato()
    assert broadcast.da_scaricare(elenco, stato) == []
    assert broadcast.stima(broadcast.Ricetta(), stato)[::2] == (4, 0)


def test_un_mese_occupato_non_ferma_gli_altri_e_si_riprova(catalogo, monkeypatch):
    """Un file tenuto da un altro programma non e' rovinato."""
    _conteggi_di_prima(catalogo)
    vera = broadcast.impronta

    def occupata(percorso):
        if "2024-05" in percorso:
            raise PermissionError("occupato")
        return vera(percorso)

    monkeypatch.setattr(broadcast, "impronta", occupata)
    assert broadcast.riconta(["2024-05", "2025-01"]) == (1, [], "occupato")
    assert broadcast.da_ricontare(broadcast.carica_lo_stato()) == ["2024-05"]


def test_lo_stato_tenuto_un_momento_da_un_altro_programma_si_scrive(catalogo, windows_rifiuta_una_volta):
    """Il riconteggio salva lo stato un'ottantina di volte di fila."""
    broadcast.salva_lo_stato({"mesi": {}}, catalogo)
    assert windows_rifiuta_una_volta == [os.path.join(catalogo, broadcast.FILE_DELLO_STATO + ".nuovo")]
    assert broadcast.carica_lo_stato() == {"mesi": {}}


def _seconda_scrittura_negata(monkeypatch):
    vera = broadcast.salva_lo_stato
    scritture = []

    def salva(stato, dove=None):
        scritture.append(dove)
        if len(scritture) == 2:
            raise OSError("disco pieno")
        vera(stato, dove)

    monkeypatch.setattr(broadcast, "salva_lo_stato", salva)


def test_se_lo_stato_non_si_scrive_il_conto_dei_mesi_e_vero(catalogo, monkeypatch):
    _conteggi_di_prima(catalogo)
    _seconda_scrittura_negata(monkeypatch)
    assert broadcast.riconta(["2024-05", "2025-01"]) == (1, [], "disco pieno")
    assert broadcast.da_ricontare(broadcast.carica_lo_stato()) == ["2025-01"]


def test_un_file_estratto_prima_vale_dopo_il_riconteggio(catalogo):
    ricette = [broadcast.Ricetta(), broadcast.Ricetta(cadenze=broadcast.CADENZE)]
    estratti = [broadcast.estrai(ricetta)[:2] for ricetta in ricette]
    _conteggi_di_prima(catalogo)
    broadcast.riconta(["2024-05", "2025-01"])
    stato = broadcast.carica_lo_stato()
    assert [broadcast.gia_estratto(ricetta, stato) for ricetta in ricette] == estratti


def test_stima_ed_estrazione(catalogo, tmp_path):
    stato = broadcast.carica_lo_stato()
    ricetta = broadcast.Ricetta()
    assert broadcast.stima(ricetta, stato)[0] == 4
    assert broadcast.stima(broadcast.Ricetta(cadenze=broadcast.CADENZE), stato)[0] == 6
    assert broadcast.stima(broadcast.Ricetta(dall_anno=2025), stato)[0] == 2
    assert broadcast.nome_del_file(ricetta, stato) == "Broadcast 2300 2024-2025.pgn"
    assert broadcast.nome_del_file(broadcast.Ricetta(dall_anno=2025, cadenze=broadcast.CADENZE, togli_commenti=False), stato) == "Broadcast 2300 2025 con lampo con commenti.pgn"
    passi = []
    percorso, scritte, fermata = broadcast.estrai(ricetta, avanzamento=lambda *a: passi.append(a))
    assert (scritte, fermata) == (4, False)
    assert percorso == str(tmp_path / "pgn" / "Broadcast 2300 2024-2025.pgn")
    with open(percorso, encoding="utf-8") as file:
        testo = file.read()
    assert testo.count("[Event ") == 4 and "{" not in testo
    stima_byte = broadcast.stima(ricetta, stato)[1]
    assert abs(len(testo.encode("utf-8")) - stima_byte) <= 4
    assert passi[0] == ("2024-05", 1, 2, 0) and passi[1] == ("2025-01", 2, 2, 2)
    # Coi commenti restano.
    percorso, _scritte, _fermata = broadcast.estrai(broadcast.Ricetta(togli_commenti=False))
    with open(percorso, encoding="utf-8") as file:
        assert "[%clk" in file.read()
    # Fermata dopo il primo mese: le partite scritte restano.
    percorso, scritte, fermata = broadcast.estrai(broadcast.Ricetta(soglia=2600), fermato=lambda: True)
    assert percorso is None and scritte == 0 and fermata
    assert broadcast.estrai(broadcast.Ricetta(dall_anno=2030)) == (None, 0, False)


def test_il_file_gia_estratto_si_riusa(catalogo, tmp_path):
    ricetta = broadcast.Ricetta()
    assert broadcast.gia_estratto(ricetta, broadcast.carica_lo_stato()) is None
    percorso, scritte, _fermata = broadcast.estrai(ricetta)
    stato = broadcast.carica_lo_stato()
    assert broadcast.gia_estratto(ricetta, stato) == (percorso, scritte)
    # Un'altra ricetta ha il suo file e il suo ricordo.
    assert broadcast.gia_estratto(broadcast.Ricetta(soglia=2600), stato) is None
    # Un file toccato a mano non vale piu'.
    with open(percorso, "a", encoding="utf-8") as file:
        file.write("\n")
    assert broadcast.gia_estratto(ricetta, stato) is None
    broadcast.estrai(ricetta)
    stato = broadcast.carica_lo_stato()
    assert broadcast.gia_estratto(ricetta, stato) is not None
    # Un mese del periodo cambiato su Lichess, e riscaricato: si rifa'.
    stato["mesi"]["2025-01"]["sha256"] = "d" * 64
    assert broadcast.gia_estratto(ricetta, stato) is None
    # Un mese fuori dal periodo non conta.
    assert broadcast.gia_estratto(broadcast.Ricetta(all_anno=2024), stato) is None
    broadcast.estrai(broadcast.Ricetta(all_anno=2024))
    stato = broadcast.carica_lo_stato()
    stato["mesi"]["2025-01"]["sha256"] = "d" * 64
    assert broadcast.gia_estratto(broadcast.Ricetta(all_anno=2024), stato) is not None
    # Un'estrazione fermata a meta' non si riusa.
    broadcast.estrai(ricetta, fermato=lambda: True)
    assert broadcast.gia_estratto(ricetta, broadcast.carica_lo_stato()) is None
    # Un file sparito, nemmeno.
    broadcast.estrai(ricetta)
    os.remove(percorso)
    assert broadcast.gia_estratto(ricetta, broadcast.carica_lo_stato()) is None


def test_contatori_e_righe(catalogo):
    stato = broadcast.carica_lo_stato()
    per_anno, per_soglia = broadcast.contatori(stato)
    assert per_anno == {"2024": 6, "2025": 6}
    assert per_soglia == {2200: 6, 2300: 6, 2400: 2, 2500: 2, 2600: 2}
    righe = broadcast.righe_del_catalogo(stato)
    assert righe[0].startswith("Catalogo locale: 2 mesi, da 2024-05 a 2025-01, 12 partite, ")
    assert righe[1] == "Partite per anno: 2024 6, 2025 6."
    assert righe[2] == "Coi due giocatori almeno a: 2200 6, 2300 6, 2400 2, 2500 2, 2600 2."
    assert broadcast.righe_del_catalogo({"mesi": {}}) == ["Il catalogo locale e' vuoto: scarica i mesi da Lichess."]
    assert broadcast.mesi_detti(1) == "1 mese" and broadcast.mb(0) == "0 MB" and broadcast.mb(1_600_000) == "2 MB"


# La finestra.


class Prova:
    def __init__(self, monkeypatch, stato=None):
        self.suoni = []
        self.bip = []
        self.detti = []
        self.avvisi = []
        self.domande = []
        self.risposta = True
        monkeypatch.setattr(finestra_broadcast, "suona", self.suoni.append)
        monkeypatch.setattr(finestra_broadcast, "bip", self.bip.append)
        self.stato = stato or broadcast.Stato(elenco={}, byte_da_scaricare={})
        self.dialogo = finestra_broadcast.FinestraBroadcast(None, self.stato, self._conferma, lambda _g, t: self.avvisi.append(t), self.detti.extend)
        self.dialogo.Show()

    def _conferma(self, _genitore, testo, si=False):
        self.domande.append((testo, si))
        return self.risposta

    def chiudi(self):
        if self.dialogo:
            self.dialogo.Destroy()
        pompa(lambda: False, 0.05)


@pytest.fixture
def aperta(app, monkeypatch, catalogo):
    aperte = []

    def apri(**opzioni):
        prova = Prova(monkeypatch, **opzioni)
        aperte.append(prova)
        return prova

    yield apri
    for prova in reversed(aperte):
        prova.chiudi()


def test_la_finestra_dice_il_catalogo_e_la_stima(aperta):
    prova = aperta()
    dialogo = prova.dialogo
    righe = dialogo.catalogo.GetValue().split("\n")
    assert righe[0].startswith("Catalogo locale: 2 mesi")
    assert righe[3] == "Il catalogo e' aggiornato."
    assert righe[-1].endswith("licenza CC BY-SA 4.0.")
    assert not dialogo.pulsante_scarica.IsEnabled()
    assert dialogo.soglia.GetStringSelection() == "2300"
    assert [(casella.GetLabel(), casella.GetValue()) for casella in dialogo.cadenze.values()] == [
        ("Classiche", True), ("Rapide", True), ("Lampo", False), ("Senza cadenza dichiarata", True)]
    assert dialogo.togli_commenti.GetValue()
    assert dialogo.stima.GetValue().startswith("Circa 4 partite, ")
    assert dialogo.stima.GetValue().endswith("nel file Broadcast 2300 2024-2025.pgn")
    _spunta(dialogo, "lampo", True)
    assert dialogo.stima.GetValue().startswith("Circa 6 partite, ")
    assert dialogo.stima.GetValue().endswith("nel file Broadcast 2300 2024-2025 con lampo.pgn")
    for scelta in ("lampo", "rapida", "senza"):
        _spunta(dialogo, scelta, False)
    assert prova.stato.ricetta.cadenze == ("classica",)
    assert dialogo.stima.GetValue().startswith("Circa 2 partite, ")
    assert dialogo.stima.GetValue().endswith("nel file Broadcast 2300 2024-2025 solo classiche.pgn")


def _spunta(dialogo, scelta, accesa):
    """Come lo Spazio sulla casella: il valore e il suo evento."""
    casella = dialogo.cadenze[scelta]
    casella.SetValue(accesa)
    evento = wx.CommandEvent(wx.wxEVT_CHECKBOX, casella.GetId())
    evento.SetEventObject(casella)
    casella.ProcessWindowEvent(evento)


def test_le_caselle_ricordano_la_ricetta(aperta):
    stato = broadcast.Stato(elenco={}, ricetta=broadcast.Ricetta(cadenze=("lampo",)))
    dialogo = aperta(stato=stato).dialogo
    assert [scelta for scelta, casella in dialogo.cadenze.items() if casella.GetValue()] == ["lampo"]


def test_l_ordine_del_tab_nelle_cadenze(aperta):
    """Le quattro caselle stanno dopo gli anni e prima dei commenti, in un
    gruppo col suo nome."""
    dialogo = aperta().dialogo
    gruppo = dialogo.cadenze["classica"].GetParent()
    assert isinstance(gruppo, wx.StaticBox) and gruppo.GetLabel() == "Cadenze"
    assert [figlio for figlio in gruppo.GetChildren() if isinstance(figlio, wx.CheckBox)] == list(dialogo.cadenze.values())
    fratelli = list(gruppo.GetParent().GetChildren())
    assert fratelli.index(dialogo.all_anno) < fratelli.index(gruppo) < fratelli.index(dialogo.togli_commenti)


def test_senza_cadenze_estrai_lo_dice_e_non_parte(aperta, tmp_path):
    prova = aperta()
    dialogo = prova.dialogo
    for scelta in broadcast.CADENZE:
        _spunta(dialogo, scelta, False)
    assert dialogo.stima.GetValue() == "Scegli almeno una cadenza."
    dialogo.estrai()
    assert prova.suoni == ["no"] and prova.detti == ["Scegli almeno una cadenza."]
    assert dialogo.uscita is None and dialogo._fermata is None
    assert not (tmp_path / "pgn").exists()


def test_la_finestra_riconta_da_se_i_mesi_di_prima(aperta, catalogo):
    _conteggi_di_prima(catalogo)
    prova = aperta()
    dialogo = prova.dialogo
    righe = dialogo.catalogo.GetValue().split("\n")
    assert righe[3].startswith("Da ricontare per cadenza: 2 mesi.")
    assert dialogo.stima.GetValue() == "Almeno 0 partite, 0 MB, nel file Broadcast 2300 2024-2025.pgn: mancano i conteggi di 2 mesi"
    assert pompa(lambda: prova.detti and prova.detti[-1] == "Ricontati 2 su 2 mesi.")
    assert prova.detti[0] == "Riconto 2 mesi per cadenza, dai file gia' scaricati: Esc ferma tenendo quelli fatti."
    assert dialogo.stima.GetValue().startswith("Circa 4 partite, ")
    assert "Da ricontare" not in dialogo.catalogo.GetValue()
    assert dialogo._fermata is None and not dialogo._barra.IsRunning()
    assert prova.avvisi == [] and prova.suoni == []
    # Una volta sola.
    seconda = aperta()
    pompa(lambda: False, 0.1)
    assert seconda.detti == []


def test_esito_del_controllo_e_riconteggio_in_un_annuncio_solo(aperta, catalogo, monkeypatch):
    """Un annuncio nuovo di un dialogo prende il posto di quelli in fila per
    il braille: due di seguito e il primo non si leggerebbe."""
    _conteggi_di_prima(catalogo)
    monkeypatch.setattr(broadcast, "leggi_l_elenco", lambda: ({}, None))
    prova = aperta(stato=broadcast.Stato())
    annunci = []
    prova.dialogo._annuncia = annunci.append
    assert pompa(lambda: annunci and annunci[-1] == ["Ricontati 2 su 2 mesi."])
    assert annunci[0] == ["Il catalogo e' aggiornato.", "Riconto 2 mesi per cadenza, dai file gia' scaricati: Esc ferma tenendo quelli fatti."]


def test_durante_il_riconteggio_gli_altri_lavori_aspettano_e_esc_ferma(aperta, catalogo, monkeypatch):
    _conteggi_di_prima(catalogo)
    vera = broadcast.conta
    cominciato, via = threading.Event(), threading.Event()

    def lenta(percorso, fermato=None):
        cominciato.set()
        via.wait(5)
        return vera(percorso, fermato)

    monkeypatch.setattr(broadcast, "conta", lenta)
    prova = aperta()
    dialogo = prova.dialogo
    assert pompa(cominciato.is_set)
    for lavoro in (dialogo.estrai, dialogo.scarica):
        lavoro()
        assert prova.detti[-1] == "C'e' gia' un lavoro in corso: aspetta che finisca, o fermalo con Esc."
    assert prova.suoni == ["no", "no"] and dialogo.uscita is None
    evento = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    evento.SetKeyCode(wx.WXK_ESCAPE)
    dialogo._tasto(evento)
    via.set()
    assert pompa(lambda: prova.detti[-1] == "Ricontati 0 su 2 mesi.")
    # La finestra resta aperta, e l'estrazione adesso parte.
    assert not dialogo._chiusa and dialogo._fermata is None
    assert broadcast.da_ricontare(broadcast.carica_lo_stato()) == ["2024-05", "2025-01"]
    dialogo.estrai()
    assert pompa(lambda: dialogo.uscita is not None)


def test_un_mese_rovinato_si_annuncia_e_accende_scarica(aperta, catalogo):
    _conteggi_di_prima(catalogo)
    _rovina(catalogo, "2024-05")
    mesi = broadcast.carica_lo_stato()["mesi"]
    mesi["2024-05"]["byte"] = 23_000_000
    broadcast.salva_lo_stato({"mesi": mesi})
    elenco = {mese: (broadcast.BASE + voce["file"], voce["sha256"]) for mese, voce in mesi.items()}
    prova = aperta(stato=broadcast.Stato(elenco=elenco))
    dialogo = prova.dialogo
    assert not dialogo.pulsante_scarica.IsEnabled()
    assert pompa(lambda: prova.suoni == ["no"])
    pompa(lambda: "Ricontati" in prova.detti[-1])
    assert prova.detti[-1] == "Ricontati 1 su 2 mesi. Rovinati sul disco: 2024-05. Scarica i mesi nuovi li riprende da Lichess."
    assert prova.avvisi == []
    assert dialogo.stima.GetValue().endswith(": mancano i conteggi di 1 mese")
    assert dialogo.pulsante_scarica.IsEnabled()
    assert "Mesi nuovi o cambiati su Lichess: 1 mese, 23 MB." in dialogo.catalogo.GetValue()
    # Alla prossima apertura non si riconta e non risuona.
    seconda = aperta(stato=prova.stato)
    pompa(lambda: False, 0.1)
    assert seconda.detti == [] and seconda.suoni == []


def test_un_errore_del_disco_non_azzera_il_conto(aperta, catalogo, monkeypatch):
    _conteggi_di_prima(catalogo)
    _seconda_scrittura_negata(monkeypatch)
    prova = aperta()
    assert pompa(lambda: prova.detti and prova.detti[-1] == "Ricontati 1 su 2 mesi. disco pieno")
    assert prova.suoni == ["no"] and prova.avvisi == []


def test_estrai_durante_il_controllo_rimanda_il_riconteggio(aperta, catalogo, monkeypatch):
    """L'estrazione chiesta mentre Lichess non ha ancora risposto passa per
    prima; se la finestra poi resta aperta, i mesi si ricontano."""
    _conteggi_di_prima(catalogo)
    via = threading.Event()
    monkeypatch.setattr(broadcast, "leggi_l_elenco", lambda: via.wait(5) and ({}, None))
    prova = aperta(stato=broadcast.Stato())
    dialogo = prova.dialogo
    dialogo.soglia.SetStringSelection("2700")
    dialogo.estrai()
    via.set()
    assert pompa(lambda: prova.detti[-1] == "Ricontati 2 su 2 mesi.")
    assert prova.avvisi == ["Nessuna partita passa questa ricetta."]
    assert dialogo.uscita is None and broadcast.da_ricontare(broadcast.carica_lo_stato()) == []


def test_il_catalogo_che_cambia_non_sposta_il_cursore(aperta):
    dialogo = aperta().dialogo
    testo = dialogo.catalogo
    testo.SetInsertionPoint(testo.XYToPosition(5, 2))
    dialogo.stato.errore_dell_elenco = "Server non raggiungibile."
    dialogo._mostra()
    assert "Lichess non risponde" in testo.GetValue()
    assert testo.PositionToXY(testo.GetInsertionPoint()) == (True, 5, 2)
    # Sparisce una riga sopra, come alla fine del riconteggio: il cursore
    # segue quella che si legge.
    dialogo._metti_il_catalogo("zero\nuno\nda ricontare\nmesi nuovi\ndati")
    testo.SetInsertionPoint(testo.XYToPosition(4, 3))
    dialogo._metti_il_catalogo("zero\nuno\nmesi nuovi\ndati")
    assert testo.PositionToXY(testo.GetInsertionPoint()) == (True, 4, 2)
    testo.SetInsertionPoint(testo.XYToPosition(3, 3))
    # Le righe calano: il cursore resta dentro il testo.
    dialogo._metti_il_catalogo("una\ndue")
    assert testo.PositionToXY(testo.GetInsertionPoint()) == (True, 3, 1)


def test_estrai_esce_col_file(aperta):
    prova = aperta()
    dialogo = prova.dialogo
    dialogo.estrai()
    assert pompa(lambda: dialogo.uscita is not None)
    assert os.path.basename(dialogo.uscita) == "Broadcast 2300 2024-2025.pgn"
    assert prova.detti[-1] == "Ho scritto 4 partite nel file Broadcast 2300 2024-2025.pgn, nella cartella pgn."
    # Riaperta, la stessa ricetta non riparte: il file c'e' gia'.
    seconda = aperta()
    dialogo = seconda.dialogo
    assert dialogo.stima.GetValue().startswith("Gia' estratto: 4 partite, ")
    dialogo.estrai()
    assert os.path.basename(dialogo.uscita) == "Broadcast 2300 2024-2025.pgn"
    assert seconda.detti[-1] == "Il file Broadcast 2300 2024-2025.pgn e' gia' pronto, con 4 partite: lo apro nella ricerca PGN."


def test_estrai_con_gli_anni_rovesciati_dice_di_no(aperta):
    prova = aperta()
    dialogo = prova.dialogo
    dialogo.dall_anno.SetStringSelection("2025")
    dialogo.all_anno.SetStringSelection("2024")
    dialogo._ricetta_cambiata()
    assert dialogo.stima.GetValue() == "Il periodo finisce prima di cominciare."
    dialogo.estrai()
    assert prova.suoni == ["no"] and dialogo.uscita is None


def test_il_controllo_e_lo_scaricamento(aperta, monkeypatch, tmp_path):
    sorgente, nome, impronta = _mese(str(tmp_path), "2025-02")
    with open(sorgente, "rb") as file:
        dati = file.read()
    elenco = {"2024-05": ("a", broadcast.carica_lo_stato()["mesi"]["2024-05"]["sha256"]),
              "2025-01": ("b", broadcast.carica_lo_stato()["mesi"]["2025-01"]["sha256"]),
              "2025-02": (broadcast.BASE + nome, impronta)}
    monkeypatch.setattr(broadcast, "leggi_l_elenco", lambda: (elenco, None))
    monkeypatch.setattr(broadcast, "byte_dichiarati", lambda _indirizzo: 23_000_000)
    scarica, _chiamate = _scarica_finto(dati)
    monkeypatch.setattr(broadcast, "scarica", scarica)
    prova = aperta(stato=broadcast.Stato())
    dialogo = prova.dialogo
    assert pompa(lambda: prova.stato.elenco is not None)
    pompa(dialogo.pulsante_scarica.IsEnabled)
    assert "Mesi nuovi o cambiati su Lichess: 1 mese, 23 MB." in dialogo.catalogo.GetValue()
    assert prova.detti[-1].startswith("Mesi nuovi o cambiati su Lichess: 1 mese")
    dialogo.scarica()
    assert pompa(lambda: "Scaricati" in " ".join(prova.detti))
    assert prova.detti[-1] == "Scaricati 1 su 1 mese."
    assert dialogo.catalogo.GetValue().startswith("Catalogo locale: 3 mesi")
    assert "Il catalogo e' aggiornato." in dialogo.catalogo.GetValue()
    assert not dialogo.pulsante_scarica.IsEnabled()


def test_frazione_e_nota_della_barra():
    assert finestra_broadcast.frazione_fatta([10, 30], 1, 0.0) == 0.0
    assert finestra_broadcast.frazione_fatta([10, 30], 1, 1.0) == 0.25
    assert finestra_broadcast.frazione_fatta([10, 30], 2, 0.5) == 0.625
    # Un peso che manca: ogni mese vale uno.
    assert finestra_broadcast.frazione_fatta([10, 0], 2, 0.0) == 0.5
    assert finestra_broadcast.frazione_fatta([], 1, 0.0) == 0.0
    assert round(finestra_broadcast.frequenza_della_barra(0.0), 2) == 130.81
    assert round(finestra_broadcast.frequenza_della_barra(1.0)) == 4186
    assert round(finestra_broadcast.frequenza_della_barra(0.2), 2) == 261.63
    assert finestra_broadcast.frequenza_della_barra(2.0) == finestra_broadcast.frequenza_della_barra(1.0)


def test_il_bip_segue_il_volume_delle_impostazioni(monkeypatch):
    from orologic_modules import config

    suonati = []
    monkeypatch.setattr(finestra_broadcast, "Acusticator", lambda score, **opzioni: suonati.append((score, opzioni)))
    monkeypatch.setattr(config, "VOLUME", 0.3)
    finestra_broadcast.bip(0.0)
    monkeypatch.setattr(config, "VOLUME", 0.7)
    finestra_broadcast.bip(1.0)
    assert [score[3] for score, _opzioni in suonati] == [0.3, 0.7]
    assert suonati[0][1] == {"kind": 1, "adsr": finestra_broadcast.INVILUPPO_DEL_BIP}
    assert round(suonati[1][0][0]) == 4186


def test_la_barra_suona_e_annuncia(aperta):
    prova = aperta()
    dialogo = prova.dialogo
    dialogo._fermata = object()
    dialogo._avvia_la_barra()
    assert dialogo._barra.IsRunning()
    dialogo._progresso = (0.4, "Mese 2024-05, 1 di 2, 40%")
    dialogo._tic()
    assert prova.bip == [0.4] and "Mese 2024-05, 1 di 2, 40%" not in prova.detti
    # Passati venti secondi, anche l'annuncio.
    dialogo._annunciato -= finestra_broadcast.ANNUNCIO_OGNI
    dialogo._tic()
    assert prova.bip == [0.4, 0.4] and prova.detti[-1] == "Mese 2024-05, 1 di 2, 40%"
    dialogo._ferma_la_barra()
    assert not dialogo._barra.IsRunning() and dialogo._fermata is None
    dialogo._tic()
    assert prova.bip == [0.4, 0.4]


def test_senza_rete_si_lavora_coi_mesi_che_ci_sono(aperta, monkeypatch):
    monkeypatch.setattr(broadcast, "leggi_l_elenco", lambda: (None, "Server non raggiungibile."))
    prova = aperta(stato=broadcast.Stato())
    assert pompa(lambda: prova.stato.errore_dell_elenco is not None)
    pompa(lambda: "Lichess non risponde" in prova.dialogo.catalogo.GetValue())
    assert "Lichess non risponde, lavoro con i mesi che ci sono: Server non raggiungibile." in prova.dialogo.catalogo.GetValue()


def test_run_passa_il_file_alla_ricerca(monkeypatch):
    from orologic_modules import pgn_search, strato

    uscite = iter(["C:\\pgn\\Broadcast 2300 2020-2026.pgn", None])
    stati = []
    monkeypatch.setattr(strato, "broadcast", lambda stato: stati.append(stato) or next(uscite))
    aperti = []
    monkeypatch.setattr(pgn_search, "run", lambda indirizzo=None: aperti.append(indirizzo))
    broadcast.run()
    assert aperti == ["C:\\pgn\\Broadcast 2300 2020-2026.pgn"]
    assert len(stati) == 2 and stati[0] is stati[1]
    assert strato.faccia().broadcast(None) is None


def test_lo_stato_si_scrive_in_json(tmp_path):
    broadcast.salva_lo_stato({"mesi": {"2020-01": {"file": "x"}}}, str(tmp_path))
    with open(tmp_path / broadcast.FILE_DELLO_STATO, encoding="utf-8") as file:
        assert json.load(file) == {"mesi": {"2020-01": {"file": "x"}}}
