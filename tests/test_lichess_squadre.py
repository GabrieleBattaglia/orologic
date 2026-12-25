# Orologic, prove delle squadre di Lichess (issue 57).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, modalita' auto).

"""Le squadre con Lichess finto: gli elenchi, la ricerca a pagine, la
scheda. Il finto risponde come il sorgente di Lichess del 22 dicembre 2026;
la rete non si tocca."""

import urllib.parse

import pytest

from orologic_modules import (
    lichess_app,
    lichess_squadre,
    lichess_svizzeri,
    lichess_tornei,
    rete,
    strato,
)

TUTTI = frozenset(lichess_app.PERMESSI_DEL_TOKEN)
# Le voci della scheda di una squadra che ci sono per tutti.
SEMPRE = ["svizzeri", "arene", "link", "."]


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
        # I tornei delle squadre, per tipo e stato, e le schede dei tornei.
        self.tornei = {}
        self.schede = {}

    def leggi_righe_json(self, url, token=None, timeout=None):
        """I tornei di una squadra come li manda Lichess: dal piu' lontano al
        piu' vicino, e non piu' di max."""
        self.richieste.append((url.removeprefix("https://lichess.org/"), token))
        parti = urllib.parse.urlsplit(url)
        domanda = urllib.parse.parse_qs(parti.query)
        tornei = self.tornei.get((parti.path.rsplit("/", 1)[1], domanda["status"][0]), [])
        return sorted(tornei, key=lambda t: t["startsAt"], reverse=True)[: int(domanda["max"][0])], None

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
        if parti.path in self.schede:
            return self.schede[parti.path], None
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
    monkeypatch.setattr(rete, "leggi_righe_json", finto.leggi_righe_json)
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
    for modulo in (lichess_squadre, lichess_svizzeri, lichess_tornei):
        monkeypatch.setattr(modulo, "menu", scelte.risponde)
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
    # Le otto di giocatori ciechi dopo Lichess Swiss: The Blind Bishops non
    # lo e' (Gabriele, 22 dicembre 2026).
    assert elenco[0] == "Lichess Swiss" and len(elenco) == 10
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
            self.suoni = []

        def dgt(self, prompt, smax=256, **_opzioni):
            self.chieste.append(prompt)
            return self.pop(0)[:smax]

        def conferma(self, prompt):
            self.chieste.append(prompt)
            return self.pop(0)

    domande = Domande()
    monkeypatch.setattr(lichess_squadre, "dgt", domande.dgt)
    monkeypatch.setattr(lichess_squadre, "enter_escape", domande.conferma)
    muto = type("Muto", (), {"__call__": lambda *_a, **_o: domande.suoni.append("rifiuto"), "play": staticmethod(lambda nome, **_o: domande.suoni.append(nome))})
    monkeypatch.setattr(lichess_squadre, "Acusticator", muto())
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
    assert domande.suoni == ["orologic_squadra_ingresso"]
    # La scheda non si ridice, e il menu adesso offre di uscire.
    assert detto.count("12 membri.") == 1
    assert [list(voci) for voci in scelte.menu] == [["entra", *SEMPRE], ["esci", *SEMPRE]]
    assert scelte.menu[1]["esci"] == "Lascia la squadra"


def test_senza_login_non_si_entra(lichess, scelte, domande):
    _apri_la_scheda(lichess, scelte, _squadra(), chi=None)
    assert list(scelte.menu[0]) == SEMPRE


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
    assert domande.suoni == ["orologic_squadra_richiesta"]
    assert scelte.menu[1]["esci"] == "Cancella la richiesta d'ingresso"


def test_si_rinuncia_al_messaggio(lichess, scelte, domande):
    domande += [""]
    _apri_la_scheda(lichess, scelte, _squadra(open=False), "entra")
    assert lichess.moduli == [] and list(scelte.menu[1]) == ["entra", *SEMPRE]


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
    assert list(scelte.menu[1]) == ["esci", *SEMPRE] and list(scelte.menu[2]) == ["entra", *SEMPRE]


def test_la_richiesta_si_cancella_senza_domande(lichess, scelte, domande, capsys):
    _apri_la_scheda(lichess, scelte, _squadra(open=False, requested=True), "esci")
    assert lichess.moduli == [("quit", {})] and domande.chieste == []
    assert "Richiesta cancellata." in capsys.readouterr().out
    assert domande.suoni == ["orologic_squadra_uscita"]
    assert list(scelte.menu[1]) == ["entra", *SEMPRE]


def test_il_solo_amministratore_non_puo_uscire(lichess, scelte, domande, capsys):
    frase = "Nomina un altro amministratore prima di uscire."
    lichess.rifiuto = rete.ErroreDiRete(f"Lichess ha rifiutato la richiesta: {frase}", 400, frase)
    domande += [True]
    _apri_la_scheda(lichess, scelte, _squadra(joined=True), "esci")
    assert f"Uscita non riuscita. Lichess ha rifiutato la richiesta: {frase}" in capsys.readouterr().out
    assert domande.suoni == ["rifiuto"]
    assert list(scelte.menu[1]) == ["esci", *SEMPRE]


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


def test_i_tre_suoni_sono_diversi_da_tutti_e_firmati():
    """Approvati da Gabriele all'ascolto il 22 dicembre 2026."""
    from GBUtils import Acusticator

    nomi = ["orologic_squadra_ingresso", "orologic_squadra_richiesta", "orologic_squadra_uscita"]
    impronte = {repr(Acusticator.preset(nome)) for nome in nomi}
    assert len(impronte) == 3 and repr((None, None, None)) not in impronte
    altri = {repr(Acusticator.preset(nome)) for nome in Acusticator.usati_da("orologic") if nome not in nomi}
    assert altri and not impronte & altri
    assert all("orologic" in Acusticator.usato_da(nome) for nome in nomi)


# Tappa 4: i tornei della squadra.


def _svizzero(numero, limite=600, **altro):
    """Uno svizzero del 2027: il numero dice il giorno di gennaio e l'ora."""
    return {
        "id": f"s{numero}",
        "startsAt": f"2027-01-{1 + numero // 24:02}T{numero % 24:02}:00:00Z",
        "name": "Rapid",
        "clock": {"limit": limite, "increment": 0},
        "variant": "standard",
        "round": 0,
        "nbRounds": 7,
        "nbPlayers": 2,
        "status": "created",
        "rated": True,
        **altro,
    }


def _arena(stato=10, limite=600):
    return {
        "id": "a1",
        "fullName": "Arena di prova",
        "clock": {"limit": limite, "increment": 0},
        "variant": {"key": "standard", "name": "Standard"},
        "minutes": 60,
        "nbPlayers": 3,
        "rated": True,
        "status": stato,
        "startsAt": 1800000000000,
        "finishesAt": 1800003600000,
    }


def test_gli_svizzeri_in_arrivo_dal_piu_vicino(lichess, scelte, capsys):
    lichess.tornei["swiss", "created"] = [_svizzero(2), _svizzero(1, limite=180), _svizzero(3)]
    _apri_la_scheda(lichess, scelte, _squadra(), "svizzeri", "in_arrivo", chi=None)
    assert ("api/team/prova/swiss?status=created&max=300", None) in lichess.richieste
    detto = capsys.readouterr().out
    assert "Leggo i tornei della squadra, aspetta qualche secondo." in detto and "3 tornei." in detto
    righe = list(scelte.menu[2])
    # Pochi tornei: niente cadenze. La riga e' la chiave, e comincia dal nome.
    assert len(righe) == 4 and righe[-1] == "." and set(scelte.menu[2].values()) == {"", "Torna indietro"}
    assert all(riga.startswith("Rapid, ") for riga in righe[:3])
    assert righe[0].endswith("non si gioca su Orologic") and "non si gioca" not in righe[1] + righe[2]


def test_dall_elenco_si_apre_la_scheda_col_nome_della_squadra(lichess, scelte, capsys):
    torneo = _svizzero(1, nextRound={"in": 7200})
    lichess.tornei["swiss", "created"] = [torneo]
    lichess.schede["/api/swiss/s1"] = torneo
    riga = lichess_svizzeri.riga_elenco(torneo)
    _apri_la_scheda(lichess, scelte, _squadra(), "svizzeri", "in_arrivo", riga)
    detto = capsys.readouterr().out
    assert "1 torneo." in detto and "Torneo svizzero della squadra Squadra di prova." in detto and "fra 2 ore." in detto
    assert list(scelte.menu[3]) == ["classifica", "link", "."]


def test_quando_sono_tanti_prima_la_cadenza(lichess, scelte, capsys):
    """Duecento in arrivo, come in Lichess Swiss: si leggono tutti, e fra le
    cadenze ci sono solo quelle presenti."""
    lichess.tornei["swiss", "created"] = [_svizzero(n, limite=(180, 600)[n % 4 == 0]) for n in range(200)]
    _apri_la_scheda(lichess, scelte, _squadra(), "svizzeri", "in_arrivo", "rapid", ".", "tutte")
    assert list(scelte.menu[2]) == ["blitz", "rapid", "tutte", "."]
    assert len(scelte.menu[3]) == 51 and len(scelte.menu[5]) == 201
    assert "50 tornei." in capsys.readouterr().out
    vicini = [lichess_svizzeri.riga_elenco(_svizzero(n)) for n in (0, 4, 8)]
    assert list(scelte.menu[3])[:3] == vicini


@pytest.fixture
def cambiate(monkeypatch):
    """Quello che arriva alla plancia."""
    arrivate = []
    monkeypatch.setattr(lichess_squadre.strato, "voci_cambiate", arrivate.append)
    return arrivate


def _la_scheda_fa(monkeypatch, *esiti):
    """La scheda, finta, che dice all'elenco com'e' adesso il torneo."""
    esiti = list(esiti)
    monkeypatch.setattr(lichess_svizzeri, "scheda", lambda _id, _db, _squadra, _token, _chi, cambiato: [cambiato(t) for t in esiti.pop(0)])


def test_il_torneo_cambiato_cambia_la_sua_riga(lichess, scelte, monkeypatch, cambiate):
    """Prova dal vivo di Gabriele, 25 dicembre 2026: i turni erano 7 e
    l'elenco diceva ancora 5, finche' non si richiudeva il ramo."""
    primo, secondo = _svizzero(1, nbRounds=5), _svizzero(2)
    dopo = {**primo, "nbRounds": 7}
    lichess.tornei["swiss", "created"] = [primo, secondo]
    _la_scheda_fa(monkeypatch, [primo, dopo, dopo])
    riga = lichess_svizzeri.riga_elenco
    _apri_la_scheda(lichess, scelte, _squadra(), "svizzeri", "in_arrivo", riga(primo))
    # Subito nella plancia, una volta sola, e poi nel menu, allo stesso posto.
    assert cambiate == [{riga(primo): riga(dopo)}]
    assert list(scelte.menu[2]) == [riga(primo), riga(secondo), "."] and list(scelte.menu[3]) == [riga(dopo), riga(secondo), "."]


def test_il_torneo_chiuso_esce_dall_elenco(lichess, scelte, monkeypatch, cambiate, capsys):
    primo, secondo = _svizzero(1), _svizzero(2)
    lichess.tornei["swiss", "created"] = [primo, secondo]
    _la_scheda_fa(monkeypatch, [primo, None, None], [secondo, None])
    riga = lichess_svizzeri.riga_elenco
    _apri_la_scheda(lichess, scelte, _squadra(), "svizzeri", "in_arrivo", riga(primo), riga(secondo))
    assert cambiate == [] and list(scelte.menu[3]) == [riga(secondo), "."]
    # Chiuso anche l'ultimo non c'e' piu' niente da scegliere: si torna su.
    assert "in_arrivo" in scelte.menu[4]
    assert "2 tornei." in capsys.readouterr().out


def test_fra_due_righe_uguali_cambiano_tutte_e_due(lichess, scelte, monkeypatch, cambiate):
    """Quella col suo identificativo in fondo, sparita la gemella, lo perde."""
    primo = _svizzero(1)
    gemello = {**primo, "id": "gemello"}
    lichess.tornei["swiss", "created"] = [primo, gemello]
    _la_scheda_fa(monkeypatch, [primo, None])
    riga = lichess_svizzeri.riga_elenco(primo)
    _apri_la_scheda(lichess, scelte, _squadra(), "svizzeri", "in_arrivo", riga)
    assert cambiate == [{f"{riga}, gemello": riga}] and list(scelte.menu[3]) == [riga, "."]


def test_anche_sotto_le_cadenze_l_elenco_si_tiene_aggiornato(lichess, scelte, monkeypatch, cambiate):
    tornei = [_svizzero(n, limite=180) for n in range(1, 60)] + [_svizzero(0)]
    lichess.tornei["swiss", "created"] = tornei
    rapid = tornei[-1]
    blitz = {**rapid, "clock": {"limit": 180, "increment": 0}}
    _la_scheda_fa(monkeypatch, [rapid, blitz])
    riga = lichess_svizzeri.riga_elenco
    _apri_la_scheda(lichess, scelte, _squadra(), "svizzeri", "in_arrivo", "rapid", riga(rapid), ".", "tutte")
    assert list(scelte.menu[2]) == ["blitz", "rapid", "tutte", "."]
    # Di rapid non ce ne sono piu', e il cambiato sta fra tutti.
    assert list(scelte.menu[5]) == ["blitz", "tutte", "."]
    assert len(scelte.menu[6]) == 61 and riga(blitz) in scelte.menu[6] and cambiate == [{riga(rapid): riga(blitz)}]


def test_spariti_tutti_sotto_le_cadenze_si_torna_su(lichess, scelte, monkeypatch, cambiate):
    tornei = [_svizzero(n) for n in range(21)]
    lichess.tornei["swiss", "created"] = tornei
    riga = lichess_svizzeri.riga_elenco
    _la_scheda_fa(monkeypatch, *([None] for _t in tornei))
    _apri_la_scheda(lichess, scelte, _squadra(), "svizzeri", "in_arrivo", "tutte", *(riga(t) for t in tornei))
    # La scheda della squadra, gli stati e le cadenze; poi un elenco a testa, e
    # di nuovo gli stati.
    assert "in_arrivo" in scelte.menu[3 + len(tornei)] and cambiate == []


def test_due_tornei_uguali_restano_due(lichess, scelte):
    primo = _svizzero(1)
    lichess.tornei["swiss", "created"] = [primo, {**primo, "id": "gemello"}]
    _apri_la_scheda(lichess, scelte, _squadra(), "svizzeri", "in_arrivo")
    righe = list(scelte.menu[2])
    assert len(righe) == 3 and righe[1] == f"{righe[0]}, gemello"


def test_nessun_torneo_e_nessuna_rete(lichess, scelte, capsys, monkeypatch):
    _apri_la_scheda(lichess, scelte, _squadra(), "svizzeri", "in_corso", "finiti")
    assert capsys.readouterr().out.count("Nessun torneo di questo tipo.") == 2
    assert [list(voci) for voci in scelte.menu[1:4]] == [["in_corso", "in_arrivo", "finiti", "."]] * 3
    monkeypatch.setattr(rete, "leggi_righe_json", lambda *_a, **_o: (None, "Senza rete."))
    _apri_la_scheda(lichess, scelte, _squadra(), "arene", "finiti")
    assert "Elenco dei tornei non scaricato. Senza rete." in capsys.readouterr().out


def test_l_arena_di_una_squadra_si_apre_con_la_sua_scheda(lichess, scelte, capsys):
    """Chi trova un'arena rapid la gioca con la scheda di sempre."""
    arena = _arena()
    lichess.tornei["arena", "created"] = [arena, {**_arena(limite=180), "id": "a2"}]
    lichess.schede["/api/tournament/a1"] = {**arena, "secondsToStart": 300}
    riga = lichess_tornei.riga_elenco(arena)
    _apri_la_scheda(lichess, scelte, _squadra(), "arene", "in_arrivo", riga)
    assert ("api/team/prova/arena?status=created&max=300", None) in lichess.richieste
    righe = list(scelte.menu[2])
    assert [riga.endswith("non si gioca su Orologic") for riga in righe[:2]] == [False, True]
    assert "Inizia fra 5 minuti." in capsys.readouterr().out
    assert "iscriviti" in scelte.menu[3]


def test_l_arena_finita(lichess, scelte, capsys):
    arena = _arena(stato=30)
    lichess.tornei["arena", "finished"] = [arena]
    lichess.schede["/api/tournament/a1"] = {**arena, "isFinished": True}
    riga = lichess_tornei.riga_elenco(arena, segna=True)
    assert ", 3 giocatori, finito " in riga and "inizia" not in riga
    _apri_la_scheda(lichess, scelte, _squadra(), "arene", "finiti", riga)
    assert "Finito." in capsys.readouterr().out
    assert list(scelte.menu[3]) == ["classifica", "link", "."]


def test_dallo_svizzero_si_entra_nella_squadra(lichess, scelte, domande, capsys):
    """Issue 57, tappa 6: l'iscrizione a uno svizzero fa entrare da qui. Una
    richiesta gia' fatta non si rifa', e una squadra che intanto si e' aperta
    si'."""
    lichess.squadre = {"prova": _squadra()}
    identificativo = _squadra()["id"]

    def entra(**campi):
        lichess.squadre = {identificativo: _squadra(**campi)}
        lichess.moduli.clear()
        return lichess_squadre.entra_e_dillo({"id": identificativo}, "nuovo")

    assert entra() is True and len(lichess.moduli) == 1
    assert "Sei entrato nella squadra" in capsys.readouterr().out
    assert entra(joined=True) is True and not lichess.moduli
    assert entra(open=False, requested=True) is False and not lichess.moduli
    assert "Hai gia' chiesto di entrare" in capsys.readouterr().out
    assert entra(requested=True) is True and len(lichess.moduli) == 1


# Tappa 7: organizzare i tornei delle squadre che si guidano.


def _mia(identificativo="mia", nome="Squadra mia", **altro):
    return _squadra(identificativo, nome, **{"leaders": [{"id": "capo", "name": "Capo"}, {"id": "gabry", "name": "Gabry"}], "joined": True, **altro})


@pytest.fixture
def organizzate(monkeypatch):
    """Le squadre per cui si e' chiesto un torneo nuovo."""
    chieste = []
    monkeypatch.setattr(lichess_squadre.lichess_organizza, "crea_un_torneo", lambda squadra, _db, token, utente: chieste.append((squadra["id"], token, utente)))
    return chieste


def test_chi_guida_una_squadra():
    assert lichess_squadre.la_guida(_mia(), "GABRY") and lichess_squadre.la_guida(_squadra(), "capo")
    assert not lichess_squadre.la_guida(_squadra(), "Gabry") and not lichess_squadre.la_guida(_mia(), None)
    # Chi ha creato la squadra conta anche se fra le guide non c'e'; una
    # squadra senza guide visibili non e' di nessuno.
    assert lichess_squadre.la_guida(_squadra(leaders=[]), "Capo")
    assert not lichess_squadre.la_guida({"id": "vuota"}, "Capo")


def test_organizza_solo_a_chi_guida(lichess, scelte, organizzate, monkeypatch):
    lichess.squadre = {"mia": _mia(), "prova": _squadra()}
    scritti = []
    monkeypatch.setattr(lichess_squadre.lichess_organizza, "scrivi_alla_squadra", lambda squadra, _db, token: scritti.append((squadra["id"], token)))
    scelte += ["organizza", "crea", "messaggio", ".", "."]
    lichess_squadre._scheda("mia", {}, "nuovo", "Gabry")
    assert scritti == [("mia", "nuovo")]
    assert list(scelte.menu[0]) == ["esci", "svizzeri", "arene", "organizza", "link", "."]
    assert list(scelte.menu[1]) == ["crea", "messaggio", "."]
    assert organizzate == [("mia", "nuovo", "Gabry")]
    scelte.menu.clear()
    lichess_squadre._scheda("prova", {}, "nuovo", "Gabry")
    lichess_squadre._scheda("mia", {}, None, None)
    assert all("organizza" not in voci for voci in scelte.menu)


def test_organizza_dal_menu_delle_squadre(lichess, scelte, organizzate):
    lichess.mie = [_mia("zeta", "Zeta"), _squadra("altrui", "Altrui", joined=True), _mia("alfa", "Alfa")]
    scelte += ["organizza", "Zeta", "crea"]
    lichess_squadre.menu_squadre({}, "nuovo", "Gabry")
    assert list(scelte.menu[0]) == ["mie", "cerca", "proposte", "organizza", "."]
    # Solo quelle che si guidano, in ordine di nome.
    assert list(scelte.menu[1]) == ["Alfa", "Zeta", "."]
    assert organizzate == [("zeta", "nuovo", "Gabry")]


@pytest.mark.parametrize(("risposta", "si_apre"), [(True, True), (True, False), (False, True)])
def test_a_chi_non_guida_nessuna_squadra_la_pagina_per_crearla(lichess, scelte, domande, capsys, monkeypatch, risposta, si_apre):
    pagine = []
    monkeypatch.setattr(lichess_squadre.webbrowser, "open", lambda indirizzo: pagine.append(indirizzo) or si_apre)
    lichess.mie = [_squadra(joined=True)]
    domande += [risposta]
    scelte += ["organizza"]
    lichess_squadre.menu_squadre({}, "nuovo", "Gabry")
    assert pagine == (["https://lichess.org/team/new"] if risposta else [])
    uscita = capsys.readouterr().out
    assert "Per organizzare un torneo devi guidare una squadra" in uscita
    assert ("Vai manualmente su: https://lichess.org/team/new" in uscita) == (risposta and not si_apre)


def test_senza_login_non_si_organizza(lichess, scelte, domande, capsys):
    scelte += ["organizza"]
    lichess_squadre.menu_squadre({}, None, None)
    assert "Devi prima effettuare il login" in capsys.readouterr().out and lichess.richieste == [] and domande.chieste == []


def test_uscire_vuole_un_tasto_nuovo(monkeypatch):
    """Un Invio tenuto giu' sulla voce esci lasciava la squadra da se', prima
    che la domanda si sentisse. Cancellare una richiesta non chiede niente."""
    passi = []
    monkeypatch.setattr(lichess_squadre.strato, "solo_i_tasti_nuovi", lambda: passi.append("guardia"))
    monkeypatch.setattr(lichess_squadre, "enter_escape", lambda _domanda: passi.append("domanda"))
    assert lichess_squadre.esci(_squadra(joined=True), "nuovo") is False
    assert passi == ["guardia", "domanda"]
    monkeypatch.setattr(lichess_squadre.rete, "manca_il_permesso", lambda *_a: "manca")
    monkeypatch.setattr(lichess_squadre, "_non_riuscito", lambda *_a: False)
    assert lichess_squadre.esci(_squadra(requested=True), "nuovo") is False
    assert passi == ["guardia", "domanda"]
