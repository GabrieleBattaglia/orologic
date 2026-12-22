# Orologic, prove delle squadre di Lichess (issue 57).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, modalita' auto).

"""Le squadre con Lichess finto: gli elenchi, la ricerca a pagine, la
scheda. Il finto risponde come il sorgente di Lichess del 22 dicembre 2026;
la rete non si tocca."""

import urllib.parse

import pytest

from orologic_modules import lichess_app, lichess_squadre, rete, strato

TUTTI = frozenset(lichess_app.PERMESSI_DEL_TOKEN)


def _squadra(identificativo="prova", nome="Squadra di prova", **altro):
    return {
        "id": identificativo,
        "name": nome,
        "description": "Una squadra.\r\n\r\nDi prova.",
        "open": True,
        "leader": {"id": "capo", "name": "Capo"},
        "leaders": [{"id": "capo", "name": "Capo"}],
        "nbMembers": 12,
        "joined": False,
        "requested": False,
        **altro,
    }


class Lichess:
    """Lichess finto: le squadre per identificativo, quelle di chi gioca, le
    pagine della ricerca. Si segna le richieste, col token."""

    def __init__(self):
        self.squadre = {}
        self.mie = []
        self.pagine = [[]]
        self.pagine_dette = None
        self.permessi = {"nuovo": TUTTI, "vecchio": TUTTI - {"team:read", "team:write"}}
        self.richieste = []
        # Le squadre con la password, i rifiuti da dare e i moduli arrivati.
        self.password = {}
        self.codice_del_modulo = 400
        self.rifiuto = None
        self.moduli = []

    def permessi_del_token(self, token):
        return self.permessi[token], None

    def _modulo_rifiutato(self, campo, testo):
        return None, rete.ErroreDiRete(f"Lichess ha rifiutato la richiesta: {campo}: {testo}", self.codice_del_modulo, f"{campo}: {testo}", {campo: testo})

    def _manda(self, identificativo, azione, dati):
        """L'ingresso e l'uscita, come li decide il sorgente di Lichess."""
        dati = dati or {}
        self.moduli.append((azione, dict(dati)))
        squadra = self.squadre[identificativo]
        if self.rifiuto:
            return None, self.rifiuto
        if azione == "quit":
            squadra.update(joined=False, requested=False)
            return {"ok": True}, None
        if not squadra["open"] and not 30 <= len(dati.get("message", "")) <= 2000:
            return self._modulo_rifiutato("message", "Request message required")
        if identificativo in self.password and dati.get("password") != self.password[identificativo]:
            return self._modulo_rifiutato("password", "Codice d'ingresso errato")
        squadra["joined" if squadra["open"] else "requested"] = True
        return {"ok": True}, None

    def leggi_json(self, url, token=None, metodo="GET", dati=None, timeout=None):
        self.richieste.append((url.removeprefix("https://lichess.org/"), token))
        parti = urllib.parse.urlsplit(url)
        if metodo == "POST":
            _vuoto, _team, identificativo, azione = parti.path.split("/")
            return self._manda(identificativo, azione, dati)
        if token and "team:read" not in self.permessi[token]:
            return None, rete.ErroreDiRete("respinto", 403, "Missing scope: team:read")
        if parti.path == "/api/team/search":
            domanda = urllib.parse.parse_qs(parti.query)
            pagina = int(domanda["page"][0])
            return {
                "currentPage": pagina,
                "currentPageResults": self.pagine[pagina - 1],
                "nbPages": self.pagine_dette or len(self.pagine),
            }, None
        if parti.path.startswith("/api/team/of/"):
            return self.mie, None
        squadra = self.squadre.get(parti.path.removeprefix("/api/team/"))
        if squadra is None:
            return None, rete.ErroreDiRete("Lichess ha rifiutato la richiesta: Not found", 404, "Not found")
        # Senza token Lichess non sa chi legge.
        return (dict(squadra) if token else {**squadra, "joined": False, "requested": False}), None


@pytest.fixture
def lichess(monkeypatch):
    finto = Lichess()
    monkeypatch.setattr(rete, "leggi_json", finto.leggi_json)
    monkeypatch.setattr(rete, "permessi_del_token", finto.permessi_del_token)
    return finto


@pytest.fixture
def scelte(monkeypatch):
    """Le risposte ai menu, una dopo l'altra, e le voci che i menu hanno
    mostrato. Finite le risposte si esce da ogni menu."""

    class Scelte(list):
        def __init__(self):
            super().__init__()
            self.menu = []

        def risponde(self, voci, **_opzioni):
            self.menu.append(dict(voci))
            scelta = self.pop(0) if self else "."
            assert scelta in voci, (scelta, list(voci))
            return scelta

    scelte = Scelte()
    monkeypatch.setattr(lichess_squadre, "menu", scelte.risponde)
    monkeypatch.setattr(lichess_squadre.frequenze_dei_menu, "ordine", lambda *_a: True)
    return scelte


def test_la_scheda_di_una_squadra():
    righe = lichess_squadre.righe_scheda(_squadra(), connesso=True)
    assert righe == [
        "Squadra di prova",
        "12 membri.",
        "La guida Capo.",
        "Squadra aperta: si entra subito.",
        "Una squadra.",
        "Di prova.",
    ]
    chiusa = _squadra(open=False, nbMembers=1, leaders=[{"name": "Capo"}, {"name": "Vice"}], requested=True, description="")
    assert lichess_squadre.righe_scheda(chiusa, connesso=True) == [
        "Squadra di prova",
        "1 membro.",
        "La guidano Capo, Vice.",
        "Squadra chiusa: chi la guida decide chi entra.",
        "Hai gia' chiesto di entrare: la richiesta aspetta, o non e' stata accettata.",
    ]
    # Una squadra senza guide, com'e' quella dei giocatori ciechi delle
    # Filippine, e i membri che leggono la descrizione riservata.
    mia = _squadra(leaders=[], joined=True, descriptionPrivate="Solo per noi.")
    assert lichess_squadre.righe_scheda(mia, connesso=True)[2:] == ["Squadra aperta: si entra subito.", "Fai parte di questa squadra.", "Solo per noi."]
    # Senza token non si dice niente di chi legge.
    assert not any("parte" in riga or "chiesto" in riga for riga in lichess_squadre.righe_scheda({**mia, "requested": True}))


def test_la_descrizione_senza_i_segni_del_markdown():
    """I pezzi vengono da descrizioni vere: Lichess Atomic, The Blind Mode
    Team, GESF. I segni si leggerebbero uno per uno, e le righe di trattini
    sono separatori grafici."""
    testo = (
        "## Upcoming events\n\n| Day       | Time [(UTC)](https://time.is/UTC) | Tournament |\n"
        "|-----------|-----------------------------------|------------|\n| Saturday  | 17:00   | Hyper      |\n\n---\n\n"
        "**How to learn**\n\n![Logo](https://i.example/x.png) Welcome\n![](https://i.example/y.png)\n"
        "* [Tutorial](https://lichess.org/page/blind-mode-tutorial)\n- `send` you *team* messages, from my_user_name\n"
        "https://forms.gle/YzKZ_xs2__Rq\r\n1. Primo\n=====\n2 * 3 * 4"
    )
    assert lichess_squadre.testo_semplice(testo) == [
        "Upcoming events",
        "Day, Time (UTC) (https://time.is/UTC), Tournament",
        "Saturday, 17:00, Hyper",
        "How to learn",
        "Logo Welcome",
        "Tutorial (https://lichess.org/page/blind-mode-tutorial)",
        "send you team messages, from my_user_name",
        "https://forms.gle/YzKZ_xs2__Rq",
        "1. Primo",
        "2 * 3 * 4",
    ]
    assert lichess_squadre.testo_semplice(None) == []


def test_le_mie_squadre(lichess, scelte, capsys):
    lichess.mie = [_squadra("b", "beta"), _squadra("a", "Alfa", nbMembers=1), _squadra("b2", "beta")]
    lichess.squadre = {"a": _squadra("a", "Alfa", joined=True)}
    scelte += ["mie", "Alfa"]
    lichess_squadre.menu_squadre({}, "nuovo", "io")
    # In ordine di nome; due squadre omonime si distinguono.
    assert scelte.menu[1] == {"Alfa": "1 membro", "beta": "12 membri", "beta (b2)": "12 membri", ".": "Torna al menu delle squadre"}
    assert lichess.richieste == [("api/team/of/io", "nuovo"), ("api/team/a", "nuovo")]
    assert "Fai parte di questa squadra." in capsys.readouterr().out


def test_una_squadra_sola_si_sceglie_lo_stesso(lichess, scelte):
    """menu, con una voce sola, la restituisce senza chiedere: con la voce
    per tornare indietro l'elenco si vede sempre."""
    lichess.mie = [_squadra("a", "Alfa")]
    scelte += ["mie"]
    lichess_squadre.menu_squadre({}, "nuovo", "io")
    assert list(scelte.menu[1]) == ["Alfa", "."]


@pytest.mark.parametrize(
    ("token", "utente", "frase", "richieste"),
    [
        (None, None, "Devi prima effettuare il login per vedere le tue squadre.", 0),
        ("vecchio", "io", "Al tuo token manca il permesso team:read, che serve per leggere le tue squadre.", 0),
        ("nuovo", "io", "Non fai parte di nessuna squadra: guarda in cerca o in proposte.", 1),
    ],
)
def test_quando_le_mie_squadre_non_ci_sono(lichess, scelte, capsys, token, utente, frase, richieste):
    scelte += ["mie"]
    lichess_squadre.menu_squadre({}, token, utente)
    assert frase in capsys.readouterr().out
    assert len(lichess.richieste) == richieste


def test_la_ricerca_gira_le_pagine(lichess, scelte, capsys, monkeypatch):
    lichess.pagine = [[_squadra("a", "Alfa")], [_squadra("b", "Beta"), _squadra("c", "avanti")], [_squadra("d", "Delta")]]
    monkeypatch.setattr(lichess_squadre, "dgt", lambda *_a, **_o: " scacchi & amici ")
    scelte += ["cerca", "avanti", "avanti", "indietro"]
    lichess_squadre.menu_squadre({}, None, None)
    assert scelte.menu[1] == {"Alfa": "12 membri", "avanti": "Pagina 2 di 3", ".": "Torna al menu delle squadre"}
    # Una squadra che si chiama come una voce dell'elenco non la copre.
    assert list(scelte.menu[2]) == ["Beta", "avanti (c)", "avanti", "indietro", "."]
    assert list(scelte.menu[3]) == ["Delta", "indietro", "."]
    assert [richiesta for richiesta, _token in lichess.richieste] == [f"api/team/search?text=scacchi+%26+amici&page={p}" for p in (1, 2, 3, 2)]
    assert "Pagina 3 di 3" in capsys.readouterr().out


def test_la_ricerca_si_ferma_alla_pagina_quaranta(lichess, scelte, monkeypatch):
    lichess.pagine = [[_squadra(f"s{n}", f"Squadra {n}")] for n in range(41)]
    lichess.pagine_dette = 98
    monkeypatch.setattr(lichess_squadre, "dgt", lambda *_a, **_o: "chess")
    scelte += ["cerca", *["avanti"] * 39]
    lichess_squadre.menu_squadre({}, None, None)
    assert scelte.menu[1]["avanti"] == "Pagina 2 di 40"
    ultima = [voci for voci in scelte.menu if "indietro" in voci][-1]
    assert ultima["indietro"] == "Pagina 39 di 40" and "avanti" not in ultima


def test_la_ricerca_vuota_e_quella_senza_risultati(lichess, scelte, capsys, monkeypatch):
    risposte = ["", "zzz"]
    monkeypatch.setattr(lichess_squadre, "dgt", lambda *_a, **_o: risposte.pop(0))
    scelte += ["cerca", "cerca"]
    lichess_squadre.menu_squadre({}, None, None)
    assert len(lichess.richieste) == 1
    assert "Nessuna squadra trovata." in capsys.readouterr().out


def test_le_proposte_si_leggono_senza_token(lichess, scelte, capsys):
    """Le proposte sono pubbliche; una squadra che non c'e' piu' si dice, e
    si resta nell'elenco."""
    lichess.squadre = {"lichess-swiss": _squadra("lichess-swiss", "Lichess Swiss", joined=True)}
    scelte += ["proposte", "Lichess Swiss", ".", "TNBCA"]
    lichess_squadre.menu_squadre({}, None, None)
    elenco = list(scelte.menu[1])
    assert elenco[0] == "Lichess Swiss" and len(elenco) == 11
    assert lichess.richieste == [("api/team/lichess-swiss", None), ("api/team/tnbca", None)]
    detto = capsys.readouterr().out
    assert "Fai parte" not in detto
    assert "Squadra non scaricata. Non trovato: l'indirizzo richiesto non esiste su Lichess." in detto


def test_la_scheda_con_un_token_vecchio_si_legge_senza_token(lichess, scelte, capsys, monkeypatch):
    """Lichess respinge anche dalla scheda il token senza team:read: si legge
    senza, e non si dice se si fa parte della squadra."""
    lichess.squadre = {"tnbca": _squadra("tnbca", "TNBCA", joined=True)}
    scelte += ["proposte", "TNBCA"]
    lichess_squadre.menu_squadre({}, "vecchio", "io")
    assert lichess.richieste == [("api/team/tnbca", None)]
    # E anche quando i permessi non si sono potuti chiedere.
    lichess.richieste.clear()
    monkeypatch.setattr(rete, "permessi_del_token", lambda _token: (None, "Senza rete."))
    scelte += ["proposte", "TNBCA"]
    lichess_squadre.menu_squadre({}, "vecchio", "io")
    assert lichess.richieste == [("api/team/tnbca", "vecchio"), ("api/team/tnbca", None)]
    detto = capsys.readouterr().out
    assert detto.count("12 membri.") == 2 and "Fai parte" not in detto


def test_il_link_della_squadra(lichess, scelte, monkeypatch):
    copiati = []
    monkeypatch.setattr(lichess_squadre.ui, "copia_negli_appunti", lambda testo, conferma: copiati.append((testo, conferma)))
    lichess.squadre = {"tnbca": _squadra("tnbca", "TNBCA")}
    scelte += ["proposte", "TNBCA", "link"]
    lichess_squadre.menu_squadre({}, None, None)
    assert copiati == [("https://lichess.org/team/tnbca", "Link della squadra copiato negli appunti.")]


@pytest.mark.parametrize("finestra_aperta", [True, False])
def test_la_voce_squadre_solo_nella_finestra(monkeypatch, finestra_aperta):
    """Le novita' vanno solo nella finestra: nel terminale il menu di
    Orolichess resta com'e'."""
    visti = []
    aperte = []

    def scegli(voci, _db, _p):
        visti.append(dict(voci))
        return "squadre" if finestra_aperta and len(visti) == 1 else "."

    monkeypatch.setattr(strato, "con_la_plancia", lambda: finestra_aperta)
    monkeypatch.setattr(lichess_app, "load_secrets", dict)
    monkeypatch.setattr(lichess_app, "scegli_ascoltando_le_sfide", scegli)
    monkeypatch.setattr(lichess_squadre, "menu_squadre", lambda *argomenti: aperte.append(argomenti[1:]))
    lichess_app.run()
    assert ("squadre" in visti[0]) == finestra_aperta
    assert aperte == ([(None, None)] if finestra_aperta else [])


# Tappa 3: entrare e uscire.


@pytest.fixture
def domande(monkeypatch):
    """Le risposte alle domande, coi loro prompt e il tetto dei caratteri; le
    conferme sono vero o falso."""

    class Domande(list):
        def __init__(self):
            super().__init__()
            self.chieste = []

        def dgt(self, prompt, smax=256, **_opzioni):
            self.chieste.append(prompt)
            return self.pop(0)[:smax]

        def conferma(self, prompt):
            self.chieste.append(prompt)
            return self.pop(0)

    domande = Domande()
    monkeypatch.setattr(lichess_squadre, "dgt", domande.dgt)
    monkeypatch.setattr(lichess_squadre, "enter_escape", domande.conferma)
    monkeypatch.setattr(lichess_squadre, "Acusticator", lambda *_a, **_o: None)
    return domande


def _apri_la_scheda(lichess, scelte, squadra, *voci, chi="nuovo"):
    lichess.squadre = {squadra["id"]: squadra}
    scelte += voci
    lichess_squadre._scheda(squadra["id"], {}, chi)


def test_si_entra_subito_in_una_squadra_aperta(lichess, scelte, domande, capsys):
    _apri_la_scheda(lichess, scelte, _squadra(), "entra")
    assert lichess.moduli == [("join", {})]
    assert domande.chieste == []
    detto = capsys.readouterr().out
    assert "Sei entrato nella squadra Squadra di prova." in detto
    # La scheda non si ridice, e il menu adesso offre di uscire.
    assert detto.count("12 membri.") == 1
    assert [list(voci) for voci in scelte.menu] == [["entra", "link", "."], ["esci", "link", "."]]
    assert scelte.menu[1]["esci"] == "Lascia la squadra"


def test_senza_login_non_si_entra(lichess, scelte, domande):
    _apri_la_scheda(lichess, scelte, _squadra(), chi=None)
    assert list(scelte.menu[0]) == ["link", "."]


def test_la_squadra_chiusa_vuole_un_messaggio(lichess, scelte, domande, capsys):
    """Il messaggio si conta prima di mandarlo, e uno di 2000 caratteri passa
    intero: dgt di serie taglia a 256."""
    lungo = "Vorrei giocare con voi. " * 100
    giusto = lungo[:2000].strip().ljust(2000, "!")
    domande += ["Fatemi entrare.", lungo, giusto]
    _apri_la_scheda(lichess, scelte, _squadra(open=False), "entra")
    assert lichess.moduli == [("join", {"message": giusto})]
    detto = capsys.readouterr().out
    assert "Il messaggio ha 15 caratteri: ne servono almeno 30." in detto
    assert f"Il messaggio ha {len(lungo.strip())} caratteri: al massimo sono 2000." in detto
    assert "Richiesta inviata: decide chi guida la squadra." in detto and "Sei entrato" not in detto
    assert scelte.menu[1]["esci"] == "Cancella la richiesta d'ingresso"


def test_si_rinuncia_al_messaggio(lichess, scelte, domande):
    domande += [""]
    _apri_la_scheda(lichess, scelte, _squadra(open=False), "entra")
    assert lichess.moduli == [] and list(scelte.menu[1]) == ["entra", "link", "."]


@pytest.mark.parametrize("codice", [400, 403])
def test_la_password_si_scopre_dal_rifiuto(lichess, scelte, domande, capsys, codice):
    """La specifica dice 403, il sorgente 400: valgono tutti e due. Il testo
    del rifiuto e' tradotto da Lichess, il campo no."""
    lichess.password = {"prova": "scacco"}
    lichess.codice_del_modulo = codice
    domande += ["matto", " scacco "]
    _apri_la_scheda(lichess, scelte, _squadra(), "entra")
    assert [dati for _azione, dati in lichess.moduli] == [{}, {"password": "matto"}, {"password": "scacco"}]
    detto = capsys.readouterr().out
    assert detto.count("La password non e' giusta.") == 1 and "Sei entrato" in detto
    # Con Invio si rinuncia.
    lichess.moduli.clear()
    domande += [""]
    _apri_la_scheda(lichess, scelte, _squadra(), "entra")
    assert len(lichess.moduli) == 1 and "Ingresso non riuscito" not in capsys.readouterr().out


def test_messaggio_e_password_insieme_si_chiedono_una_volta(lichess, scelte, domande):
    lichess.password = {"prova": "scacco"}
    messaggio = "Buongiorno, vorrei entrare nella vostra squadra."
    domande += [messaggio, "scacco"]
    _apri_la_scheda(lichess, scelte, _squadra(open=False), "entra")
    assert lichess.moduli[-1] == ("join", {"message": messaggio, "password": "scacco"})
    assert len(domande.chieste) == 2


def test_la_squadra_che_si_e_chiusa_nel_frattempo(lichess, domande):
    lichess.squadre = {"prova": _squadra(open=False)}
    messaggio = "Buongiorno, vorrei entrare nella vostra squadra."
    domande += [messaggio]
    assert lichess_squadre.entra(_squadra(), "nuovo")
    assert lichess.moduli == [("join", {}), ("join", {"message": messaggio})]


@pytest.mark.parametrize("frase", ["You have joined too many teams", "You cannot join this team."])
def test_un_altro_rifiuto_si_dice(lichess, scelte, domande, capsys, frase):
    lichess.rifiuto = rete.ErroreDiRete(f"Lichess ha rifiutato la richiesta: {frase}", 400, frase)
    _apri_la_scheda(lichess, scelte, _squadra(), "entra")
    assert f"Ingresso non riuscito. Lichess ha rifiutato la richiesta: {frase}" in capsys.readouterr().out
    assert len(lichess.moduli) == 1


def test_dopo_l_ingresso_si_dice_solo_quello_che_si_sa(lichess, scelte, domande, capsys, monkeypatch):
    """Se la scheda non si rilegge, non si sa se si e' entrati o se la
    richiesta aspetta."""
    vera = lichess.leggi_json

    def senza_rete_dopo(url, **opzioni):
        if lichess.moduli and opzioni.get("metodo") != "POST":
            return None, "Senza rete."
        return vera(url, **opzioni)

    monkeypatch.setattr(rete, "leggi_json", senza_rete_dopo)
    _apri_la_scheda(lichess, scelte, _squadra(), "entra")
    detto = capsys.readouterr().out
    assert "Lichess ha ricevuto la richiesta." in detto and "Sei entrato" not in detto


def test_uscire_chiede_conferma_e_dice_le_conseguenze(lichess, scelte, domande, capsys):
    domande += [False, True]
    _apri_la_scheda(lichess, scelte, _squadra(joined=True), "esci", "esci")
    assert "Sarai ritirato anche dai suoi tornei svizzeri" in domande.chieste[0]
    # Il fuoco del display braille resta sulla domanda.
    assert domande.chieste[0].startswith("\r") and domande.chieste[0].endswith("\r")
    assert lichess.moduli == [("quit", {})]
    assert capsys.readouterr().out.count("Hai lasciato la squadra Squadra di prova.") == 1
    assert list(scelte.menu[1]) == ["esci", "link", "."] and list(scelte.menu[2]) == ["entra", "link", "."]


def test_la_richiesta_si_cancella_senza_domande(lichess, scelte, domande, capsys):
    _apri_la_scheda(lichess, scelte, _squadra(open=False, requested=True), "esci")
    assert lichess.moduli == [("quit", {})] and domande.chieste == []
    assert "Richiesta cancellata." in capsys.readouterr().out
    assert list(scelte.menu[1]) == ["entra", "link", "."]


def test_il_solo_amministratore_non_puo_uscire(lichess, scelte, domande, capsys):
    frase = "Nomina un altro amministratore prima di uscire."
    lichess.rifiuto = rete.ErroreDiRete(f"Lichess ha rifiutato la richiesta: {frase}", 400, frase)
    domande += [True]
    _apri_la_scheda(lichess, scelte, _squadra(joined=True), "esci")
    assert f"Uscita non riuscita. Lichess ha rifiutato la richiesta: {frase}" in capsys.readouterr().out
    assert list(scelte.menu[1]) == ["esci", "link", "."]


def test_senza_il_permesso_non_si_manda_niente(lichess, scelte, domande, capsys):
    """Col token vecchio non si sa se si fa parte della squadra: la voce
    entra c'e', e dice quale permesso manca prima di fare domande."""
    _apri_la_scheda(lichess, scelte, _squadra(open=False), "entra", chi="vecchio")
    assert lichess.moduli == [] and domande.chieste == []
    assert "Ingresso non riuscito. Al tuo token manca il permesso team:write, che serve per entrare nelle squadre e uscirne." in capsys.readouterr().out
    lichess.permessi["sola_lettura"] = TUTTI - {"team:write"}
    domande += [True]
    _apri_la_scheda(lichess, scelte, _squadra(joined=True), "esci", chi="sola_lettura")
    assert lichess.moduli == [] and "Uscita non riuscita. Al tuo token manca il permesso team:write" in capsys.readouterr().out
