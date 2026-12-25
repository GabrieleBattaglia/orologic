# Orologic, prove dei tornei svizzeri di Lichess (issue 57).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, modalita' auto).

"""Righe, scheda e classifica degli svizzeri, con le risposte nella forma che
Lichess dava il 22 dicembre 2026; la rete non si tocca."""

import datetime

import pytest

from orologic_modules import config, lichess_svizzeri, rete


def _svizzero(quando=None, **altro):
    quando = quando or datetime.datetime(2026, 1, 10, 20, 30, tzinfo=datetime.UTC)
    return {
        "id": "s1",
        "createdBy": "lichess",
        "startsAt": quando.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "name": "Rapid",
        "clock": {"limit": 600, "increment": 0},
        "variant": "standard",
        "round": 0,
        "nbRounds": 9,
        "nbPlayers": 12,
        "nbOngoing": 0,
        "status": "created",
        "verdicts": {"list": [{"condition": "Play your games", "verdict": "ok"}], "accepted": True},
        "rated": True,
        **altro,
    }


def _locale(quando):
    """Il giorno e l'ora sull'orologio di chi legge."""
    locale = quando.astimezone()
    return config.format_date_italian(locale, include_time=False), locale.strftime("%H:%M")


UN_GIORNO = datetime.datetime(2026, 1, 10, 20, 30, tzinfo=datetime.UTC)


def test_la_riga_in_ogni_stato():
    """L'ora di Lichess e' UTC, quella della riga e' di chi legge."""
    giorno, ora = _locale(UN_GIORNO)
    riga = lichess_svizzeri.riga_elenco
    assert riga(_svizzero()) == f"Rapid, 10+0, 9 turni, 12 giocatori, inizia {giorno} alle {ora}"
    in_corso = _svizzero(status="started", round=3)
    assert riga(in_corso) == f"Rapid, 10+0, turno 3 di 9, 12 giocatori, iniziato {giorno} alle {ora}"
    assert riga(_svizzero(status="finished", round=9)) == f"Rapid, 10+0, 9 turni, 12 giocatori, finito, iniziato {giorno} alle {ora}"
    # Oggi si dice la sola ora.
    adesso = datetime.datetime.now(tz=datetime.UTC).replace(microsecond=0)
    assert riga(_svizzero(adesso)).endswith(f", inizia alle {_locale(adesso)[1]}")


def test_la_riga_segna_quello_che_non_si_gioca():
    riga = lichess_svizzeri.riga_elenco
    blitz = _svizzero(clock={"limit": 180, "increment": 2}, nbRounds=1, nbPlayers=1)
    assert ", 3+2, 1 turno, 1 giocatore, " in riga(blitz) and riga(blitz).endswith(", non si gioca su Orologic")
    # Di un torneo finito non importa piu'.
    assert "non si gioca" not in riga({**blitz, "status": "finished"})
    assert riga(_svizzero(variant="nuovissima")).endswith(", non si gioca su Orologic")
    crazyhouse = riga(_svizzero(variant="crazyhouse", rated=False))
    assert crazyhouse.startswith("Rapid, 10+0, Crazyhouse, amichevole, ") and "non si gioca" not in crazyhouse


def test_la_scheda_di_uno_svizzero_in_arrivo():
    giorno, ora = _locale(UN_GIORNO)
    torneo = _svizzero(nextRound={"in": 303401}, password=True)
    assert lichess_svizzeri.righe_scheda(torneo, "Lichess Swiss") == [
        "Rapid",
        "Torneo svizzero della squadra Lichess Swiss.",
        "Rapido 10+0, 9 turni.",
        "Valido per il punteggio.",
        "12 giocatori.",
        f"Inizia {giorno} alle {ora}, fra 84 ore e 16 minuti.",
        "Condizione: Play your games.",
        "Per iscriverti devi far parte della squadra.",
        "Per iscriverti serve una password.",
    ]
    # La squadra che non si sa non si dice, e sotto l'ora contano i secondi.
    righe = lichess_svizzeri.righe_scheda(_svizzero(nextRound={"in": 95}))
    assert righe[1] == "Rapido 10+0, 9 turni." and righe[4].endswith(", fra 1 minuto e 35 secondi.")
    assert not any("password" in riga or "None" in riga for riga in righe)


@pytest.mark.parametrize(
    ("campi", "attese"),
    [
        ({"round": 3, "nbOngoing": 5}, ["Turno 3 di 9.", "5 partite in corso."]),
        ({"round": 3, "nbOngoing": 1}, ["Turno 3 di 9.", "1 partita in corso."]),
        ({"round": 3, "nextRound": {"in": 40}}, ["Turno 3 di 9.", "Prossimo turno fra 40 secondi."]),
        # Lo svizzero del DBSB, fermo al terzo turno dal 2022.
        ({"round": 3}, ["Turno 3 di 9.", "Il prossimo turno lo decide chi organizza."]),
        ({"round": 9}, ["Turno 9 di 9."]),
    ],
)
def test_la_scheda_di_uno_svizzero_in_corso(campi, attese):
    righe = lichess_svizzeri.righe_scheda(_svizzero(status="started", **campi))
    dopo = righe.index("12 giocatori.") + 1
    assert righe[dopo : dopo + len(attese)] == attese
    assert righe[dopo + len(attese)] == "Condizione: Play your games."


def test_la_scheda_di_uno_svizzero_finito():
    """Per uno finito condizioni, password e giocabilita' non servono."""
    giorno, ora = _locale(UN_GIORNO)
    finito = _svizzero(status="finished", round=9, password=True, rated=False, clock={"limit": 60, "increment": 0}, variant="atomic")
    assert lichess_svizzeri.righe_scheda(finito) == [
        "Rapid",
        "Bullet 1+0, 9 turni.",
        "Variante: Atomic.",
        "Amichevole.",
        "12 giocatori.",
        f"Finito, iniziato {giorno} alle {ora}.",
    ]


def test_la_scheda_dice_la_posizione_e_perche_non_si_gioca():
    scelta = {"fen": "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"}
    righe = lichess_svizzeri.righe_scheda(_svizzero(position=scelta))
    assert "La partita comincia da una posizione scelta da chi organizza." in righe
    righe = lichess_svizzeri.righe_scheda(_svizzero(position={**scelta, "name": "Difesa siciliana"}))
    assert "Apertura obbligata: Difesa siciliana." in righe
    blitz = _svizzero(clock={"limit": 300, "increment": 0})
    assert "blitz" in lichess_svizzeri.righe_scheda(blitz)[-1]


@pytest.mark.parametrize(
    ("punti", "parole"),
    [
        (0, "0 punti"),
        (0.5, "mezzo punto"),
        (1, "1 punto"),
        (1.5, "1 punto e mezzo"),
        (2, "2 punti"),
        (5.5, "5 punti e mezzo"),
        (11.0, "11 punti"),
    ],
)
def test_i_mezzi_punti_a_parole(punti, parole):
    assert lichess_svizzeri.punti_a_parole(punti) == parole


def test_la_classifica(monkeypatch, capsys):
    """Nell'ordine di Lichess, col posto davanti; chi e' assente e' in pausa
    finche' il torneo va avanti."""
    giocatori = [
        {"rank": 1, "points": 10, "tieBreak": 40.5, "rating": 2148, "username": "Prima", "title": "WGM", "performance": 2246},
        {"rank": 2, "points": 4.5, "tieBreak": 19, "rating": 1735, "username": "Secondo", "absent": True},
    ]
    chieste, mostrate = [], []

    def righe_json(url, token=None, timeout=None):
        chieste.append(url)
        return giocatori, None

    monkeypatch.setattr(lichess_svizzeri.rete, "leggi_righe_json", righe_json)
    monkeypatch.setattr(lichess_svizzeri, "menu", lambda voci, **opzioni: mostrate.append((dict(voci), opzioni)))
    lichess_svizzeri._classifica(_svizzero(status="started"))
    assert chieste == ["https://lichess.org/api/swiss/s1/results?nb=50"]
    assert mostrate == [
        (
            {
                "1": "WGM Prima, 10 punti, spareggio 40.5, Elo 2148",
                "2": "Secondo, 4 punti e mezzo, spareggio 19, Elo 1735, in pausa",
            },
            {"show_only": True, "ordered": False},
        )
    ]
    lichess_svizzeri._classifica(_svizzero(status="finished"))
    assert mostrate[1][0]["2"] == "Secondo, 4 punti e mezzo, spareggio 19, Elo 1735"
    giocatori.clear()
    lichess_svizzeri._classifica(_svizzero())
    assert "La classifica e' ancora vuota." in capsys.readouterr().out


# L'iscrizione e il ritiro (issue 57, tappa 6).


class _Lichess:
    """Lichess per l'iscrizione: i rifiuti da dare, uno dopo l'altro."""

    def __init__(self):
        self.torneo = _svizzero()
        self.giocatore = None
        self.rifiuti = []
        self.mandate = []
        self.manca = None
        self.in_corso = []

    def leggi_json(self, url, token=None, metodo="GET", dati=None, timeout=None):
        if metodo == "POST":
            self.mandate.append((url.removeprefix("https://lichess.org/api/swiss/"), dict(dati or {}), token))
            motivo = self.rifiuti.pop(0) if self.rifiuti else None
            if motivo:
                return None, rete.ErroreDiRete(f"Lichess ha rifiutato la richiesta: {motivo}", 400, motivo)
            return {"ok": True}, None
        assert url.startswith("https://lichess.org/api/"), url
        if "account/playing" in url:
            return {"nowPlaying": self.in_corso}, None
        return dict(self.torneo), None

    def leggi_righe_json(self, url, token=None, timeout=None):
        """La classifica: gli altri, e il giocatore se e' iscritto."""
        assert url == "https://lichess.org/api/swiss/s1/results"
        if isinstance(self.giocatore, str):
            return None, rete.ErroreDiRete(self.giocatore)
        return [{"rank": 1, "username": "Altro"}, *([{"username": "Prova", **self.giocatore}] if self.giocatore else [])], None


@pytest.fixture
def lichess(monkeypatch):
    finto = _Lichess()
    monkeypatch.setattr(rete, "leggi_json", finto.leggi_json)
    monkeypatch.setattr(rete, "leggi_righe_json", finto.leggi_righe_json)
    monkeypatch.setattr(rete, "manca_il_permesso", lambda _token, _permesso: finto.manca)
    finto.suoni = []

    class Suoni:
        def __call__(self, *_argomenti, **_opzioni):
            finto.suoni.append("errore")

        def play(self, nome, **_opzioni):
            finto.suoni.append(nome)

    monkeypatch.setattr(lichess_svizzeri, "Acusticator", Suoni())
    return finto


@pytest.mark.parametrize(
    ("campi", "aperte"),
    [
        ({}, True),
        ({"status": "started", "round": 4}, True),
        ({"status": "started", "round": 5}, False),
        ({"status": "started", "round": 2, "nbRounds": 5}, True),
        ({"status": "started", "round": 3, "nbRounds": 5}, False),
        ({"status": "finished", "round": 1}, False),
    ],
)
def test_ci_si_iscrive_fino_a_meta_dei_turni(campi, aperte):
    assert lichess_svizzeri.iscrizioni_aperte(_svizzero(**campi)) is aperte


def test_le_voci_della_scheda_seguono_l_iscrizione():
    def voci(io=None, connesso=True, **campi):
        return list(lichess_svizzeri.voci_scheda(_svizzero(**campi), io, connesso))

    sempre = ["classifica", "link", "."]
    in_corso = {"status": "started", "round": 2}
    assert voci() == ["iscriviti", *sempre]
    assert voci(connesso=False) == sempre
    assert voci({"rank": 1}) == ["attesa", "ritirati", *sempre]
    assert voci({"rank": 1, "absent": True}, **in_corso) == ["attesa", *sempre]
    assert voci(**in_corso) == ["iscriviti", *sempre]
    # Oltre la meta' non ci si iscrive, ma chi c'e' resta.
    assert voci(status="started", round=6) == sempre
    assert voci({"rank": 1}, status="started", round=6) == ["attesa", "ritirati", *sempre]
    assert voci({"rank": 1}, status="finished") == sempre
    assert voci(clock={"limit": 180, "increment": 0}) == sempre


def test_gestisci_solo_a_chi_ha_creato_il_torneo(lichess, monkeypatch):
    """createdBy e' l'identificativo, minuscolo; il nome dell'utente no."""
    mio = _svizzero(createdBy="prova")
    assert lichess_svizzeri.creato_da(mio, "Prova") and not lichess_svizzeri.creato_da(_svizzero(), "Prova")
    assert not lichess_svizzeri.creato_da(mio, None) and not lichess_svizzeri.creato_da({}, "Prova")

    def voci(**campi):
        return list(lichess_svizzeri.voci_scheda({**mio, **campi}, None, True, True))

    assert voci() == ["iscriviti", "classifica", "gestisci", "link", "."]
    assert "gestisci" in voci(status="started", round=9) and "gestisci" not in voci(status="finished")
    # Anche un torneo che Orologic non gioca.
    assert "gestisci" in voci(clock={"limit": 60, "increment": 0})


@pytest.mark.parametrize("sparito", [True, False])
def test_dalla_scheda_a_gestisci(lichess, monkeypatch, sparito):
    from orologic_modules import lichess_organizza

    visti = []
    mio = _svizzero(createdBy="prova")
    monkeypatch.setattr(lichess_svizzeri, "_leggi_scheda", lambda *_a, **_o: (mio, None))
    monkeypatch.setattr(lichess_svizzeri.frequenze_dei_menu, "ordine", lambda *_a: True)
    monkeypatch.setattr(lichess_organizza, "gestisci", lambda torneo, _db, token, squadra, _cambiato: visti.append(squadra) or (None if sparito else {**torneo, "status": "finished"}))
    menu = []

    def scegli(voci, **_opzioni):
        menu.append(list(voci))
        return "gestisci" if len(menu) == 1 else "."

    monkeypatch.setattr(lichess_svizzeri, "menu", scegli)
    detti = []
    lichess_svizzeri.scheda("s1", {}, {"id": "prova"}, "gettone", "Prova", detti.append)
    assert visti == [{"id": "prova"}]
    # L'elenco sa com'e' alla fine. Di un torneo che non si sa se c'e' ancora
    # non gli si dice niente.
    assert [t and t["status"] for t in detti] == ([] if sparito else ["finished"])
    # Un torneo sparito chiude la scheda; uno finito resta, senza gestisci.
    assert len(menu) == (1 if sparito else 2)
    assert sparito or "gestisci" not in menu[1]


def test_la_scheda_dice_se_sei_iscritto():
    def ultima(io=None, **campi):
        return lichess_svizzeri.righe_scheda(_svizzero(verdicts={}, **campi), io=io, connesso=True)[-1]

    in_corso = {"status": "started", "round": 5, "nbOngoing": 3}
    assert ultima({"rank": 7}) == "Sei iscritto."
    assert ultima({"rank": 7}, **in_corso) == "Sei iscritto, al posto 7."
    assert ultima({"rank": 7, "absent": True}, **in_corso) == "Sei in pausa nel torneo, al posto 7."
    assert ultima(**in_corso) == "Le iscrizioni sono chiuse: si entrava fino al turno 4."
    assert ultima() == "Per iscriverti devi far parte della squadra."


def test_l_iscrizione_con_la_password(lichess, monkeypatch, capsys):
    """Una password sbagliata si richiede; il torneo che ne ha presa una dopo
    la lettura della scheda si scopre dal rifiuto."""
    scritte = ["sbagliata", "giusta"]
    monkeypatch.setattr(lichess_svizzeri, "dgt", lambda *_argomenti, **_opzioni: scritte.pop(0))
    lichess.rifiuti = ["Wrong entry code"]
    assert lichess_svizzeri.iscriviti(_svizzero(password=True), "token") is True
    assert lichess.mandate == [("s1/join", {"password": "sbagliata"}, "token"), ("s1/join", {"password": "giusta"}, "token")]
    assert "La password non e' giusta." in capsys.readouterr().out
    scritte[:] = [""]
    lichess.rifiuti = ["Wrong entry code"]
    assert lichess_svizzeri.iscriviti(_svizzero(), "token") is False
    assert lichess.mandate[2:] == [("s1/join", {}, "token")]


@pytest.mark.parametrize(
    ("motivo", "frase"),
    [
        ("You don't satisfy the tournament requirements", "Non soddisfi le condizioni del torneo."),
        ("This tournament cannot be entered", "Il torneo non accetta piu' iscritti."),
        ("You are joining too many tournaments", "Ti sei iscritto a troppi tornei in poco tempo: riprova piu' tardi."),
        ("You are not in the team of this tournament", "Questo svizzero e' solo per i membri della sua squadra."),
        ("Something new", "Lichess ha rifiutato la richiesta: Something new"),
    ],
)
def test_i_rifiuti_nella_lingua_di_chi_gioca(lichess, capsys, motivo, frase):
    lichess.rifiuti = [motivo]
    assert lichess_svizzeri.iscriviti(_svizzero(), "token") is False
    assert f"Iscrizione non riuscita. {frase}" in capsys.readouterr().out and lichess.suoni == ["errore"]


def test_senza_permesso_o_a_torneo_finito_non_si_manda_niente(lichess, capsys):
    """A un torneo finito Lichess direbbe di si' lo stesso."""
    assert lichess_svizzeri.iscriviti(_svizzero(status="finished"), "token") is False
    lichess.manca = "Manca tournament:write."
    assert lichess_svizzeri.iscriviti(_svizzero(), "token") is False
    uscita = capsys.readouterr().out
    assert not lichess.mandate and "non ci si iscrive piu'" in uscita and "Manca tournament:write." in uscita


@pytest.mark.parametrize(("vuole", "entrato", "iscritto"), [(True, True, True), (True, False, False), (False, True, False)])
def test_chi_non_e_nella_squadra_ci_entra_da_qui(lichess, monkeypatch, capsys, vuole, entrato, iscritto):
    from orologic_modules import lichess_squadre

    monkeypatch.setattr(lichess_svizzeri, "enter_escape", lambda _domanda: vuole)
    monkeypatch.setattr(lichess_squadre, "entra_e_dillo", lambda squadra, token: entrato)
    lichess.rifiuti = ["You are not in the team of this tournament"]
    assert lichess_svizzeri.iscriviti(_svizzero(), "token", {"id": "ciechi", "name": "Ciechi"}) is iscritto
    assert "Prima entra nella squadra Ciechi" in capsys.readouterr().out
    assert len(lichess.mandate) == (2 if iscritto else 1)


def test_entrato_nella_squadra_il_secondo_rifiuto_si_dice(lichess, monkeypatch, capsys):
    from orologic_modules import lichess_squadre

    monkeypatch.setattr(lichess_svizzeri, "enter_escape", lambda _domanda: True)
    monkeypatch.setattr(lichess_squadre, "entra_e_dillo", lambda squadra, token: True)
    lichess.rifiuti = ["You are not in the team of this tournament"] * 2
    assert lichess_svizzeri.iscriviti(_svizzero(), "token", {"id": "ciechi"}) is False
    assert "solo per i membri della sua squadra" in capsys.readouterr().out


def test_il_ritiro_prima_e_dopo_l_inizio(lichess, capsys):
    domani = datetime.datetime.now(tz=datetime.UTC) + datetime.timedelta(days=1)
    assert lichess_svizzeri.ritirati(_svizzero(domani), "token")
    assert capsys.readouterr().out == "Non sei piu' iscritto al torneo.\n"
    assert lichess_svizzeri.ritirati(_svizzero(domani, status="started"), "token")
    assert "Sei in pausa: i punti restano" in capsys.readouterr().out
    # La scheda di prima dell'inizio, a torneo cominciato: Lichess mette in
    # pausa, e la partita del primo turno va avanti.
    lichess.in_corso = [{"gameId": "g1", "swissId": "s1"}]
    assert lichess_svizzeri.ritirati(_svizzero(), "token")
    uscita = capsys.readouterr().out
    assert "Sei in pausa: i punti restano" in uscita and "La tua partita di questo turno continua" in uscita
    assert lichess.mandate == [("s1/withdraw", {}, "token")] * 3 and lichess.suoni == ["orologic_torneo_ritiro"] * 3
    # Rimandato per mancanza di giocatori: Lichess sposta l'ora del primo
    # turno, e il torneo non e' cominciato.
    fra_poco = datetime.datetime.now(tz=datetime.UTC) + datetime.timedelta(seconds=40)
    lichess.in_corso = []
    assert lichess_svizzeri.ritirati(_svizzero(nextRound={"at": fra_poco.isoformat(), "in": 40}), "token")
    assert capsys.readouterr().out == "Non sei piu' iscritto al torneo.\n"
    lichess.rifiuti = ["no"]
    assert not lichess_svizzeri.ritirati(_svizzero(), "token") and "Ritiro non riuscito." in capsys.readouterr().out


def test_dalla_scheda_all_attesa(lichess, monkeypatch, capsys):
    """Iscriversi porta nell'attesa, e al ritorno le voci sono quelle nuove;
    chi e' in pausa rientra iscrivendosi di nuovo."""
    from orologic_modules import lichess_attesa_svizzera

    menu, attese = [], []
    scelte = ["iscriviti", "attesa", "ritirati", "."]

    def scegli(voci, **_opzioni):
        menu.append(list(voci))
        return scelte.pop(0)

    def attesa(torneo, token, username, db, detto=None):
        attese.append((torneo["id"], token, username, detto))
        lichess.giocatore = {"rank": 3, "absent": len(attese) == 1}

    monkeypatch.setattr(lichess_svizzeri, "menu", scegli)
    monkeypatch.setattr(lichess_svizzeri.frequenze_dei_menu, "ordine", lambda *_a: True)
    monkeypatch.setattr(lichess_attesa_svizzera, "attesa", attesa)
    lichess.torneo = _svizzero(status="started", round=1)
    lichess_svizzeri.scheda("s1", {}, {"id": "ciechi", "name": "Ciechi"}, "token", "Prova")
    # Dopo il ritiro Lichess tiene ancora la scheda di prima: vale la pausa.
    assert [voci[:2] for voci in menu] == [["iscriviti", "classifica"], ["attesa", "classifica"], ["attesa", "ritirati"], ["attesa", "classifica"]]
    assert attese == [("s1", "token", "Prova", "Sei iscritto al torneo svizzero Rapid.")] * 2
    assert [mandata[0] for mandata in lichess.mandate] == ["s1/join", "s1/join", "s1/withdraw"]
    uscita = capsys.readouterr().out
    # L'iscrizione la dice l'attesa, fra i suoi messaggi.
    assert "Sei iscritto al torneo svizzero" not in uscita and "Torneo svizzero della squadra Ciechi." in uscita


def test_senza_sapere_se_si_e_iscritti_attesa_e_pausa_restano(lichess, monkeypatch, capsys):
    """Oltre la meta' dei turni un iscritto, con la sua scheda non letta,
    restava senza attesa e senza pausa, mentre Lichess lo abbinava."""
    from orologic_modules import lichess_attesa_svizzera

    menu, scelte = [], ["attesa", "."]
    monkeypatch.setattr(lichess_svizzeri, "menu", lambda voci, **_opzioni: menu.append(list(voci)) or scelte.pop(0))
    monkeypatch.setattr(lichess_svizzeri.frequenze_dei_menu, "ordine", lambda *_a: True)
    monkeypatch.setattr(lichess_attesa_svizzera, "attesa", lambda *_argomenti, **_opzioni: None)
    lichess.giocatore = "senza rete"
    lichess.torneo = _svizzero(status="started", round=7, nbOngoing=2)
    lichess_svizzeri.scheda("s1", {}, None, "token", "Prova")
    uscita = capsys.readouterr().out
    assert "Non so se sei iscritto. senza rete" in uscita and "iscrizioni sono chiuse" not in uscita
    assert menu[0][:2] == ["attesa", "ritirati"]
    # Nel dubbio ci si iscrive di nuovo: per chi c'e' gia' non cambia niente.
    assert [mandata[0] for mandata in lichess.mandate] == ["s1/join"]


def test_il_prossimo_turno_si_conta_adesso():
    """Lichess tiene la scheda per un minuto, e i secondi che ci scrive sono
    di quando l'ha preparata."""
    fra_dieci = datetime.datetime.now(tz=datetime.UTC) + datetime.timedelta(seconds=10.5)
    torneo = _svizzero(status="started", round=3, nextRound={"at": fra_dieci.isoformat(), "in": 60})
    assert "Prossimo turno fra 10 secondi." in lichess_svizzeri.righe_scheda(torneo)


def test_chi_entra_a_turno_cominciato_sa_da_quando_gioca(lichess, monkeypatch, capsys):
    from orologic_modules import lichess_attesa_svizzera

    detti, scelte = [], ["iscriviti", "."] * 2
    monkeypatch.setattr(lichess_svizzeri, "menu", lambda *_argomenti, **_opzioni: scelte.pop(0))
    monkeypatch.setattr(lichess_svizzeri.frequenze_dei_menu, "ordine", lambda *_a: True)
    monkeypatch.setattr(lichess_attesa_svizzera, "attesa", lambda *_argomenti, detto=None: detti.append(detto))
    for in_corso in (4, 0):
        lichess.torneo = _svizzero(status="started", round=2, nbOngoing=in_corso, nbPlayers=250)
        lichess_svizzeri.scheda("s1", {}, None, "token", "Prova")
    assert detti == [
        "Sei iscritto al torneo svizzero Rapid. Il turno 2 e' gia' cominciato: giochi dal prossimo.",
        "Sei iscritto al torneo svizzero Rapid.",
    ]
    # In un torneo grande la classifica ci mette qualche secondo, e lo si dice.
    assert "Cerco la tua iscrizione, aspetta qualche secondo." in capsys.readouterr().out


# Dalla prova dal vivo di Gabriele, 25 dicembre 2026.

PROVVISORIO = " Il tuo punteggio {} e' ancora provvisorio: finche' lo e', Lichess non ti fa entrare dove c'e' una condizione sull'Elo."


@pytest.mark.parametrize(
    ("condizioni", "perfs", "fine"),
    [
        # Il suo caso: 1173, dentro i limiti, ma provvisorio.
        (
            ["Rated \u2264 2000 in Rapid for the last week", "Rated \u2265 1000 in Rapid"],
            {"rapid": {"rating": 1173, "prov": True}},
            PROVVISORIO.format("Rapido"),
        ),
        # Provvisorio in un'altra cadenza, o punteggio fuori dai limiti: le
        # condizioni si ripetono.
        (["Rated \u2265 1800 in Rapid"], {"blitz": {"prov": True}, "rapid": {"rating": 1500}}, " Condizione: Rated \u2265 1800 in Rapid."),
        (["Rated \u2265 1800 in Rapid"], None, " Condizione: Rated \u2265 1800 in Rapid."),
        # Un limite solo, in alto o in basso, basta.
        (["Rated \u2265 1000 in Rapid"], {"rapid": {"prov": True}}, PROVVISORIO.format("Rapido")),
        (["Rated \u2264 800 in Rapid for the last week"], {"rapid": {"prov": True}}, PROVVISORIO.format("Rapido")),
        # Senza condizioni sull'Elo il profilo non si chiede: lo stesso segno
        # e' anche di quante partite servono.
        (["Play your games"], "non si chiede", " Condizione: Play your games."),
        (["\u2265 200 rated Rapid games"], "non si chiede", " Condizione: \u2265 200 rated Rapid games."),
        ([], "non si chiede", ""),
    ],
)
def test_perche_non_si_soddisfano_le_condizioni(lichess, monkeypatch, capsys, condizioni, perfs, fine):
    dal_finto = lichess.leggi_json

    def leggi_json(url, **opzioni):
        if url != lichess_svizzeri.URL_PROFILO:
            return dal_finto(url, **opzioni)
        assert perfs != "non si chiede" and opzioni == {"token": "token"}
        return ({"perfs": perfs}, None) if perfs else (None, rete.ErroreDiRete("niente rete"))

    monkeypatch.setattr(rete, "leggi_json", leggi_json)
    lichess.rifiuti = ["You don't satisfy the tournament requirements"]
    torneo = _svizzero(verdicts={"list": [{"condition": c, "verdict": "ok"} for c in condizioni], "accepted": True})
    assert lichess_svizzeri.iscriviti(torneo, "token") is False
    assert capsys.readouterr().out.strip() == "Iscrizione non riuscita. Non soddisfi le condizioni del torneo." + fine


def test_il_punteggio_provvisorio_di_una_variante(lichess, monkeypatch, capsys):
    """Il profilo di Lichess non ha le varianti mai giocate."""
    perfs = {"rapid": {"rating": 1500}}
    dal_finto = lichess.leggi_json
    monkeypatch.setattr(rete, "leggi_json", lambda url, **o: ({"perfs": perfs}, None) if url == lichess_svizzeri.URL_PROFILO else dal_finto(url, **o))
    torneo = _svizzero(variant="chess960", verdicts={"list": [{"condition": "Rated \u2265 1000 in Chess960"}]})
    for gia_giocata, attesa in ((None, True), ({"prov": True}, True), ({"rating": 900}, False)):
        if gia_giocata:
            perfs["chess960"] = gia_giocata
        lichess.rifiuti = ["You don't satisfy the tournament requirements"]
        assert lichess_svizzeri.iscriviti(torneo, "token") is False
        assert (PROVVISORIO.format("Chess960") in capsys.readouterr().out) is attesa


def test_la_riga_cambia_subito_dopo_la_modifica(lichess, monkeypatch):
    """Prima di tornare alla scheda: da gestisci l'elenco dietro si vede. E se
    gestisci scopre che il torneo non c'e' piu', lo sa anche l'elenco."""
    from orologic_modules import lichess_organizza

    mio = _svizzero(createdBy="prova")
    lichess.torneo = mio
    monkeypatch.setattr(lichess_svizzeri, "_appena_cambiati", {})
    for modulo in (lichess_svizzeri, lichess_organizza):
        monkeypatch.setattr(modulo.frequenze_dei_menu, "ordine", lambda *_a: True)
    detti = []
    monkeypatch.setattr(lichess_organizza, "cambia_un_torneo", lambda scheda, _token: {**scheda, "nbRounds": 7})
    monkeypatch.setattr(lichess_svizzeri, "menu", lambda voci, **_o: "gestisci" if "gestisci" in voci and len(detti) < 3 else ".")

    chieste = []

    def in_gestisci(_voci, **_opzioni):
        chieste.append(1)
        assert len(chieste) < 6, "gestisci non finisce"
        if not detti:
            return "modifica"
        if len(detti) == 1:
            # La riga e' gia' cambiata, e si e' ancora in gestisci.
            assert detti[0]["nbRounds"] == 7
            return "."
        monkeypatch.setattr(rete, "leggi_json", lambda _url, **_o: (None, rete.ErroreDiRete("non trovato", 404)))
        return "chiudi"

    monkeypatch.setattr(lichess_organizza, "menu", in_gestisci)
    lichess_svizzeri.scheda("s1", {}, None, "token", "Prova", detti.append)
    assert [d and d["nbRounds"] for d in detti] == [7, 7, None]


def test_un_torneo_non_trovato_lo_sa_anche_l_elenco(lichess, monkeypatch):
    def leggi_json(_url, **_opzioni):
        return None, rete.ErroreDiRete("non trovato", 404)

    monkeypatch.setattr(lichess_svizzeri, "_appena_cambiati", {})
    monkeypatch.setattr(rete, "leggi_json", leggi_json)
    detti = []
    lichess_svizzeri.scheda("s1", {}, None, "token", "Prova", detti.append)
    assert detti == [None]
    # Un errore di rete non vuol dire che il torneo e' sparito.
    monkeypatch.setattr(lichess_svizzeri, "_appena_cambiati", {})
    monkeypatch.setattr(rete, "leggi_json", lambda _url, **_opzioni: (None, rete.ErroreDiRete("niente rete")))
    lichess_svizzeri.scheda("s1", {}, None, "token", "Prova", detti.append)
    assert detti == [None]


def test_da_gestisci_senza_cambiare_niente_la_riga_resta(lichess, monkeypatch):
    """La scheda letta aprendola puo' essere piu' vecchia dell'elenco."""
    from orologic_modules import lichess_organizza

    mio = _svizzero(createdBy="prova")
    monkeypatch.setattr(lichess_svizzeri, "_leggi_scheda", lambda *_a, **_o: (mio, None))
    monkeypatch.setattr(lichess_svizzeri.frequenze_dei_menu, "ordine", lambda *_a: True)
    monkeypatch.setattr(lichess_organizza, "gestisci", lambda torneo, *_a: torneo)
    risposte, detti = ["gestisci", "."], []
    monkeypatch.setattr(lichess_svizzeri, "menu", lambda *_a, **_o: risposte.pop(0))
    lichess_svizzeri.scheda("s1", {}, None, "gettone", "Prova", detti.append)
    assert detti == []


def test_l_ingresso_nella_squadra_vuole_un_tasto_nuovo(monkeypatch):
    passi = []
    monkeypatch.setattr(lichess_svizzeri.strato, "solo_i_tasti_nuovi", lambda: passi.append("guardia"))
    monkeypatch.setattr(lichess_svizzeri, "enter_escape", lambda _domanda: passi.append("domanda"))
    assert lichess_svizzeri._entra_nella_squadra({"id": "prova"}, "token") is False
    assert passi == ["guardia", "domanda"]
