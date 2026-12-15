# Orologic, prove: l'ordine d'uso dei menu nella finestra (issue 89).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""L'ordine d'uso dei menu: solo nella finestra, non con i menu numerati,
spento e azzerato dalle impostazioni, salvato in un file suo accanto al
database. Il conteggio lo fa menu di GBUtils, dalla V5.4.0: qui si prova
che Orologic gli passi i contatori giusti e li salvi."""

import json
import os

import pytest
from GBUtils import menu, sorgente_delle_scelte

from orologic_modules import config, frequenze_dei_menu, strato

VOCI = {"analizza": "Analisi", "gioca": "Partita", "orologi": "Orologi", ".": "Esci"}


@pytest.fixture
def contatori(monkeypatch, tmp_path):
    """Il file dei contatori in una cartella della prova, e la finestra
    accesa; alla fine i contatori si rileggono dal file vero."""
    monkeypatch.setattr(config, "DB_FILE", str(tmp_path / "orologic_db.json"))
    monkeypatch.setattr(strato, "con_la_plancia", lambda: True)
    frequenze_dei_menu.dimentica()
    yield tmp_path / frequenze_dei_menu.NOME_DEL_FILE
    frequenze_dei_menu.dimentica()


@pytest.fixture
def plancia_finta():
    """Una sorgente delle scelte come la plancia: annota le voci nell'ordine
    in cui menu le consegna, e sceglie quello che la prova le dice."""
    consegnate = []
    scelte = []

    def sorgente(tipo, voci, _prompt, _vuoto):
        consegnate.append([chiave for chiave, _descrizione in voci])
        return scelte.pop(0)

    prima = sorgente_delle_scelte(sorgente)
    try:
        yield consegnate, scelte
    finally:
        sorgente_delle_scelte(prima)


def test_nel_terminale_l_ordine_resta_alfabetico(contatori, monkeypatch):
    monkeypatch.setattr(strato, "con_la_plancia", lambda: False)
    assert frequenze_dei_menu.ordine("principale") is True


def test_con_i_menu_numerati_l_ordine_resta_alfabetico(contatori):
    assert frequenze_dei_menu.ordine("principale", True) is True


def test_con_i_numeri_nelle_impostazioni_ogni_menu_resta_fermo(contatori):
    from orologic_modules import storage

    db = storage.LoadDB()
    db["menu_numerati"] = True
    storage.SaveDB(db)
    assert frequenze_dei_menu.menu_numerati() is True
    # Anche i menu che nel terminale restano a parole: la plancia li numera.
    assert frequenze_dei_menu.ordine("colore", False) is True
    db["menu_numerati"] = False
    storage.SaveDB(db)
    assert frequenze_dei_menu.ordine("colore", False) == {}


def test_nella_finestra_arrivano_i_contatori_del_menu(contatori):
    primi = frequenze_dei_menu.ordine("principale")
    assert primi == {}
    primi["gioca"] = 1.0
    assert frequenze_dei_menu.ordine("principale") is primi
    assert frequenze_dei_menu.ordine("impostazioni") == {}


def test_le_scelte_cambiano_l_ordine_e_si_salvano(contatori, plancia_finta):
    consegnate, scelte = plancia_finta
    scelte.extend(["orologi", "orologi", "gioca"])
    for _giro in range(3):
        menu(VOCI, ordered=frequenze_dei_menu.ordine("principale"))
    # La prima volta l'ordine e' alfabetico; poi orologi, scelto due volte,
    # va in cima, e gioca subito dopo.
    assert consegnate[0] == [".", "analizza", "gioca", "orologi"]
    assert consegnate[1][0] == "orologi"
    assert consegnate[2][0] == "orologi"
    frequenze_dei_menu.salva()
    salvati = json.loads(contatori.read_text(encoding="utf-8"))
    assert salvati["attivo"] is True
    assert set(salvati["menu"]["principale"]) == {"orologi", "gioca"}
    assert salvati["menu"]["principale"]["orologi"] > salvati["menu"]["principale"]["gioca"]
    # Riletti dal file, i contatori mettono ancora orologi in cima.
    frequenze_dei_menu.dimentica()
    scelte.append(".")
    menu(VOCI, ordered=frequenze_dei_menu.ordine("principale"))
    assert consegnate[-1][:2] == ["orologi", "gioca"]


def test_il_punto_non_si_conta(contatori, plancia_finta):
    # Torna indietro o esci scende sotto le voci usate, e resta sopra quelle
    # mai usate, dove vale l'ordine alfabetico.
    consegnate, scelte = plancia_finta
    scelte.extend(["gioca", ".", "."])
    for _giro in range(3):
        menu(VOCI, ordered=frequenze_dei_menu.ordine("principale"))
    assert consegnate[2] == ["gioca", ".", "analizza", "orologi"]
    frequenze_dei_menu.salva()
    salvati = json.loads(contatori.read_text(encoding="utf-8"))
    assert list(salvati["menu"]["principale"]) == ["gioca"]


def test_il_punto_dei_conti_di_prima_se_ne_va(contatori):
    contatori.write_text(json.dumps({"attivo": True, "menu": {"principale": {".": 5.0, "gioca": 1.0}}}), encoding="utf-8")
    assert frequenze_dei_menu.ordine("principale") == {"gioca": 1.0}


def test_esc_non_conta(contatori, plancia_finta):
    _consegnate, scelte = plancia_finta
    scelte.append(None)
    contati = frequenze_dei_menu.ordine("principale")
    assert menu(VOCI, ordered=contati) is None
    assert contati == {}


def test_spento_torna_alfabetico_e_resta_spento(contatori):
    frequenze_dei_menu.ordine("principale")["gioca"] = 3.0
    frequenze_dei_menu.imposta(False)
    assert frequenze_dei_menu.ordine("principale") is True
    frequenze_dei_menu.dimentica()
    assert frequenze_dei_menu.attivo() is False
    frequenze_dei_menu.imposta(True)
    # Spegnere non cancella: riacceso, il menu ritrova i suoi contatori.
    assert frequenze_dei_menu.ordine("principale") == {"gioca": 3.0}


def test_azzera_toglie_tutti_i_contatori(contatori):
    frequenze_dei_menu.ordine("principale")["gioca"] = 3.0
    frequenze_dei_menu.ordine("lichess")["tornei"] = 2.0
    frequenze_dei_menu.azzera()
    frequenze_dei_menu.dimentica()
    assert frequenze_dei_menu.ordine("principale") == {}
    assert frequenze_dei_menu.ordine("lichess") == {}
    assert frequenze_dei_menu.attivo() is True


def test_un_file_rovinato_vale_come_vuoto(contatori):
    contatori.write_text("{non e' JSON", encoding="utf-8")
    assert frequenze_dei_menu.ordine("principale") == {}
    assert frequenze_dei_menu.attivo() is True


def test_il_file_si_scrive_solo_quando_cambia(contatori):
    frequenze_dei_menu.ordine("principale")["gioca"] = 1.0
    assert frequenze_dei_menu.salva() is True
    momento = os.path.getmtime(contatori)
    assert frequenze_dei_menu.salva() is False
    assert os.path.getmtime(contatori) == momento


def test_il_terminale_non_ha_voci_nuove(contatori, monkeypatch):
    # Le voci stanno nelle impostazioni della finestra, test_impostazioni.py:
    # il sottomenu del terminale riceve solo correzioni.
    import orologic

    monkeypatch.setattr(strato, "con_la_plancia", lambda: False)
    assert not {"ordine", "azzera"} & set(orologic._voci_impostazioni({}))
