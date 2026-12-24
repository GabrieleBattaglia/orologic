# Orologic, prove del messaggio ai membri di una squadra di Lichess (issue 57).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""Tappa 9: il testo e la sua lunghezza, il permesso in piu' chiesto solo a
chi organizza, l'invio che vale solo se Lichess dice ok, i rifiuti detti in
parole, e la finestra. La rete non si tocca."""

import datetime

import pytest
import wx
from conftest import pompa

from orologic_modules import (
    finestra_messaggio,
    lichess_app,
    lichess_organizza,
    lichess_svizzeri,
    rete,
    strato,
)

SQUADRA = {"id": "prova", "name": "Squadra di prova", "nbMembers": 12}
DI_TUTTI = frozenset(lichess_app.PERMESSI_DEL_TOKEN)
OK = ('{"ok":true}', None)


# Il testo.


@pytest.mark.parametrize(("testo", "va"), [("", False), ("ok", False), ("sì!", True), ("x" * 9000, True), ("x" * 9001, False), ("♞" * 3, True), ("😀" * 4500, True), ("😀" * 4501, False)])
def test_la_lunghezza_del_messaggio(testo, va):
    """Come la conta Lichess: un'emoji vale due caratteri."""
    motivo = lichess_organizza.il_messaggio_non_va(testo)
    assert (motivo is None) == va
    assert va or "da 3 a 9000 caratteri" in motivo


def _scheda(**campi):
    return {
        "id": "AbCdEfGh", "name": "Natale", "startsAt": "2036-12-25T20:00:00Z", "clock": {"limit": 1800, "increment": 0},
        "variant": "standard", "round": 0, "nbRounds": 5, "nbPlayers": 0, "status": "created", "rated": True, **campi,
    }


def test_l_annuncio_di_un_torneo():
    quando = datetime.datetime(2036, 12, 25, 20, 0, tzinfo=datetime.UTC).astimezone()
    giorno = lichess_organizza.nome_del_giorno(quando)
    # Lo scarto da UTC, perche' chi legge puo' vivere altrove.
    ora = f"{quando:%H:%M} (UTC{quando.isoformat()[-6:]})"
    testo = lichess_organizza.annuncio(_scheda())
    assert testo == f"Torneo svizzero Natale, 30+0, 5 turni, inizia {giorno} alle {ora}. Per iscriverti: https://lichess.org/swiss/AbCdEfGh"
    assert lichess_organizza.il_messaggio_non_va(testo) is None


PASSATO = "2026-01-10T20:00:00Z"


@pytest.mark.parametrize(
    ("campi", "pezzo", "fine"),
    [
        ({"status": "started", "round": 1, "variant": "atomic"}, "Natale, 30+0, Atomic, 5 turni, iniziato ", "Per iscriverti: "),
        # Oltre la meta' dei turni non ci si iscrive piu'.
        ({"status": "started", "round": 3}, "iniziato ", "Per seguirlo: "),
        # L'ora e' passata: rimandato perche' e' vuoto, o scheda vecchia.
        ({"nbPlayers": 1}, "comincia appena ci sono due iscritti", "Per iscriverti: "),
        ({"nbPlayers": 8}, "iniziato ", "Per iscriverti: "),
    ],
)
def test_l_annuncio_non_dice_cose_passate(campi, pezzo, fine):
    testo = lichess_organizza.annuncio(_scheda(startsAt=PASSATO, **campi))
    assert pezzo in testo and "inizia " not in testo and testo.endswith(fine + "https://lichess.org/swiss/AbCdEfGh")


# L'invio.


@pytest.fixture
def spedito(monkeypatch):
    """Quello che si manda a Lichess, e la risposta da dare."""

    class Spedito:
        def __init__(self):
            self.richieste = []
            self.risposte = [OK]

        def leggi(self, url, token=None, metodo="GET", dati=None, timeout=None, accetta=None, testo=None):
            self.richieste.append((metodo, url, token, dati, accetta))
            return self.risposte.pop(0)

    spedito = Spedito()
    monkeypatch.setattr(rete, "leggi", spedito.leggi)
    return spedito


def test_il_messaggio_parte(spedito):
    assert lichess_organizza.manda_alla_squadra(SQUADRA, "Ciao a tutti\nstasera si gioca", "gettone") is None
    assert spedito.richieste == [
        ("POST", "https://lichess.org/team/prova/pm-all", "gettone", {"message": "Ciao a tutti\nstasera si gioca"}, "application/json")
    ]


@pytest.mark.parametrize("risposta", ["<!DOCTYPE html><html></html>", '{"id":"prova","name":"Squadra di prova"}', '{"ok":false}', "[]", ""])
def test_una_pagina_non_e_una_conferma(spedito, risposta):
    """A chi non guida la squadra Lichess risponde con la pagina della
    squadra, e un codice di riuscita."""
    spedito.risposte = [(risposta, None)]
    frase = lichess_organizza.manda_alla_squadra(SQUADRA, "Ciao", "gettone")
    assert frase == "Messaggio non inviato. Per scrivere ai membri devi guidare la squadra e avere il permesso dei messaggi."


@pytest.mark.parametrize(
    ("errore", "pezzo"),
    [
        (rete.ErroreDiRete("no", 400, "message: corto", {"message": "corto"}), "Lichess non accetta il testo: corto"),
        (rete.ErroreDiRete("Troppe richieste.", 429), "Troppe richieste. Una causa possibile: Lichess accetta dieci messaggi ogni sette giorni"),
        (rete.ErroreDiRete("Spenta.", non_partita=True), "Messaggio non inviato. Spenta."),
        (rete.ErroreDiRete("respinto", 403, "un motivo"), "Messaggio non inviato. respinto"),
        # Fuori da /api una protezione puo' fermare la richiesta: il token,
        # che la frase di sempre accuserebbe, non c'entra.
        (rete.ErroreDiRete("Il tuo token non ha i permessi", 403), "Lichess ha fermato la richiesta senza dire perche'"),
    ],
)
def test_i_rifiuti(spedito, errore, pezzo):
    spedito.risposte = [(None, errore)]
    frase = lichess_organizza.manda_alla_squadra(SQUADRA, "Ciao", "gettone")
    assert frase.startswith("Messaggio non inviato. ") and pezzo in frase
    assert ("token" in frase) == ("non dipende dal tuo token" in frase)


@pytest.mark.parametrize(
    ("errore", "inizio"),
    [
        ("Nessuna risposta entro 15 secondi.", "Nessuna risposta entro 15 secondi. Non so se"),
        (rete.ErroreDiRete("Lichess ha un problema momentaneo (errore 502). Riprova piu' tardi.", 502), "Lichess ha un problema momentaneo (errore 502). Non so se"),
    ],
)
def test_quando_non_si_sa_se_e_partito(spedito, errore, inizio):
    """Rimandarlo e' innocuo solo entro dieci minuti e con lo stesso testo: un
    altro consiglio lo farebbe arrivare due volte a tutta la squadra. Se era
    partito Lichess risponde duplicate, e allora non si dice il contrario."""
    duplicato = rete.ErroreDiRete("no", 400, "duplicate: no", {"duplicate": "You already sent this message recently"})
    spedito.risposte = [(None, errore), (None, duplicato)]
    prima = lichess_organizza.manda_alla_squadra(SQUADRA, "Ciao", "gettone")
    assert prima.startswith(inizio) and "entro dieci minuti e senza cambiarlo" in prima and "piu' tardi" not in prima
    dopo = lichess_organizza.manda_alla_squadra(SQUADRA, "Ciao", "gettone")
    assert "quasi di sicuro e' partito" in dopo
    for frase in (prima, dopo):
        assert "non inviato" not in frase and "cambialo" not in frase


def test_i_campi_rifiutati_senza_la_chiave_error():
    """Come li da' l'indirizzo dei messaggi: {"message": ["motivo"]}."""
    import io

    def dettaglio(corpo):
        return rete._dettaglio_lichess(io.BytesIO(corpo))

    assert dettaglio(b'{"duplicate":["You already sent this message recently"]}') == (
        "duplicate: You already sent this message recently",
        {"duplicate": "You already sent this message recently"},
    )
    # Le forme di prima restano com'erano.
    assert dettaglio(b'{"error":"No such team"}') == ("No such team", {})
    assert dettaglio(b'{"error":{"name":["no"]},"name":["no"]}') == ("name: no", {"name": "no"})
    for altro in (b"{}", b'{"id":"x","lista":[]}', b"[1]", b"<html>"):
        assert dettaglio(altro) == ("", {})


# Il permesso.


@pytest.fixture
def permessi(monkeypatch):
    """I token di Lichess coi loro permessi, quello salvato, e il login."""

    class Permessi:
        def __init__(self):
            self.salvato = {"lichess_token": "vecchio"}
            self.token = {"vecchio": DI_TUTTI, "nuovo": DI_TUTTI | {"team:lead"}, "zoppo": DI_TUTTI}
            self.al_login = "nuovo"
            self.nome = "io"
            self.login = []
            self.domande = []
            self.risposte = []

        def entra(self, _db, in_piu=()):
            self.login.append(in_piu)
            if self.al_login is None:
                return None
            self.salvato = {"lichess_token": self.al_login, "lichess_username": self.nome}
            return {"username": self.nome}

        def conferma(self, prompt):
            self.domande.append(prompt)
            return self.risposte.pop(0)

        def di(self, token):
            esito = self.token[token]
            return (None, esito) if isinstance(esito, str) else (esito, None)

    permessi = Permessi()
    monkeypatch.setattr(lichess_app, "load_secrets", lambda: dict(permessi.salvato))
    monkeypatch.setattr(lichess_app, "save_secrets", lambda segreti: setattr(permessi, "salvato", dict(segreti)))
    monkeypatch.setattr(lichess_app, "menu_login", permessi.entra)
    monkeypatch.setattr(rete, "permessi_del_token", permessi.di)
    monkeypatch.setattr(strato, "solo_i_tasti_nuovi", lambda: None)
    monkeypatch.setattr(lichess_organizza, "enter_escape", permessi.conferma)
    muto = type("Muto", (), {"__call__": lambda *_a, **_o: None, "play": staticmethod(lambda *_a, **_o: None)})()
    monkeypatch.setattr(lichess_organizza, "Acusticator", muto)
    monkeypatch.setattr(lichess_svizzeri, "Acusticator", muto)
    return permessi


def test_il_permesso_si_chiede_la_prima_volta(permessi, capsys):
    permessi.risposte = [True]
    assert lichess_organizza._token_di_chi_scrive({}, "vecchio") == "nuovo"
    assert permessi.login == [("team:lead",)]
    detto = capsys.readouterr().out
    assert "team:lead" in detto and "allontanare i membri" in detto
    # Poi non piu', anche se il menu aperto ha ancora il token di prima.
    assert lichess_organizza._token_di_chi_scrive({}, "vecchio") == "nuovo" and len(permessi.login) == 1


def test_si_puo_rinunciare_al_permesso(permessi):
    permessi.risposte = [False]
    assert lichess_organizza._token_di_chi_scrive({}, "vecchio") is None and permessi.login == []
    permessi.risposte, permessi.al_login = [True], None
    assert lichess_organizza._token_di_chi_scrive({}, "vecchio") is None and permessi.salvato == {"lichess_token": "vecchio"}


def test_un_token_nuovo_senza_il_permesso(permessi, capsys):
    permessi.risposte, permessi.al_login = [True], "zoppo"
    assert lichess_organizza._token_di_chi_scrive({}, "vecchio") is None
    assert "Lo chiede la voce messaggio" in capsys.readouterr().out


def test_il_token_di_un_altro_nome_non_si_tiene(permessi, capsys):
    """Il browser era su Lichess con un altro account: resta il login di
    prima, a cui appartengono i menu aperti e la squadra."""
    di_prima = {"lichess_token": "vecchio", "lichess_username": "Gabry"}
    permessi.salvato, permessi.risposte, permessi.nome = dict(di_prima), [True], "Altro"
    assert lichess_organizza._token_di_chi_scrive({}, "vecchio") is None
    assert permessi.salvato == di_prima and "e' di Altro, e non di Gabry" in capsys.readouterr().out
    # Lo stesso nome con le maiuscole diverse va bene.
    permessi.risposte, permessi.nome = [True], "gabry"
    assert lichess_organizza._token_di_chi_scrive({}, "vecchio") == "nuovo"


def test_il_login_chiede_davvero_il_permesso_in_piu(monkeypatch, tmp_path, capsys):
    aperte = []
    monkeypatch.setattr(lichess_app, "SECRETS_FILE", str(tmp_path / "secrets.json"))
    monkeypatch.setattr(lichess_app, "key", lambda *_a, **_o: "\r")
    monkeypatch.setattr(lichess_app.webbrowser, "open", aperte.append)
    monkeypatch.setattr(lichess_app, "dgt", lambda *_a, **_o: "finto")
    monkeypatch.setattr(lichess_app, "fetch_profile_info", lambda _token: {"username": "io"})
    monkeypatch.setattr(rete, "permessi_del_token", lambda _token: (DI_TUTTI, None))
    assert lichess_app.menu_login({}, in_piu=("team:lead",)) == {"username": "io"}
    assert aperte == [lichess_app.indirizzo_del_token(("team:lead",))]
    assert "A questo token mancano dei permessi: team:lead." in capsys.readouterr().out


def test_se_lichess_non_dice_i_permessi_si_prova(permessi):
    permessi.token["vecchio"] = "Senza rete."
    assert lichess_organizza._token_di_chi_scrive({}, "vecchio") == "vecchio" and permessi.login == []


def test_la_pagina_del_token_di_chi_organizza():
    """Il login di tutti non chiede team:lead; quello dei messaggi si', in
    piu' degli altri."""
    di_tutti, con_la_squadra = lichess_app.indirizzo_del_token(), lichess_app.indirizzo_del_token(("team:lead",))
    assert "team:lead" not in di_tutti
    assert con_la_squadra == di_tutti.replace("&description=", "&scopes%5B%5D=team:lead&description=")


def test_la_frase_del_permesso_non_manda_a_rifare_il_login():
    assert "logout" not in rete.frase_del_permesso("team:lead") and "logout" in rete.frase_del_permesso("team:write")


# Il giro.


@pytest.fixture
def giro(permessi, spedito, monkeypatch):
    """La voce messaggio coi testi che la finestra restituisce."""
    permessi.salvato = {"lichess_token": "nuovo"}
    permessi.testi = []
    permessi.aperti = []
    permessi.partenze = []

    def finestra(nome, testo="", partenza=None):
        permessi.aperti.append((nome, testo))
        permessi.partenze.append(partenza)
        return permessi.testi.pop(0)

    monkeypatch.setattr(strato, "messaggio_alla_squadra", finestra)
    return permessi


def test_scrivere_ai_membri(giro, spedito, capsys):
    giro.testi, giro.risposte = ["Ciao\na tutti"], [True]
    lichess_organizza.scrivi_alla_squadra(SQUADRA, {}, "vecchio")
    assert giro.aperti == [("Squadra di prova", "")] and spedito.richieste[0][2:4] == ("nuovo", {"message": "Ciao\na tutti"})
    righe = capsys.readouterr().out.splitlines()
    assert righe[:3] == ["Messaggio ai membri di Squadra di prova:", "Ciao", "a tutti"]
    assert righe[3].startswith("La squadra ha 12 membri: ") and "dieci ogni sette giorni" in righe[3]
    assert righe[-1] == "Messaggio inviato ai membri della squadra."
    assert giro.domande[0].startswith("\r") and giro.domande[0].endswith("\r")


def test_dalla_rilettura_e_dopo_un_rifiuto_il_testo_resta(giro, spedito, capsys):
    giro.testi, giro.risposte = ["Ciao", "Ciao a tutti", None], [False, True, True]
    spedito.risposte = [(None, rete.ErroreDiRete("no", 400, "message: no", {"message": "no"}))]
    lichess_organizza.scrivi_alla_squadra(SQUADRA, {}, "vecchio", "Annuncio")
    assert [testo for _nome, testo in giro.aperti] == ["Annuncio", "Ciao", "Ciao a tutti"]
    # Riaprendo, il confronto per non buttare il testo resta col primo.
    assert giro.partenze == ["Annuncio"] * 3
    assert len(spedito.richieste) == 1 and "Messaggio inviato" not in capsys.readouterr().out


def test_chi_rinuncia_non_manda_niente(giro, spedito):
    giro.testi = [None]
    lichess_organizza.scrivi_alla_squadra(SQUADRA, {}, "vecchio")
    assert spedito.richieste == [] and giro.domande == []
    # Senza il permesso la finestra non si apre nemmeno.
    giro.salvato, giro.risposte = {"lichess_token": "vecchio"}, [False]
    lichess_organizza.scrivi_alla_squadra(SQUADRA, {}, "vecchio")
    assert len(giro.aperti) == 1


@pytest.mark.parametrize("squadra", [SQUADRA, None])
def test_l_annuncio_dal_menu_del_torneo(monkeypatch, squadra):
    """La voce c'e' solo quando si sa la squadra, e parte dai dati del torneo
    riletti: intanto puo' essere cominciato. Il permesso dei tornei non le
    serve."""
    menu, scritti = [], []

    def scegli(voci, **_opzioni):
        menu.append(list(voci))
        return "messaggio" if squadra and len(menu) == 1 else "."

    monkeypatch.setattr(lichess_organizza, "menu", scegli)
    monkeypatch.setattr(lichess_organizza.frequenze_dei_menu, "ordine", lambda *_a: True)
    monkeypatch.setattr(lichess_organizza, "scrivi_alla_squadra", lambda *argomenti: scritti.append(argomenti))
    scheda, adesso = _scheda(), _scheda(status="started", round=1)
    monkeypatch.setattr(lichess_svizzeri, "leggi_il_torneo", lambda _id: (adesso, None))
    monkeypatch.setattr(rete, "manca_il_permesso", lambda _token, permesso: f"manca {permesso}")
    assert lichess_organizza.gestisci(scheda, {}, "gettone", squadra) == (adesso if squadra else scheda)
    assert ("messaggio" in menu[0]) == bool(squadra)
    assert scritti == ([(SQUADRA, {}, "gettone", lichess_organizza.annuncio(adesso))] if squadra else [])


def test_un_torneo_finito_non_si_annuncia(monkeypatch, capsys):
    monkeypatch.setattr(lichess_organizza, "menu", lambda _voci, **_opzioni: "messaggio")
    monkeypatch.setattr(lichess_organizza.frequenze_dei_menu, "ordine", lambda *_a: True)
    monkeypatch.setattr(lichess_svizzeri, "leggi_il_torneo", lambda _id: (_scheda(status="finished", round=5), None))
    monkeypatch.setattr(lichess_organizza, "scrivi_alla_squadra", lambda *_a: pytest.fail("non si scrive"))
    assert lichess_organizza.gestisci(_scheda(), {}, "gettone", SQUADRA)["status"] == "finished"
    assert "Il torneo e' finito" in capsys.readouterr().out


# La finestra.


@pytest.fixture
def aperta(app, monkeypatch):
    aperte, suoni = [], []
    monkeypatch.setattr(finestra_messaggio, "suona", suoni.append)

    def apri(testo="", conferma=True, partenza=None):
        avvisi, domande, chiusure = [], [], []
        dialogo = finestra_messaggio.FinestraMessaggio(
            None, "Squadra di prova", testo, lambda _g, t: avvisi.append(t), lambda _g, t: domande.append(t) or conferma, partenza
        )
        dialogo.EndModal = chiusure.append
        aperte.append(dialogo)
        dialogo.Show()
        pompa(lambda: False, 0.05)
        return dialogo, avvisi, domande, chiusure, suoni

    yield apri
    for dialogo in reversed(aperte):
        dialogo.Destroy()
    pompa(lambda: False, 0.05)


def _premi(dialogo, identificativo):
    dialogo.FindWindowById(identificativo, dialogo).GetEventHandler().ProcessEvent(wx.CommandEvent(wx.wxEVT_BUTTON, identificativo))


def test_la_finestra_e_la_sua_etichetta(aperta):
    dialogo, *_resto = aperta("Annuncio")
    assert dialogo.GetTitle() == "Messaggio ai membri di Squadra di prova" and dialogo.testo.GetValue() == "Annuncio"
    fratelli = list(dialogo.testo.GetParent().GetChildren())
    prima = fratelli[fratelli.index(dialogo.testo) - 1]
    assert prima.GetLabel() == dialogo.testo.GetName() == "Messaggio, da 3 a 9000 caratteri"


def test_continua_controlla_la_lunghezza(aperta):
    dialogo, avvisi, _domande, chiusure, suoni = aperta()
    dialogo.testo.SetValue(" x ")
    _premi(dialogo, wx.ID_OK)
    assert "questo ne ha 1" in avvisi[0] and suoni == ["no"] and chiusure == [] and dialogo.esito is None
    dialogo.testo.SetValue("Prima riga\nseconda\n")
    _premi(dialogo, wx.ID_OK)
    assert dialogo.esito == "Prima riga\nseconda" and chiusure == [wx.ID_OK]


def test_un_testo_lungo_ci_sta_tutto(aperta):
    dialogo, _avvisi, _domande, chiusure, _suoni = aperta("riga di prova\n" * 640)
    _premi(dialogo, wx.ID_OK)
    assert dialogo.esito == ("riga di prova\n" * 640).strip() and chiusure == [wx.ID_OK]


def test_annulla_non_butta_un_testo_senza_chiedere(aperta):
    dialogo, _avvisi, domande, chiusure, _suoni = aperta("Annuncio", conferma=False)
    _premi(dialogo, wx.ID_CANCEL)
    assert domande == [] and chiusure == [wx.ID_CANCEL]
    dialogo.testo.SetValue("Un testo mio")
    _premi(dialogo, wx.ID_CANCEL)
    assert "si perde" in domande[0] and chiusure == [wx.ID_CANCEL] and dialogo.esito is None
    altra, _avvisi, domande, chiusure, _suoni = aperta(conferma=True)
    altra.testo.SetValue("Un testo mio")
    _premi(altra, wx.ID_CANCEL)
    assert len(domande) == 1 and chiusure == [wx.ID_CANCEL]
    # Riaperta sul testo gia' scritto, un Esc in piu' non lo butta.
    riaperta, _avvisi, domande, chiusure, _suoni = aperta("Un testo mio", conferma=False, partenza="")
    _premi(riaperta, wx.ID_CANCEL)
    assert len(domande) == 1 and chiusure == []


def _invio(dialogo, tasto=wx.WXK_RETURN):
    evento = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    evento.SetKeyCode(tasto)
    evento.Skip(False)
    dialogo.GetEventHandler().ProcessEvent(evento)
    return evento.GetSkipped()


def test_l_invio_del_menu_non_scrive_righe_vuote(aperta):
    dialogo, *_resto = aperta()
    dialogo.guardia.riparti()
    assert not _invio(dialogo)
    dialogo.guardia.ultimo -= 10
    # Da qui in poi Invio va a capo, anche ripetuto.
    assert _invio(dialogo) and _invio(dialogo)


def test_dopo_un_altro_tasto_l_invio_vale_subito(aperta):
    """Tab e Invio in fretta, sull'annuncio gia' pronto."""
    dialogo, *_resto = aperta("Annuncio")
    dialogo.guardia.riparti()
    assert _invio(dialogo, wx.WXK_TAB) and _invio(dialogo)


def test_dal_nucleo(finestra, monkeypatch):
    aperte, esiti = [], []

    def mostra(dialogo):
        aperte.append((dialogo.GetTitle(), dialogo.testo.GetValue(), dialogo._di_partenza))
        dialogo.esito = "Ciao a tutti" if len(aperte) == 1 else None
        return wx.ID_OK

    monkeypatch.setattr(finestra_messaggio.FinestraMessaggio, "ShowModal", mostra)

    def nucleo():
        esiti.append(strato.messaggio_alla_squadra("Prova", "Annuncio", "Inizio"))
        esiti.append(strato.messaggio_alla_squadra("Prova"))

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: len(esiti) == 2)
    assert esiti == ["Ciao a tutti", None]
    assert aperte == [("Messaggio ai membri di Prova", "Annuncio", "Inizio"), ("Messaggio ai membri di Prova", "", "")]


def test_nel_terminale_non_c_e():
    assert strato.FacciaTerminale().messaggio_alla_squadra("Prova", "", None) is None
