# Orologic, l'incarico di Tornello: i file della cartella di scambio.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""Il formato con cui Tornello e Orologic si parlano (issue 115 di Tornello),
senza finestra: si legge e si scrive l'esempio del contratto, che sta uguale
nei due repository; la risposta e' una sola da qualunque strada arrivi."""

import copy
import json
import os
import pathlib
import threading

import pytest

from orologic_modules import clock, incarico, partita_di_tornello

QUI = pathlib.Path(__file__).parent
CONTRATTO = QUI / "contratto_tornello_orologic.json"


def _esempio():
    return json.loads(CONTRATTO.read_text(encoding="utf-8"))


def _scrivi(cartella, dati):
    percorso = cartella / f"{dati['id']}{incarico.SEGNO_DELL_INCARICO}"
    percorso.write_text(json.dumps(dati, ensure_ascii=False), encoding="utf-8")
    return str(percorso)


def _accanto(percorso, tipo):
    with open(incarico.risposta_accanto(percorso, tipo), encoding="utf-8") as file:
        return json.load(file)


@pytest.fixture
def commissionato(tmp_path):
    return incarico.leggi(_scrivi(tmp_path, _esempio()["incarico"]), "9.26.0")


def test_l_incarico_del_contratto_si_legge(commissionato):
    assert (commissionato.torneo, commissionato.turno, commissionato.scacchiera) == ("Città d'Autunno", "3", "2.1")
    assert commissionato.tag["Black"] == "Müller, Jörg" and commissionato.tag["BlackElo"] == "-"
    assert (commissionato.minuti, commissionato.secondi, commissionato.incremento) == (45, 2700, 15)
    assert commissionato.contesto == "Incontro 2, Bianco Alfieri & Torri, Nero Pedoni"
    assert commissionato.programmazione == {"data": "2026-12-26", "ora": "18:00", "sala": "WhatsApp", "arbitro": "Gabry"}
    assert commissionato.risposto is None and not commissionato.annullato and commissionato.ricevuta() is None


def test_le_risposte_si_scrivono_come_nel_contratto(tmp_path, monkeypatch):
    esempio = _esempio()
    for tipo, rispondi in (
        ("presa", lambda voluto: voluto.prendi(65550)),
        ("esito", lambda voluto: voluto.consegna("0-1", esempio["esito"]["pgn"], 4, True)),
        ("chiuso", lambda voluto: voluto.chiudi("rinuncia")),
    ):
        cartella = tmp_path / tipo
        cartella.mkdir()
        percorso = _scrivi(cartella, esempio["incarico"])
        monkeypatch.setattr(incarico, "_adesso", lambda tipo=tipo: esempio[tipo]["quando"])
        monkeypatch.setattr(os, "getpid", lambda: 4321)
        assert rispondi(incarico.leggi(percorso, "9.26.0")) is True
        monkeypatch.undo()
        assert _accanto(percorso, tipo) == esempio[tipo]
    assert esempio["motivi"] == list(incarico.MOTIVI)


def test_il_contratto_e_lo_stesso_in_tornello():
    """L'esempio sta in due repository che si rilasciano separati. Dove il
    sorgente di Tornello c'e', accanto a questo, i due file sono identici."""
    vicini = [QUI.parent.parent / nome / "tests" / CONTRATTO.name for nome in ("tornello_crossover", "Tornello")]
    trovati = [vicino for vicino in vicini if vicino.is_file()]
    if not trovati:
        pytest.skip("il sorgente di Tornello non c'e'")
    assert json.loads(trovati[0].read_text(encoding="utf-8")) == _esempio()


def test_la_ricevuta_e_l_annullo_di_tornello(commissionato):
    esempio = _esempio()
    for tipo in ("ricevuto", "annullato"):
        pathlib.Path(incarico.risposta_accanto(commissionato.percorso, tipo)).write_text(json.dumps(esempio[tipo]), encoding="utf-8")
    assert commissionato.ricevuta()["finestra"] == 65552
    assert commissionato.annullato


@pytest.mark.parametrize(("cambia", "codice"), [
    (lambda d: d.update(formato=2), "formato"),
    (lambda d: d.update(tipo="esito"), "illeggibile"),
    (lambda d: d.pop("tag"), "illeggibile"),
    (lambda d: d["tag"].update(White="  "), "illeggibile"),
    (lambda d: d["cadenza"].update(minuti="45"), "illeggibile"),
    (lambda d: d["cadenza"].update(incremento=True), "illeggibile"),
    (lambda d: d["cadenza"].update(minuti=0), "tempo"),
    (lambda d: d["cadenza"].update(minuti=24 * 60), "tempo"),
    (lambda d: d["cadenza"].update(incremento=301), "tempo"),
])
def test_un_incarico_che_non_va_si_rifiuta(tmp_path, cambia, codice):
    dati = copy.deepcopy(_esempio()["incarico"])
    cambia(dati)
    with pytest.raises(incarico.NonValido) as errore:
        incarico.leggi(_scrivi(tmp_path, dati))
    assert errore.value.codice == codice


def test_un_file_di_un_altro_incarico_non_vale(tmp_path):
    """Un file copiato con un altro nome risponderebbe alla partita
    sbagliata."""
    percorso = tmp_path / f"altro{incarico.SEGNO_DELL_INCARICO}"
    percorso.write_text(json.dumps(_esempio()["incarico"]), encoding="utf-8")
    with pytest.raises(incarico.NonValido):
        incarico.leggi(str(percorso))
    with pytest.raises(incarico.NonValido):
        incarico.leggi(str(tmp_path / f"manca{incarico.SEGNO_DELL_INCARICO}"))


def test_i_tag_diventano_testi_su_una_riga(tmp_path):
    """python-chess rifiuta un tag che non e' un testo o che va a capo, e se
    ne accorgerebbe dopo il conto alla rovescia."""
    dati = copy.deepcopy(_esempio()["incarico"])
    dati["tag"].update(Round=3, WhiteElo=None, Site="On\nline")
    voluto = incarico.leggi(_scrivi(tmp_path, dati))
    assert (voluto.tag["Round"], voluto.tag["WhiteElo"], voluto.tag["Site"]) == ("3", "", "On line")


def test_la_risposta_e_una_sola(commissionato):
    assert commissionato.consegna("1-0", "", 0, False) is True
    assert commissionato.chiudi(incarico.INTERROTTA) is False
    assert commissionato.consegna("0-1", "", 0, True) is False
    assert commissionato.risposto == "esito"
    assert _accanto(commissionato.percorso, "esito")["risultato"] == "1-0"
    assert not os.path.exists(incarico.risposta_accanto(commissionato.percorso, "chiuso"))


def test_due_fili_rispondono_una_volta_sola(commissionato):
    """Il salvataggio d'emergenza puo' girare nel filo della finestra mentre
    il nucleo consegna."""
    partenza, esiti = threading.Barrier(2), []

    def rispondi(azione):
        partenza.wait()
        esiti.append(azione())

    fili = [
        threading.Thread(target=rispondi, args=(lambda: commissionato.consegna("1-0", "", 0, True),)),
        threading.Thread(target=rispondi, args=(lambda: commissionato.chiudi(incarico.INTERROTTA),)),
    ]
    for filo in fili:
        filo.start()
    for filo in fili:
        filo.join(10)
    assert sorted(esiti) == [False, True]
    scritti = [tipo for tipo in ("esito", "chiuso") if os.path.exists(incarico.risposta_accanto(commissionato.percorso, tipo))]
    assert scritti == [commissionato.risposto]


def test_un_file_gia_scritto_non_si_sostituisce(tmp_path):
    percorso = str(tmp_path / "uno.json")
    assert incarico.scrivi_una_volta(percorso, {"n": 1}) is True
    assert incarico.scrivi_una_volta(percorso, {"n": 2}) is False
    assert incarico.leggi_json(percorso) == {"n": 1}
    assert os.listdir(tmp_path) == ["uno.json"]


def test_la_scrittura_riprova_se_windows_rifiuta(tmp_path, monkeypatch):
    vero, tentativi = os.rename, []

    def una_volta_no(sorgente, destinazione):
        tentativi.append(destinazione)
        if len(tentativi) == 1:
            raise PermissionError(13, "Accesso negato")
        vero(sorgente, destinazione)

    monkeypatch.setattr(os, "rename", una_volta_no)
    assert incarico.scrivi_una_volta(str(tmp_path / "uno.json"), {}) is True
    assert len(tentativi) == 2


def test_una_consegna_fallita_si_puo_ripetere(commissionato, monkeypatch):
    def mai(_sorgente, _destinazione):
        raise PermissionError(13, "Accesso negato")

    monkeypatch.setattr(incarico, "ATTESA_DELLA_SCRITTURA", 0.0)
    monkeypatch.setattr(os, "rename", mai)
    with pytest.raises(OSError, match="Accesso negato"):
        commissionato.consegna("1-0", "", 0, True)
    monkeypatch.undo()
    assert commissionato.risposto is None
    assert commissionato.consegna("1-0", "", 0, True) is True
    assert not [nome for nome in os.listdir(os.path.dirname(commissionato.percorso)) if nome.endswith(".tmp")]


def test_la_partita_presa_non_si_prende_due_volte(commissionato):
    assert commissionato.prendi(1) is True
    assert incarico.leggi(commissionato.percorso).prendi(2) is False


def test_il_rifiuto_non_solleva_mai(tmp_path):
    percorso = _scrivi(tmp_path, _esempio()["incarico"])
    assert incarico.rifiuta(percorso, incarico.OCCUPATO, "9.26.0") is True
    scritto = _accanto(percorso, "chiuso")
    assert scritto["motivo"] == "occupato" and scritto["partita"] == _esempio()["incarico"]["partita"]
    assert incarico.rifiuta(percorso, incarico.OCCUPATO) is False
    assert incarico.rifiuta(str(tmp_path / "senza_segno.json"), incarico.OCCUPATO) is False
    assert incarico.rifiuta(str(tmp_path / "non_c_e" / f"x{incarico.SEGNO_DELL_INCARICO}"), incarico.OCCUPATO) is False


def test_l_argomento_della_riga_di_comando():
    assert incarico.dagli_argomenti(["orologic.py"]) is None
    assert incarico.dagli_argomenti(["orologic.py", "--incarico"]) is None
    assert incarico.dagli_argomenti(["orologic.py", "--incarico", "E:\\una cartella\\x.incarico.json"]) == "E:\\una cartella\\x.incarico.json"


def test_lo_sportello_prende_solo_al_menu():
    sportello = incarico.Sportello()
    assert sportello.offri("a") is False
    sportello.apri()
    assert sportello.offri("a") is True and sportello.arrivata.is_set()
    # Una alla volta.
    assert sportello.offri("b") is False
    assert sportello.chiudi() == "a"
    assert not sportello.arrivata.is_set()
    assert sportello.offri("c") is False and sportello.chiudi() is None


# Il tempo del torneo e il nome dell'orologio.


def _orologio(nome="Uno", **cambi):
    fase = {"white_time": 2700, "black_time": 2700, "white_inc": 15, "black_inc": 15, "moves": 0}
    fase.update(cambi)
    return {"name": nome, "same_time": True, "phases": [fase], "alarms": []}


def test_l_orologio_col_tempo_del_torneo():
    assert clock.differenze_dal_tempo(_orologio(), 2700, 15) == []
    assert clock.differenze_dal_tempo(_orologio(tipo="prima"), 2700, 15) == []
    assert clock.differenze_dal_tempo(_orologio(white_time=2700.0), 2700, 15) == []


@pytest.mark.parametrize(("orologio", "parola"), [
    (_orologio(white_time=2400), "Bianco ha 40 minuti"),
    (_orologio(black_time=2400), "Nero ha 40 minuti"),
    (_orologio(white_inc=10), "L'incremento del Bianco e' 10 secondi"),
    (_orologio(black_inc=0), "L'incremento del Nero e' 0 secondi"),
    (_orologio(moves=40), "40 mosse"),
    # Il valore dell'incremento resta nella fase anche se la tipologia non lo
    # usa: da solo farebbe passare per buono un orologio Bronstein.
    (_orologio(tipo="bronstein"), "Ritardo Bronstein"),
    (_orologio(tipo="clessidra"), "Clessidra"),
])
def test_l_orologio_con_un_altro_tempo_dice_che_cosa_non_va(orologio, parola):
    frasi = clock.differenze_dal_tempo(orologio, 2700, 15)
    assert len(frasi) == 1 and parola in frasi[0]


def test_due_fasi_non_sono_il_tempo_del_torneo():
    orologio = _orologio()
    orologio["phases"].append(dict(orologio["phases"][0]))
    assert "2" in clock.differenze_dal_tempo(orologio, 2700, 15)[0]


def test_nel_nome_non_contano_spazi_maiuscole_e_accenti():
    ridotto = partita_di_tornello.nome_ridotto
    assert ridotto("Primavera2") == ridotto("primavera 2") == ridotto("Primavera_2")
    assert ridotto("Città d'Autunno") == ridotto("citta d'autunno")
    assert ridotto("Primavera 2") != ridotto("Primavera 3")
