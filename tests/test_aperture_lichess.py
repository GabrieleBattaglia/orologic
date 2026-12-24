# Orologic, prove delle aperture di Lichess (issue 78).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Le aperture di Lichess, lichess-org/chess-openings, al posto dell'eco.pgn
di pgn-extract (Gabriele, 30 novembre 2026): la conversione dei cinque file
TSV in eco.pgn coi tag ECO, Opening, Variation e SubVariation, il file in
uso fra quello del pacchetto e quello scaricato, il controllo ogni 30 giorni
nella sola finestra, col riepilogo in una finestra da leggere, e la
sottovariante dove Orologic scrive e dice l'apertura. La rete non si tocca:
l'elenco di GitHub e gli scaricamenti sono finti."""

import datetime
import io
import types

import chess
import chess.pgn
import GBUtils
import pytest

from orologic_modules import aperture, archivio_pgn, board_utils, rete, storage, strato
from orologic_modules import aperture_lichess as al


def _tsv(*righe):
    return "eco\tname\tpgn\n" + "".join(f"{eco}\t{nome}\t{mosse}\n" for eco, nome, mosse in righe)


NAJDORF = "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6"

FILE = {
    "a.tsv": _tsv(("A00", "Amar Opening", "1. Nh3"), ("A00", "Amar Opening: Paris Gambit", "1. Nh3 d5 2. g3 e5 3. f4")),
    "b.tsv": _tsv(
        ("B00", "King's Pawn Game", "1. e4"),
        ("B20", "Sicilian Defense", "1. e4 c5"),
        ("B90", "Sicilian Defense: Najdorf Variation", NAJDORF),
        ("B90", "Sicilian Defense: Najdorf Variation, English Attack", NAJDORF + " 6. Be3"),
    ),
    "c.tsv": _tsv(
        ("C20", "King's Pawn Game", "1. e4 e5"),
        ("C60", "Ruy Lopez", "1. e4 e5 2. Nf3 Nc6 3. Bb5"),
        ("C65", "Ruy Lopez: Berlin Defense", "1. e4 e5 2. Nf3 Nc6 3. Bb5 Nf6"),
    ),
    "d.tsv": _tsv(("D00", "Queen's Pawn Game", "1. d4 d5"), ("D02", "Queen's Pawn Game: London System", "1. d4 d5 2. Nf3 Nf6 3. Bf4")),
    "e.tsv": _tsv(("E60", "King's Indian Defense", "1. d4 Nf6 2. c4 g6")),
}

# Un mese dopo: una posizione nuova, una tolta, un nome e un codice ECO
# cambiati.
CAMBIATI = {
    **FILE,
    "b.tsv": FILE["b.tsv"] + "B90\tSicilian Defense: Najdorf Variation, English Attack, Anti-English\t" + NAJDORF + " 6. Be3 e5 7. Nb3 Be6 8. Qd2\n",
    "c.tsv": _tsv(
        ("C20", "King's Pawn Game", "1. e4 e5"),
        ("C61", "Ruy Lopez", "1. e4 e5 2. Nf3 Nc6 3. Bb5"),
        ("C65", "Ruy Lopez: Berlin Defense, Main Line", "1. e4 e5 2. Nf3 Nc6 3. Bb5 Nf6"),
    ),
    "d.tsv": _tsv(("D00", "Queen's Pawn Game", "1. d4 d5")),
}

ADESSO = datetime.datetime(2026, 12, 31, 10, 0)


def _impronte(testi):
    return {nome: al.impronta_git(testo.encode("utf-8")) for nome, testo in testi.items()}


def _scrivi_eco(percorso, testi, quando, impronte=None):
    percorso.parent.mkdir(parents=True, exist_ok=True)
    testo = al.testo_di_eco_pgn(al.converti(testi), impronte or _impronte(testi), quando)
    percorso.write_text(testo, encoding="utf-8", newline="\n")


def _elenco(testi):
    """L'elenco della cartella di Lichess come lo da' GitHub: i cinque file
    e gli altri."""
    elenco = [{"name": nome, "sha": impronta, "type": "file"} for nome, impronta in _impronte(testi).items()]
    return [{"name": "README.md", "sha": "f" * 40, "type": "file"}, *elenco]


def _scarica_da(testi, guasto=None):
    def scarica(sorgente, destinazione=None, **_opzioni):
        assert destinazione is None
        nome = sorgente.rsplit("/", 1)[-1]
        scarica.chiamate.append(nome)
        if nome == guasto:
            return GBUtils.EsitoScaricamento(b"", 0, None, "rete", OSError("connessione caduta"))
        dati = testi[nome].encode("utf-8")
        return GBUtils.EsitoScaricamento(dati, len(dati), len(dati))

    scarica.chiamate = []
    return scarica


def _vietata(*_argomenti, **_opzioni):
    raise AssertionError("la rete non si doveva toccare")


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    """Il database delle impostazioni in un dizionario, le due copie di
    eco.pgn in una cartella temporanea e la rete chiusa: ogni prova apre
    solo quello che le serve."""
    registro = {}
    monkeypatch.setattr(storage, "LoadDB", lambda silenziosa=False: dict(registro))
    monkeypatch.setattr(storage, "SetValue", registro.__setitem__)
    pacchetto = tmp_path / "resources" / "eco.pgn"
    scaricato = tmp_path / "settings" / "eco.pgn"
    monkeypatch.setattr(board_utils, "percorso_del_pacchetto", lambda: str(pacchetto))
    monkeypatch.setattr(board_utils, "percorso_scaricato", lambda: str(scaricato))
    monkeypatch.setattr(rete, "leggi_json", _vietata)
    monkeypatch.setattr(GBUtils, "scarica", _vietata)
    return types.SimpleNamespace(registro=registro, pacchetto=pacchetto, scaricato=scaricato)


# La conversione.


@pytest.mark.parametrize(
    ("nome", "parti"),
    [
        ("Amar Opening", ("Amar Opening", "", "")),
        ("Amar Opening: Paris Gambit", ("Amar Opening", "Paris Gambit", "")),
        ("Amar Opening: Paris Gambit, Gent Gambit", ("Amar Opening", "Paris Gambit", "Gent Gambit")),
        (
            "English Opening: King's English Variation, Four Knights Variation, Fianchetto Line",
            ("English Opening", "King's English Variation", "Four Knights Variation, Fianchetto Line"),
        ),
        ("King's Indian Attack, with Bf5", ("King's Indian Attack", "with Bf5", "")),
        ("  Sicilian   Defense:  Najdorf  Variation ", ("Sicilian Defense", "Najdorf Variation", "")),
    ],
)
def test_il_nome_si_divide_in_apertura_variante_e_sottovariante(nome, parti):
    assert al.dividi_il_nome(nome) == parti


def test_la_conversione_da_le_voci_con_la_sottovariante():
    voci = al.converti(FILE)
    assert len(voci) == 12
    inglese = next(voce for voce in voci if voce["subvariation"] == "English Attack")
    board = chess.Board()
    mosse = ["e4", "c5", "Nf3", "d6", "d4", "cxd4", "Nxd4", "Nf6", "Nc3", "a6", "Be3"]
    for san in mosse:
        board.push_san(san)
    assert inglese == {
        "eco": "B90", "opening": "Sicilian Defense", "variation": "Najdorf Variation", "subvariation": "English Attack",
        "moves": mosse, "fen": board.epd(), "ply": 11,
    }


@pytest.mark.parametrize(
    ("file", "testo", "nel_motivo"),
    [
        ("b.tsv", _tsv(("B00", "King's Pawn Game", "1. e4 e5 2. Ke3")), "b.tsv"),
        ("c.tsv", "eco\tnome\tpgn\nC20\tKing's Pawn Game\t1. e4 e5\n", "c.tsv"),
        ("d.tsv", _tsv(("Z99", "Queen's Pawn Game", "1. d4 d5")), "Z99"),
        ("e.tsv", _tsv(("E60", "", "1. d4 Nf6 2. c4 g6")), "e.tsv"),
        ("a.tsv", "eco\tname\tpgn\n", "a.tsv"),
        ("a.tsv", "eco\tname\tpgn\nA00\tAmar Opening\n", "a.tsv"),
        ("e.tsv", None, "e.tsv"),
        # R201: graffe nei nomi, cifre che non sono ASCII, apertura vuota.
        ("a.tsv", _tsv(("A00", "Gambetto {detto Vecchio}", "1. Nh3")), "graffa"),
        ("b.tsv", _tsv(("B" + chr(0x0660) * 2, "King's Pawn Game", "1. e4")), "b.tsv"),
        ("c.tsv", _tsv(("C20", ": Senza famiglia", "1. e4 e5")), "c.tsv"),
    ],
)
def test_i_dati_guasti_fermano_la_conversione(file, testo, nel_motivo):
    testi = dict(FILE)
    if testo is None:
        del testi[file]
    else:
        testi[file] = testo
    with pytest.raises(al.DatiGuasti) as guasto:
        al.converti(testi)
    assert nel_motivo in str(guasto.value)


def test_l_impronta_e_quella_di_git():
    assert al.impronta_git(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"


# eco.pgn: scrittura, lettura e copia in uso.


def test_eco_pgn_si_scrive_e_si_rilegge(tmp_path):
    testi = {**FILE, "a.tsv": _tsv(("A00", 'Amar Opening: The "Paris" Gambit \\ bis', "1. Nh3 d5 2. g3 e5 3. f4"))}
    voci = al.converti(testi)
    quando = datetime.datetime(2026, 11, 30, 16, 20)
    percorso = tmp_path / "eco.pgn"
    _scrivi_eco(percorso, testi, quando)
    letto = board_utils.leggi_eco(str(percorso))
    assert sorted((voce for voci in letto.values() for voce in voci), key=lambda voce: voce["fen"]) == sorted(voci, key=lambda voce: voce["fen"])
    assert al.intestazione(str(percorso)) == (_impronte(testi), quando)
    testo = percorso.read_text(encoding="utf-8")
    assert '[Variation "The \\"Paris\\" Gambit \\\\ bis"]' in testo
    assert '[SubVariation "English Attack"]' in testo
    assert "lichess-org/chess-openings" in testo.split("}")[0]


def test_una_graffa_in_un_tag_di_eco_pgn_non_fa_sparire_le_linee(tmp_path):
    """R201: leggi_eco toglieva i commenti da tutto il testo, righe dei tag
    comprese, e una graffa in un nome faceva sparire le linee fino alla
    graffa dopo."""
    percorso = tmp_path / "eco.pgn"
    percorso.write_text(
        '{\nintestazione\n}\n\n[ECO "A00"]\n[Opening "Gambetto {aperta"]\n\n1. Nh3 *\n\n'
        '[ECO "A00"]\n[Opening "Normale"]\n\n1. a3 { un commento } *\n\n'
        '[ECO "A00"]\n[Opening "Chiusa}"]\n\n1. b3 *\n',
        encoding="utf-8",
    )
    voci = [voce for voci in board_utils.leggi_eco(str(percorso)).values() for voce in voci]
    assert sorted(voce["opening"] for voce in voci) == ["Chiusa}", "Gambetto {aperta", "Normale"]


def test_il_vecchio_eco_pgn_si_legge_ancora(tmp_path):
    vecchio = (
        "{\r\nA PGN file of ECO classifications\r\n}\r\n\r\n"
        '[ECO "A00"]\r\n[Opening "Polish (Sokolsky) opening"]\r\n\r\n1. b4 *\r\n\r\n'
        '[ECO "A00"]\r\n[Opening "Impossibile"]\r\n\r\n1. e5 *\r\n\r\n'
        '[ECO "B90"]\r\n[Opening "Sicilian"]\r\n[Variation "Najdorf"]\r\n\r\n' + NAJDORF + " *\r\n"
    )
    percorso = tmp_path / "eco.pgn"
    percorso.write_bytes(vecchio.encode("utf-8"))
    letto = board_utils.leggi_eco(str(percorso))
    voci = sorted((voce for voci in letto.values() for voce in voci), key=lambda voce: voce["ply"])
    assert [(voce["opening"], voce["variation"], voce["subvariation"], voce["ply"]) for voce in voci] == [
        ("Polish (Sokolsky) opening", "", "", 1),
        ("Sicilian", "Najdorf", "", 10),
    ]
    assert al.intestazione(str(percorso)) == ({}, None)


def test_il_file_in_uso_e_il_piu_recente(ambiente):
    _scrivi_eco(ambiente.pacchetto, FILE, datetime.datetime(2026, 11, 30))
    assert board_utils.percorso_eco() == str(ambiente.pacchetto)
    _scrivi_eco(ambiente.scaricato, CAMBIATI, datetime.datetime(2026, 12, 31))
    assert board_utils.percorso_eco() == str(ambiente.scaricato)
    # Una release che porta aperture piu' nuove di quelle scaricate.
    _scrivi_eco(ambiente.pacchetto, FILE, datetime.datetime(2027, 1, 15))
    assert board_utils.percorso_eco() == str(ambiente.pacchetto)
    # Una copia scaricata senza intestazione non vince.
    ambiente.scaricato.write_text('[ECO "A00"]\n\n1. b4 *\n', encoding="utf-8")
    assert board_utils.percorso_eco() == str(ambiente.pacchetto)


@pytest.mark.parametrize("guasto", ["vuoto", "zeri", "troncato", "illeggibile"])
def test_uno_scaricato_guasto_lascia_il_posto_al_pacchetto(ambiente, guasto):
    """R185: uno scaricato con l'intestazione buona e il corpo guasto, come
    dopo una mancanza di corrente, lasciava Orologic senza aperture, o con
    una parte, mentre quello del pacchetto era buono."""
    _scrivi_eco(ambiente.pacchetto, FILE, datetime.datetime(2026, 11, 30))
    _scrivi_eco(ambiente.scaricato, CAMBIATI, datetime.datetime(2026, 12, 31))
    testo = ambiente.scaricato.read_bytes()
    testa = testo[: testo.index(b"}") + 2]
    corpo = testo[len(testa):]
    guasti = {
        "vuoto": testa,
        "zeri": testa + b"\0" * len(corpo),
        "troncato": testa + corpo[: len(corpo) // 2],
        "illeggibile": testa + corpo[:100] + b"\xff\xfe" + corpo[100:],
    }
    ambiente.scaricato.write_bytes(guasti[guasto])
    assert board_utils.percorso_eco() == str(ambiente.pacchetto)
    db = board_utils.LoadEcoDatabaseWithFEN("eco.pgn")
    assert sum(len(voci) for voci in db.values()) == 12


def test_il_controllo_ripara_uno_scaricato_guasto(ambiente, monkeypatch, capsys):
    """R185: con un byte illeggibile nello scaricato il controllo cadeva a
    ogni avvio senza scrivere il file nuovo, e la riga diceva che restava il
    database di prima."""
    _scrivi_eco(ambiente.pacchetto, FILE, ADESSO - datetime.timedelta(days=100))
    _scrivi_eco(ambiente.scaricato, FILE, ADESSO - datetime.timedelta(days=61))
    testo = ambiente.scaricato.read_bytes()
    ambiente.scaricato.write_bytes(testo[:-40] + b"\xff\xfe" + testo[-38:])
    monkeypatch.setattr(rete, "leggi_json", lambda _indirizzo, **_opzioni: (_elenco(CAMBIATI), None))
    monkeypatch.setattr(GBUtils, "scarica", _scarica_da(CAMBIATI))
    al.controlla(ADESSO)
    assert "Le aperture di Lichess non si sono aggiornate" not in capsys.readouterr().out
    assert board_utils.percorso_eco() == str(ambiente.scaricato)
    assert al.linee_dichiarate(str(ambiente.scaricato)) == 12
    assert ambiente.registro[al.CHIAVE_DEL_CONTROLLO] == ADESSO.isoformat(timespec="seconds")


def test_un_eco_pgn_tenuto_un_momento_da_un_altro_programma_si_scrive(ambiente, monkeypatch, capsys, windows_rifiuta_una_volta):
    """L'antivirus tiene un file appena scritto per qualche millesimo di
    secondo, e Windows ne rifiuta la sostituzione: le aperture nuove non si
    salvavano, e la prova qui sopra cadeva una volta su molte (22 dicembre
    2026)."""
    _scrivi_eco(ambiente.pacchetto, FILE, ADESSO - datetime.timedelta(days=100))
    _scrivi_eco(ambiente.scaricato, FILE, ADESSO - datetime.timedelta(days=61))
    monkeypatch.setattr(rete, "leggi_json", lambda _indirizzo, **_opzioni: (_elenco(CAMBIATI), None))
    monkeypatch.setattr(GBUtils, "scarica", _scarica_da(CAMBIATI))
    assert al.controlla(ADESSO)
    assert windows_rifiuta_una_volta == [str(ambiente.scaricato) + ".orologic"]
    assert "non si sono salvate" not in capsys.readouterr().out
    assert board_utils.percorso_eco() == str(ambiente.scaricato)
    assert ambiente.registro[al.CHIAVE_DEL_CONTROLLO] == ADESSO.isoformat(timespec="seconds")


def test_load_eco_database_legge_la_copia_in_uso(ambiente):
    _scrivi_eco(ambiente.pacchetto, FILE, datetime.datetime(2026, 11, 30))
    _scrivi_eco(ambiente.scaricato, CAMBIATI, datetime.datetime(2026, 12, 31))
    db = board_utils.LoadEcoDatabaseWithFEN("eco.pgn")
    assert any(voce["subvariation"] == "English Attack, Anti-English" for voci in db.values() for voce in voci)


# Il controllo ogni 30 giorni.


def test_prima_dei_trenta_giorni_non_si_controlla(ambiente):
    _scrivi_eco(ambiente.pacchetto, FILE, ADESSO - datetime.timedelta(days=29))
    assert al.controlla(ADESSO) is None
    ambiente.registro[al.CHIAVE_DEL_CONTROLLO] = (ADESSO - datetime.timedelta(days=5)).isoformat()
    _scrivi_eco(ambiente.pacchetto, FILE, ADESSO - datetime.timedelta(days=60))
    assert al.controlla(ADESSO) is None


def test_i_rami_del_controllo_senza_prova(ambiente, monkeypatch, capsys):
    """R226: tre rami del controllo non li percorreva nessuna prova:
    l'elenco di GitHub senza uno dei cinque file, un file che non e' in
    UTF-8, la scrittura che fallisce."""
    _scrivi_eco(ambiente.pacchetto, FILE, ADESSO - datetime.timedelta(days=31))
    # L'elenco senza c.tsv: dati guasti, controllo segnato, niente scritto.
    senza = [voce for voce in _elenco(CAMBIATI) if voce["name"] != "c.tsv"]
    monkeypatch.setattr(rete, "leggi_json", lambda _indirizzo, **_opzioni: (senza, None))
    assert al.controlla(ADESSO) is None
    assert "c.tsv" in capsys.readouterr().out
    assert ambiente.registro.pop(al.CHIAVE_DEL_CONTROLLO) and not ambiente.scaricato.exists()
    # b.tsv in latin-1: lo stesso.
    latino = {**CAMBIATI, "b.tsv": CAMBIATI["b.tsv"] + "B01\tScandinavian Défense\t1. e4 d5\n"}
    monkeypatch.setattr(rete, "leggi_json", lambda _indirizzo, **_opzioni: (_elenco(CAMBIATI), None))

    def scarica_latina(sorgente, destinazione=None, **_opzioni):
        nome = sorgente.rsplit("/", 1)[-1]
        dati = latino[nome].encode("latin-1") if nome == "b.tsv" else CAMBIATI[nome].encode("utf-8")
        return GBUtils.EsitoScaricamento(dati, len(dati), len(dati))

    monkeypatch.setattr(GBUtils, "scarica", scarica_latina)
    assert al.controlla(ADESSO) is None
    assert "b.tsv" in capsys.readouterr().out
    assert ambiente.registro.pop(al.CHIAVE_DEL_CONTROLLO) and not ambiente.scaricato.exists()
    # La scrittura rifiutata: una riga, il controllo non segnato; quello
    # dopo, con la scrittura che va, scrive e da' il riepilogo.
    monkeypatch.setattr(GBUtils, "scarica", _scarica_da(CAMBIATI))

    def rifiutata(_percorso, _testo):
        raise PermissionError(13, "accesso negato")

    vera = archivio_pgn.scrivi_il_file
    monkeypatch.setattr(archivio_pgn, "scrivi_il_file", rifiutata)
    assert al.controlla(ADESSO) is None
    assert "non si sono salvate" in capsys.readouterr().out
    assert al.CHIAVE_DEL_CONTROLLO not in ambiente.registro
    monkeypatch.setattr(archivio_pgn, "scrivi_il_file", vera)
    assert al.controlla(ADESSO)
    assert ambiente.scaricato.exists()


def test_le_prove_non_escono_in_rete_nemmeno_con_scarica():
    """R226: la difesa delle prove copriva solo rete.apri_richiesta, e
    scarica_da_lichess, che apre l'indirizzo dentro GBUtils, passava oltre.
    Ora la rete e' chiusa alla radice."""
    import socket

    with pytest.raises(OSError):
        socket.create_connection(("raw.githubusercontent.com", 443), timeout=1)
    assert al.scarica_da_lichess() is None


def test_la_scrittura_fallita_non_lascia_il_provvisorio(tmp_path, monkeypatch):
    """R205: col file occupato o il disco pieno os.replace falliva, e il
    file provvisorio .orologic restava accanto."""
    import os

    destinazione = tmp_path / "eco.pgn"
    destinazione.write_text("prima", encoding="utf-8")

    def occupato(_da, _a):
        raise PermissionError(13, "file occupato")

    monkeypatch.setattr(os, "replace", occupato)
    monkeypatch.setattr(storage, "ATTESA_DELLO_SPOSTAMENTO", 0.05)
    with pytest.raises(OSError):
        archivio_pgn.scrivi_il_file(str(destinazione), "dopo")
    assert destinazione.read_text(encoding="utf-8") == "prima"
    assert not (tmp_path / "eco.pgn.orologic").exists()


def test_le_date_col_fuso_o_nel_futuro_non_bloccano(ambiente):
    """R204: una data col fuso faceva sollevare TypeError a ogni confronto,
    e una data nel futuro bloccava il controllo fino a quel giorno."""
    _scrivi_eco(ambiente.pacchetto, FILE, ADESSO - datetime.timedelta(days=60))
    for strana in ("2026-11-01T10:00:00+01:00", "2026-11-01T10:00:00Z"):
        ambiente.registro[al.CHIAVE_DEL_CONTROLLO] = strana
        assert al.e_ora_di_controllare(ADESSO)
    ambiente.registro[al.CHIAVE_DEL_CONTROLLO] = "2099-01-01T00:00:00"
    assert al.e_ora_di_controllare(ADESSO)
    # Lo scaricato con la data col fuso non fa cadere la scelta del file.
    ambiente.scaricato.parent.mkdir(parents=True, exist_ok=True)
    testo = (ambiente.pacchetto.read_text(encoding="utf-8")).replace("Converted: ", "Converted: 2026-12-30T10:00:00+01:00\nOld: ", 1)
    ambiente.scaricato.write_text(testo, encoding="utf-8")
    assert board_utils.percorso_eco() in (str(ambiente.scaricato), str(ambiente.pacchetto))


def test_se_lichess_non_e_cambiato_non_si_scarica(ambiente, monkeypatch, capsys):
    _scrivi_eco(ambiente.pacchetto, FILE, ADESSO - datetime.timedelta(days=31))
    chieste = []
    monkeypatch.setattr(rete, "leggi_json", lambda indirizzo, **_opzioni: chieste.append(indirizzo) or (_elenco(FILE), None))
    assert al.controlla(ADESSO) is None
    assert chieste == [al.INDIRIZZO_DELL_ELENCO]
    assert ambiente.registro[al.CHIAVE_DEL_CONTROLLO] == ADESSO.isoformat(timespec="seconds")
    assert not ambiente.scaricato.exists()
    assert capsys.readouterr().out == ""


def test_senza_rete_si_tace_e_si_riprova(ambiente, monkeypatch, capsys):
    _scrivi_eco(ambiente.pacchetto, FILE, ADESSO - datetime.timedelta(days=31))
    monkeypatch.setattr(rete, "leggi_json", lambda _indirizzo, **_opzioni: (None, "Nessuna connessione."))
    assert al.controlla(ADESSO) is None
    assert al.CHIAVE_DEL_CONTROLLO not in ambiente.registro
    # Uno scaricamento interrotto a meta' e' lo stesso.
    monkeypatch.setattr(rete, "leggi_json", lambda _indirizzo, **_opzioni: (_elenco(CAMBIATI), None))
    scarica = _scarica_da(CAMBIATI, guasto="c.tsv")
    monkeypatch.setattr(GBUtils, "scarica", scarica)
    assert al.controlla(ADESSO) is None
    assert "c.tsv" in scarica.chiamate
    assert al.CHIAVE_DEL_CONTROLLO not in ambiente.registro
    assert not ambiente.scaricato.exists()
    assert capsys.readouterr().out == ""


def test_un_file_diverso_dall_elenco_non_si_usa(ambiente, monkeypatch, capsys):
    """R203: un file arrivato troncato, senza la lunghezza dichiarata, si
    accettava; ora le impronte devono essere quelle dell'elenco di GitHub,
    e altrimenti si tace e si riprova all'avvio dopo."""
    _scrivi_eco(ambiente.pacchetto, FILE, ADESSO - datetime.timedelta(days=31))
    troncati = {**CAMBIATI, "e.tsv": CAMBIATI["e.tsv"][:-10]}
    monkeypatch.setattr(rete, "leggi_json", lambda _indirizzo, **_opzioni: (_elenco(CAMBIATI), None))
    monkeypatch.setattr(GBUtils, "scarica", _scarica_da(troncati))
    assert al.controlla(ADESSO) is None
    assert not ambiente.scaricato.exists()
    assert al.CHIAVE_DEL_CONTROLLO not in ambiente.registro
    assert capsys.readouterr().out == ""


def test_le_aperture_cambiate_si_scrivono_e_si_riassumono(ambiente, monkeypatch, capsys):
    _scrivi_eco(ambiente.pacchetto, FILE, ADESSO - datetime.timedelta(days=31))
    monkeypatch.setattr(rete, "leggi_json", lambda _indirizzo, **_opzioni: (_elenco(CAMBIATI), None))
    scarica = _scarica_da(CAMBIATI)
    monkeypatch.setattr(GBUtils, "scarica", scarica)
    righe = al.controlla(ADESSO)
    assert sorted(scarica.chiamate) == sorted(al.FILE_DI_LICHESS)
    assert al.intestazione(str(ambiente.scaricato)) == (_impronte(CAMBIATI), ADESSO.replace(microsecond=0))
    assert board_utils.percorso_eco() == str(ambiente.scaricato)
    assert ambiente.registro[al.CHIAVE_DEL_CONTROLLO] == ADESSO.isoformat(timespec="seconds")
    assert righe[0].startswith("Aggiornamento delle aperture da Lichess, ")
    assert righe[1:] == [
        "Linee: 12, erano 12.",
        "Posizioni nuove: 1. Tolte: 1.",
        "Nomi cambiati: 1. Codici ECO cambiati: 1.",
        "Posizioni nuove:",
        "B90 - Sicilian Defense (Najdorf Variation, English Attack, Anti-English)",
        "Posizioni tolte:",
        "D02 - Queen's Pawn Game (London System)",
        "Nomi cambiati:",
        "C65 - Ruy Lopez (Berlin Defense) diventa C65 - Ruy Lopez (Berlin Defense, Main Line)",
        "Codici ECO cambiati:",
        "Ruy Lopez: da C60 a C61",
    ]
    assert capsys.readouterr().out == ""


def test_i_dati_guasti_lasciano_il_database_di_prima(ambiente, monkeypatch, capsys):
    _scrivi_eco(ambiente.pacchetto, FILE, ADESSO - datetime.timedelta(days=31))
    guasti = {**CAMBIATI, "e.tsv": _tsv(("E60", "King's Indian Defense", "1. d4 Nf6 2. c4 g6 3. Kd2 Kd7"))}
    monkeypatch.setattr(rete, "leggi_json", lambda _indirizzo, **_opzioni: (_elenco(guasti), None))
    monkeypatch.setattr(GBUtils, "scarica", _scarica_da(guasti))
    assert al.controlla(ADESSO) is None
    uscita = capsys.readouterr().out
    assert "Le aperture di Lichess non si sono aggiornate" in uscita and "e.tsv" in uscita
    assert not ambiente.scaricato.exists()
    assert board_utils.percorso_eco() == str(ambiente.pacchetto)
    # Si riprova fra 30 giorni, non a ogni avvio.
    assert ambiente.registro[al.CHIAVE_DEL_CONTROLLO] == ADESSO.isoformat(timespec="seconds")


def test_troppe_linee_in_meno_sono_dati_guasti(ambiente, monkeypatch, capsys):
    _scrivi_eco(ambiente.pacchetto, FILE, ADESSO - datetime.timedelta(days=31))
    pochi = {**FILE, "b.tsv": _tsv(("B00", "King's Pawn Game", "1. e4")), "c.tsv": _tsv(("C20", "King's Pawn Game", "1. e4 e5"))}
    monkeypatch.setattr(rete, "leggi_json", lambda _indirizzo, **_opzioni: (_elenco(pochi), None))
    monkeypatch.setattr(GBUtils, "scarica", _scarica_da(pochi))
    assert al.controlla(ADESSO) is None
    assert "Le aperture di Lichess non si sono aggiornate" in capsys.readouterr().out
    assert not ambiente.scaricato.exists()


def test_file_nuovi_con_le_stesse_aperture_non_aprono_la_finestra(ambiente, monkeypatch):
    _scrivi_eco(ambiente.pacchetto, FILE, ADESSO - datetime.timedelta(days=31))
    # Le stesse linee in un ordine diverso: le impronte cambiano, le aperture no.
    rimescolati = {**FILE, "c.tsv": _tsv(
        ("C65", "Ruy Lopez: Berlin Defense", "1. e4 e5 2. Nf3 Nc6 3. Bb5 Nf6"),
        ("C20", "King's Pawn Game", "1. e4 e5"),
        ("C60", "Ruy Lopez", "1. e4 e5 2. Nf3 Nc6 3. Bb5"),
    )}
    monkeypatch.setattr(rete, "leggi_json", lambda _indirizzo, **_opzioni: (_elenco(rimescolati), None))
    monkeypatch.setattr(GBUtils, "scarica", _scarica_da(rimescolati))
    assert al.controlla(ADESSO) is None
    # Il file nuovo si tiene, con le impronte nuove: il mese dopo non si riscarica.
    assert al.intestazione(str(ambiente.scaricato))[0] == _impronte(rimescolati)


def _rigenera_eco():
    import importlib.util
    import pathlib

    percorso = pathlib.Path(__file__).resolve().parent.parent / "strumenti" / "rigenera_eco.py"
    specifica = importlib.util.spec_from_file_location("rigenera_eco", percorso)
    modulo = importlib.util.module_from_spec(specifica)
    specifica.loader.exec_module(modulo)
    return modulo


def test_lo_strumento_della_release_fa_i_controlli_del_mensile(tmp_path, monkeypatch, capsys):
    """R202: rigenera_eco scriveva nel pacchetto anche con un calo forte
    delle linee, senza rileggere il file, e usciva con zero."""
    rigenera = _rigenera_eco()
    monkeypatch.setattr(rigenera, "RADICE", str(tmp_path))
    destinazione = tmp_path / "resources" / "eco.pgn"
    _scrivi_eco(destinazione, FILE, datetime.datetime(2026, 11, 30))
    prima = destinazione.read_bytes()
    pochi = {**FILE, "b.tsv": _tsv(("B00", "King's Pawn Game", "1. e4")), "c.tsv": _tsv(("C20", "King's Pawn Game", "1. e4 e5"))}
    monkeypatch.setattr(al, "scarica_da_lichess", lambda: (pochi, _impronte(pochi)))
    assert rigenera.main([]) == 1
    assert destinazione.read_bytes() == prima
    assert "--forza" in capsys.readouterr().out
    assert rigenera.main(["--forza"]) == 0
    assert al.linee_dichiarate(str(destinazione)) == len(al.converti(pochi))


def test_l_eco_pgn_del_pacchetto_dichiara_le_sue_linee():
    """R185 e R202: l'eco.pgn del pacchetto dice quante linee ha, e le ha."""
    percorso = board_utils.percorso_del_pacchetto()
    linee = sum(len(voci) for voci in board_utils.leggi_eco(percorso).values())
    assert al.linee_dichiarate(percorso) == linee > 3000


def test_il_controllo_mensile_solo_nella_finestra(monkeypatch):
    chiamate = []
    monkeypatch.setattr(al, "controlla", lambda: chiamate.append("controlla") or ["Una riga"])
    finestre = []
    monkeypatch.setattr(strato, "leggi_in_una_finestra", lambda titolo, righe: finestre.append((titolo, list(righe))))
    monkeypatch.setattr(strato, "con_la_plancia", lambda: False)
    al.controlla_ogni_trenta_giorni()
    assert chiamate == [] and finestre == []
    monkeypatch.setattr(strato, "con_la_plancia", lambda: True)
    al.controlla_ogni_trenta_giorni()
    assert finestre == [("Aperture aggiornate", ["Una riga"])]
    # Niente cambiato, niente finestra.
    monkeypatch.setattr(al, "controlla", lambda: None)
    al.controlla_ogni_trenta_giorni()
    assert len(finestre) == 1


def test_un_errore_imprevisto_non_ferma_l_avvio(monkeypatch, capsys):
    def guasto():
        raise RuntimeError("imprevisto")

    monkeypatch.setattr(al, "controlla", guasto)
    monkeypatch.setattr(strato, "con_la_plancia", lambda: True)
    al.controlla_ogni_trenta_giorni()
    assert "imprevisto" in capsys.readouterr().out


def test_l_avvio_chiama_il_controllo_mensile():
    import inspect

    import orologic

    assert "aperture_lichess.controlla_ogni_trenta_giorni()" in inspect.getsource(orologic.Main)
    # R184: e il menu principale dice l'esito arrivato dopo.
    assert "aperture_lichess.mostra_l_esito()" in inspect.getsource(orologic.Main)


def test_un_controllo_lento_non_ferma_l_avvio(monkeypatch):
    """R184: il controllo girava nel nucleo, e con una rete lenta l'avvio
    restava fermo e muto. Ora l'avvio aspetta al piu' l'attesa data, e
    l'esito arriva al ritorno al menu."""
    import threading
    import time

    via = threading.Event()

    def lento():
        via.wait(5)
        print("Una riga del controllo.")
        return ["Riepilogo"]

    monkeypatch.setattr(al, "controlla", lento)
    monkeypatch.setattr(strato, "con_la_plancia", lambda: True)
    finestre = []
    monkeypatch.setattr(strato, "leggi_in_una_finestra", lambda titolo, righe: finestre.append((titolo, list(righe))))
    inizio = time.monotonic()
    al.controlla_ogni_trenta_giorni(attesa=0.2)
    assert time.monotonic() - inizio < 2
    assert finestre == []
    via.set()
    limite = time.monotonic() + 5
    while time.monotonic() < limite and "esito" not in al._ESITO:
        time.sleep(0.02)
    detti = []
    monkeypatch.setattr("builtins.print", lambda *a, **_k: detti.append(" ".join(map(str, a))))
    al.mostra_l_esito()
    assert finestre == [("Aperture aggiornate", ["Riepilogo"])]
    assert detti == ["Una riga del controllo."]
    # Detto una volta sola.
    al.mostra_l_esito()
    assert len(finestre) == 1


# La sottovariante dove Orologic dice e scrive l'apertura.


def _voce(eco, opening, mosse, variation="", sub=""):
    board = chess.Board()
    for san in mosse.split():
        board.push_san(san)
    return {"eco": eco, "opening": opening, "variation": variation, "subvariation": sub, "moves": mosse.split(), "fen": board.epd(), "ply": len(mosse.split())}


def _db(*voci):
    db = {}
    for voce in voci:
        db.setdefault(voce["fen"], []).append(voce)
    return db


MOSSE_NAJDORF = "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6"
INGLESE = _voce("B90", "Sicilian Defense", MOSSE_NAJDORF + " Be3", "Najdorf Variation", "English Attack")
DB = _db(
    _voce("B00", "King's Pawn Game", "e4"),
    _voce("B20", "Sicilian Defense", "e4 c5"),
    _voce("B90", "Sicilian Defense", MOSSE_NAJDORF, "Najdorf Variation"),
    INGLESE,
)


def test_il_nome_dell_apertura():
    assert board_utils.nome_dell_apertura(INGLESE) == "B90 - Sicilian Defense (Najdorf Variation, English Attack)"
    assert board_utils.nome_dell_apertura(_voce("B90", "Sicilian Defense", MOSSE_NAJDORF, "Najdorf Variation")) == "B90 - Sicilian Defense (Najdorf Variation)"
    assert board_utils.nome_dell_apertura(_voce("B20", "Sicilian Defense", "e4 c5")) == "B20 - Sicilian Defense"
    assert board_utils.intestazioni_dell_apertura(INGLESE) == {
        "ECO": "B90", "Opening": "Sicilian Defense", "Variation": "Najdorf Variation", "SubVariation": "English Attack",
    }
    assert board_utils.intestazioni_dell_apertura(_voce("B20", "Sicilian Defense", "e4 c5")) == {"ECO": "B20", "Opening": "Sicilian Defense"}


def test_gli_annunci_solo_quando_il_nome_cambia():
    """Gabriele, 30 novembre 2026: un nome gia' annunciato non si ripete,
    anche se fra le due posizioni ce n'e' una senza nome."""
    db = _db(
        _voce("B00", "King's Pawn Game", "e4"),
        _voce("B20", "Sicilian Defense", "e4 c5"),
        _voce("B20", "Sicilian Defense", "e4 c5 Nf3 d6"),
        _voce("B50", "Sicilian Defense", "e4 c5 Nf3 d6 d4", "Modern Variations"),
    )
    board, gia_detti, detti = chess.Board(), set(), []
    for san in ["e4", "c5", "Nf3", "d6", "d4"]:
        board.push_san(san)
        nome = board_utils.annuncio_dell_apertura(board, db, gia_detti)
        if nome:
            detti.append(nome)
            gia_detti.add(nome)
    assert detti == ["B00 - King's Pawn Game", "B20 - Sicilian Defense", "B50 - Sicilian Defense (Modern Variations)"]


def test_la_catalana_chiusa_resta_catalana_come_per_pgn_extract():
    """R198: vinceva la linea catalogata piu' lunga, anche oltre le mosse
    giocate, e la Catalana chiusa diventava una Bogo-Indiana, mentre
    pgn-extract e l'albero dicono Catalana (decisione di Gabriele, 1
    dicembre 2026). Con l'eco.pgn vero del pacchetto."""
    db = board_utils.leggi_eco(board_utils.percorso_del_pacchetto())
    partita = chess.pgn.read_game(io.StringIO("1. d4 Nf6 2. c4 e6 3. g3 d5 4. Bg2 Be7 5. Nf3 O-O 6. O-O Nbd7 7. Qc2 c6 8. Bf4 b6 9. Nbd2 a5 *"))
    voce, _semimosse = board_utils.rileva_apertura(list(partita.mainline_moves()), db)
    assert (voce["eco"], voce["opening"]) == ("E08", "Catalan Opening")


def test_un_nome_gia_detto_non_torna_dopo_un_altro():
    """R197: il confronto era solo con l'ultimo nome detto, e con 1. e4 e6
    2. d4 d5 la Difesa Francese tornava dopo la sua variante (decisione di
    Gabriele, 1 dicembre 2026)."""
    db = _db(
        _voce("B00", "King's Pawn Game", "e4"),
        _voce("C00", "French Defense", "e4 e6"),
        _voce("C00", "French Defense", "e4 e6 d4", "Normal Variation"),
        _voce("C00", "French Defense", "e4 e6 d4 d5"),
    )
    board, gia_detti, detti = chess.Board(), set(), []
    for san in ["e4", "e6", "d4", "d5"]:
        board.push_san(san)
        nome = board_utils.annuncio_dell_apertura(board, db, gia_detti)
        if nome:
            detti.append(nome)
            gia_detti.add(nome)
    assert detti == ["B00 - King's Pawn Game", "C00 - French Defense", "C00 - French Defense (Normal Variation)"]


def test_l_apertura_della_partita_col_criterio_di_pgn_extract():
    partita = chess.pgn.read_game(io.StringIO(f"{NAJDORF} 6. Be3 e5 7. Nb3 Be6 8. f3 *"))
    assert board_utils.apertura_della_partita(partita, DB) is INGLESE
    chess960 = chess.pgn.read_game(io.StringIO(
        '[Variant "Chess960"]\n[SetUp "1"]\n[FEN "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"]\n\n1. e4 c5 *'
    ))
    assert board_utils.apertura_della_partita(chess960, DB) is None
    studio = chess.pgn.read_game(io.StringIO('[SetUp "1"]\n[FEN "4k3/8/8/8/8/8/8/4K3 w - - 0 1"]\n\n1. Kd2 *'))
    assert board_utils.apertura_della_partita(studio, DB) is None
    assert board_utils.apertura_della_partita(chess.pgn.read_game(io.StringIO("1. a3 *")), DB) is None


def test_la_partita_col_motore_scrive_la_sottovariante(monkeypatch):
    from orologic_modules import gioca

    monkeypatch.setattr(board_utils, "LoadEcoDatabaseWithFEN", lambda _nome="eco.pgn": DB)
    partita = chess.pgn.read_game(io.StringIO(f"{NAJDORF} 6. Be3 e5 *"))
    gioca._classifica_apertura(partita)
    assert {tag: partita.headers.get(tag) for tag in board_utils.TAG_DELL_APERTURA} == {
        "ECO": "B90", "Opening": "Sicilian Defense", "Variation": "Najdorf Variation", "SubVariation": "English Attack",
    }


def test_la_chiusura_dell_arbitraggio_scrive_la_sottovariante(monkeypatch):
    """L'intestazione col criterio di pgn-extract sulle mosse della partita,
    anche quelle di prima di una ripresa; il riepilogo di testo riceve la
    stessa voce."""
    from orologic_modules import game_flow

    mosse = (MOSSE_NAJDORF + " Be3 e5").split()
    board = chess.Board()
    for san in mosse:
        board.push_san(san)
    orologio = {"name": "Prova", "same_time": True, "phases": [{"white_time": 300, "black_time": 300, "white_inc": 0, "black_inc": 0, "moves": 0}], "alarms": []}
    dati = {
        "clock_config": orologio, "board_fen": board.fen(), "white_remaining": 250, "black_remaining": 250,
        "white_phase": 0, "black_phase": 0, "white_moves": 6, "black_moves": 6, "active_color": "white", "move_history": list(mosse),
        "move_times": [1.0] * len(mosse), "clocks_history": [299.0] * len(mosse),
        "white_player": "A", "black_player": "B", "pgn_string": f'[White "A"]\n[Black "B"]\n\n{NAJDORF} 6. Be3 e5 *\n',
    }
    monkeypatch.setattr(game_flow.board_utils, "LoadEcoDatabaseWithFEN", lambda _nome="eco.pgn": DB)
    stato, _eco, _salva = game_flow.prepara_la_ripresa(dati)
    salvati, riepiloghi = [], []
    monkeypatch.setattr(game_flow, "salva_pgn_partita", lambda testo, _nome: salvati.append(testo))
    monkeypatch.setattr(game_flow, "Acusticator", lambda *_argomenti, **_opzioni: None)
    monkeypatch.setattr(GBUtils, "enter_escape", lambda _domanda: False)
    monkeypatch.setattr(game_flow.ui, "enter_escape", lambda _domanda: False)
    monkeypatch.setattr(game_flow.ui, "save_text_summary", lambda _stato, _mosse, voce: riepiloghi.append(voce))
    monkeypatch.setattr(game_flow.pyperclip, "copy", lambda _testo: None)
    monkeypatch.setattr(game_flow.clock, "registra_corsa", lambda _stato: None)
    game_flow._finalizza_partita(stato, False)
    assert '[SubVariation "English Attack"]' in salvati[0] and '[Variation "Najdorf Variation"]' in salvati[0]
    assert riepiloghi == [INGLESE]


def test_classifica_scrive_la_sottovariante_e_toglie_le_vecchie(tmp_path, monkeypatch):
    monkeypatch.setattr(archivio_pgn.config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    file = tmp_path / "prova.pgn"
    file.write_text(
        f'[Event "A"]\n[Variation "Vecchia"]\n[SubVariation "Vecchissima"]\n\n{NAJDORF} 6. Be3 e5 *\n\n'
        '[Event "B"]\n[SubVariation "Vecchia"]\n\n1. e4 c5 2. Nf3 *\n',
        encoding="utf-8",
    )
    archivio, _righe = archivio_pgn.carica("file", str(file))
    cambi = archivio_pgn.classifica(archivio, [0, 1], DB)
    assert '[Variation "Najdorf Variation"]' in cambi[0] and '[SubVariation "English Attack"]' in cambi[0]
    assert "Vecchi" not in cambi[0]
    assert '[ECO "B20"]' in cambi[1] and '[Opening "Sicilian Defense"]' in cambi[1]
    assert "[Variation " not in cambi[1] and "[SubVariation " not in cambi[1]


def test_metti_le_intestazioni_toglie_quelle_a_none():
    testo = '[Event "A"]\n[Variation "X"]\n\n1. e4 *'
    assert archivio_pgn.metti_le_intestazioni(testo, {"ECO": "B00", "Variation": None, "SubVariation": None}) == '[Event "A"]\n[ECO "B00"]\n\n1. e4 *'
    # R200: di due righe dello stesso tag se ne andava solo la prima.
    doppie = '[Event "A"]\n[Variation "Prima"]\n[Variation "Seconda"]\n[ECO "A00"]\n[ECO "A01"]\n\n1. e4 *'
    assert archivio_pgn.metti_le_intestazioni(doppie, {"ECO": "B00", "Variation": None}) == '[Event "A"]\n[ECO "B00"]\n\n1. e4 *'


def test_l_albero_dice_la_sottovariante():
    assert aperture.nome_della_voce(INGLESE) == "B90 Sicilian Defense, Najdorf Variation, English Attack"
    albero = aperture.costruisci(DB)
    board = chess.Board()
    giocate = []
    for san in INGLESE["moves"]:
        giocate.append(board.parse_san(san))
        board.push(giocate[-1])
    partita = aperture.partita(aperture.trova(albero, giocate))
    assert partita.headers["SubVariation"] == "English Attack" and partita.headers["Variation"] == "Najdorf Variation"


def test_il_riepilogo_testuale_dice_la_sottovariante(tmp_path, monkeypatch):
    from orologic_modules import config, ui

    monkeypatch.setattr(config, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    partita = chess.pgn.read_game(io.StringIO('[White "A"]\n[Black "B"]\n\n1. e4 c5 *'))
    stato = types.SimpleNamespace(pgn_game=partita, white_remaining=60, black_remaining=60)
    ui.save_text_summary(stato, ["e4", "c5"], INGLESE)
    testo = next((tmp_path / "txt").iterdir()).read_text(encoding="utf-8")
    assert "Apertura: B90 - Sicilian Defense (Najdorf Variation, English Attack)\nLista Mosse:" in testo
