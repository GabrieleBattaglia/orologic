# Orologic, prove del database delle impostazioni (rilievi R7, R29 e R30
# della revisione 2, 26 novembre 2026).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Il database in una cartella temporanea della prova: un errore di lettura
non e' corruzione e non fa scrivere i predefiniti; un file guasto va da
parte e si riparte dall'ultima copia buona; i salvataggi di piu' fili
insieme non si pestano i piedi."""

import builtins
import json
import os
import threading

import pytest

from orologic_modules import config, storage


@pytest.fixture
def database(tmp_path, monkeypatch):
    percorso = tmp_path / "orologic_db.json"
    monkeypatch.setattr(config, "DB_FILE", str(percorso))
    monkeypatch.setattr(storage, "PAUSA_FRA_I_TENTATIVI", 0)
    return percorso


def _scrivi(percorso, dati):
    percorso.write_text(json.dumps(dati), encoding="utf-8")


def test_un_errore_di_lettura_non_tocca_il_database(database, monkeypatch):
    _scrivi(database, {"launch_count": 77})
    vera = builtins.open
    tentativi = []

    def bloccata(file, *a, **k):
        if str(file) == str(database) and not a:
            tentativi.append(file)
            raise PermissionError("tenuto da un altro programma")
        return vera(file, *a, **k)

    monkeypatch.setattr(builtins, "open", bloccata)
    db = storage.UpdateDB(lambda d: d.update(launch_count=d["launch_count"] + 1))
    monkeypatch.setattr(builtins, "open", vera)
    assert isinstance(db, storage.DatabaseNonLetto)
    assert len(tentativi) == storage.TENTATIVI_DI_LETTURA
    # Il database vero e' rimasto com'era, e nessuna copia "danneggiata".
    assert json.loads(database.read_text(encoding="utf-8")) == {"launch_count": 77}
    assert [p.name for p in database.parent.iterdir()] == [database.name]
    assert not storage.SaveDB(db)


def test_un_errore_di_lettura_passeggero_si_riprova(database, monkeypatch):
    _scrivi(database, {"launch_count": 77})
    vera = builtins.open
    errori = [PermissionError("un attimo")]

    def una_volta(file, *a, **k):
        if str(file) == str(database) and not a and errori:
            raise errori.pop()
        return vera(file, *a, **k)

    monkeypatch.setattr(builtins, "open", una_volta)
    assert storage.LoadDB()["launch_count"] == 77


def test_il_file_guasto_riparte_dall_ultima_copia_buona(database, capsys):
    _scrivi(database, {"launch_count": 5})
    db = storage.LoadDB()
    assert storage.SaveDB(db)
    assert os.path.isfile(storage.copia_di_riserva())
    database.write_text("{ guasto", encoding="utf-8")
    ripreso = storage.LoadDB()
    assert ripreso["launch_count"] == 5
    assert "ultima copia buona" in capsys.readouterr().out
    assert any(p.name.startswith("orologic_db.json.danneggiato-") for p in database.parent.iterdir())
    # Il file vero e' tornato buono.
    assert json.loads(database.read_text(encoding="utf-8"))["launch_count"] == 5


def test_un_json_che_non_e_un_oggetto_e_un_guasto(database, capsys):
    _scrivi(database, [1, 2, 3])
    db = storage.LoadDB()
    assert db["clocks"] == []
    assert "non e' leggibile" in capsys.readouterr().out
    assert any(p.name.startswith("orologic_db.json.danneggiato-") for p in database.parent.iterdir())


def test_senza_copia_messa_da_parte_i_predefiniti_non_coprono_il_guasto(database, monkeypatch):
    database.write_text("{ guasto", encoding="utf-8")
    monkeypatch.setattr(storage, "metti_da_parte", lambda percorso: None)
    db = storage.UpdateDB(lambda d: d.update(launch_count=1))
    assert isinstance(db, storage.DatabaseNonLetto)
    assert database.read_text(encoding="utf-8") == "{ guasto"


def test_i_predefiniti_non_si_modificano_da_fuori(database):
    db = storage.LoadDB()
    db["clocks"].append({"name": "prova"})
    assert storage.DEFAULT_DB["clocks"] == []


def test_i_salvataggi_di_piu_fili_non_si_perdono(database):
    _scrivi(database, {"launch_count": 0})

    def conta():
        for _volta in range(20):
            storage.UpdateDB(lambda d: d.update(launch_count=d["launch_count"] + 1))

    fili = [threading.Thread(target=conta) for _filo in range(4)]
    for filo in fili:
        filo.start()
    for filo in fili:
        filo.join()
    assert storage.LoadDB()["launch_count"] == 80
    assert not [p.name for p in database.parent.iterdir() if p.name.endswith(".tmp")]


def test_la_lettura_silenziosa_mette_da_parte_gli_avvisi(database, capsys):
    """R31: la prima lettura, all'importazione, avvisava nel vuoto della
    finestra; ora gli avvisi aspettano Main, che li dice dopo il benvenuto."""
    storage.avvisi_in_sospeso()
    database.write_text("{ guasto", encoding="utf-8")
    storage.LoadDB(silenziosa=True)
    assert capsys.readouterr().out == ""
    avvisi = storage.avvisi_in_sospeso()
    assert avvisi[0].startswith("Il database delle impostazioni non e' leggibile")
    assert storage.avvisi_in_sospeso() == []
    # Le letture di dopo parlano di nuovo.
    database.write_text("{ guasto", encoding="utf-8")
    storage.LoadDB()
    assert "non e' leggibile" in capsys.readouterr().out


def test_i_nomi_salvati_sono_solo_le_differenze():
    """R33: cambiando un nome si salvavano tutti i termini nella lingua del
    momento, che restavano anche passando a un'altra lingua."""
    from orologic_modules import localizzazione

    nomi = localizzazione.predefinito()
    nomi["pieces"]["rook"]["name"] = "rocca"
    nomi["columns"]["a"] = "Alfa"
    assert localizzazione.differenze(nomi) == {"pieces": {"rook": {"name": "rocca"}}, "columns": {"a": "Alfa"}}
    assert localizzazione.differenze(localizzazione.predefinito()) == {}


# R96, R97 e R98: i rilievi bassi.


def test_il_prompt_salvato_in_ansi_si_legge(tmp_path):
    from orologic_modules import modello_prompt

    file = tmp_path / "prompt.txt"
    file.write_bytes("$ commento\n{mossa} è qui\n".encode("cp1252"))
    assert modello_prompt.leggi_file(str(file)) == "{mossa} è qui"


def test_il_volume_e_i_predefiniti(database):
    _scrivi(database, {"volume": 7})
    assert storage.LoadDB()["volume"] == 1.0
    db, _scartati, _completati = storage._normalizza([1, 2])
    db["clocks"].append({"name": "x"})
    assert storage.DEFAULT_DB["clocks"] == []


def test_una_data_nel_futuro_non_e_negativa():
    import datetime

    from orologic_modules import tempo

    adesso = datetime.datetime.now()
    assert "-" not in tempo.fra_date(adesso + datetime.timedelta(hours=3), adesso)


def test_la_correzione_dell_arbitro_sposta_l_inizio_del_turno():
    from orologic_modules import board_utils, controlli

    stato = board_utils.GameState({"phases": [{"white_time": 60, "black_time": 60, "white_inc": 0, "black_inc": 0, "moves": 0, "tipo": "bronstein", "white_ritardo": 5, "black_ritardo": 5}]})
    controlli.inizio_partita(stato)
    prima = stato.controllo["white"]["inizio_turno"]
    controlli.corretto(stato, True, 30)
    assert stato.controllo["white"]["inizio_turno"] == prima + 30


def test_select_clock_dice_gli_orologi_a_parole(monkeypatch):
    """R99: SelectClock mostrava ancora la forma B=N F1:00:05:00+0."""
    from orologic_modules import clock

    mostrate = []
    monkeypatch.setattr(clock, "menu", lambda scelte, **k: mostrate.append(dict(scelte)) or None)
    db = {"clocks": [{"name": "Lampo", "same_time": True, "phases": [{"white_time": 300, "black_time": 300, "white_inc": 3, "black_inc": 3, "moves": 0}]}]}
    clock.SelectClock(db)
    voce = mostrate[0]["Lampo"]
    assert "B=N" not in voce and "F1:" not in voce and "5 minuti" in voce


def _con_la_riserva(database, dati):
    """Il database scritto e salvato una volta, cosi' c'e' anche la copia di
    riserva."""
    _scrivi(database, dati)
    assert storage.SaveDB(storage.LoadDB())
    assert os.path.isfile(storage.copia_di_riserva())


def test_il_database_che_manca_riparte_dalla_riserva(database, capsys):
    """R108: se orologic_db.json mancava e il .bak c'era, si partiva dai
    predefiniti, e il primo salvataggio copriva anche la riserva."""
    _con_la_riserva(database, {"launch_count": 77})
    database.unlink()
    db = storage.LoadDB()
    assert db["launch_count"] == 77
    assert "ultima copia buona" in capsys.readouterr().out
    assert json.loads(database.read_text(encoding="utf-8"))["launch_count"] == 77


def test_la_riserva_che_non_si_lascia_leggere_non_si_copre(database, monkeypatch):
    """R108: col database guasto e la riserva che in quel momento non si
    lasciava leggere, si ripartiva dai predefiniti e li si scriveva sopra la
    riserva buona."""
    _con_la_riserva(database, {"launch_count": 77})
    database.write_text("{ guasto", encoding="utf-8")
    vera = builtins.open
    riserva = storage.copia_di_riserva()

    def bloccata(file, *a, **k):
        if str(file) == riserva and not a:
            raise PermissionError("tenuta da un altro programma")
        return vera(file, *a, **k)

    monkeypatch.setattr(builtins, "open", bloccata)
    db = storage.UpdateDB(lambda d: d.update(launch_count=1))
    monkeypatch.setattr(builtins, "open", vera)
    assert isinstance(db, storage.DatabaseNonLetto)
    with open(riserva, encoding="utf-8") as file:
        assert json.load(file)["launch_count"] == 77


def test_il_database_dei_predefiniti_non_scrive_la_riserva(database):
    """R108: un database nato dai predefiniti, perche' il vero e la riserva
    erano guasti, non si scrive sopra la riserva."""
    _con_la_riserva(database, {"launch_count": 77})
    with open(storage.copia_di_riserva(), "w", encoding="utf-8") as file:
        file.write("{ guasta anche lei")
    database.write_text("{ guasto", encoding="utf-8")
    db = storage.LoadDB()
    assert isinstance(db, storage.DatabasePredefinito)
    assert storage.SaveDB(db)
    with open(storage.copia_di_riserva(), encoding="utf-8") as file:
        assert file.read() == "{ guasta anche lei"


def test_i_nomi_salvati_interi_di_prima_si_sfoltiscono(database):
    """R110: dalla 9.5.26 dei nomi si salvano solo le differenze, ma un
    database di prima teneva il dizionario intero, nella lingua di allora,
    e cambiando lingua pezzi, colonne e giudizi restavano nella vecchia. Al
    caricamento le voci uguali ai nomi di partenza di una lingua qualunque
    dei cataloghi si tolgono, una volta, e restano le scelte vere."""
    import gettext

    from orologic_modules import localizzazione

    inglese = gettext.translation("messages", localedir=config.CARTELLA_LOCALES, languages=["en"]).gettext
    intero = localizzazione.predefinito(inglese)
    assert intero["pieces"]["rook"]["name"] != localizzazione.predefinito()["pieces"]["rook"]["name"]
    intero["columns"]["a"] = "Arezzo"
    _scrivi(database, {"localization": intero})
    dizionario = localizzazione.carica()
    assert dizionario["pieces"]["rook"]["name"] == localizzazione.predefinito()["pieces"]["rook"]["name"]
    assert dizionario["columns"]["a"] == "Arezzo"
    assert storage.LoadDB()["localization"] == {"columns": {"a": "Arezzo"}}
    # Le sole differenze, salvate dopo la 9.5.26, restano come sono, anche
    # quando somigliano ai nomi di un'altra lingua.
    _scrivi(database, {"localization": {"pieces": {"rook": {"name": intero["pieces"]["rook"]["name"]}}}})
    assert localizzazione.carica()["pieces"]["rook"]["name"] == intero["pieces"]["rook"]["name"]


def test_l_avviso_della_prima_lettura_non_dice_il_falso(database, monkeypatch):
    """R135: l'avviso Le modifiche non si salvano, messo da parte alla prima
    lettura, si diceva anche dopo che il database era tornato leggibile e il
    salvataggio era riuscito."""
    _scrivi(database, {"launch_count": 3})
    vera = builtins.open
    storage.avvisi_in_sospeso()

    def bloccata(file, *a, **k):
        if str(file) == str(database) and not a:
            raise PermissionError("tenuto da un altro programma")
        return vera(file, *a, **k)

    monkeypatch.setattr(builtins, "open", bloccata)
    assert isinstance(storage.LoadDB(silenziosa=True), storage.DatabaseNonLetto)
    monkeypatch.setattr(builtins, "open", vera)
    assert storage.UpdateDB(lambda d: d.update(launch_count=4))["launch_count"] == 4
    avvisi = storage.avvisi_in_sospeso()
    assert "Le modifiche non si salvano finche' il database non torna leggibile." not in avvisi
    assert "Ora il database si legge di nuovo, e le modifiche si salvano." in avvisi


def test_la_scrittura_del_database_si_riprova_e_dice_com_e_andata(database, monkeypatch):
    """R136: la scrittura del database non si riprovava, e UpdateDB buttava
    l'esito, quindi chi chiamava diceva salvato quando non lo era."""
    vera = storage.scrivi_json
    tentativi = []

    def a_singhiozzo(percorso, dati, **opzioni):
        tentativi.append(percorso)
        if len(tentativi) <= 2:
            raise PermissionError("tenuto da un altro programma")
        return vera(percorso, dati, **opzioni)

    monkeypatch.setattr(storage, "scrivi_json", a_singhiozzo)
    assert storage.SaveDB({"launch_count": 5})
    assert storage.salvataggio_riuscito()
    monkeypatch.setattr(storage, "scrivi_json", lambda *_a, **_k: (_ for _ in ()).throw(PermissionError("sempre")))
    storage.SetValue("launch_count", 6)
    assert not storage.salvataggio_riuscito()


def test_dopo_una_lettura_fallita_la_successiva_non_dorme(database, monkeypatch):
    """R136: i dieci tentativi di lettura dormivano col lucchetto preso, a
    ogni lettura, finche' il file restava illeggibile."""
    _scrivi(database, {"launch_count": 77})
    vera = builtins.open
    tentativi = []

    def bloccata(file, *a, **k):
        if str(file) == str(database) and not a:
            tentativi.append(file)
            raise PermissionError("tenuto da un altro programma")
        return vera(file, *a, **k)

    monkeypatch.setattr(builtins, "open", bloccata)
    storage.LoadDB()
    assert len(tentativi) == storage.TENTATIVI_DI_LETTURA
    storage.LoadDB()
    assert len(tentativi) == storage.TENTATIVI_DI_LETTURA + 1
    monkeypatch.setattr(builtins, "open", vera)
    assert storage.LoadDB()["launch_count"] == 77


def test_i_provvisori_vecchi_della_scrittura_se_ne_vanno(database):
    """R136: un'interruzione a meta' scrittura lasciava file .tmp che nessuno
    toglieva."""
    import time

    vecchio = database.parent / "orologic_db.json.abc123.tmp"
    nuovo = database.parent / "orologic_db.json.def456.tmp"
    for provvisorio in (vecchio, nuovo):
        provvisorio.write_text("{", encoding="utf-8")
    passato = time.time() - 3600
    os.utime(vecchio, (passato, passato))
    storage.scrivi_json(str(database), {"launch_count": 1})
    assert not vecchio.exists() and nuovo.exists()


def test_il_volume_torna_quando_il_database_si_legge(database, monkeypatch):
    """R136: col database illeggibile all'avvio il volume restava quello
    predefinito per tutta la sessione."""
    monkeypatch.setattr(config, "VOLUME_LETTO", False)
    monkeypatch.setattr(config, "VOLUME", 1.0)
    _scrivi(database, {"volume": 0.25})
    storage.LoadDB()
    assert config.VOLUME == 0.25 and config.VOLUME_LETTO


def test_il_registro_tiene_la_voce_se_non_si_gira(tmp_path, monkeypatch):
    """R136: se la rotazione del registro falliva, la voce si perdeva."""
    from orologic_modules import registro

    file = tmp_path / "errori.log"
    file.write_text("x" * 50, encoding="utf-8")
    monkeypatch.setattr(registro, "percorso", lambda: str(file))
    monkeypatch.setattr(registro, "MASSIMO", 10)

    def rifiuta(*_argomenti):
        raise PermissionError("aperto da un altro programma")

    monkeypatch.setattr(registro.os, "replace", rifiuta)
    assert registro.scrivi("la voce che conta") == str(file)
    assert "la voce che conta" in file.read_text(encoding="utf-8")


def test_il_database_letto_mentre_la_localizzazione_nasce(database, monkeypatch):
    """Regressione di R136, trovata dalla prova di R93: su un'installazione
    nuova il database non c'e' quando config legge il volume, e la prima
    lettura arriva da dentro l'import di localizzazione, che non ha ancora
    L10N. _quando_torna_leggibile la toccava, e Orologic cadeva al primo
    avvio; ora la lascia stare, perche' L10N nasce proprio da quella
    lettura."""
    import sys
    import types

    from orologic_modules import localizzazione

    # Il modulo a meta' import: le funzioni scritte prima di L10N ci sono,
    # L10N no.
    nascente = types.ModuleType(localizzazione.__name__)
    for nome in ("unisci", "predefinito", "sfoltisci"):
        setattr(nascente, nome, getattr(localizzazione, nome))
    monkeypatch.setitem(sys.modules, localizzazione.__name__, nascente)
    monkeypatch.setattr(config, "VOLUME_LETTO", False)
    monkeypatch.setattr(config, "VOLUME", 1.0)
    _scrivi(database, {"volume": 0.5, "localization": {}})
    storage.LoadDB()
    assert config.VOLUME == 0.5 and config.VOLUME_LETTO


def _nomi_inglesi():
    import gettext

    from orologic_modules import localizzazione

    return localizzazione.predefinito(gettext.translation("messages", localedir=config.CARTELLA_LOCALES, languages=["en"]).gettext)


def _copie_dello_sfoltimento(database):
    return [file for file in database.parent.iterdir() if "sfoltimento" in file.name]


def test_lo_sfoltimento_tiene_le_scelte_uguali_a_un_altra_lingua(database):
    """R149: lo sfoltimento toglieva ogni voce uguale ai nomi di partenza di
    una lingua qualunque, e chi aveva scelto apposta, in un dizionario
    italiano, due colonne e lo scacco dell'inglese li perdeva al primo
    avvio, senza avviso e senza copia. Ora la lingua del dizionario e'
    quella con piu' voci uguali, e se ne vanno solo le sue; il database di
    prima resta in una copia, e un avviso dice quante voci sono uscite."""
    from orologic_modules import localizzazione

    inglese = _nomi_inglesi()
    intero = localizzazione.predefinito()
    scelte = {"columns": {"b": inglese["columns"]["b"], "c": inglese["columns"]["c"]}, "moves": {"check": inglese["moves"]["check"]}}
    localizzazione.unisci(intero, scelte)
    assert localizzazione.differenze(intero) == scelte
    _scrivi(database, {"localization": intero})
    storage.avvisi_in_sospeso()
    dizionario = localizzazione.carica(silenziosa=True)
    assert storage.LoadDB()["localization"] == scelte
    assert dizionario["columns"]["b"] == inglese["columns"]["b"] and dizionario["moves"]["check"] == inglese["moves"]["check"]
    copie = _copie_dello_sfoltimento(database)
    assert len(copie) == 1
    assert json.loads(copie[0].read_text(encoding="utf-8"))["localization"] == intero
    tolte = len(localizzazione._foglie(intero)) - 3
    avvisi = storage.avvisi_in_sospeso()
    assert len(avvisi) == 1 and str(tolte) in avvisi[0] and str(copie[0]) in avvisi[0]


def test_un_dizionario_intero_a_cui_manca_qualche_voce_si_sfoltisce(database):
    """R149: un dizionario intero a cui mancava anche una sola voce, come
    quelli delle versioni che non l'avevano ancora, non si sfoltiva
    affatto."""
    from orologic_modules import localizzazione

    intero = localizzazione.predefinito()
    del intero["annotations"]["?!"]
    del intero["moves"]["mate"]
    intero["columns"]["a"] = "Arezzo"
    _scrivi(database, {"localization": intero})
    localizzazione.carica()
    assert storage.LoadDB()["localization"] == {"columns": {"a": "Arezzo"}}
    storage.avvisi_in_sospeso()


def test_senza_la_copia_il_database_non_si_sfoltisce(database, monkeypatch):
    """R149: il database si riscrive solo dopo averne fatto la copia; se la
    copia non riesce resta com'e', e lo sfoltito vale per questa volta."""
    import shutil

    from orologic_modules import localizzazione

    def rifiuta(*_argomenti, **_opzioni):
        raise PermissionError("disco in sola lettura")

    monkeypatch.setattr(shutil, "copy2", rifiuta)
    intero = localizzazione.predefinito()
    intero["columns"]["a"] = "Arezzo"
    _scrivi(database, {"localization": intero})
    dizionario = localizzazione.carica()
    assert dizionario["columns"]["a"] == "Arezzo"
    assert storage.LoadDB()["localization"] == intero
    assert _copie_dello_sfoltimento(database) == []
    storage.avvisi_in_sospeso()


def test_il_volume_scelto_resta_quando_il_database_torna_leggibile(database, monkeypatch):
    """R163: dopo una lettura fallita il volume appena scelto, che il
    database non aveva salvato, tornava a quello vecchio alla prima lettura
    riuscita, per tutta la sessione."""
    monkeypatch.setattr(config, "VOLUME_LETTO", False)
    monkeypatch.setattr(config, "VOLUME", 1.0)
    config.imposta_il_volume(0.4)
    _scrivi(database, {"volume": 0.9})
    monkeypatch.setitem(storage._ULTIMA_LETTURA, "riuscita", False)
    storage.LoadDB()
    assert config.VOLUME == 0.4


def test_la_riserva_ripresa_dice_di_quando_e(database, capsys):
    """R163: ripartendo dall'ultima copia buona non si diceva di quando
    fosse: poteva essere molto vecchia."""
    import time

    _scrivi(database, {"launch_count": 1})
    storage.SaveDB(storage.LoadDB())
    riserva = storage.copia_di_riserva()
    assert os.path.isfile(riserva)
    quando = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(riserva)))
    os.remove(database)
    capsys.readouterr()
    storage.LoadDB()
    assert quando in capsys.readouterr().out


def test_eliminare_un_orologio_nel_terminale_dice_solo_il_vero(database, monkeypatch, capsys):
    """R163: nel terminale l'orologio si diceva eliminato anche quando il
    database non si scriveva."""
    from orologic_modules import clock

    _scrivi(database, {"clocks": [{"name": "Resta", "note": "", "same_time": True, "phases": [], "alarms": []}]})
    monkeypatch.setattr(clock, "SelectClock", lambda _db=None: {"name": "Resta"})
    monkeypatch.setattr(clock, "enter_escape", lambda _domanda: True)
    monkeypatch.setattr(clock, "Acusticator", lambda *_argomenti, **_opzioni: None)

    def rifiuta(*_argomenti, **_opzioni):
        raise OSError("disco pieno")

    monkeypatch.setattr(storage, "scrivi_json", rifiuta)
    capsys.readouterr()
    clock.DeleteClock()
    assert "Orologio eliminato." not in capsys.readouterr().out


def test_lo_sfoltimento_di_una_voce_dice_il_singolare(database, monkeypatch):
    """R178: l'avviso dello sfoltimento prende la forma per uno. Una voce
    sola si toglie solo da un dizionario riconosciuto intero con poche
    voci: qui la quota dell'intero e' a zero."""
    from orologic_modules import localizzazione

    monkeypatch.setattr(localizzazione, "QUOTA_DEL_DIZIONARIO_INTERO", 0)
    nomi = localizzazione.predefinito()
    _scrivi(database, {"localization": {"columns": {"a": nomi["columns"]["a"], "b": "Bari"}}})
    storage.avvisi_in_sospeso()
    localizzazione.carica(silenziosa=True)
    avvisi = storage.avvisi_in_sospeso()
    assert len(avvisi) == 1 and avvisi[0].startswith("Nomi personalizzati: ho tolto una voce uguale ai nomi di partenza")
    for copia in _copie_dello_sfoltimento(database):
        copia.unlink()


def _tutte_diverse(dizionario, prefisso="Mio"):
    """Il dizionario coi valori tutti nuovi: le sole differenze di chi ha
    personalizzato ogni nome."""
    return {chiave: _tutte_diverse(valore, f"{prefisso}{chiave}") if isinstance(valore, dict) else f"{prefisso}{chiave}" for chiave, valore in dizionario.items()}


def test_il_dizionario_intero_di_una_versione_vecchia_si_sfoltisce(database):
    """R220: un dizionario intero salvato fino alla 9.0.0 ha i nomi di
    partenza di una versione vecchia, e solo 35 voci su 60 uguali a quelli
    di oggi; dalla 9.5.164 non se ne sfoltiva piu' nessuna, e passando a
    un'altra lingua i nomi dei pezzi restavano in italiano. Ora si sfoltisce
    come prima: restano solo le voci diverse dai nomi di oggi (decisione di
    Gabriele, 1 dicembre 2026)."""
    from orologic_modules import localizzazione

    oggi = localizzazione.predefinito()
    vecchio = json.loads(json.dumps(oggi))
    cambiate = 0
    for gruppo in vecchio.values():
        if not isinstance(gruppo, dict):
            continue
        for chiave in list(gruppo)[: len(gruppo) * 2 // 5]:
            if isinstance(gruppo[chiave], str):
                gruppo[chiave] = gruppo[chiave] + " di allora"
                cambiate += 1
    assert cambiate
    _scrivi(database, {"localization": vecchio})
    storage.avvisi_in_sospeso()
    localizzazione.carica(silenziosa=True)
    rimaste = storage.LoadDB()["localization"]
    assert sum(len(gruppo) for gruppo in rimaste.values() if isinstance(gruppo, dict)) == cambiate
    assert all(valore.endswith(" di allora") for gruppo in rimaste.values() if isinstance(gruppo, dict) for valore in gruppo.values())


def test_le_scelte_salvate_dalla_finestra_dei_nomi_non_si_sfoltiscono(database):
    """R170: le scelte salvate da Orologic sono gia' le sole differenze, e
    il database lo segna: anche tutte uguali ai nomi dell'inglese restano,
    invece di sfoltirsi a ogni avvio."""
    from orologic_modules import localizzazione

    inglese = _nomi_inglesi()
    _scrivi(database, {})
    assert localizzazione.salva_le_scelte(inglese)
    salvate = storage.LoadDB()["localization"]
    assert salvate == localizzazione.differenze(inglese) and salvate
    storage.avvisi_in_sospeso()
    localizzazione.carica(silenziosa=True)
    assert storage.LoadDB()["localization"] == salvate
    assert storage.avvisi_in_sospeso() == [] and _copie_dello_sfoltimento(database) == []


def test_lo_sfoltimento_che_non_si_scrive_non_avvisa_e_non_lascia_copie(database, monkeypatch):
    """R170: dopo la copia l'esito della scrittura non si guardava: col
    database che non si scrive l'avviso diceva di aver tolto le voci, e a
    ogni avvio nasceva una copia nuova. Qui il database e' in sola
    lettura: lo sfoltito vale per questa volta, senza avviso e senza
    copia."""
    import stat

    from orologic_modules import localizzazione

    monkeypatch.setattr(storage, "PAUSA_FRA_I_TENTATIVI", 0)
    intero = localizzazione.predefinito()
    intero["columns"]["a"] = "Arezzo"
    _scrivi(database, {"localization": intero})
    storage.avvisi_in_sospeso()
    os.chmod(database, stat.S_IREAD)
    try:
        dizionario = localizzazione.carica(silenziosa=True)
    finally:
        os.chmod(database, stat.S_IREAD | stat.S_IWRITE)
    assert dizionario["columns"]["a"] == "Arezzo"
    assert not any("Nomi personalizzati" in avviso for avviso in storage.avvisi_in_sospeso())
    assert _copie_dello_sfoltimento(database) == []
