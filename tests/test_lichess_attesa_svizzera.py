# Orologic, prove dell'attesa fra i turni di uno svizzero (issue 57, tappa 6).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""L'attesa con un orologio finto e un Lichess finto, che risponde nella forma
registrata nella tappa 0 e vista il 24 dicembre 2026; i giocatori sono
inventati. Poi l'attesa nella finestra, sul desktop nascosto."""

import contextlib
import datetime
import json
import types

import pytest
from conftest import attiva, pompa, rami_della_plancia

from orologic_modules import (
    lichess_attesa_svizzera,
    lichess_eventi,
    lichess_svizzeri,
    modello_prompt,
    rete,
    strato,
)

ADESSO = datetime.datetime(2026, 12, 23, 20, 0, tzinfo=datetime.UTC).timestamp()


class Orologio:
    def __init__(self, adesso=ADESSO):
        self.adesso = adesso

    def __call__(self):
        return self.adesso

    def avanti(self, secondi):
        self.adesso += secondi


def _iso(quando):
    return datetime.datetime.fromtimestamp(quando, tz=datetime.UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _scheda(**altro):
    return {
        "id": "s1",
        "createdBy": "lichess",
        "startsAt": "2026-12-23T18:00:00Z",
        "name": "Classical",
        "clock": {"limit": 1800, "increment": 0},
        "variant": "standard",
        "round": 3,
        "nbRounds": 5,
        "nbPlayers": 7,
        "nbOngoing": 4,
        "status": "started",
        "verdicts": {"list": [], "accepted": True},
        "rated": True,
        **altro,
    }


def _classifica(mio_posto=5, quanti=7, **mio):
    righe = [{"rank": n, "points": 2, "tieBreak": 1.5, "rating": 1900 - n, "username": f"Giocatore{n}"} for n in range(1, quanti + 1)]
    righe[mio_posto - 1] = {"rank": mio_posto, "points": 0.5, "tieBreak": 0.5, "rating": 1645, "username": "Prova", **mio}
    return righe


def _partita(identificativo="ultima01", stato="started"):
    return {
        "id": identificativo,
        "status": stato,
        "players": {"white": {"user": {"name": "Rossi", "id": "rossi"}, "rating": 1500}, "black": {"user": {"name": "Bianchi", "id": "bianchi"}, "rating": 1600}},
    }


class Lichess:
    """Le risposte di Lichess; una mancante e' un errore di rete."""

    def __init__(self):
        self.scheda = _scheda()
        self.classifica = _classifica()
        self.in_corso = []
        self.partite = []
        self.mie = []
        self.muto = False
        self.richieste = []
        self.mandate = []

    def _risposta(self, dati):
        return (None, rete.ErroreDiRete("senza rete")) if self.muto else (json.loads(json.dumps(dati)), None)

    def leggi_json(self, url, token=None, metodo="GET", dati=None, timeout=None):
        percorso = url.removeprefix("https://lichess.org/")
        self.richieste.append(percorso)
        if metodo == "POST":
            self.mandate.append((percorso, dict(dati or {}), token))
            return self._risposta({"ok": True})
        if percorso.startswith("api/account/playing"):
            assert token, percorso
            return self._risposta({"nowPlaying": self.in_corso})
        if percorso == "api/swiss/s1":
            return self._risposta(self.scheda)
        # Fuori da /api Cloudflare a volte ferma i programmi: niente altro.
        raise AssertionError(percorso)

    def leggi_righe_json(self, url, token=None, timeout=None):
        percorso = url.removeprefix("https://lichess.org/")
        self.richieste.append(percorso)
        if percorso == "api/swiss/s1/results":
            return self._risposta(self.classifica)
        return self._risposta(self.mie if "player=Prova" in percorso else self.partite)


@pytest.fixture
def lichess(monkeypatch):
    finto = Lichess()
    monkeypatch.setattr(rete, "leggi_json", finto.leggi_json)
    monkeypatch.setattr(rete, "leggi_righe_json", finto.leggi_righe_json)
    # L'ultima partita si segue solo nelle prove che la guardano.
    monkeypatch.setattr(lichess_attesa_svizzera.UltimaPartita, "parti", lambda self: self)
    monkeypatch.setattr(lichess_eventi, "_partite_viste", set())
    monkeypatch.setattr(lichess_attesa_svizzera, "ATTESA_DEI_RISULTATI", 0)
    return finto


@pytest.fixture
def suoni(monkeypatch):
    sentiti = []
    monkeypatch.setattr(lichess_attesa_svizzera, "_suona", sentiti.append)
    return sentiti


def _torneo(orologio=None, **scheda):
    return lichess_attesa_svizzera.Torneo(_scheda(**scheda), "token", "Prova", orologio or Orologio())


def _mia_partita(identificativo, colore="white", elo=1645, variazione=None, vince=None, nata=0):
    altro = "black" if colore == "white" else "white"
    mio = {"user": {"name": "Prova", "id": "prova"}, "rating": elo}
    if variazione is not None:
        mio["ratingDiff"] = variazione
    partita = {"id": identificativo, "status": "mate", "createdAt": nata, "players": {colore: mio, altro: {"user": {"name": "Rossi", "id": "rossi"}, "rating": 1500}}}
    return partita if vince is None else {**partita, "winner": colore if vince else altro}


def _righe(torneo):
    return [riga for _sezione, riga in lichess_attesa_svizzera.righe_del_torneo(torneo)]


def _seguita(orologio, limite=1800, **partita):
    return lichess_attesa_svizzera.UltimaPartita(_partita(**partita), limite, orologio)


def _leggi_tutto(torneo, volte=12):
    """Tutte le letture dovute adesso."""
    for _volta in range(volte):
        if not torneo.passo():
            return
    raise AssertionError("le letture non finiscono")


# L'ultima partita del turno.


def _posizione(tratto, bianco, nero, mossa="e2e4"):
    return {"fen": f"8/8/8/8/8/8/8/8 {tratto}", "lm": mossa, "wc": bianco, "bc": nero}


def test_gli_orologi_dell_ultima_partita_scendono_dalla_parte_giusta():
    """Il flusso e' indietro di tre semimosse: dopo una mossa del Bianco
    tocca di nuovo al Bianco."""
    orologio = Orologio()
    ultima = lichess_attesa_svizzera.UltimaPartita(_partita(), 1800, orologio)
    assert ultima.nomi == {"white": "Rossi", "black": "Bianchi"} and ultima.orologi() == (1800, 1800)
    ultima.riga({"id": "ultima01", "status": {"id": 20, "name": "started"}})
    ultima.riga(_posizione("w", 1800, 1800))
    ultima.riga(_posizione("b", 760, 495))
    orologio.avanti(10)
    assert ultima.orologi() == (750, 495) and ultima.restano() == 1245
    ultima.riga(_posizione("w", 760, 480, "e7e5"))
    orologio.avanti(20)
    assert ultima.orologi() == (760, 460)
    # Gli orologi non vanno sotto zero.
    orologio.avanti(5000)
    assert ultima.orologi() == (760, 0) and ultima.restano() == 0


def test_alla_ripresa_del_flusso_l_orologio_non_riparte():
    """Lichess rimanda tutte le mosse dalla prima: quelle gia' viste non
    riportano indietro il tempo."""
    orologio = Orologio()
    ultima = lichess_attesa_svizzera.UltimaPartita(_partita(), 1800, orologio)
    mosse = [_posizione("w", 1800, 1800), _posizione("b", 1700, 1800), _posizione("w", 1700, 1650)]
    for mossa in mosse:
        ultima.riga(mossa)
    orologio.avanti(100)
    ultima.ripresa()
    for mossa in mosse:
        ultima.riga(mossa)
    assert ultima.orologi() == (1700, 1550)
    ultima.riga(_posizione("b", 1600, 1650))
    assert ultima.orologi() == (1600, 1650)


def test_il_flusso_dice_la_fine_e_le_righe_vuote_non_contano():
    ultima = lichess_attesa_svizzera.UltimaPartita(_partita(), 1800, Orologio())
    ultima.riga({})
    ultima.riga([])
    assert not ultima.finita
    ultima.riga({"id": "ultima01", "status": {"id": 31, "name": "resign"}, "winner": "white"})
    assert ultima.finita


def test_il_filo_dell_ultima_partita_legge_e_si_ferma(monkeypatch):
    righe = [{"id": "ultima01"}, _posizione("w", 1800, 1800), _posizione("b", 900, 800), {"status": {"name": "outoftime"}}]
    aperte = []

    def apri(url, **opzioni):
        aperte.append((url, opzioni["accetta"]))
        if len(aperte) == 1:
            return None, "senza rete"
        return contextlib.nullcontext([json.dumps(riga).encode() + b"\n" for riga in righe] + [b"\n"]), None

    monkeypatch.setattr(rete, "apri", apri)
    monkeypatch.setattr(lichess_attesa_svizzera, "PAUSA_DEL_FLUSSO", 0)
    ultima = lichess_attesa_svizzera.UltimaPartita(_partita(), 1800, Orologio())
    ultima.segui()
    assert ultima.finita and ultima.orologi() == (900, 800)
    assert aperte == [("https://lichess.org/api/stream/game/ultima01", "application/x-ndjson")] * 2


# Quello che si sa del torneo.


def test_le_fasi_del_torneo():
    assert _torneo(status="created", round=0, nbOngoing=0).fase() == "iscritto"
    assert _torneo().fase() == "turno"
    assert _torneo(nbOngoing=1).fase() == "ultima"
    assert _torneo(nbOngoing=0).fase() == "intervallo"
    assert _torneo(status="finished").fase() == "finito"


def test_quanto_manca_al_turno_dopo():
    orologio = Orologio()
    # Finche' le partite sono piu' d'una non si dice.
    torneo = _torneo(orologio)
    assert torneo.prossimo_turno() is None
    # Dell'ultima, la somma degli orologi piu' cinque minuti nel classico.
    torneo = _torneo(orologio, nbOngoing=1)
    torneo.seguite = (_seguita(orologio),)
    torneo.ultima.riga(_posizione("b", 760, 495))
    assert torneo.prossimo_turno() == (1255 + 300, False)
    # Finita, e prima che la scheda dica l'ora: l'intervallo che resta.
    torneo._turno_finito()
    orologio.avanti(40)
    assert torneo.fase() == "intervallo" and torneo.prossimo_turno() == (260, False)
    # L'ora di Lichess vale piu' di tutto.
    torneo.scheda = _scheda(nbOngoing=0, nextRound={"at": _iso(orologio() + 200), "in": 200})
    assert torneo.prossimo_turno() == (pytest.approx(200), True)
    orologio.avanti(500)
    assert torneo.prossimo_turno() == (0, True)
    # Un turno che decide chi organizza non ha un'ora, nemmeno stimata.
    torneo.scheda = _scheda(nbOngoing=0)
    assert torneo.prossimo_turno() is None
    # Nel rapid l'intervallo e' un minuto, e dopo l'ultimo turno non c'e'.
    rapid = {"limit": 600, "increment": 0}
    assert _torneo(clock=rapid).intervallo() == 60
    torneo = _torneo(orologio, nbOngoing=1, round=5)
    torneo.seguite = (_seguita(orologio),)
    assert torneo.prossimo_turno() is None


def test_prima_dell_inizio_conta_l_ora_della_scheda():
    orologio = Orologio()
    torneo = _torneo(orologio, status="created", round=0, startsAt=_iso(orologio() + 750))
    assert torneo.prossimo_turno() == (pytest.approx(750), True)
    # Lichess rimanda quando gli iscritti sono meno di due.
    torneo.scheda["nextRound"] = {"at": _iso(orologio() + 871), "in": 871}
    assert torneo.prossimo_turno() == (pytest.approx(871), True)


def test_il_turno_della_partita_con_la_scheda_in_ritardo():
    torneo = _torneo(status="created", round=0)
    assert torneo.turno_della_partita("a") == 1
    torneo = _torneo()
    assert torneo.turno_della_partita("c") == 3
    torneo.giocate = {2: "b", 3: "c"}
    assert (torneo.turno_della_partita("b"), torneo.turno_della_partita("c"), torneo.turno_della_partita("d")) == (2, 3, 4)
    torneo = _torneo()
    torneo.saltati = {3: "bye"}
    assert torneo.turno_della_partita("d") == 4


def test_le_letture_partono_dalla_propria_partita(lichess):
    lichess.in_corso = [{"gameId": "altra"}, {"gameId": "mia", "swissId": "s1"}]
    lichess.mie = [_mia_partita("g1"), _mia_partita("g2"), _mia_partita("mia")]
    orologio = Orologio()
    torneo = _torneo(orologio)
    _leggi_tutto(torneo)
    assert lichess.richieste[0].startswith("api/account/playing")
    assert torneo.partita["gameId"] == "mia" and torneo.giocate == {1: "g1", 2: "g2", 3: "mia"}
    assert torneo.mia["rank"] == 5 and not torneo.novita
    # Niente si rilegge prima del tempo, e la scheda non piu' di ogni venti secondi.
    lichess.richieste.clear()
    orologio.avanti(5)
    _leggi_tutto(torneo)
    assert not lichess.richieste
    for _volta in range(60):
        orologio.avanti(1)
        _leggi_tutto(torneo)
    quante = {nome: sum(nome in richiesta for richiesta in lichess.richieste) for nome in ("playing", "results", "player=")}
    assert quante["playing"] <= 7 and quante["results"] == 1 and quante["player="] == 0
    assert lichess.richieste.count("api/swiss/s1") <= 4


def test_attorno_al_turno_la_partita_si_cerca_ogni_tre_secondi(lichess):
    orologio = Orologio()
    lichess.scheda = _scheda(nbOngoing=0, nextRound={"at": _iso(orologio() + 4), "in": 4})
    torneo = _torneo(orologio, nbOngoing=0, nextRound=lichess.scheda["nextRound"])
    for _volta in range(15):
        _leggi_tutto(torneo)
        orologio.avanti(1)
    assert sum("playing" in richiesta for richiesta in lichess.richieste) == 5


def _comincia_il_quarto(lichess, torneo, orologio, **mio):
    """Il turno 4 comincia sotto gli occhi, dopo aver letto i punti di fine
    turno 3; passano i secondi dell'abbinamento."""
    lichess.scheda = _scheda(nbOngoing=0)
    orologio.avanti(21)
    _leggi_tutto(torneo)
    orologio.avanti(3)
    _leggi_tutto(torneo)
    lichess.scheda = _scheda(round=4)
    lichess.classifica = _classifica(**mio)
    orologio.avanti(21)
    _leggi_tutto(torneo)
    assert torneo.turno == 4 and not torneo.novita
    orologio.avanti(31)
    _leggi_tutto(torneo)


@pytest.mark.parametrize(
    ("mio", "motivo", "frase"),
    [
        ({"points": 1.5}, "bye", "Turno 4: riposi, e prendi un punto."),
        ({"absent": True}, "mia_pausa", "Turno 4: sei in pausa, e non giochi."),
        ({}, "nessuna", "Turno 4: Lichess non ti ha abbinato."),
    ],
)
def test_un_turno_nuovo_senza_la_propria_partita(lichess, suoni, capsys, mio, motivo, frase):
    """Chi c'era, non e' in pausa e non ha una partita riposa: il punto in
    piu' lo conferma."""
    orologio = Orologio()
    torneo = _torneo(orologio)
    _leggi_tutto(torneo)
    _comincia_il_quarto(lichess, torneo, orologio, **mio)
    novita = [cosa for cosa in torneo.novita if cosa[0] != "in_pausa"]
    assert novita == [(motivo, 4)] and torneo.saltati == {4: motivo}
    lichess_attesa_svizzera._di_le_novita(torneo)
    assert frase in capsys.readouterr().out
    assert suoni == (["orologic_svizzero_riposo"] if motivo == "bye" else []) and not torneo.novita


def test_senza_aver_letto_le_partite_in_corso_non_si_parla_di_riposo(lichess):
    """Un riposo falso farebbe perdere la partita a tempo."""
    orologio = Orologio()
    torneo = _torneo(orologio)
    _leggi_tutto(torneo)
    vera = lichess.leggi_json

    def senza_partite(url, **opzioni):
        return (None, "senza rete") if "account/playing" in url else vera(url, **opzioni)

    rete.leggi_json = senza_partite
    _comincia_il_quarto(lichess, torneo, orologio, points=1.5)
    assert not torneo.novita
    rete.leggi_json = vera
    lichess.in_corso = [_abbinata()]
    orologio.avanti(31)
    _leggi_tutto(torneo)
    assert torneo.partita["gameId"] == "g4" and not torneo.novita


def test_entrando_non_si_indovina_perche_non_si_gioca(lichess):
    """Chi entra a turno cominciato puo' aver gia' finito la sua partita."""
    for fase in ({}, {"nbOngoing": 0}):
        orologio = Orologio()
        torneo = _torneo(orologio, **fase)
        lichess.scheda = _scheda(**fase)
        for _volta in range(4):
            _leggi_tutto(torneo)
            orologio.avanti(31)
        assert not torneo.novita


def test_la_pausa_messa_da_lichess_si_dice_una_volta(lichess, suoni, capsys):
    orologio = Orologio()
    torneo = _torneo(orologio)
    _leggi_tutto(torneo)
    lichess.classifica = _classifica(absent=True)
    for _volta in range(3):
        orologio.avanti(61)
        _leggi_tutto(torneo)
    assert torneo.in_pausa and torneo.novita == [("in_pausa", 3)]
    lichess_attesa_svizzera._di_le_novita(torneo)
    assert "Lichess ti ha messo in pausa." in capsys.readouterr().out
    assert lichess_attesa_svizzera.riga_del_posto(torneo) == "Posto 5 di 7, mezzo punto, in pausa"
    assert lichess_attesa_svizzera.riga_breve(torneo).startswith("In pausa. Turno 3 di 5")


def test_l_ultima_partita_si_cerca_quando_ne_resta_una(lichess):
    orologio = Orologio()
    lichess.scheda = _scheda(nbOngoing=1)
    lichess.partite = [_partita("finita01", "resign"), _partita()]
    torneo = _torneo(orologio, nbOngoing=1)
    # Mentre si gioca la propria, l'ultima e' lei.
    lichess.in_corso = [{"gameId": "mia", "swissId": "s1"}]
    _leggi_tutto(torneo)
    assert torneo.ultima is None
    lichess.in_corso = []
    orologio.avanti(12)
    _leggi_tutto(torneo)
    orologio.avanti(2)
    _leggi_tutto(torneo)
    ultima = torneo.ultima
    assert ultima.id == "ultima01" and sum("ongoing" in richiesta for richiesta in lichess.richieste) == 1
    # Finisce: il turno e' finito, anche se la scheda dice ancora di no.
    ultima.finita = True
    _leggi_tutto(torneo)
    assert torneo.fase() == "intervallo" and torneo.ultima is None and ultima._ferma.is_set()
    # E il turno dopo ricomincia da capo.
    lichess.scheda = _scheda(round=4, nbOngoing=2)
    lichess.partite = [_partita("finita01", "resign")]
    orologio.avanti(21)
    _leggi_tutto(torneo)
    # Con le partite nuove non ancora in elenco non e' gia' finito.
    orologio.avanti(20)
    _leggi_tutto(torneo)
    assert torneo.fase() == "turno" and torneo.turno == 4


def test_le_ultime_tre_partite_si_seguono_insieme(lichess):
    """Nel rapid la scheda, in ritardo di un minuto, mancava il momento in cui
    resta una partita sola, e il conto alla rovescia partiva tardi."""
    orologio = Orologio()
    lichess.scheda = _scheda(nbOngoing=3)
    lichess.partite = [_partita(f"p{n}") for n in range(3)]
    torneo = _torneo(orologio, nbOngoing=3)
    _leggi_tutto(torneo)
    prima, seconda, terza = torneo.seguite
    assert torneo.fase() == "turno" and torneo.in_corso == 3 and torneo.ultima is None
    prima.finita = terza.finita = True
    assert torneo.fase() == "ultima" and torneo.ultima is seconda and torneo.in_corso == 1
    # La scheda vecchia non cambia il conto.
    orologio.avanti(21)
    _leggi_tutto(torneo)
    assert torneo.fase() == "ultima" and "Partite in corso: 1" in _righe(torneo)
    # Un flusso rimasto muto si scopre dalla scheda, quando ne conta di meno.
    lichess.scheda = _scheda(nbOngoing=0, nextRound={"at": _iso(orologio() + 240), "in": 240})
    orologio.avanti(21)
    _leggi_tutto(torneo)
    assert torneo.fase() == "intervallo" and seconda._ferma.is_set() and torneo.prossimo_turno()[1] is True


def test_una_scheda_in_ritardo_non_riporta_indietro(lichess):
    orologio = Orologio()
    torneo = _torneo(orologio, round=4)
    orologio.avanti(21)
    _leggi_tutto(torneo)
    assert torneo.turno == 4
    # E se tutte le partite sono finite, il turno e' finito.
    lichess.scheda = _scheda(round=4, nbOngoing=1)
    lichess.partite = [_partita("finita01", "mate")]
    orologio.avanti(21)
    _leggi_tutto(torneo)
    orologio.avanti(2)
    _leggi_tutto(torneo)
    assert torneo.finito_alle[0] == 4 and torneo.fase() == "intervallo"


def test_senza_rete_restano_i_dati_di_prima_e_lo_si_dice(lichess):
    orologio = Orologio()
    torneo = _torneo(orologio)
    _leggi_tutto(torneo)
    lichess.muto = True
    for _volta in range(20):
        orologio.avanti(10)
        _leggi_tutto(torneo)
    assert torneo.turno == 3 and torneo.mia["rank"] == 5
    assert "Lichess non risponde da 4 minuti" in _righe(torneo)
    lichess.muto = False
    orologio.avanti(20)
    _leggi_tutto(torneo)
    assert not any("non risponde" in riga for riga in _righe(torneo))


def test_un_torneo_cancellato_non_e_la_rete_che_manca(lichess, monkeypatch):
    """Lichess cancella lo svizzero annullato prima dell'inizio, e quello che
    non trova due giocatori: la scheda risponde 404 per sempre."""
    orologio = Orologio()
    torneo = _torneo(orologio, status="created", round=0)
    vera = lichess.leggi_json

    def leggi_json(url, **opzioni):
        if url.endswith("/api/swiss/s1"):
            return None, rete.ErroreDiRete("Non trovato", 404)
        return vera(url, **opzioni)

    monkeypatch.setattr(rete, "leggi_json", leggi_json)
    orologio.avanti(21)
    _leggi_tutto(torneo)
    assert torneo.fase() == "iscritto"
    orologio.avanti(21)
    _leggi_tutto(torneo)
    assert torneo.fase() == "cancellato" and lichess_attesa_svizzera.riga_breve(torneo) == "Il torneo non c'e' piu'."


def test_la_classifica_che_cambia_mentre_si_legge(lichess):
    """Il filo cambia prima la classifica e poi il proprio posto: chi legge in
    mezzo non deve cadere."""
    torneo = _torneo()
    _leggi_tutto(torneo)
    torneo.classifica = _classifica(2)
    assert lichess_attesa_svizzera.righe_dei_vicini(torneo)[1] == "2. Prova, mezzo punto, Elo 1645"
    torneo.classifica = [g for g in _classifica(2) if g["username"] != "Prova"]
    assert lichess_attesa_svizzera.righe_dei_vicini(torneo) == []


# Le righe.


def test_due_informazioni_sulla_stessa_riga_a_blocchi_di_quaranta():
    blocchi = lichess_attesa_svizzera.a_blocchi
    assert blocchi("Ultima: Rossi 12:40,", "Bianchi 08:15") == "Ultima: Rossi 12:40, Bianchi 08:15"
    lunga = blocchi("Ultima: UnNomeDaVentiLettere 12:40,", "UnAltroNomeLunghissimo 08:15")
    assert lunga[40:] == "UnAltroNomeLunghissimo 08:15" and lunga[:40].rstrip().endswith("12:40,")
    # Fra i due resta sempre uno spazio.
    assert blocchi("a" * 40, "b") == "a" * 40 + " " * 40 + "b"


def test_le_righe_dell_attesa_come_le_vuole_gabriele(lichess):
    """La proposta approvata il 24 dicembre 2026: turno e partite in corso,
    gli orologi dell'ultima, quanto manca al massimo, il posto coi punti, due
    giocatori sopra e due sotto."""
    orologio = Orologio()
    lichess.scheda = _scheda(nbOngoing=1)
    lichess.partite = [_partita()]
    torneo = _torneo(orologio, nbOngoing=1)
    _leggi_tutto(torneo)
    torneo.ultima.riga(_posizione("b", 760, 495))
    righe = _righe(torneo)
    assert [sezione for sezione, _riga in lichess_attesa_svizzera.righe_del_torneo(torneo)] == ["torneo", "turno", "turno", "turno", "posto"]
    assert righe == [
        "Classical 30+0, turno 3 di 5",
        "Partite in corso: 1",
        "Ultima: Rossi 12:40, Bianchi 08:15",
        "Prossimo turno: al massimo fra 26 minuti",
        "Posto 5 di 7, mezzo punto",
    ]
    vicini = lichess_attesa_svizzera.righe_dei_vicini(torneo)
    assert vicini == [
        "3. Giocatore3, 2 punti, Elo 1897",
        "4. Giocatore4, 2 punti, Elo 1896",
        "5. Prova, mezzo punto, Elo 1645",
        "6. Giocatore6, 2 punti, Elo 1894",
        "7. Giocatore7, 2 punti, Elo 1893",
    ]
    assert all(len(riga) <= 40 for riga in [*righe, *vicini])
    assert lichess_attesa_svizzera.riga_breve(torneo) == "Ultima partita: turno 4 entro 26 minuti"
    # Con piu' partite in corso si dice soltanto quante sono.
    torneo.seguite = ()
    torneo.scheda = _scheda()
    assert _righe(torneo) == ["Classical 30+0, turno 3 di 5", "Partite in corso: 4", "Posto 5 di 7, mezzo punto"]
    assert lichess_attesa_svizzera.riga_breve(torneo) == "Turno 3 di 5, 4 partite in corso"


def test_le_righe_nelle_altre_fasi():
    orologio = Orologio()
    righe, breve = _righe, lichess_attesa_svizzera.riga_breve
    torneo = _torneo(orologio, status="created", round=0, nbOngoing=0, startsAt=_iso(orologio() + 750))
    assert righe(torneo) == ["Classical 30+0, 5 turni", "Iscritti: 7", "Primo turno: fra 12:30"]
    assert breve(torneo) == "Inizia fra 12:30"
    orologio.avanti(750)
    assert breve(torneo) == "Sta per cominciare"
    torneo = _torneo(orologio, nbOngoing=0, nextRound={"at": _iso(orologio() + 252), "in": 252})
    assert righe(torneo) == ["Classical 30+0, turno 3 di 5", "Turno 3 finito", "Prossimo turno: fra 04:12"]
    assert breve(torneo) == "Turno 4 fra 04:12"
    orologio.avanti(252)
    assert breve(torneo) == "Turno 4: sta per cominciare"
    # Finito senza un'ora: la stima, e poi niente.
    torneo = _torneo(orologio, nbOngoing=1)
    torneo._turno_finito()
    orologio.avanti(28)
    assert "Prossimo turno: circa fra 04:32" in righe(torneo) and breve(torneo) == "Turno 4 circa fra 04:32"
    orologio.avanti(60)
    torneo.scheda = _scheda(nbOngoing=0)
    assert righe(torneo) == ["Classical 30+0, turno 3 di 5", "Turno 3 finito"] and breve(torneo) == "Turno 3 finito, aspetto il prossimo"
    torneo = _torneo(orologio, nbOngoing=0, round=5)
    assert breve(torneo) == "Ultimo turno finito, aspetto la classifica"
    # Con l'incremento e' una stima, e nell'ultimo turno si dice la fine.
    torneo = _torneo(orologio, nbOngoing=1, clock={"limit": 1500, "increment": 3})
    torneo.seguite = (_seguita(orologio, 1500),)
    assert "Prossimo turno: circa fra 55 minuti" in righe(torneo)
    # Oltre le quaranta celle il tempo comincia dalla quarantunesima.
    assert breve(torneo) == "Ultima partita:".ljust(40) + "turno 4 circa fra 55 minuti"
    torneo.mia = {"rank": 1, "absent": True}
    assert breve(torneo) == "In pausa. Ultima partita:".ljust(40) + "turno 4 circa fra 55 minuti"
    torneo = _torneo(orologio, nbOngoing=1, round=5)
    assert breve(torneo) == "Turno 5 di 5, ultima partita"
    torneo.seguite = (_seguita(orologio),)
    assert "Fine del torneo: al massimo fra 1 ora" in righe(torneo)
    assert breve(torneo) == "Ultima partita: fine entro 1 ora"
    torneo = _torneo(orologio, nbOngoing=1)
    torneo.seguite = (_seguita(orologio),)
    orologio.avanti(60)
    assert "Prossimo turno: al massimo fra".ljust(40) + "1 ora e 4 minuti" in righe(torneo)


def test_i_vicini_ai_due_capi_e_la_classifica_intera(lichess):
    torneo = _torneo()
    for posto, attesi in ((1, "12345"), (7, "34567")):
        torneo.classifica = _classifica(posto)
        torneo.mia = torneo.classifica[posto - 1]
        assert "".join(riga[0] for riga in lichess_attesa_svizzera.righe_dei_vicini(torneo)) == attesi
    # La classifica dal primo; chi sta oltre il cinquantesimo ha i vicini in fondo.
    torneo.classifica = _classifica(60, 70)
    torneo.mia = torneo.classifica[59]
    righe = lichess_attesa_svizzera.righe_della_classifica(torneo)
    assert len(righe) == 55 and righe[0] == "1. Giocatore1, 2 punti, spareggio 1.5, Elo 1899"
    assert righe[49].startswith("50. ") and righe[52] == "60. Prova, mezzo punto, spareggio 0.5, Elo 1645"
    assert lichess_attesa_svizzera.righe_della_classifica(_torneo()) == ["La classifica e' ancora vuota."]
    assert lichess_attesa_svizzera.righe_dei_vicini(_torneo()) == []


# Lo schermo.


@pytest.fixture
def scritte(monkeypatch):
    """Le righe in fondo, ognuna con vero se scritta nel rinfresco."""
    fatte = []
    nel_rinfresco = []

    @contextlib.contextmanager
    def rinfresco():
        nel_rinfresco.append(True)
        try:
            yield
        finally:
            nel_rinfresco.pop()

    monkeypatch.setattr(strato, "rinfresco", rinfresco)
    monkeypatch.setattr(lichess_attesa_svizzera.lichess_tornei, "_scrivi_riga", lambda riga: fatte.append((riga, bool(nel_rinfresco))))
    return fatte


def test_l_area_si_aggiorna_con_l_intervallo_del_prompt(monkeypatch, scritte):
    """Come l'arbitraggio: ogni tanti secondi quanti ne dice il prompt; la
    voce dice la riga in fondo solo quando cambia lo stato."""
    monkeypatch.setattr(modello_prompt, "intervallo", lambda: 12)
    orologio, passati = Orologio(), Orologio(0)
    torneo = _torneo(orologio, status="created", round=0, startsAt=_iso(orologio() + 600))
    schermo = lichess_attesa_svizzera.Schermo(torneo, passati)
    assert schermo.aggiorna() is True and scritte == [("Inizia fra 10:00", False)]
    viste = []
    for _volta in range(24):
        passati.avanti(1)
        orologio.avanti(1)
        assert schermo.aggiorna() is False
        viste.append(schermo.righe[2][1])
    assert viste.count("Primo turno: fra 10:00") == 11 and viste.count("Primo turno: fra 09:48") == 12 and viste[-1] == "Primo turno: fra 09:36"
    # Fra un aggiornamento e l'altro la riga si riscrive uguale, in silenzio.
    assert len(scritte) == 25 and all(silenziosa for _riga, silenziosa in scritte[1:])
    # Lo stato che cambia si dice subito, senza aspettare i dodici secondi.
    torneo.scheda = _scheda(round=1)
    assert schermo.aggiorna() is True and scritte[-1] == ("Turno 1 di 5, 4 partite in corso", False)
    # Il numero delle partite da solo non e' un cambio di stato.
    torneo.scheda = _scheda(round=1, nbOngoing=3)
    passati.avanti(12)
    assert schermo.aggiorna() is False and scritte[-1] == ("Turno 1 di 5, 3 partite in corso", True)


def test_col_prompt_statico_l_area_si_aggiorna_ogni_mezzo_minuto(monkeypatch, scritte):
    """Il modello predefinito non ha un intervallo, e il conto alla rovescia
    restava fermo."""
    monkeypatch.setattr(modello_prompt, "intervallo", lambda: 0)
    passati = Orologio(0)
    torneo = _torneo()
    schermo = lichess_attesa_svizzera.Schermo(torneo, passati)
    schermo.aggiorna()
    prima = schermo.righe
    torneo.scheda = _scheda(nbOngoing=3)
    passati.avanti(29)
    schermo.aggiorna()
    assert schermo.righe is prima
    passati.avanti(1)
    schermo.aggiorna()
    assert ("turno", "Partite in corso: 3") in schermo.righe
    torneo.scheda = _scheda(nbOngoing=2)
    schermo.aggiorna(subito=True)
    assert ("turno", "Partite in corso: 2") in schermo.righe


def test_quello_che_arriva_dopo_si_mostra_subito_e_in_silenzio(lichess, scritte):
    """La classifica arriva dopo il cambio di stato, come l'ultima partita:
    l'area restava senza posto e senza vicini fino al giro dopo."""
    orologio, passati = Orologio(), Orologio(0)
    torneo = _torneo(orologio)
    schermo = lichess_attesa_svizzera.Schermo(torneo, passati)
    schermo.aggiorna()
    assert not any(sezione in ("posto", "vicini") for sezione, _riga in schermo.righe)
    _leggi_tutto(torneo)
    assert schermo.aggiorna() is False and ("posto", "Posto 5 di 7, mezzo punto") in schermo.righe and scritte[-1][1] is True
    prima = schermo.righe
    lichess.classifica = _classifica(4)
    orologio.avanti(61)
    _leggi_tutto(torneo)
    schermo.aggiorna()
    # La stessa classifica, riletta nello stesso turno, aspetta il suo giro.
    assert schermo.righe is prima


def test_le_viste_dell_area(lichess, scritte):
    torneo = _torneo()
    _leggi_tutto(torneo)
    schermo = lichess_attesa_svizzera.Schermo(torneo)

    def sezioni(vista):
        schermo.cambia_vista(vista)
        schermo.aggiorna(subito=True)
        return [testo for sezione, testo in schermo.dati()["righe"] if sezione == schermo.vista]

    assert len(sezioni("classifica")) == 7 and schermo.vista == "classifica"
    scheda = sezioni("scheda")
    # A che punto e' il torneo lo dicono le righe in alto, piu' fresche.
    assert "Sei iscritto, al posto 5." in scheda and not any("in corso" in riga or "Turno" in riga for riga in scheda)
    aiuto = sezioni("aiuto")
    assert any(riga.startswith("ESC: ") for riga in aiuto) and any("tre semimosse di ritardo" in riga for riga in aiuto)
    # Lo stesso tasto torna ai vicini.
    assert len(sezioni("aiuto")) == 5 and schermo.vista == "vicini"
    assert schermo.dati()["board"] is None


# Il ciclo.


@pytest.fixture
def ciclo(monkeypatch, lichess, suoni, scritte):
    """Il ciclo dell'attesa senza il filo delle letture: a ogni giro si
    leggono i dati e passa un secondo. passi sono i tasti, o funzioni che
    cambiano il mondo."""
    orologio = Orologio()
    mondo = types.SimpleNamespace(orologio=orologio, lichess=lichess, suoni=suoni, passi=[], partite=[], risposte=[], domande=[], comandi=[])
    mondo.fine = "white"

    def key(prompt="", attesa=None):
        _leggi_tutto(mondo.torneo)
        orologio.avanti(1)
        if not mondo.passi:
            return "\x1b"
        passo = mondo.passi.pop(0)
        if callable(passo):
            passo()
            return ""
        return passo

    def play_game(id_partita, token, username, svizzero=None, domande=True):
        assert (token, username, svizzero, domande) == ("token", "Prova", "s1", False)
        assert mondo.torneo._sospeso.is_set()
        mondo.partite.append(id_partita)
        lichess.in_corso = []
        stato = types.SimpleNamespace(move_history=["e4"] * mondo.semimosse, white_player="Prova (1645)", black_player="Rossi (1500)")
        if mondo.fine:
            stato.winner = mondo.fine
        else:
            stato.lasciata = mondo.apposta
            stato.rifiutata = mondo.rifiutata
        stato.percorso_pgn = mondo.pgn
        if mondo.dopo:
            mondo.dopo.pop(0)()
        return stato

    def enter_escape(domanda):
        mondo.domande.append(domanda)
        if mondo.intanto:
            mondo.intanto.pop(0)()
        return mondo.risposte.pop(0)

    from orologic_modules import lichess_board

    mondo.semimosse, mondo.apposta, mondo.pgn, mondo.rifiutata = 40, True, None, False
    # Quello che succede a partita chiusa, e mentre si risponde alla domanda.
    mondo.dopo, mondo.intanto = [], []
    monkeypatch.setattr(lichess_attesa_svizzera, "key", key)
    monkeypatch.setattr(lichess_attesa_svizzera, "enter_escape", enter_escape)
    monkeypatch.setattr(lichess_board, "play_game", play_game)
    monkeypatch.setattr(strato, "fornisci", lambda fornitore, comandi=None, esc=None: mondo.comandi.append((comandi, esc)))
    monkeypatch.setattr(lichess_svizzeri.Acusticator, "play", lambda nome, **_opzioni: suoni.append(nome))

    def aspetta(partita=None, detto=None, **scheda):
        lichess.scheda = _scheda(**scheda)
        mondo.torneo = lichess_attesa_svizzera.Torneo(lichess.scheda, "token", "Prova", orologio)
        mondo.da_rivedere = {}
        mondo.schermo = lichess_attesa_svizzera.Schermo(mondo.torneo, orologio)
        return lichess_attesa_svizzera._ciclo(mondo.torneo, mondo.schermo, mondo.da_rivedere, partita, detto)

    mondo.aspetta = aspetta
    return mondo


def _abbinata(identificativo="g4", colore="white"):
    return {"gameId": identificativo, "swissId": "s1", "color": colore, "opponent": {"username": "Rossi", "id": "rossi"}}


def test_a_ogni_turno_la_partita_si_apre_da_sola(ciclo, capsys):
    """Trovata fra le partite in corso, col suo suono; finita, si torna
    nell'attesa senza domande, e l'annuncio di Lichess che arriva dopo non la
    riapre e non suona."""
    ciclo.passi = ["", lambda: ciclo.lichess.in_corso.append(_abbinata()), *[""] * 12]
    ciclo.passi += [lambda: lichess_eventi._partita_iniziata(_abbinata()), "", ""]
    ciclo.risposte = [False]
    lichess_eventi.entra_in_attesa("s1")
    try:
        assert ciclo.aspetta(nbOngoing=0) == "uscito"
    finally:
        lichess_eventi.esci_dall_attesa()
    assert ciclo.partite == ["g4"] and list(ciclo.da_rivedere) == [4]
    uscita = capsys.readouterr().out
    assert "Turno 4: giochi col Bianco contro Rossi." in uscita
    assert ciclo.suoni.count("orologic_torneo_abbinamento") == 1
    # Dopo la partita l'area torna all'attesa, coi suoi tasti.
    assert len(ciclo.comandi) == 2 and ciclo.comandi[1][1] == "\x1b" and [tasto for tasto, _riga in ciclo.comandi[1][0]] == ["c", "s", "g", "?"]


def test_la_partita_arrivata_dal_flusso_non_suona_due_volte(ciclo, monkeypatch, capsys):
    monkeypatch.setattr(lichess_eventi.Acusticator, "play", lambda nome, **_opzioni: ciclo.suoni.append(nome))
    lichess_eventi.entra_in_attesa("s1")
    try:
        ciclo.passi = [lambda: lichess_eventi._partita_iniziata(_abbinata(colore="black")), "", ""]
        ciclo.risposte = [False]
        ciclo.aspetta(status="created", round=0, nbOngoing=0, startsAt=_iso(ADESSO))
    finally:
        lichess_eventi.esci_dall_attesa()
    assert ciclo.partite == ["g4"] and ciclo.suoni.count("orologic_torneo_abbinamento") == 1
    assert "Turno 1: giochi col Nero contro Rossi." in capsys.readouterr().out


def test_una_partita_corta_non_si_rivede_e_una_lasciata_si_riprende(ciclo, capsys):
    """Una partita lasciata aperta non si riapre da sola: lo fa il tasto g."""
    ciclo.semimosse = 7
    ciclo.fine = None

    def ancora_in_corso():
        ciclo.lichess.in_corso = [_abbinata("g3")]

    def finisce():
        ciclo.fine = "white"

    ciclo.lichess.in_corso = [_abbinata("g3")]
    ciclo.dopo = [ancora_in_corso]
    ciclo.passi = [*[""] * 13, finisce, "g", "", *[""] * 12, "g"]
    ciclo.risposte = [False]
    ciclo.aspetta()
    assert ciclo.partite == ["g3", "g3"] and ciclo.da_rivedere == {}
    uscita = capsys.readouterr().out
    assert uscita.count("La partita continua su Lichess: g la riprende.") == 1
    assert uscita.count("Non hai partite in corso nel torneo.") == 1


def test_senza_rete_g_riapre_la_partita_lasciata(ciclo, lichess):
    """Prima g diceva che non c'erano partite in corso, finche' una lettura
    non riusciva: e l'orologio scendeva."""
    ciclo.fine = None
    lichess.in_corso = [_abbinata("g3")]

    def cade_la_rete():
        lichess.muto = True

    def finisce():
        ciclo.fine = "white"

    ciclo.dopo = [cade_la_rete]
    ciclo.passi = ["", "", finisce, "g", ""]
    ciclo.risposte = [False]
    ciclo.aspetta()
    assert ciclo.partite == ["g3", "g3"]


def test_una_partita_caduta_con_la_rete_si_riapre_da_sola(ciclo, lichess, capsys, tmp_path):
    """E il pezzo salvato quando e' caduta lascia il posto alla partita
    intera."""
    pezzo, intera = tmp_path / "pezzo.pgn", tmp_path / "intera.pgn"
    pezzo.write_text("1. e4 *", encoding="utf-8")
    intera.write_text("1. e4 1-0", encoding="utf-8")
    ciclo.fine, ciclo.apposta, ciclo.pgn = None, False, str(pezzo)
    lichess.in_corso = [_abbinata("g3")]

    def cade_la_rete():
        lichess.muto = True

    def torna():
        lichess.muto = False
        lichess.in_corso = [_abbinata("g3")]
        ciclo.fine, ciclo.pgn = "white", str(intera)

    ciclo.dopo = [cade_la_rete]
    ciclo.passi = [*[""] * 15, torna, *[""] * 15]
    ciclo.risposte = [False]
    ciclo.aspetta()
    assert ciclo.partite == ["g3", "g3"] and list(ciclo.da_rivedere) == [3]
    assert "Il collegamento con Lichess e' tornato: riapro la tua partita." in capsys.readouterr().out
    assert not pezzo.exists() and intera.exists()


def test_i_pezzi_di_una_partita_caduta_due_volte_spariscono_tutti(ciclo, lichess, tmp_path):
    file = [tmp_path / nome for nome in ("uno.pgn", "due.pgn", "intera.pgn")]
    for percorso in file:
        percorso.write_text("1. e4 *", encoding="utf-8")
    ciclo.fine, ciclo.apposta, ciclo.pgn = None, False, str(file[0])

    def seconda():
        lichess.in_corso = [_abbinata("g3")]
        ciclo.pgn = str(file[1])

    def intera():
        lichess.in_corso = [_abbinata("g3")]
        ciclo.pgn, ciclo.fine = str(file[2]), "white"

    lichess.in_corso = [_abbinata("g3")]
    ciclo.dopo = [seconda, intera]
    ciclo.passi, ciclo.risposte = [""] * 60, [False]
    ciclo.aspetta()
    assert ciclo.partite == ["g3"] * 3 and [percorso.exists() for percorso in file] == [False, False, True]


def test_una_partita_che_lichess_rifiuta_non_si_riapre(ciclo, lichess, capsys):
    """Un blitz a cui ci si e' iscritti dal sito: Lichess non lo lascia
    giocare da qui, e ogni mezzo minuto si riprovava."""
    ciclo.fine, ciclo.apposta, ciclo.rifiutata = None, False, True
    ciclo.dopo = [lambda: lichess.in_corso.append(_abbinata("g3"))]
    lichess.in_corso = [_abbinata("g3")]

    def finisce():
        lichess.in_corso = []

    ciclo.passi = [*[""] * 60, finisce, *[""] * 15]
    ciclo.risposte = [False]
    ciclo.aspetta()
    assert ciclo.partite == ["g3"] and "riapro" not in capsys.readouterr().out


def test_la_partita_lasciata_non_si_perde_se_il_torneo_va_avanti(ciclo, lichess, capsys):
    """Finita con l'ultimo turno, o mentre cominciava quello dopo."""
    ciclo.fine = None

    def finisce_tutto():
        ciclo.fine = "black"
        lichess.scheda = _scheda(status="finished", round=5, nbOngoing=0)

    lichess.in_corso = [_abbinata("g5")]
    ciclo.dopo = [finisce_tutto]
    ciclo.passi = [""] * 40
    assert ciclo.aspetta(round=5, nbOngoing=2) == "finito"
    assert ciclo.partite == ["g5", "g5"] and list(ciclo.da_rivedere) == [5]
    # Il turno dopo e' gia' cominciato: prima la partita nuova, poi quella.
    ciclo.partite, ciclo.fine = [], None

    def comincia_la_quarta():
        ciclo.fine = "white"
        lichess.in_corso = [_abbinata("g4")]

    lichess.in_corso = [_abbinata("g3")]
    ciclo.dopo = [comincia_la_quarta]
    ciclo.passi, ciclo.risposte = [""] * 40, [False]
    ciclo.aspetta()
    assert ciclo.partite == ["g3", "g4", "g3"] and sorted(ciclo.da_rivedere) == [3, 4]
    # Chiuso da chi organizza a partita in corso: si dice dove ritrovarla.
    ciclo.partite, ciclo.fine = [], None
    capsys.readouterr()

    def chiude():
        lichess.in_corso = [_abbinata("g6")]
        lichess.scheda = _scheda(status="finished", nbOngoing=0)

    lichess.in_corso = [_abbinata("g6")]
    ciclo.dopo, ciclo.passi = [chiude], [""] * 40
    assert ciclo.aspetta() == "finito" and ciclo.partite == ["g6"]
    assert "La tua partita di questo turno continua" in capsys.readouterr().out


@pytest.mark.parametrize("pausa", [True, False])
def test_la_rete_che_torna_mentre_si_esce(ciclo, lichess, capsys, pausa):
    """La novita' arrivata a domanda aperta si buttava, e la partita restava
    chiusa con l'orologio che correva."""
    ciclo.fine, ciclo.apposta = None, False
    lichess.in_corso = [_abbinata("g3")]

    def cade_la_rete():
        lichess.muto = True

    def torna():
        lichess.muto = False
        lichess.in_corso = [_abbinata("g3")]
        ciclo.torneo._fra("in_corso", 0)
        ciclo.torneo.passo()
        ciclo.fine = "white"

    ciclo.dopo, ciclo.intanto = [cade_la_rete], [torna]
    ciclo.passi = [*[""] * 14, "\x1b", "", "\x1b"]
    ciclo.risposte = [pausa, False]
    assert ciclo.aspetta() == "uscito"
    assert ciclo.partite == ["g3", "g3"] and "riapro la tua partita" in capsys.readouterr().out


def test_la_pausa_scelta_non_si_attribuisce_a_lichess(ciclo, lichess, capsys):
    """E se intanto il turno comincia non si manda in riprendi: la partita si
    apre subito."""

    def comincia():
        lichess.classifica = _classifica(absent=True)
        lichess.in_corso = [_abbinata()]
        ciclo.torneo.partita = _abbinata()

    ciclo.passi = ["", "", "\x1b", *[""] * 30]
    ciclo.intanto, ciclo.risposte = [comincia], [True]
    ciclo.aspetta(nbOngoing=0)
    uscita = capsys.readouterr().out
    assert ciclo.partite == ["g4"] and "Sei in pausa: i punti restano" in uscita
    assert "Lichess ti ha messo in pausa" not in uscita and "alla voce riprendi" not in uscita


def test_uscendo_mentre_si_cercano_le_ultime_partite_non_restano_flussi(lichess, monkeypatch):
    partiti = []
    monkeypatch.setattr(lichess_attesa_svizzera.UltimaPartita, "parti", lambda self: partiti.append(self) or self)
    lichess.partite = [_partita("p1"), _partita("p2")]
    torneo = _torneo(nbOngoing=2)
    vera = lichess.leggi_righe_json

    def leggi(url, **opzioni):
        torneo._ferma.set()
        return vera(url, **opzioni)

    monkeypatch.setattr(rete, "leggi_righe_json", leggi)
    torneo._leggi_ultima()
    assert not partiti and torneo.seguite == ()


def test_una_partita_che_non_si_apre_non_si_riapre_di_continuo(ciclo, lichess):
    ciclo.fine, ciclo.apposta = None, False
    ciclo.dopo = [lambda: lichess.in_corso.append(_abbinata("g3")) for _volta in range(20)]
    lichess.in_corso = [_abbinata("g3")]
    ciclo.passi = [""] * 70
    ciclo.risposte = [False]
    ciclo.aspetta()
    assert 2 <= len(ciclo.partite) <= 4


def test_la_partita_finita_mentre_non_la_guardi_si_riapre_una_volta(ciclo, lichess, capsys):
    """Per dire il risultato e salvarla: prima spariva in silenzio."""
    ciclo.fine = None
    lichess.in_corso = [_abbinata("g3")]

    def finisce():
        ciclo.fine = "black"

    ciclo.dopo = [finisce]
    ciclo.passi = [""] * 15
    ciclo.risposte = [False]
    ciclo.aspetta()
    assert ciclo.partite == ["g3", "g3"] and list(ciclo.da_rivedere) == [3]
    assert "La partita che avevi lasciato e' finita: la riapro per il risultato." in capsys.readouterr().out
    # Se non si riesce a leggerla, non si insiste.
    ciclo.partite, ciclo.fine, ciclo.dopo = [], None, []
    lichess.in_corso = [_abbinata("g5")]
    ciclo.passi, ciclo.risposte = [""] * 40, [False]
    ciclo.aspetta()
    assert ciclo.partite == ["g5", "g5"]


@pytest.mark.parametrize("pausa", [True, False])
@pytest.mark.parametrize("dal_flusso", [True, False])
def test_il_turno_che_comincia_mentre_si_esce_si_gioca(ciclo, lichess, capsys, pausa, dal_flusso):
    """Rispondendo alla domanda di uscita la partita nuova si perdeva, senza
    una parola, e l'orologio correva."""

    def comincia():
        if dal_flusso:
            lichess_eventi._partita_iniziata(_abbinata())
        else:
            ciclo.torneo.partita = _abbinata()

    ciclo.passi = ["", "\x1b", "", "", "\x1b"]
    ciclo.intanto = [comincia]
    ciclo.risposte = [pausa, False]
    lichess_eventi.entra_in_attesa("s1")
    try:
        assert ciclo.aspetta(nbOngoing=0) == "uscito"
    finally:
        lichess_eventi.esci_dall_attesa()
    assert ciclo.partite == ["g4"] and "Intanto il turno e' cominciato: apro la tua partita." in capsys.readouterr().out


def test_la_riga_da_dire_entrando_resta_fra_i_messaggi(ciclo, capsys):
    ciclo.risposte = [False]
    ciclo.aspetta(detto="Sei iscritto al torneo svizzero Classical.")
    assert capsys.readouterr().out.count("Sei iscritto al torneo svizzero Classical.") == 1 and len(ciclo.comandi) == 1


def test_i_suoni_dell_attesa(ciclo, lichess):
    """Uno quando resta una partita sola, uno a turno finito; niente per lo
    stato trovato entrando."""
    lichess.partite = [_partita()]

    def ne_resta_una():
        lichess.scheda = _scheda(nbOngoing=1)

    def finisce():
        assert ciclo.suoni == ["orologic_svizzero_ultima_partita"]
        ciclo.torneo.ultima.finita = True

    ciclo.passi = ["", ne_resta_una, *[""] * 25, finisce, *[""] * 5]
    ciclo.risposte = [False]
    ciclo.aspetta()
    assert ciclo.suoni == ["orologic_svizzero_ultima_partita", "orologic_svizzero_fine_turno"]


def test_il_torneo_finito_chiude_l_attesa(ciclo, lichess):
    def finisce():
        lichess.scheda = _scheda(status="finished", round=5, nbOngoing=0)

    ciclo.passi = [finisce, *[""] * 30]
    assert ciclo.aspetta(round=5, nbOngoing=0) == "finito"
    assert not ciclo.domande


@pytest.mark.parametrize("tasto", ["\x1b", "."])
def test_chi_esce_sceglie_fra_pausa_e_iscrizione(ciclo, lichess, capsys, tasto):
    """La decisione 2 del 22 dicembre 2026: Orologic chiede ogni volta."""
    ciclo.passi = [tasto]
    ciclo.risposte = [True]
    assert ciclo.aspetta() == "uscito"
    assert lichess.mandate == [("api/swiss/s1/withdraw", {}, "token")]
    assert ciclo.domande[0].startswith("\rVuoi metterti in pausa?") and ciclo.domande[0].endswith("\r")
    assert "Sei in pausa: i punti restano" in capsys.readouterr().out
    ciclo.passi, ciclo.risposte = [tasto], [False]
    ciclo.aspetta()
    uscita = capsys.readouterr().out
    assert len(lichess.mandate) == 1 and "mettiti in pausa dalla scheda" in uscita and "togli l'iscrizione" not in uscita


def test_prima_dell_inizio_e_in_pausa_non_si_chiede_niente(ciclo, lichess, capsys):
    ciclo.aspetta(status="created", round=0, nbOngoing=0, startsAt=_iso(ADESSO + 900))
    assert not ciclo.domande and "togli l'iscrizione" in capsys.readouterr().out
    lichess.classifica = _classifica(absent=True)
    ciclo.passi = ["", "", ""]
    ciclo.aspetta()
    assert not ciclo.domande and "Resti iscritto" not in capsys.readouterr().out


def test_i_tasti_cambiano_la_vista(ciclo, capsys):
    viste = []
    ciclo.passi = ["", "", "C", lambda: viste.append(ciclo.schermo.vista), "s", lambda: viste.append(ciclo.schermo.vista)]
    ciclo.passi += ["s", lambda: viste.append(ciclo.schermo.vista), "?", lambda: viste.append(ciclo.schermo.vista), "\r", "x"]
    ciclo.risposte = [False]
    ciclo.aspetta()
    assert viste == ["classifica", "scheda", "vicini", "aiuto"]
    uscita = capsys.readouterr().out
    for frase in ("Nell'area c'e' la classifica, dal primo.", "Nell'area c'e' la scheda del torneo.", "Nell'area ci sono i tuoi vicini in classifica."):
        assert frase in uscita


def test_i_tre_suoni_dell_attesa_sono_diversi_da_tutti_e_firmati():
    """Approvati da Gabriele all'ascolto il 24 dicembre 2026; stanno nella
    collezione di GBUtils dalla V348."""
    from GBUtils import Acusticator

    nomi = [lichess_attesa_svizzera.SUONO_DELL_ULTIMA, lichess_attesa_svizzera.SUONO_DI_FINE_TURNO, lichess_attesa_svizzera.SUONO_DEL_RIPOSO]
    impronte = {repr(Acusticator.preset(nome)) for nome in nomi}
    assert len(impronte) == 3 and repr((None, None, None)) not in impronte
    altri = {repr(Acusticator.preset(nome)) for nome in Acusticator.usati_da("orologic") if nome not in nomi}
    assert altri and not impronte & altri
    assert all("orologic" in Acusticator.usato_da(nome) for nome in nomi)


# La fine del torneo.


def _finito(orologio=None, **scheda):
    return _torneo(orologio, **{"status": "finished", "round": 5, "nbOngoing": 0, **scheda})


def test_il_riepilogo_dice_elo_punti_e_ogni_turno(lichess, capsys):
    """Le richieste di Gabriele del 23 dicembre 2026: l'Elo come a fine
    partita, coi punti fatti sul totale. Una vittoria contro chi non ha mai
    mosso vale il punto e non cambia l'Elo; e l'Elo scritto nelle partite
    resta quello dell'iscrizione, come nella tappa 0."""
    torneo = _finito()
    torneo.giocate = {2: "g2", 3: "g3", 4: "g4"}
    lichess.classifica = _classifica(points=3, tieBreak=4.25)
    lichess.mie = [_mia_partita("g2", vince=True), _mia_partita("g3", "black", variazione=-6, vince=False), _mia_partita("g4", "black", variazione=2)]
    lichess_attesa_svizzera.riepilogo(torneo)
    assert capsys.readouterr().out.splitlines() == [
        "Leggo i risultati del torneo, aspetta qualche secondo.",
        "Il torneo e' finito: posto 5 di 7, 3 punti su 5, spareggio 4.25.",
        "Elo: da 1645 a 1641, -4.",
        "Turno 1: non c'eri ancora, mezzo punto.",
        "Turno 2: vinta col Bianco contro Rossi.",
        "Turno 3: persa col Nero contro Rossi, Elo -6.",
        "Turno 4: patta col Nero contro Rossi, Elo +2.",
        "Turno 5: riposo, 1 punto.",
    ]
    # I turni si sapevano dall'attesa: l'elenco intero non serve.
    assert not any("ongoing" in richiesta for richiesta in lichess.richieste)


def test_i_turni_delle_proprie_partite_dall_elenco_del_torneo(lichess, capsys):
    """Chi e' entrato nell'attesa a torneo avanzato: le partite di un turno
    nascono insieme, e Lichess le manda in ordine di turno."""
    minuto = 60000
    torneo = _finito(rated=False)
    lichess.partite = [
        {"id": identificativo, "createdAt": nata}
        for turno in range(5)
        for identificativo, nata in ((f"a{turno}", turno * 40 * minuto), (f"g{turno + 1}", turno * 40 * minuto + 3000))
        if identificativo not in ("g1", "g3")
    ]
    lichess.mie = [_mia_partita("g2", vince=True), _mia_partita("g4", vince=True), _mia_partita("g5", vince=False)]
    lichess.classifica = _classifica(points=2)
    lichess_attesa_svizzera.riepilogo(torneo)
    assert [riga.split(" ", 3)[2] for riga in capsys.readouterr().out.splitlines()[2:]] == ["non", "vinta", "non", "vinta", "persa"]
    # Un torneo enorme non si scarica per questo, e il turno non si inventa.
    torneo = _finito(rated=False, nbPlayers=3000)
    lichess.richieste.clear()
    lichess_attesa_svizzera.riepilogo(torneo)
    uscita = capsys.readouterr().out
    assert uscita.count("Turno ?: ") == 3 and "non hai giocato" not in uscita
    assert not any("ongoing" in richiesta for richiesta in lichess.richieste)


def test_i_turni_non_giocati_dai_punti_che_avanzano():
    def motivi(mancanti, avanzano, **saltati):
        torneo = _finito()
        torneo.saltati = {int(turno[1:]): motivo for turno, motivo in saltati.items()}
        return lichess_attesa_svizzera._perche_non_giocati(torneo, mancanti, avanzano)

    assert motivi([1], 0.5) == {1: "late"} and motivi([1], 1) == {1: "bye"} and motivi([4], 1) == {4: "bye"}
    assert motivi([1, 4], 1.5) == {1: "late", 4: "bye"} and motivi([2, 4], 2) == {2: "bye", 4: "bye"}
    # Un punto e due turni: quale dei due e' il riposo non si sa.
    assert motivi([2, 4], 1) == {} and motivi([2, 4], 1, t4="bye") == {4: "bye"} and motivi([3], 0) == {}


def test_il_riepilogo_senza_elo_e_senza_rete(lichess, capsys):
    torneo = _finito(rated=False)
    lichess.mie = [_mia_partita("g5", variazione=5, vince=True)]
    torneo.giocate = {5: "g5"}
    lichess.classifica = _classifica(points=1)
    lichess_attesa_svizzera.riepilogo(torneo)
    uscita = capsys.readouterr().out
    assert "Elo: " not in uscita and "Turno 1: non hai giocato." in uscita
    # Senza la classifica finale non si dicono il posto e i punti di prima.
    lichess.muto = True
    assert torneo.mia is not None
    lichess_attesa_svizzera.riepilogo(torneo)
    assert capsys.readouterr().out.splitlines() == [
        "Leggo i risultati del torneo, aspetta qualche secondo.",
        "Il torneo e' finito.",
        "La classifica finale non e' arrivata. senza rete",
        "I tuoi turni non sono arrivati. senza rete",
    ]


def test_il_riepilogo_aspetta_i_punti_ricalcolati(lichess, monkeypatch, capsys):
    """Lichess dice finito prima di aver ricalcolato: si riprova finche' ci
    sono almeno i punti delle proprie partite."""
    torneo = _finito(rated=False)
    torneo.giocate = {4: "g4", 5: "g5"}
    lichess.mie = [_mia_partita("g4", vince=True), _mia_partita("g5", vince=True)]
    lichess.classifica = _classifica(points=1)
    attese = []

    def sleep(secondi):
        attese.append(secondi)
        if len(attese) == 2:
            lichess.classifica = _classifica(3, points=2)

    monkeypatch.setattr(lichess_attesa_svizzera.time, "sleep", sleep)
    lichess_attesa_svizzera.riepilogo(torneo)
    assert len(attese) == 2 and "posto 3 di 7, 2 punti su 5" in capsys.readouterr().out


def test_il_turno_interrotto_da_chi_organizza(lichess, capsys):
    torneo = _finito(rated=False, round=3, nbRounds=3)
    lichess.mie = [_mia_partita("g1", vince=True)]
    lichess.classifica = _classifica(points=1)
    torneo.giocate = {1: "g1", 3: "g3"}
    lichess_attesa_svizzera.riepilogo(torneo)
    uscita = capsys.readouterr().out
    assert "Turno 2: non hai giocato." in uscita
    assert "Turno 3: il torneo e' stato chiuso prima della fine della tua partita, che non conta." in uscita


def test_le_domande_rimandate_partita_per_partita(monkeypatch, capsys):
    """La decisione 3 del 22 dicembre 2026: tempi e resoconto a torneo
    finito, e i tempi nel PGN gia' salvato, non in uno nuovo."""
    from orologic_modules import lichess_board

    fatte, riscritte, domande = [], [], []

    def domande_di_fine_partita(stato, token, username):
        fatte.append(stato.nome)
        stato.save_clock_times = stato.nome == "seconda"

    monkeypatch.setattr(lichess_board, "domande_di_fine_partita", domande_di_fine_partita)
    monkeypatch.setattr(lichess_board, "riscrivi_coi_tempi", lambda stato: riscritte.append(stato.nome))
    risposte = [True, False]
    monkeypatch.setattr(lichess_attesa_svizzera, "enter_escape", lambda domanda: domande.append(domanda) or risposte.pop(0))
    partite = {n: types.SimpleNamespace(nome=nome, white_player="Prova (1645)", black_player="Rossi (1500)") for n, nome in ((4, "seconda"), (2, "prima"))}
    lichess_attesa_svizzera.rivedi(partite, "token", "Prova")
    assert fatte == ["prima", "seconda"] and riscritte == ["seconda"]
    assert "Turno 2: Prova (1645) contro Rossi (1500)." in capsys.readouterr().out
    assert domande == ["\rVuoi i tempi e il resoconto delle tue 2 partite? (INVIO per si', ESC per no)\r"]
    lichess_attesa_svizzera.rivedi({2: partite[2]}, "token", "Prova")
    assert domande[1].startswith("\rVuoi i tempi e il resoconto della tua partita?") and len(fatte) == 2
    lichess_attesa_svizzera.rivedi({}, "token", "Prova")
    assert len(domande) == 2


def test_riprendi_apre_la_partita_e_resta_nell_attesa(monkeypatch, lichess):
    from orologic_modules import lichess_app, lichess_board

    attese, giocate = [], []
    monkeypatch.setattr(lichess_attesa_svizzera, "attesa", lambda scheda, token, username, db, partita=None: attese.append((scheda["id"], partita)))
    monkeypatch.setattr(lichess_board, "play_game", lambda *argomenti, **opzioni: giocate.append((*argomenti, opzioni)))
    partite = [{"gameId": "g1"}, _abbinata("g3")]
    monkeypatch.setattr(strato, "con_la_plancia", lambda: True)
    lichess_app.riprendi_la_partita("g3", partite, "token", "Prova", {})
    assert attese == [("s1", {"gameId": "g3"})] and not giocate
    # Una partita qualunque si riapre come sempre, e nel terminale anche quella.
    lichess_app.riprendi_la_partita("g1", partite, "token", "Prova", {})
    monkeypatch.setattr(strato, "con_la_plancia", lambda: False)
    lichess_app.riprendi_la_partita("g3", partite, "token", "Prova", {})
    assert giocate == [("g1", "token", "Prova", {"svizzero": None}), ("g3", "token", "Prova", {"svizzero": "s1"})]
    # Se il torneo non si legge la partita si apre lo stesso: l'orologio corre.
    monkeypatch.setattr(strato, "con_la_plancia", lambda: True)
    lichess.muto = True
    lichess_app.riprendi_la_partita("g3", partite, "token", "Prova", {})
    assert len(attese) == 1 and giocate[-1] == ("g3", "token", "Prova", {"svizzero": "s1"})


# Nella finestra.


def test_l_attesa_nell_area_centrale(finestra, lichess, suoni, monkeypatch):
    """Le righe stanno nell'area di Orologic, senza finestre nuove; i tasti
    alla plancia; il cursore resta dov'era quando le righe cambiano; Esc dalla
    plancia chiede se mettersi in pausa."""
    import wx

    monkeypatch.setattr(modello_prompt, "intervallo", lambda: 1)
    monkeypatch.setattr(lichess_eventi, "avvia", lambda *_argomenti: None)
    monkeypatch.setattr(lichess_svizzeri.Acusticator, "play", lambda *_argomenti, **_opzioni: None)
    monkeypatch.setitem(lichess_attesa_svizzera.OGNI_QUANTO, "scheda", 0.2)
    usciti = []

    def nucleo():
        print("Prima dell'attesa.")
        lichess_attesa_svizzera.attesa(_scheda(), "token", "Prova", {})
        usciti.append(True)

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: ("vicini", "5. Prova, mezzo punto, Elo 1645") in finestra.mostrate)
    assert finestra.mostrate[0] == ("torneo", "Classical 30+0, turno 3 di 5")
    assert finestra.mostrate[-1] == ("prompt", "Turno 3 di 5, 4 partite in corso")
    assert "c: tutta la classifica, o solo i tuoi vicini" in [testo for _livello, testo in rami_della_plancia(finestra)]
    # Lo spazio non apre la scacchiera: qui non c'e'.
    assert not finestra.si_apre_la_scacchiera()
    # Il cursore sul proprio posto: le righe sopra cambiano di numero, e lui
    # resta sull'informazione che si leggeva.
    finestra._vai(finestra.mostrate.index(("posto", "Posto 5 di 7, mezzo punto")), 3)
    lichess.partite = [_partita()]
    lichess.scheda = _scheda(nbOngoing=1)
    assert pompa(lambda: any(riga.startswith("Ultima: Rossi") for _sezione, riga in finestra.mostrate))
    assert finestra._riga_e_colonna() == (finestra.mostrate.index(("posto", "Posto 5 di 7, mezzo punto")), 3)
    # La voce ha detto lo stato una volta, e non a ogni aggiornamento.
    assert sum("4 partite in corso" in testo for testo in finestra.sintesi.testi()) == 1
    lichess.scheda = _scheda(nbOngoing=0, nextRound={"at": _iso(datetime.datetime.now(tz=datetime.UTC).timestamp() + 240), "in": 240})
    assert pompa(lambda: any(testo.startswith("Turno 4 fra 0") for testo in finestra.sintesi.testi()))
    # Quello che l'attesa dice da se' si accoda, anche dopo un tasto.
    finestra.faccia.premi("x")
    pompa(lambda: False, 0.5)
    lichess.scheda = _scheda(round=4)
    assert pompa(lambda: any(testo.startswith("Turno 4 di 5") for testo in finestra.sintesi.testi()))
    assert next(interrompi for testo, interrompi in finestra.sintesi.detti if testo.startswith("Turno 4 di 5")) is False
    # Un comando dalla plancia, che cambia la parte bassa dell'area.
    attiva(finestra, "c: tutta la classifica, o solo i tuoi vicini")
    assert pompa(lambda: ("classifica", "1. Giocatore1, 2 punti, spareggio 1.5, Elo 1899") in finestra.mostrate)
    evento = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    evento.SetKeyCode(wx.WXK_ESCAPE)
    finestra._tasto_della_plancia(evento)
    assert pompa(lambda: finestra.attesa.tipo == "sino")
    finestra.faccia.premi("\r")
    assert pompa(lambda: usciti and finestra.fornitore is None)
    testo = finestra.area.GetValue()
    assert "Prima dell'attesa." in testo and "Sei in pausa: i punti restano" in testo
    assert lichess.mandate == [("api/swiss/s1/withdraw", {}, "token")]
