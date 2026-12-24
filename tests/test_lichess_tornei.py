# Orologic, prove dei tornei di Lichess (seconda verifica della revisione 2,
# 29 novembre 2026).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""La scheda di un torneo e la sua giocabilita', e l'attesa del torneo,
con Lichess finto: la rete non si tocca."""

import pytest
from conftest import pompa

from orologic_modules import lichess_tornei


def _arena(variante="standard", nome="Standard", limite=600):
    return {
        "id": "t1",
        "fullName": "Arena di prova",
        "clock": {"limit": limite, "increment": 0},
        "variant": {"key": variante, "name": nome},
        "minutes": 60,
        "nbPlayers": 3,
        "secondsToStart": 300,
    }


def test_un_torneo_in_una_variante_sconosciuta_non_offre_l_iscrizione():
    """R154: la giocabilita' di un torneo guardava solo la cadenza, e
    un'arena rapid in una variante offriva l'iscrizione: a ogni abbinamento
    Orologic diceva che la partita si segue sul sito e rimetteva in attesa,
    con partite perse a tempo in un torneo classificato. Ora conta anche la
    variante, e la scheda dice perche'. Dalla 9.15.0 le sette varianti di
    Lichess si giocano, e restano fuori quelle che nasceranno (issue 77)."""
    variante = _arena("nuovissima", "Nuovissima")
    assert not lichess_tornei.giocabile(variante)
    assert "iscriviti" not in lichess_tornei.voci_scheda(variante, connesso=True)
    assert "Nuovissima" in lichess_tornei.perche_non_si_gioca(variante)
    crazyhouse = _arena("crazyhouse", "Crazyhouse")
    assert lichess_tornei.giocabile(crazyhouse)
    assert "iscriviti" in lichess_tornei.voci_scheda(crazyhouse, connesso=True)
    standard = _arena()
    assert lichess_tornei.giocabile(standard)
    assert "iscriviti" in lichess_tornei.voci_scheda(standard, connesso=True)
    assert lichess_tornei.perche_non_si_gioca(standard) is None
    assert lichess_tornei.giocabile(_arena("chess960", "Chess960"))
    # La cadenza vale come prima.
    assert "blitz" in lichess_tornei.perche_non_si_gioca(_arena(limite=180))


def _in_corso(posto, giocatori, pagina=1, in_pausa=False):
    return {
        "id": "t1",
        "isStarted": True,
        "secondsToFinish": 600,
        "me": {"rank": posto, "withdraw": in_pausa},
        "standing": {"page": pagina, "players": giocatori},
    }


def test_l_attesa_dice_posto_punti_e_pausa_anche_fuori_dalla_prima_pagina(monkeypatch):
    """R162: nell'attesa del torneo i punti si vedevano solo se l'utente
    stava nella pagina di classifica che Lichess manda, la prima; e la riga
    annunciata non diceva ne' i punti ne' la pausa. Ora la rilettura chiede
    la pagina dell'utente, e la riga dice tutto."""
    from orologic_modules import rete

    prima_pagina = [{"name": f"Altro{numero}", "rank": numero, "score": 30 - numero} for numero in range(1, 11)]
    terza_pagina = [{"name": "Prova", "rank": 25, "score": 7}]
    chieste = []

    def leggi_json(indirizzo, token=None):
        chieste.append(indirizzo)
        if indirizzo.endswith("?page=3"):
            return _in_corso(25, terza_pagina, pagina=3), None
        return _in_corso(25, prima_pagina), None

    monkeypatch.setattr(rete, "leggi_json", leggi_json)
    torneo = lichess_tornei._aggiorna("t1", "token", "prova")
    assert chieste == ["https://lichess.org/api/tournament/t1", "https://lichess.org/api/tournament/t1?page=3"]
    assert lichess_tornei.stato_dell_attesa(torneo, "prova")[3] == 7
    riga = lichess_tornei.riga_attesa(torneo, "prova")
    assert "25" in riga and "7 punti" in riga
    assert lichess_tornei.riga_attesa(_in_corso(25, terza_pagina, in_pausa=True), "prova").startswith("In pausa")


def test_dalla_scheda_l_attesa_parte_coi_punti(monkeypatch):
    """R212: la scheda passava all'attesa il torneo letto senza la seconda
    richiesta, e oltre il decimo posto la prima riga non aveva i punti; alla
    prima rilettura la voce ripeteva l'annuncio senza cambi."""
    from orologic_modules import rete

    prima_pagina = [{"name": f"Altro{numero}", "rank": numero, "score": 30 - numero} for numero in range(1, 11)]
    terza_pagina = [{"name": "Prova", "rank": 25, "score": 7}]

    def leggi_json(indirizzo, token=None):
        if indirizzo.endswith("?page=3"):
            return _in_corso(25, terza_pagina, pagina=3), None
        return _in_corso(25, prima_pagina, in_pausa=True), None

    monkeypatch.setattr(rete, "leggi_json", leggi_json)
    scelte = iter(["attesa", "."])
    monkeypatch.setattr(lichess_tornei, "menu", lambda *_argomenti, **_opzioni: next(scelte))
    monkeypatch.setattr(lichess_tornei, "_rinnova", lambda *_argomenti: (True, None))
    monkeypatch.setattr(lichess_tornei, "righe_scheda", lambda *_argomenti, **_opzioni: [])
    monkeypatch.setattr(lichess_tornei, "perche_non_si_gioca", lambda *_argomenti: None)
    ricevuti = []
    monkeypatch.setattr(lichess_tornei, "attesa", lambda torneo, *_resto: ricevuti.append(torneo))
    lichess_tornei._scheda({"id": "t1"}, "token", {}, "prova")
    assert len(ricevuti) == 1
    assert lichess_tornei.stato_dell_attesa(ricevuti[0], "prova")[3] == 7
    # Rientrato, la pausa e' finita anche se Lichess la dice ancora (R177).
    assert not lichess_tornei.riga_attesa(ricevuti[0], "prova").startswith("In pausa")


def test_l_attesa_si_riscrive_senza_annunciarsi_quando_cambiano_solo_i_secondi(monkeypatch):
    """R77, con R139: l'attesa del torneo riscrive la sua riga ogni secondo;
    quando cambiano solo i secondi la riscrive nel rinfresco, che nella
    finestra non si annuncia, e la dice quando cambiano posto, punti o
    stato. La prova di R139 guardava solo la funzione del confronto."""
    import contextlib

    from orologic_modules import lichess_eventi, strato

    viste = [_in_corso(12, []), _in_corso(12, []), _in_corso(11, []), _in_corso(11, [])]
    for numero, vista in enumerate(viste):
        vista["secondsToFinish"] -= numero
    scritte = []
    nel_rinfresco = []

    @contextlib.contextmanager
    def rinfresco():
        nel_rinfresco.append(True)
        try:
            yield
        finally:
            nel_rinfresco.pop()

    # Fra i tasti, una freccia: ha un nome, e l'attesa non la guarda.
    tasti = ["?", "up", "?", "\x1b"]
    monkeypatch.setattr(lichess_tornei, "_in_vista", lambda _torneo, _partenza: viste.pop(0) if len(viste) > 1 else viste[0])
    monkeypatch.setattr(lichess_tornei, "_scrivi_riga", lambda riga: scritte.append((riga, bool(nel_rinfresco))))
    monkeypatch.setattr(lichess_tornei.strato, "rinfresco", rinfresco)
    monkeypatch.setattr(lichess_tornei, "key", lambda attesa: tasti.pop(0))
    monkeypatch.setattr(lichess_tornei, "_aiuto_attesa", lambda: None)
    monkeypatch.setattr(lichess_tornei, "_aggiorna", lambda *_argomenti: None)
    monkeypatch.setattr(lichess_tornei, "_rinnova", lambda *_argomenti: (True, None))
    for nome in ("avvia", "entra_in_attesa", "esci_dall_attesa"):
        monkeypatch.setattr(lichess_eventi, nome, lambda *_argomenti: None)
    monkeypatch.setattr(lichess_eventi, "partita_di_torneo", lambda: None)
    assert strato is lichess_tornei.strato
    lichess_tornei.attesa({"id": "t1", "isStarted": False}, "token", "prova", {})
    assert [silenziosa for _riga, silenziosa in scritte] == [False, True, False, True]


def test_nella_finestra_la_voce_dice_i_cambi_di_posto_e_di_punti(finestra, monkeypatch):
    """Issue 96: l'attesa leggeva i tasti come il prompt delle mosse, che la
    finestra riscrive senza annunciarlo: la voce taceva anche quando
    cambiavano posto e punti. I secondi restano muti, e quello che arriva da
    se' si accoda, anche dopo un tasto."""
    from orologic_modules import lichess_eventi, rete

    def torneo(posto, punti):
        return {**_in_corso(posto, [{"name": "Prova", "rank": posto, "score": punti}]), "secondsToFinish": 3000}

    adesso = {"torneo": torneo(9, 2)}
    monkeypatch.setattr(rete, "leggi_json", lambda *_argomenti, **_opzioni: (dict(adesso["torneo"]), None))
    monkeypatch.setattr(rete, "invia", lambda *_argomenti, **_opzioni: (True, None))
    monkeypatch.setattr(lichess_tornei, "AGGIORNA_TORNEO", 0.2)
    for nome in ("avvia", "entra_in_attesa", "esci_dall_attesa"):
        monkeypatch.setattr(lichess_eventi, nome, lambda *_argomenti: None)

    def detti(inizio):
        return [(testo, interrompi) for testo, interrompi in finestra.sintesi.detti if inizio in testo]

    finestra.avvia_il_nucleo(lambda: lichess_tornei.attesa(torneo(9, 2), "token", "Prova", {}))
    assert pompa(lambda: detti("Posto 9, 2 punti"))
    pompa(lambda: False, 2.2)
    assert len(detti("Posto 9")) == 1
    finestra.faccia.premi("?")
    assert pompa(lambda: detti("Attesa del torneo."))
    pompa(lambda: False, 1.2)
    adesso["torneo"] = torneo(4, 6)
    assert pompa(lambda: detti("Posto 4, 6 punti"))
    assert detti("Posto 4, 6 punti")[0][1] is False
    finestra.faccia.premi("\x1b")
    assert pompa(lambda: not finestra.nucleo.is_alive())


def test_un_401_degli_eventi_durante_la_partita_si_dice_alla_fine(monkeypatch):
    """R162: un 401 o un 403 del flusso degli eventi durante una partita
    non si diceva mai: l'ascolto si fermava in silenzio, e le sfide e gli
    abbinamenti non arrivavano piu'. Ora si dice a fine partita."""
    import threading

    from orologic_modules import lichess_eventi, rete

    scritti = []
    monkeypatch.setattr(lichess_eventi, "_scrivi", scritti.append)
    monkeypatch.setattr(rete, "apri", lambda *_argomenti, **_opzioni: (None, rete.ErroreDiRete("Il token non vale piu'.", 401)))
    monkeypatch.setitem(lichess_eventi._stato, "respinto", None)
    with lichess_eventi.solo_suono():
        lichess_eventi._ascolta("token", "prova", threading.Event())
        assert scritti == []
    assert len(scritti) == 1 and "non arrivano piu'" in scritti[0]


def test_rientrando_dalla_pausa_l_attesa_non_dice_in_pausa(monkeypatch):
    """R177: rientrando nell'attesa da in pausa, per trenta secondi riga e
    voce dicevano ancora "In pausa.": l'attesa partiva coi dati letti
    prima del rientro."""
    torneo = {"id": "abcd1234", "isStarted": True, "secondsToFinish": 600, "me": {"rank": 3, "withdraw": True}}
    monkeypatch.setattr(lichess_tornei.rete, "leggi_json", lambda *_a, **_k: (dict(torneo, me=dict(torneo["me"])), None))
    monkeypatch.setattr(lichess_tornei, "righe_scheda", lambda *_a, **_k: [])
    monkeypatch.setattr(lichess_tornei, "perche_non_si_gioca", lambda _torneo: None)
    scelte = iter(["attesa", "."])
    monkeypatch.setattr(lichess_tornei, "menu", lambda *_a, **_k: next(scelte))
    monkeypatch.setattr(lichess_tornei, "_rinnova", lambda *_a: (True, None))
    righe = []
    monkeypatch.setattr(lichess_tornei, "attesa", lambda letto, *_a: righe.append(lichess_tornei.riga_attesa(letto)))
    lichess_tornei._scheda({"id": "abcd1234"}, "token", {})
    assert righe and not righe[0].startswith("In pausa.")


def test_i_punti_di_prima_restano_se_la_seconda_lettura_manca():
    """R177: i punti arrivano da una seconda richiesta, quella della pagina
    della classifica dove sta l'utente; se manca, la riga li perdeva e la
    voce ripeteva l'annuncio a ogni rilettura, senza cambi. Col posto
    uguale valgono quelli di prima."""
    vecchio = {"me": {"rank": 23}, "standing": {"players": [{"name": "Prova", "score": 9}]}}
    nuovo = {"me": {"rank": 23}, "standing": {"players": [{"name": "Altro", "score": 30}]}}
    lichess_tornei._con_i_punti_di_prima(nuovo, vecchio, "prova")
    assert lichess_tornei.punti_dell_utente(nuovo, "prova") == 9
    spostato = {"me": {"rank": 22}, "standing": {"players": [{"name": "Altro", "score": 30}]}}
    lichess_tornei._con_i_punti_di_prima(spostato, vecchio, "prova")
    assert lichess_tornei.punti_dell_utente(spostato, "prova") is None


def test_il_rifiuto_di_un_torneo_guarda_codice_e_motivo():
    """Issue 57: spiega_errore confrontava la frase intera della rete, e una
    parola cambiata li' la spegneva."""
    from orologic_modules import rete

    senza_motivo = rete.ErroreDiRete("respinto", 403)
    assert "tournament:write, che serve per iscriverti ai tornei" in lichess_tornei.spiega_errore(senza_motivo)
    password = rete.ErroreDiRete("Lichess non ti permette questa operazione: Wrong entry code", 403, "Wrong entry code")
    assert lichess_tornei.spiega_errore(password) is password
    assert lichess_tornei.spiega_errore("Senza rete.") == "Senza rete."


def test_un_token_senza_il_permesso_dei_tornei_si_riconosce_prima(monkeypatch, capsys):
    """Issue 57: prima si chiedeva la password del torneo, si mandava
    l'iscrizione, e solo allora Lichess la rifiutava."""
    from orologic_modules import rete

    monkeypatch.setattr(lichess_tornei, "Acusticator", lambda *_a, **_o: None)
    monkeypatch.setattr(lichess_tornei, "dgt", lambda *_a, **_o: pytest.fail("la password non si chiede"))
    monkeypatch.setattr(rete, "invia", lambda *_a, **_o: pytest.fail("non si manda niente"))
    monkeypatch.setattr(rete, "permessi_del_token", lambda _token: (frozenset({"board:play"}), None))
    assert lichess_tornei.iscriviti({**_arena(), "private": True}, "vecchio") is False
    detto = capsys.readouterr().out
    assert "Iscrizione non riuscita. Al tuo token manca il permesso tournament:write" in detto


def _elenco_ufficiale(monkeypatch, plancia, tutte, *scelte):
    """menu_tornei con quattro arene, una per cadenza: i menu mostrati."""
    arene = [{**_arena(limite=limite), "id": f"t{limite}", "startsAt": 1800000000000 + limite, "status": 10} for limite in (60, 180, 600, 1800)]
    mostrati = []
    risposte = list(scelte)

    def menu(voci, **_opzioni):
        mostrati.append(dict(voci))
        return risposte.pop(0) if risposte else None

    monkeypatch.setattr(lichess_tornei.rete, "leggi_json", lambda *_a, **_o: ({"started": [], "created": arene}, None))
    monkeypatch.setattr(lichess_tornei.strato, "con_la_plancia", lambda: plancia)
    impostazione = {"arene_tutte": tutte}
    monkeypatch.setattr(lichess_tornei.storage, "LoadDB", lambda: impostazione)
    monkeypatch.setattr(lichess_tornei.frequenze_dei_menu, "ordine", lambda *_a: True)
    monkeypatch.setattr(lichess_tornei, "menu", menu)
    lichess_tornei.menu_tornei({})
    return mostrati


def test_nella_finestra_di_partenza_solo_le_arene_che_si_giocano(monkeypatch):
    """Issue 57, tappa 5: bullet e blitz non ci sono, neanche sotto tutte."""
    cadenze, elenco, _di_nuovo = _elenco_ufficiale(monkeypatch, True, False, "tutte", None)
    assert list(cadenze) == ["rapid", "classical", "tutte", "."]
    assert cadenze["tutte"] == "Rapid e classiche insieme"
    # La riga intera e' la chiave: la prima cosa che si legge e' il nome.
    assert [riga.split(", ")[:2] for riga in elenco] == [["Arena di prova", "10+0"], ["Arena di prova", "30+0"]]
    assert set(elenco.values()) == {""} and not any("non si gioca" in riga for riga in elenco)


def test_nella_finestra_tutte_le_arene_segnate(monkeypatch):
    cadenze, elenco, _di_nuovo = _elenco_ufficiale(monkeypatch, True, True, "tutte", None)
    assert list(cadenze) == ["bullet", "blitz", "rapid", "classical", "tutte", "."]
    assert [riga.endswith(", non si gioca su Orologic") for riga in elenco] == [True, True, False, False]


def test_dalla_riga_si_apre_la_scheda_del_suo_torneo(monkeypatch):
    """Anche fra due arene con la stessa riga, che si distinguono in fondo."""
    gemelle = [{**_arena(), "id": nome, "startsAt": 1800000000000, "status": 10} for nome in ("prima", "seconda")]
    voci, scelti = lichess_tornei.voci_per_riga(gemelle, lichess_tornei.riga_elenco)
    prima, seconda = voci
    assert seconda == f"{prima}, seconda"
    assert [scelti[prima]["id"], scelti[seconda]["id"]] == ["prima", "seconda"]
    aperte = []
    monkeypatch.setattr(lichess_tornei, "_scheda", lambda torneo, *_a: aperte.append(torneo["id"]))
    riga = lichess_tornei.riga_elenco({**_arena(limite=1800), "startsAt": 1800000001800, "status": 10}, segna=True)
    _elenco_ufficiale(monkeypatch, True, False, "tutte", riga, None)
    _elenco_ufficiale(monkeypatch, False, False, "tutte", "t600", None)
    assert aperte == ["t1800", "t600"]


def test_nel_terminale_l_elenco_resta_com_era(monkeypatch):
    """Le novita' sono solo della finestra: niente filtro e niente nota."""
    cadenze, elenco, _di_nuovo = _elenco_ufficiale(monkeypatch, False, False, "tutte", None)
    assert list(cadenze) == ["bullet", "blitz", "rapid", "classical", "tutte", "."]
    assert cadenze["tutte"] == "Senza filtro di cadenza"
    assert list(elenco) == ["t60", "t180", "t600", "t1800"] and not any("non si gioca" in riga for riga in elenco.values())


def test_un_cambio_dell_impostazione_vale_subito(monkeypatch):
    """Le impostazioni si aprono anche da dentro Orolichess: il menu delle
    cadenze rilegge il valore a ogni giro."""
    valori = iter([False, True])
    monkeypatch.setattr(lichess_tornei, "_tutte_le_arene", lambda: next(valori))
    prima, _elenco, dopo = _elenco_ufficiale(monkeypatch, True, False, "tutte", None)
    assert "bullet" not in prima and "bullet" in dopo


def test_le_partite_degli_svizzeri_arrivano_dal_flusso(monkeypatch):
    """Issue 57: il flusso degli eventi mette gli svizzeri in swissId, e la
    partita cominciava senza che Orologic lo dicesse."""
    from orologic_modules import lichess_eventi

    scritti, suoni = [], []
    monkeypatch.setattr(lichess_eventi, "_scrivi", scritti.append)
    monkeypatch.setattr(lichess_eventi.Acusticator, "play", lambda nome, **_opzioni: suoni.append(nome))
    monkeypatch.setattr(lichess_eventi, "_partite_viste", set())
    partita = {"gameId": "g1", "swissId": "s1", "source": "swiss", "opponent": {"username": "Rossi"}}
    lichess_eventi._partita_iniziata(partita)
    lichess_eventi._partita_iniziata(partita)
    assert len(scritti) == 1 and "contro Rossi" in scritti[0] and suoni == ["orologic_torneo_abbinamento"]
    lichess_eventi.entra_in_attesa("s1")
    try:
        lichess_eventi._partita_iniziata({**partita, "gameId": "g2"})
        assert lichess_eventi.partita_di_torneo()["gameId"] == "g2" and len(scritti) == 1
        # Una partita gia' trovata dall'attesa non si annuncia di nuovo.
        assert lichess_eventi.gia_vista("g2") and not lichess_eventi.gia_vista("g3")
        lichess_eventi._partita_iniziata({**partita, "gameId": "g3"})
        assert lichess_eventi.partita_di_torneo() is None and len(suoni) == 2
    finally:
        lichess_eventi.esci_dall_attesa()
    # Una partita qualunque non riguarda i tornei.
    lichess_eventi._partita_iniziata({"gameId": "g4"})
    assert len(suoni) == 2


def test_la_partita_di_torneo_cominciata_mentre_se_ne_gioca_un_altra(monkeypatch):
    """Issue 57: uno svizzero abbina anche chi e' uscito dall'attesa. Durante
    un'altra partita suona soltanto, e la frase arriva alla fine; quella della
    partita che si sta giocando no."""
    from orologic_modules import lichess_eventi

    scritti, suoni = [], []
    monkeypatch.setattr(lichess_eventi, "_scrivi", scritti.append)
    monkeypatch.setattr(lichess_eventi.Acusticator, "play", lambda nome, **_opzioni: suoni.append(nome))
    monkeypatch.setattr(lichess_eventi, "_partite_viste", set())
    with lichess_eventi.solo_suono("questa"):
        for identificativo, avversario in (("questa", "Bianchi"), ("altra", "Rossi")):
            lichess_eventi._partita_iniziata({"gameId": identificativo, "swissId": "s1", "opponent": {"username": avversario}})
        assert not scritti and len(suoni) == 2
    assert len(scritti) == 1 and "contro Rossi" in scritti[0]
    with lichess_eventi.solo_suono():
        pass
    assert len(scritti) == 1
