# Orologic, prove delle impostazioni del motore in settings/motore.json (issue 95).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""Il file e' del solo computer: nasce dal database della 9.15.3, non torna
mai nel database, e un database arrivato da un altro computer non lo tocca."""

import glob
import json
import os
import pathlib
import shutil
import subprocess
import threading

import pytest

from orologic_modules import config, engine, storage

GIGANTE = {"engine_path": "engine\\stockfish\\universal.exe", "engine_is_relative": True, "hash_size": 2048, "num_cores": 28, "skill_level": 20, "move_overhead": 0}
ALTRO = {**GIGANTE, "engine_path": "engine\\stockfish\\avx2.exe", "num_cores": 8}


@pytest.fixture(autouse=True)
def _pulite(impostazioni_rimesse, monkeypatch):
    monkeypatch.setattr(storage.os, "cpu_count", lambda: 28)
    monkeypatch.setitem(storage._MOTORE, "scrittura_fallita", float("-inf"))
    for percorso in (storage.file_del_motore(), storage.copia_di_riserva()):
        if os.path.exists(percorso):
            os.remove(percorso)


def _nel_database(**voci):
    """Scrive le voci nel file del database, come le lascia un altro
    computer, senza passare da storage."""
    with open(config.DB_FILE, encoding="utf-8") as f:
        dati = json.load(f)
    dati.update(voci)
    with open(config.DB_FILE, "w", encoding="utf-8") as f:
        json.dump(dati, f)


def _su_disco(percorso):
    with open(percorso, encoding="utf-8") as f:
        return json.load(f)


@pytest.mark.parametrize("prima", ["LoadDB", "LoadEngine"])
def test_nasce_dal_database_di_prima(prima):
    _nel_database(engine_config=GIGANTE)
    getattr(storage, prima)()
    assert storage.LoadEngine() == GIGANTE == _su_disco(storage.file_del_motore())
    storage.SetValue("volume", 0.5)
    assert "engine_config" not in _su_disco(config.DB_FILE)
    assert "engine_config" not in _su_disco(storage.copia_di_riserva())


def test_il_database_di_un_altro_computer_non_conta():
    """Quello che e' successo il 23 dicembre 2026: il pull porta un percorso
    che qui non c'e'."""
    storage.UpdateEngine(GIGANTE)
    _nel_database(engine_config=ALTRO)
    assert "engine_config" not in storage.LoadDB()
    assert storage.LoadEngine() == GIGANTE


def test_nasce_anche_dalla_copia_di_riserva():
    """Il database si guasta prima del primo avvio con la versione nuova."""
    with open(storage.copia_di_riserva(), "w", encoding="utf-8") as f:
        json.dump({"engine_config": GIGANTE}, f)
    with open(config.DB_FILE, "w", encoding="utf-8") as f:
        f.write("{")
    assert storage.LoadEngine() == GIGANTE


@pytest.mark.parametrize("prima", ["SetValue", "LoadEngine"])
def test_sugli_altri_computer_nasce_dalla_loro_copia_di_riserva(prima, monkeypatch):
    """Il pull porta insieme il programma nuovo e il database gia' senza la
    voce: la copia di riserva, che non viaggia, ha ancora quella di qui. Si
    prende prima che il primo salvataggio, all'avvio, la copra."""
    with open(storage.copia_di_riserva(), "w", encoding="utf-8") as f:
        json.dump({"engine_config": {**ALTRO, "num_cores": 28}}, f)
    monkeypatch.setattr(storage.os, "cpu_count", lambda: 8)
    if prima == "SetValue":
        storage.SetValue("launch_count", 5)
        assert "engine_config" not in _su_disco(storage.copia_di_riserva())
    # I core del computer grande non arrivano su quello piccolo.
    assert storage.LoadEngine() == ALTRO


def test_la_copia_di_riserva_vince_sul_database():
    """Il pull porta il programma nuovo insieme alla voce di un altro
    computer: valgono le impostazioni di qui, che sono nella riserva."""
    with open(storage.copia_di_riserva(), "w", encoding="utf-8") as f:
        json.dump({"engine_config": GIGANTE}, f)
    _nel_database(engine_config=ALTRO)
    storage.SetValue("launch_count", 5)
    assert storage.LoadEngine() == GIGANTE


@pytest.mark.parametrize("tenuto", ["database", "riserva"])
def test_un_file_tenuto_al_primo_avvio_non_fa_perdere_niente(tenuto, monkeypatch, capsys):
    """Un altro programma tiene il database, o la riserva, durante il primo
    avvio: il motore si cerca, ma i valori di partenza non si scrivono, e le
    impostazioni vere arrivano appena il file si libera."""
    percorso = config.DB_FILE if tenuto == "database" else storage.copia_di_riserva()
    if tenuto == "database":
        _nel_database(engine_config=GIGANTE)
    else:
        # Il pull ha portato la voce di un altro computer.
        _nel_database(engine_config=ALTRO)
        with open(percorso, "w", encoding="utf-8") as f:
            json.dump({"engine_config": GIGANTE}, f)
    vera = storage.leggi_json

    def leggi(file):
        if file == percorso:
            raise PermissionError("occupato")
        return vera(file)

    with monkeypatch.context() as guasto:
        guasto.setattr(storage, "leggi_json", leggi)
        assert storage.LoadEngine() == {}
        assert storage.UpdateEngine({"hash_size": 128}) is False
        storage.SetValue("launch_count", 5)
        assert not os.path.exists(storage.file_del_motore())
    assert "Impostazioni del motore non salvate" in capsys.readouterr().out
    assert storage.LoadEngine() == GIGANTE


def test_la_scrittura_fallita_non_rallenta_ogni_lettura(monkeypatch):
    """Una cartella che non si lascia scrivere: solo la prima lettura del
    database riprova, le altre provano una volta."""
    _nel_database(engine_config=GIGANTE)
    tentativi = []

    def scrivi(percorso, dati, indent=4):
        tentativi.append(percorso)
        raise PermissionError("vietato")

    monkeypatch.setattr(storage, "PAUSA_FRA_I_TENTATIVI", 0)
    monkeypatch.setattr(storage, "scrivi_json", scrivi)
    storage.LoadDB()
    assert len(tentativi) == storage.TENTATIVI_DI_SCRITTURA
    storage.LoadDB()
    assert len(tentativi) == storage.TENTATIVI_DI_SCRITTURA + 1


def test_nessuno_cerca_il_motore_nel_database():
    """La voce vecchia la conosce soltanto storage: chi la leggesse ancora
    dal database troverebbe sempre i valori di partenza."""
    radice = pathlib.Path(config.__file__).parent
    chi = {file.name for file in radice.rglob("*.py") if '"engine_config"' in file.read_text(encoding="utf-8")}
    assert chi == {"storage.py"}


def test_senza_niente_e_vuoto():
    _nel_database(engine_config={})
    assert storage.LoadEngine() == {}
    assert not os.path.exists(storage.file_del_motore())


def test_se_non_si_scrive_la_voce_resta(monkeypatch):
    _nel_database(engine_config=GIGANTE)
    with monkeypatch.context() as guasto:
        guasto.setattr(storage, "PAUSA_FRA_I_TENTATIVI", 0)
        guasto.setattr(storage, "scrivi_json", lambda *a, **k: (_ for _ in ()).throw(OSError("pieno")))
        assert storage.LoadDB()["engine_config"] == GIGANTE
        # E intanto il motore si trova lo stesso.
        assert storage.LoadEngine() == GIGANTE
    assert storage.LoadEngine() == GIGANTE
    assert "engine_config" not in storage.LoadDB()


def test_se_non_si_scrive_valgono_quelle_di_qui(monkeypatch):
    """motore.json non si scrive, e il database ha la voce di un altro
    computer: valgono quelle della riserva, e un salvataggio non le perde."""
    with open(storage.copia_di_riserva(), "w", encoding="utf-8") as f:
        json.dump({"engine_config": GIGANTE}, f)
    _nel_database(engine_config=ALTRO)
    vera = storage.scrivi_json

    def scrivi(percorso, dati, indent=4):
        if percorso == storage.file_del_motore():
            raise PermissionError("vietato")
        return vera(percorso, dati, indent)

    with monkeypatch.context() as guasto:
        guasto.setattr(storage, "PAUSA_FRA_I_TENTATIVI", 0)
        guasto.setattr(storage, "scrivi_json", scrivi)
        assert storage.LoadEngine() == GIGANTE
        storage.SetValue("launch_count", 5)
        assert storage.LoadEngine() == GIGANTE
    assert storage.LoadEngine() == GIGANTE == _su_disco(storage.file_del_motore())


def test_si_aggiorna_un_valore_per_volta():
    storage.UpdateEngine(GIGANTE)
    assert storage.UpdateEngine({"num_cores": 4}) is True and storage.salvataggio_riuscito()
    assert storage.LoadEngine() == {**GIGANTE, "num_cores": 4}


@pytest.mark.parametrize("contenuto", ["{", "[1, 2]"])
def test_guasto_si_mette_da_parte(contenuto, capsys):
    with open(storage.file_del_motore(), "w", encoding="utf-8") as f:
        f.write(contenuto)
    assert storage.LoadEngine() == {}
    assert "Le impostazioni del motore non sono leggibili." in capsys.readouterr().out
    copie = glob.glob(storage.file_del_motore() + ".danneggiato-*")
    assert len(copie) == 1
    assert storage.UpdateEngine(GIGANTE) and storage.LoadEngine() == GIGANTE


def test_guasto_che_non_si_sposta_non_si_copre(monkeypatch):
    with open(storage.file_del_motore(), "w", encoding="utf-8") as f:
        f.write("{ a meta'")
    monkeypatch.setattr(storage, "metti_da_parte", lambda _percorso: None)
    assert storage.LoadEngine() == {}
    assert storage.UpdateEngine({"num_cores": 1}) is False
    with open(storage.file_del_motore(), encoding="utf-8") as f:
        assert f.read() == "{ a meta'"


def test_i_valori_di_partenza_non_coprono_quelli_veri(monkeypatch, tmp_path):
    """Il file si libera mentre InitEngine cerca il motore: i valori di
    partenza riempiono solo quello che manca."""
    storage.UpdateEngine(GIGANTE)
    vera, tenuto = storage.leggi_json, [True]

    def leggi(file):
        if tenuto[0] and file == storage.file_del_motore():
            raise PermissionError("occupato")
        return vera(file)

    def cerca():
        tenuto[0] = False
        (tmp_path / "finto.exe").write_bytes(b"")
        return str(tmp_path), "finto.exe", False

    def popen(*_a, **_k):
        raise OSError("finto")

    monkeypatch.setattr(storage, "leggi_json", leggi)
    monkeypatch.setattr(engine, "SearchForEngine", cerca)
    monkeypatch.setattr(engine.chess.engine.SimpleEngine, "popen_uci", popen)
    monkeypatch.setattr(engine, "ENGINE", None)
    engine.InitEngine()
    assert not tenuto[0] and storage.LoadEngine() == GIGANTE


def test_una_scrittura_rifiutata_una_volta_si_riprova(monkeypatch):
    vero, rifiutati = os.replace, []

    def replace(sorgente, destinazione):
        if not rifiutati:
            rifiutati.append(sorgente)
            raise PermissionError("occupato")
        return vero(sorgente, destinazione)

    monkeypatch.setattr(storage.os, "replace", replace)
    assert storage.UpdateEngine(GIGANTE) is True
    assert rifiutati and storage.LoadEngine() == GIGANTE


def test_due_fili_non_si_coprono():
    """La finestra e il filo del motore scrivono insieme voci diverse."""
    storage.UpdateEngine(GIGANTE)
    partenza = threading.Barrier(2)

    def scrivi(voce):
        for n in range(1, 21):
            partenza.wait(10)
            storage.UpdateEngine({voce: n})

    fili = [threading.Thread(target=scrivi, args=(voce,)) for voce in ("hash_size", "move_overhead")]
    for filo in fili:
        filo.start()
    for filo in fili:
        filo.join(30)
    assert storage.LoadEngine() == {**GIGANTE, "hash_size": 20, "move_overhead": 20}


def test_chi_le_usa_le_riceve(monkeypatch):
    """Il livello con cui si analizza, e i dati del rapporto."""
    storage.UpdateEngine({**GIGANTE, "skill_level": 7})
    dati = []

    class Motore:
        def __init__(self):
            self.options = {"Skill Level": None}
            self.id = {"name": "Finto", "author": "Nessuno"}

        def configure(self, opzioni):
            dati.append(opzioni)

    monkeypatch.setattr(engine, "ENGINE", Motore())
    prima = dict(engine.forza)
    try:
        engine.forza_della_configurazione()
        assert dati == [{"Skill Level": 7}] and engine.forza["valore"] == 7
    finally:
        engine.forza.clear()
        engine.forza.update(prima)
    assert engine._dati_motore()["options"] == {"Hash": 2048, "Threads": 28, "Skill Level": 7}


def test_il_motore_accanto_a_orologic_si_salva_relativo():
    engine.scegli_il_motore(config.percorso_salvataggio(os.path.join("engine", "stockfish", "s.exe")))
    cfg = storage.LoadEngine()
    assert cfg == {"engine_path": os.path.join("engine", "stockfish", "s.exe"), "engine_is_relative": True}


def test_illeggibile_non_si_copre(monkeypatch, capsys):
    """Tenuto da un altro programma: niente si scrive, e lo si dice."""
    storage.UpdateEngine(GIGANTE)

    def chiuso(percorso):
        raise PermissionError("occupato")

    with monkeypatch.context() as guasto:
        guasto.setattr(storage, "leggi_json", chiuso)
        assert storage.LoadEngine() == {}
        assert storage.UpdateEngine({"num_cores": 1}) is False and not storage.salvataggio_riuscito()
    assert "Impostazioni del motore non salvate: il file non si lascia leggere" in capsys.readouterr().out
    assert storage.LoadEngine() == GIGANTE


def test_prima_la_cartella_di_orologic(monkeypatch, tmp_path):
    """La cartella delle versioni vecchie si guarda per ultima: lo Stockfish
    18 rimasto li' vinceva sul 19 scaricato."""
    vecchia = tmp_path / "dati" / "Orologic" / "Engine" / "stockfish"
    nuova = tmp_path / "engine" / "stockfish"
    vecchia.mkdir(parents=True)
    (vecchia / "stockfish18.exe").write_bytes(b"")
    monkeypatch.setattr(engine.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "dati"))
    monkeypatch.setattr(engine, "percorso_salvataggio", lambda nome: str(tmp_path / nome))
    assert engine.SearchForEngine()[:2] == (str(vecchia), "stockfish18.exe")
    nuova.mkdir(parents=True)
    (nuova / "stockfish19.exe").write_bytes(b"")
    assert engine.SearchForEngine()[:2] == (str(nuova), "stockfish19.exe")


def test_resta_fuori_dal_repository():
    """Il file, i suoi provvisori e le copie messe da parte."""
    radice = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    nomi = ["settings/motore.json", "settings/motore.json.danneggiato-20261223-190000", "settings/motore.json.x.tmp"]
    git = shutil.which("git")
    if git is None:
        pytest.skip("git non c'e'")
    esito = subprocess.run([git, "check-ignore", *nomi], cwd=radice, capture_output=True, text=True, check=False)
    if esito.returncode == 128:
        pytest.skip("non e' un repository")
    assert esito.stdout.split() == nomi
