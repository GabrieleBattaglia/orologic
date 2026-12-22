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

    def permessi_del_token(self, token):
        return self.permessi[token], None

    def leggi_json(self, url, token=None, metodo="GET", dati=None, timeout=None):
        self.richieste.append((url.removeprefix("https://lichess.org/"), token))
        parti = urllib.parse.urlsplit(url)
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
        return (squadra if token else {**squadra, "joined": False, "requested": False}), None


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
