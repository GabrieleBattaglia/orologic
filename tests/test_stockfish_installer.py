# Orologic, prove dell'installazione di Stockfish (rilievo R109 della
# verifica della revisione 2).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""L'aggiornamento di Stockfish sostituisce solo il programma: i file
dell'utente nella cartella del motore restano, anche nelle sottocartelle e
anche quando il nome comincia per stockfish. Il programma si riconosce
dall'elenco dei file del suo archivio, che l'installazione scrive accanto.
Lo scaricamento e' finto: l'archivio e' uno zip fatto qui, e la rete non si
tocca. La cartella del motore e' quella delle prove."""

import os
import shutil
import zipfile

import pytest

from orologic_modules import config, stockfish_installer

ESEGUIBILE = "stockfish-windows-x86-64-avx2.exe"


def _scrivi(percorso, testo):
    os.makedirs(os.path.dirname(percorso), exist_ok=True)
    with open(percorso, "w", encoding="utf-8") as file:
        file.write(testo)


def _leggi(percorso):
    with open(percorso, encoding="utf-8") as file:
        return file.read()


def _archivio(percorso, file):
    with zipfile.ZipFile(percorso, "w") as zip_scritto:
        for nome, testo in file.items():
            zip_scritto.writestr(nome, testo)
    return percorso


@pytest.fixture
def motore(tmp_path, monkeypatch):
    cartella = config.percorso_salvataggio("engine")
    shutil.rmtree(cartella, ignore_errors=True)
    monkeypatch.setattr(stockfish_installer, "GetLatestStockfishURL", lambda: "https://example.invalid/stockfish.zip")
    scaricati = []

    def scarica(_indirizzo, percorso):
        shutil.copyfile(scaricati.pop(0), percorso)

    monkeypatch.setattr(stockfish_installer, "_scarica_file", scarica)
    yield cartella, scaricati, tmp_path
    for resto in (cartella, cartella + ".vecchio", cartella + ".nuovo"):
        shutil.rmtree(resto, ignore_errors=True)


def test_l_aggiornamento_tiene_i_file_dell_utente(motore):
    """R109: i file del programma si riconoscevano dal nome che comincia per
    stockfish, e solo nella radice della cartella: le note dell'utente, una
    versione tenuta apposta e un libro nella sottocartella del programma
    restavano nella cartella vecchia, che subito dopo si cancellava."""
    cartella, scaricati, tmp_path = motore
    # Stockfish installato da una versione di Orologic di prima, senza
    # l'elenco dell'archivio, e i file messi li' dall'utente.
    _scrivi(os.path.join(cartella, "stockfish", ESEGUIBILE), "vecchio")
    _scrivi(os.path.join(cartella, "stockfish", "AUTHORS"), "autori vecchi")
    _scrivi(os.path.join(cartella, "Stockfish_note.txt"), "le mie note")
    _scrivi(os.path.join(cartella, "stockfish-17", "stockfish-17.exe"), "tenuta apposta")
    _scrivi(os.path.join(cartella, "stockfish", "libri", "apertura.bin"), "il mio libro")
    scaricati.append(_archivio(tmp_path / "nuovo.zip", {f"stockfish/{ESEGUIBILE}": "nuovo", "stockfish/AUTHORS": "autori nuovi", "stockfish/README.md": "leggimi"}))
    radice, eseguibile = stockfish_installer.DownloadAndInstallEngine()
    assert (os.path.normcase(radice), eseguibile) == (os.path.normcase(os.path.join(cartella, "stockfish")), ESEGUIBILE)
    assert _leggi(os.path.join(cartella, "stockfish", ESEGUIBILE)) == "nuovo"
    assert _leggi(os.path.join(cartella, "stockfish", "AUTHORS")) == "autori nuovi"
    assert _leggi(os.path.join(cartella, "Stockfish_note.txt")) == "le mie note"
    assert _leggi(os.path.join(cartella, "stockfish-17", "stockfish-17.exe")) == "tenuta apposta"
    assert _leggi(os.path.join(cartella, "stockfish", "libri", "apertura.bin")) == "il mio libro"
    assert not os.path.exists(cartella + ".vecchio") and not os.path.exists(cartella + ".nuovo")
    # L'elenco dell'archivio sta accanto: all'aggiornamento dopo, un file
    # del programma che l'archivio nuovo non ha piu' se ne va, quelli
    # dell'utente restano.
    elenco = stockfish_installer.leggi_l_elenco(cartella)
    assert os.path.join("stockfish", "README.md") in elenco and "Stockfish_note.txt" not in elenco
    scaricati.append(_archivio(tmp_path / "dopo.zip", {f"stockfish/{ESEGUIBILE}": "dopo"}))
    stockfish_installer.DownloadAndInstallEngine()
    assert _leggi(os.path.join(cartella, "stockfish", ESEGUIBILE)) == "dopo"
    assert not os.path.exists(os.path.join(cartella, "stockfish", "README.md"))
    assert not os.path.exists(os.path.join(cartella, "stockfish", "AUTHORS"))
    assert _leggi(os.path.join(cartella, "Stockfish_note.txt")) == "le mie note"
    assert _leggi(os.path.join(cartella, "stockfish", "libri", "apertura.bin")) == "il mio libro"


def test_la_riga_dei_file_rimasti_dice_il_numero_e_le_cartelle(motore, capsys):
    """R150: dopo un aggiornamento la riga Nella cartella del motore
    restano anche nominava ogni file dell'utente uno per uno: con 290 file
    erano 5840 caratteri per la voce e la barra. Ora il numero e i soli
    nomi di primo livello."""
    cartella, scaricati, tmp_path = motore
    _scrivi(os.path.join(cartella, "stockfish", ESEGUIBILE), "vecchio")
    _scrivi(os.path.join(cartella, "note.txt"), "le mie note")
    for numero in range(30):
        _scrivi(os.path.join(cartella, "libri", f"libro{numero:02d}.bin"), "un libro")
    scaricati.append(_archivio(tmp_path / "nuovo.zip", {f"stockfish/{ESEGUIBILE}": "nuovo"}))
    capsys.readouterr()
    stockfish_installer.DownloadAndInstallEngine()
    riga = next(riga for riga in capsys.readouterr().out.splitlines() if "restano" in riga)
    assert "31" in riga and "libri" in riga and "note.txt" in riga and "libro07" not in riga
    assert _leggi(os.path.join(cartella, "libri", "libro07.bin")) == "un libro"


def test_senza_elenco_l_eseguibile_configurato_non_resta(motore, impostazioni_rimesse):
    """R150: da un'installazione senza l'elenco, come la cartella engine di
    oggi, l'eseguibile vecchio restava come file dell'utente quando il nuovo
    ha un altro nome, e la ricerca del motore lo trovava per primo."""
    from orologic_modules import storage

    cartella, scaricati, tmp_path = motore
    vecchio = os.path.join(cartella, "stockfish", "stockfish-vecchio.exe")
    _scrivi(vecchio, "vecchio")
    _scrivi(os.path.join(cartella, "note.txt"), "le mie note")
    storage.UpdateEngine({"engine_path": os.path.join("engine", "stockfish", "stockfish-vecchio.exe"), "engine_is_relative": True})
    scaricati.append(_archivio(tmp_path / "nuovo.zip", {f"stockfish/{ESEGUIBILE}": "nuovo"}))
    stockfish_installer.DownloadAndInstallEngine()
    assert not os.path.exists(vecchio)
    assert _leggi(os.path.join(cartella, "stockfish", ESEGUIBILE)) == "nuovo"
    assert _leggi(os.path.join(cartella, "note.txt")) == "le mie note"


def test_la_cartella_vecchia_rimasta_non_si_cancella_coi_file_dentro(motore):
    """R150: se un aggiornamento non aveva potuto riportare tutto, la
    cartella di prima restava, con dentro file dell'utente; l'aggiornamento
    dopo la cancellava per prima cosa, senza riportarli. Con l'elenco del
    suo programma i file dell'utente tornano nella cartella del motore, e il
    programma vecchio no; senza elenco la cartella si mette da parte, col
    nome e l'ora, perche' i file dell'utente non si distinguono."""
    cartella, scaricati, tmp_path = motore
    vecchia = cartella + ".vecchio"
    _scrivi(os.path.join(cartella, "stockfish", ESEGUIBILE), "vecchio")
    _scrivi(os.path.join(vecchia, "stockfish", "stockfish-di-prima.exe"), "di prima")
    _scrivi(os.path.join(vecchia, stockfish_installer.ELENCO), os.path.join("stockfish", "stockfish-di-prima.exe") + "\n")
    _scrivi(os.path.join(vecchia, "rimasto.bin"), "rimasto da prima")
    scaricati.append(_archivio(tmp_path / "nuovo.zip", {f"stockfish/{ESEGUIBILE}": "nuovo"}))
    stockfish_installer.DownloadAndInstallEngine()
    assert _leggi(os.path.join(cartella, "rimasto.bin")) == "rimasto da prima"
    assert not os.path.exists(os.path.join(cartella, "stockfish", "stockfish-di-prima.exe"))
    assert not os.path.exists(vecchia)
    # Senza elenco.
    _scrivi(os.path.join(vecchia, "stockfish", "stockfish-di-prima.exe"), "di prima")
    _scrivi(os.path.join(vecchia, "altro.bin"), "rimasto da prima")
    scaricati.append(_archivio(tmp_path / "dopo.zip", {f"stockfish/{ESEGUIBILE}": "dopo"}))
    stockfish_installer.DownloadAndInstallEngine()
    messe_da_parte = [nome for nome in os.listdir(os.path.dirname(cartella)) if nome.startswith(os.path.basename(vecchia) + "-")]
    assert len(messe_da_parte) == 1
    da_parte = os.path.join(os.path.dirname(cartella), messe_da_parte[0])
    try:
        assert _leggi(os.path.join(da_parte, "altro.bin")) == "rimasto da prima"
        assert not os.path.exists(os.path.join(cartella, "stockfish", "stockfish-di-prima.exe"))
    finally:
        shutil.rmtree(da_parte, ignore_errors=True)


def test_un_file_dell_utente_omonimo_non_si_perde(motore):
    """R211: nella cartella rimasta da un aggiornamento passato, un file
    dell'utente con lo stesso nome di uno della cartella del motore, ma
    diverso, si saltava in silenzio e si cancellava con la cartella. Ora la
    cartella si mette da parte, col nome e l'ora."""
    cartella, scaricati, tmp_path = motore
    vecchia = cartella + ".vecchio"
    _scrivi(os.path.join(cartella, "stockfish", ESEGUIBILE), "vecchio")
    _scrivi(os.path.join(cartella, "note.txt"), "le note di adesso")
    _scrivi(os.path.join(vecchia, "stockfish", "stockfish-di-prima.exe"), "di prima")
    _scrivi(os.path.join(vecchia, stockfish_installer.ELENCO), os.path.join("stockfish", "stockfish-di-prima.exe") + "\n")
    _scrivi(os.path.join(vecchia, "note.txt"), "le note di prima")
    scaricati.append(_archivio(tmp_path / "nuovo.zip", {f"stockfish/{ESEGUIBILE}": "nuovo"}))
    stockfish_installer.DownloadAndInstallEngine()
    messe_da_parte = [nome for nome in os.listdir(os.path.dirname(cartella)) if nome.startswith(os.path.basename(vecchia) + "-")]
    try:
        assert len(messe_da_parte) == 1
        assert _leggi(os.path.join(os.path.dirname(cartella), messe_da_parte[0], "note.txt")) == "le note di prima"
        assert _leggi(os.path.join(cartella, "note.txt")) == "le note di adesso"
    finally:
        for nome in messe_da_parte:
            shutil.rmtree(os.path.join(os.path.dirname(cartella), nome), ignore_errors=True)


def test_senza_elenco_un_altro_motore_configurato_resta(motore, impostazioni_rimesse):
    """R168, regressione di R150: senza l'elenco, l'eseguibile della
    configurazione si toglieva qualunque motore fosse. Con lc0 nella
    cartella engine, scaricando Stockfish lc0.exe si cancellava senza
    cestino, e i suoi pesi restavano. Ora si toglie solo se e' Stockfish,
    riconosciuto come nell'archivio dal nome."""
    from orologic_modules import storage

    cartella, scaricati, tmp_path = motore
    lc0 = os.path.join(cartella, "lc0", "lc0.exe")
    _scrivi(lc0, "un altro motore")
    _scrivi(os.path.join(cartella, "lc0", "pesi.pb.gz"), "i suoi pesi")
    _scrivi(os.path.join(cartella, "stockfish", "stockfish-vecchio.exe"), "vecchio")
    storage.UpdateEngine({"engine_path": os.path.join("engine", "lc0", "lc0.exe"), "engine_is_relative": True})
    scaricati.append(_archivio(tmp_path / "nuovo.zip", {f"stockfish/{ESEGUIBILE}": "nuovo"}))
    stockfish_installer.DownloadAndInstallEngine()
    assert _leggi(lc0) == "un altro motore"
    assert _leggi(os.path.join(cartella, "lc0", "pesi.pb.gz")) == "i suoi pesi"
    assert _leggi(os.path.join(cartella, "stockfish", ESEGUIBILE)) == "nuovo"
    # R209: il vecchio Stockfish non configurato, nella cartella dove il
    # nuovo mette il suo, se ne va; restava per sempre, come file dell'utente.
    assert not os.path.exists(os.path.join(cartella, "stockfish", "stockfish-vecchio.exe"))


def test_una_cartella_tenuta_un_momento_da_un_altro_programma_si_sposta(motore, capsys, windows_rifiuta_una_volta):
    """L'antivirus tiene un file appena scritto per qualche millesimo di
    secondo, e Windows rifiuta di spostare la cartella che lo contiene:
    l'installazione si fermava con Sostituzione non riuscita, a scaricamento
    fatto, e due prove di questo file cadevano una volta su molte (22
    dicembre 2026)."""
    cartella, scaricati, tmp_path = motore
    vecchia = cartella + ".vecchio"
    _scrivi(os.path.join(cartella, "stockfish", ESEGUIBILE), "vecchio")
    _scrivi(os.path.join(cartella, "note.txt"), "le mie note")
    scaricati.append(_archivio(tmp_path / "nuovo.zip", {f"stockfish/{ESEGUIBILE}": "nuovo"}))
    radice, eseguibile = stockfish_installer.DownloadAndInstallEngine()
    assert (os.path.normcase(radice), eseguibile) == (os.path.normcase(os.path.join(cartella, "stockfish")), ESEGUIBILE)
    assert windows_rifiuta_una_volta == [cartella, cartella + ".nuovo", os.path.join(vecchia, "note.txt")]
    uscita = capsys.readouterr().out
    assert "Sostituzione non riuscita" not in uscita and "Non sono riuscita a riportare" not in uscita
    assert _leggi(os.path.join(cartella, "stockfish", ESEGUIBILE)) == "nuovo"
    assert _leggi(os.path.join(cartella, "note.txt")) == "le mie note"
    assert not os.path.exists(vecchia)


def test_la_cartella_vecchia_che_non_si_sposta_non_si_cancella(motore, monkeypatch, capsys):
    """R168: se la cartella di un aggiornamento passato non si lasciava
    mettere da parte, l'errore si ingoiava e la riga dopo la cancellava lo
    stesso, coi file dell'utente dentro. Ora l'aggiornamento si ferma, e i
    file restano."""
    cartella, scaricati, tmp_path = motore
    vecchia = cartella + ".vecchio"
    _scrivi(os.path.join(cartella, "stockfish", ESEGUIBILE), "vecchio")
    _scrivi(os.path.join(vecchia, "mio.bin"), "il mio file")
    scaricati.append(_archivio(tmp_path / "nuovo.zip", {f"stockfish/{ESEGUIBILE}": "nuovo"}))
    vero_replace = os.replace

    def replace(sorgente, destinazione):
        if os.path.normcase(os.path.abspath(sorgente)) == os.path.normcase(os.path.abspath(vecchia)):
            raise PermissionError("in uso")
        return vero_replace(sorgente, destinazione)

    monkeypatch.setattr(stockfish_installer.os, "replace", replace)
    monkeypatch.setattr(stockfish_installer.storage, "ATTESA_DELLA_CARTELLA", 0.05)
    assert stockfish_installer.DownloadAndInstallEngine() == (None, None)
    assert _leggi(os.path.join(vecchia, "mio.bin")) == "il mio file"
    assert _leggi(os.path.join(cartella, "stockfish", ESEGUIBILE)) == "vecchio"
    assert "resta invariato" in capsys.readouterr().out


def test_uno_scaricamento_troncato_non_fa_cadere(monkeypatch, tmp_path):
    """R168: _scarica_file prendeva solo OSError, e uno scaricamento a
    pezzi troncato, IncompleteRead, faceva cadere l'installazione."""
    import http.client

    class Risposta:
        def __init__(self):
            self.headers = {"content-length": "100"}

        def __enter__(self):
            return self

        def __exit__(self, *_errore):
            return False

        def read(self, _quanto):
            raise http.client.IncompleteRead(b"", 100)

    monkeypatch.setattr(stockfish_installer.rete, "apri", lambda *_a, **_k: (Risposta(), None))
    errore = stockfish_installer._scarica_file("https://example.invalid/stockfish.zip", str(tmp_path / "stockfish.zip"))
    assert errore and "interrotto" in errore


def test_un_percorso_del_motore_che_non_e_testo_non_fa_cadere(motore, impostazioni_rimesse):
    """R168: un engine_path che non e' testo, da un file ritoccato,
    faceva cadere l'installazione a scaricamento fatto."""
    from orologic_modules import storage

    cartella, scaricati, tmp_path = motore
    _scrivi(os.path.join(cartella, "stockfish", ESEGUIBILE), "vecchio")
    storage.UpdateEngine({"engine_path": 5, "engine_is_relative": True})
    scaricati.append(_archivio(tmp_path / "nuovo.zip", {f"stockfish/{ESEGUIBILE}": "nuovo"}))
    stockfish_installer.DownloadAndInstallEngine()
    assert _leggi(os.path.join(cartella, "stockfish", ESEGUIBILE)) == "nuovo"


def test_le_righe_col_numero_hanno_la_forma_per_uno(motore, capsys):
    """R178, con la scelta di Gabriele del 30 novembre 2026: ogni frase col
    numero prende la forma per uno, come "Un'altra riga nell'area.". Prima
    usciva "restano anche 1 file che non sono di Stockfish", e "e altri 1"."""
    from orologic_modules import config

    cartella, scaricati, tmp_path = motore
    _scrivi(os.path.join(cartella, "stockfish", ESEGUIBILE), "vecchio")
    _scrivi(os.path.join(cartella, "note.txt"), "le mie note")
    scaricati.append(_archivio(tmp_path / "nuovo.zip", {f"stockfish/{ESEGUIBILE}": "nuovo"}))
    capsys.readouterr()
    stockfish_installer.DownloadAndInstallEngine()
    assert "Nella cartella del motore resta anche un file che non e' di Stockfish: note.txt." in capsys.readouterr().out
    assert stockfish_installer._in_breve([f"f{numero}" for numero in range(9)]).endswith(" e un altro")
    assert stockfish_installer._in_breve([f"f{numero}" for numero in range(10)]).endswith(" e altri 2")
    assert stockfish_installer._riga_dei_non_riportati(["uno.bin"], "vecchia") == "Non sono riuscita a riportare un file: uno.bin. La cartella di prima resta in vecchia."
    assert config.con_gli_altri("a, b", 0) == "a, b" and config.con_gli_altri("a, b", 3) == "a, b e altri 3"


def test_l_aggiornamento_accettato_diventa_il_motore(impostazioni_rimesse, monkeypatch, tmp_path):
    """La proposta all'avvio: accettata, il motore configurato e' quello
    nuovo, e memoria e core restano quelli scelti."""
    import GBUtils

    from orologic_modules import engine, storage

    storage.UpdateEngine({"engine_path": "engine/stockfish/stockfish-18.exe", "engine_is_relative": True, "hash_size": 512})
    monkeypatch.setattr(engine, "ENGINE", object())
    monkeypatch.setattr(engine, "ENGINE_NAME", "Stockfish 18")
    monkeypatch.setattr(engine, "CloseEngine", lambda: None)
    monkeypatch.setattr(engine, "InitEngine", lambda: None)
    monkeypatch.setattr(GBUtils, "enter_escape", lambda *_a, **_k: True)
    monkeypatch.setattr(stockfish_installer.rete, "leggi_json", lambda *_a, **_k: ({"tag_name": "sf_19", "name": "Stockfish 19"}, None))
    monkeypatch.setattr(stockfish_installer, "_asset_windows", lambda _dati: ("https://esempio.invalid/x.zip", "x.zip"))
    monkeypatch.setattr(stockfish_installer, "DownloadAndInstallEngine", lambda: (str(tmp_path), "stockfish-19.exe"))
    stockfish_installer.CheckForStockfishUpdatesSilent()
    cfg = storage.LoadEngine()
    assert engine.percorso_assoluto(cfg["engine_path"]) == str(tmp_path / "stockfish-19.exe")
    assert cfg["hash_size"] == 512
