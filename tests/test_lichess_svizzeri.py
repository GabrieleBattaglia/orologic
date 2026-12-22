# Orologic, prove dei tornei svizzeri di Lichess (issue 57).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, modalita' auto).

"""Righe, scheda e classifica degli svizzeri, con le risposte nella forma che
Lichess dava il 22 dicembre 2026; la rete non si tocca."""

import datetime

import pytest

from orologic_modules import config, lichess_svizzeri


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
    torneo = _svizzero(nextRound={"at": "2026-01-10T20:30:00Z", "in": 303401}, password=True)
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
