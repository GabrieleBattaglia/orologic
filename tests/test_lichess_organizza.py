# Orologic, prove della creazione di uno svizzero di Lichess (issue 57).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""Tappa 7: i limiti di Lichess, il modulo che gli si manda, i rifiuti detti
in parole, il giro fra modulo, rilettura e invio, e la finestra. La rete non si
tocca."""

import datetime
import itertools
import pathlib
import re

import pytest
import wx
from conftest import pompa

from orologic_modules import (
    config,
    finestra_svizzero,
    lichess_organizza,
    lichess_svizzeri,
    rete,
    strato,
)
from orologic_modules.lichess_organizza import Torneo

ADESSO = datetime.datetime(2026, 12, 24, 17, 10)
DOMANI = datetime.datetime(2026, 12, 25, 21, 0)
# La password d'ingresso di un torneo finto.
PAROLA = {"password": "stella"}
SQUADRA = {"id": "prova", "name": "Squadra di prova", "leaders": [{"id": "capo", "name": "Capo"}]}


def _torneo(**campi):
    return Torneo(**{"inizio": DOMANI, **campi})


# I valori.


def test_l_ora_proposta_lascia_mezz_ora():
    def ora(*parti):
        return lichess_organizza.inizio_proposto(datetime.datetime(2026, 12, *parti))

    assert ora(24, 17, 10) == datetime.datetime(2026, 12, 24, 18, 0)
    assert ora(24, 17, 30) == datetime.datetime(2026, 12, 24, 18, 0)
    assert ora(24, 17, 31) == datetime.datetime(2026, 12, 24, 19, 0)
    # Dopo le ventitre' e mezza si passa a domani.
    assert ora(24, 23, 40) == datetime.datetime(2026, 12, 25, 1, 0)


def test_i_giorni_come_in_tornello():
    giorni = lichess_organizza.giorni_proposti(datetime.date(2026, 12, 24))
    assert len(giorni) == 31 and giorni[0] == datetime.date(2026, 12, 24) and giorni[-1] == datetime.date(2027, 1, 23)
    assert lichess_organizza.nome_del_giorno(giorni[0]).lower() == "giovedì 24 dicembre 2026"


def test_i_valori_sono_quelli_di_lichess():
    """Dal sorgente di Lichess: un numero fuori da questi elenchi viene
    rifiutato. La specifica delle API non nomina 35 e 45 minuti, che il
    modulo di Lichess ha."""
    assert lichess_organizza.TEMPI == (
        0, 15, 30, 45, 60, 90, 120, 180, 240, 300, 360, 420, 480, 600, 900, 1200, 1500, 1800, 2100, 2400, 2700, 3000, 3600,
        4200, 4800, 5400, 6000, 6600, 7200, 7800, 8400, 9000, 9600, 10200, 10800,
    )
    # I turni a mano, 99999999, restano al sito.
    assert lichess_organizza.INTERVALLI == (-1, 5, 10, 20, 30, 45, 60, 120, 180, 300, 600, 900, 1200, 1800, 2700, 3600, 86400, 172800, 604800)
    assert (0, *range(1000, 2601, 100)) == lichess_organizza.ELO_MINIMI and (0, *range(800, 2201, 100)) == lichess_organizza.ELO_MASSIMI
    assert lichess_organizza.PARTITE == (0, 5, 10, 15, 20, 30, 40, 50, 75, 100, 150, 200)
    assert lichess_organizza.ETA == (0, 1, 3, 7, 14, 30, 60, 90, 180, 365, 730)
    assert (lichess_organizza.TURNI_MINIMI, lichess_organizza.TURNI_MASSIMI, lichess_organizza.INCREMENTO_MASSIMO) == (3, 100, 120)
    assert set(lichess_organizza.VARIANTI) == {
        "standard", "chess960", "crazyhouse", "antichess", "atomic", "horde", "kingOfTheHill", "racingKings", "threeCheck",
    }


@pytest.mark.parametrize(
    ("secondi", "nome"),
    [(-1, "automatico"), (45, "45 secondi"), (300, "5 minuti"), (3600, "1 ora"), (86400, "1 giorno"), (604800, "7 giorni")],
)
def test_i_nomi_degli_intervalli(secondi, nome):
    assert lichess_organizza.nome_dell_intervallo(secondi) == nome


@pytest.mark.parametrize(
    ("tempo", "incremento", "secondi"),
    [(15, 0, 5), (60, 0, 10), (180, 0, 20), (300, 0, 30), (480, 0, 60), (600, 5, 60), (900, 10, 60), (1500, 0, 300), (1800, 0, 300)],
)
def test_l_intervallo_automatico_e_quello_di_lichess(tempo, incremento, secondi):
    assert lichess_organizza.intervallo_automatico(_torneo(tempo=tempo, incremento=incremento)) == secondi


# I controlli.


def test_il_torneo_di_partenza_va_bene():
    assert lichess_organizza.controlla(Torneo()) == (None, None)
    partenza = Torneo()
    assert (partenza.tempo, partenza.incremento, partenza.turni, partenza.valido, partenza.gioca_le_tue) == (1800, 0, 5, True, False)


@pytest.mark.parametrize("nome", ["", "Ok", "Svizzero di Natale 2026", "Coppa: 1ª serata, l'inizio", "Перший турнір", "x" * 30])
def test_i_nomi_buoni(nome):
    assert lichess_organizza.controlla(_torneo(nome=nome), ADESSO) == (None, None)


@pytest.mark.parametrize(
    ("nome", "pezzo"),
    [("x", "2 a 30"), ("x" * 31, "ne ha 31"), ("Natale!", "!"), ("Uno/due (tre)", "/ ( )"), ("Torneo ♞", "♞"), ("Il mio LiChess", "Lichess")],
)
def test_i_nomi_sbagliati(nome, pezzo):
    campo, motivo = lichess_organizza.controlla(_torneo(nome=nome), ADESSO)
    assert campo == "nome" and pezzo in motivo


@pytest.mark.parametrize(
    ("campi", "campo"),
    [
        ({"tempo": 0, "incremento": 0}, "tempo"),
        ({"inizio": ADESSO}, "inizio"),
        ({"inizio": ADESSO - datetime.timedelta(minutes=5)}, "inizio"),
        ({"variante": "atomic", "tempo": 15}, "valido"),
        ({"variante": "chess960", "tempo": 0, "incremento": 1}, "valido"),
        ({"elo_minimo": 1500, "elo_massimo": 1500}, "elo_minimo"),
        ({"elo_minimo": 2000, "elo_massimo": 1500}, "elo_minimo"),
    ],
)
def test_le_combinazioni_che_lichess_rifiuta(campi, campo):
    trovato, motivo = lichess_organizza.controlla(_torneo(**campi), ADESSO)
    assert trovato == campo and motivo


@pytest.mark.parametrize(
    "campi",
    [
        {"tempo": 0, "incremento": 1},
        {"tempo": 15, "incremento": 0},
        {"variante": "atomic", "tempo": 15, "valido": False},
        {"variante": "atomic", "tempo": 30},
        {"variante": "atomic", "tempo": 15, "incremento": 1},
        {"variante": "atomic", "tempo": 0, "incremento": 2},
        {"elo_minimo": 1400, "elo_massimo": 1500},
        {"elo_minimo": 2600},
        {"elo_massimo": 800},
    ],
)
def test_le_combinazioni_che_lichess_accetta(campi):
    """Gabriele, 24 dicembre 2026: la massima flessibilita', qualsiasi valore
    in qualsiasi combinazione. Si ferma solo quello che Lichess rifiuta."""
    assert lichess_organizza.controlla(_torneo(**campi), ADESSO) == (None, None)


def test_ogni_combinazione_degli_elenchi_passa():
    """Senza varianti e coi limiti in ordine, nessuna scelta ne esclude
    un'altra."""
    for tempo, incremento, turni, intervallo in itertools.product(lichess_organizza.TEMPI[1:], (0, 7, 120), (3, 100), lichess_organizza.INTERVALLI):
        assert lichess_organizza.controlla(_torneo(tempo=tempo, incremento=incremento, turni=turni, intervallo=intervallo), ADESSO) == (None, None)


# Il modulo e la rilettura.


def test_il_modulo_minimo():
    assert lichess_organizza.modulo(_torneo()) == {
        "clock.limit": 1800,
        "clock.increment": 0,
        "nbRounds": 5,
        "startsAt": int(DOMANI.timestamp() * 1000),
        "roundInterval": -1,
        "variant": "standard",
        "rated": "true",
    }


def test_l_ora_locale_diventa_quella_di_lichess():
    """I millisecondi dall'epoca: letti nell'ora di questo computer ridanno
    l'ora scelta, d'inverno e d'estate."""
    for inizio in (DOMANI, datetime.datetime(2027, 7, 1, 21, 5)):
        millisecondi = lichess_organizza.modulo(_torneo(inizio=inizio))["startsAt"]
        assert datetime.datetime.fromtimestamp(millisecondi / 1000) == inizio


def test_il_modulo_intero():
    modulo = lichess_organizza.modulo(
        _torneo(
            nome="Natale", valido=False, variante="chess960", elo_minimo=1200, elo_massimo=2000, partite=20,
            eta=30, solo_titolati=True, gioca_le_tue=True, descrizione="Prima riga\nseconda", **PAROLA,
        )
    )
    assert {campo: modulo[campo] for campo in modulo if campo not in ("startsAt", "clock.limit", "clock.increment", "nbRounds", "roundInterval")} == {
        "name": "Natale",
        "variant": "chess960",
        "rated": "false",
        "password": "stella",
        "description": "Prima riga\nseconda",
        "conditions.minRating.rating": 1200,
        "conditions.maxRating.rating": 2000,
        "conditions.nbRatedGame.nb": 20,
        "conditions.accountAge": 30,
        "conditions.titled": "true",
        "conditions.playYourGames": "true",
    }


def test_ogni_campo_del_modulo_ha_il_suo_posto():
    """Ogni campo che si manda, se Lichess lo rifiuta, riporta a un controllo."""
    tutto = _torneo(
        nome="Natale", elo_minimo=1200, elo_massimo=2000, partite=20, eta=7, solo_titolati=True, gioca_le_tue=True, descrizione="b", **PAROLA
    )
    assert set(lichess_organizza.modulo(tutto)) <= set(lichess_organizza.CAMPI_DI_LICHESS)
    assert set(lichess_organizza.CAMPI_DI_LICHESS.values()) <= set(lichess_organizza.nomi_dei_campi())


def test_la_rilettura():
    righe = lichess_organizza.righe_del_riepilogo(_torneo(nome="Natale", inizio=datetime.datetime(2031, 1, 2, 21, 5)), SQUADRA)
    assert righe == [
        "Natale",
        "Torneo svizzero della squadra Squadra di prova.",
        "Classico 30+0, 5 turni.",
        "Valido per il punteggio.",
        f"Inizia {config.format_date_italian(datetime.date(2031, 1, 2), include_time=False)} alle 21:05.",
        "Fra un turno e l'altro, automatico: 5 minuti.",
    ]


def test_la_rilettura_dice_tutto():
    torneo = _torneo(
        tempo=180, incremento=2, turni=7, intervallo=86400, valido=False, variante="threeCheck", elo_minimo=1200, elo_massimo=2000,
        partite=20, eta=365, solo_titolati=True, gioca_le_tue=True, descrizione="Si gioca in audioconferenza.", **PAROLA,
    )
    testo = "\n".join(lichess_organizza.righe_del_riepilogo(torneo, SQUADRA))
    for pezzo in (
        "Il nome lo sceglie Lichess.", "Blitz 3+2, 7 turni.", "Variante: Three-check.", "Amichevole.", "Fra un turno e l'altro: 1 giorno.",
        "Elo minimo: 1200.", "Elo massimo: 2000.", "Partite classificate richieste: 20.", "Eta' minima dell'account: 365 giorni.",
        "Si iscrivono solo i giocatori con un titolo.", "Si iscrive solo chi ha giocato il suo ultimo svizzero.",
        "Password per iscriversi: stella", "Descrizione: Si gioca in audioconferenza.", "con questa cadenza su Orologic non si gioca",
    ):
        assert pezzo in testo, pezzo


def test_la_rilettura_dice_il_giorno_anche_oggi():
    """Un giorno scelto per sbaglio si deve sentire: per oggi le altre frasi
    di Orolichess dicono soltanto l'ora."""
    oggi = datetime.datetime.now().replace(hour=23, minute=55)
    righe = lichess_organizza.righe_del_riepilogo(_torneo(inizio=oggi), SQUADRA)
    assert f"Inizia {config.format_date_italian(oggi, include_time=False)} alle 23:55." in righe


@pytest.mark.parametrize(("tempo", "incremento", "si_gioca"), [(480, 0, True), (300, 5, True), (420, 0, False), (300, 4, False)])
def test_l_avviso_delle_cadenze_che_non_si_giocano(tempo, incremento, si_gioca):
    righe = lichess_organizza.righe_del_riepilogo(_torneo(tempo=tempo, incremento=incremento), SQUADRA)
    assert ("Attenzione" in righe[-1]) != si_gioca


# I rifiuti.


@pytest.mark.parametrize(
    ("chiave", "campo", "pezzo"),
    [
        ("name", "nome", "Nome del torneo, vuoto per un nome scelto da Lichess: motivo di Lichess"),
        ("startsAt", "inizio", "L'inizio deve essere nel futuro."),
        ("clock", "tempo", "Tempo di riflessione"),
        ("conditions.maxRating.rating", "elo_massimo", "Elo massimo"),
        ("conditions", "elo_minimo", "Elo minimo"),
    ],
)
def test_il_rifiuto_di_un_campo(chiave, campo, pezzo):
    errore = rete.ErroreDiRete("Lichess ha rifiutato la richiesta", 400, f"{chiave}: motivo di Lichess", {chiave: "motivo di Lichess"})
    trovato, frase = lichess_organizza.spiega_il_rifiuto(errore)
    assert trovato == campo and pezzo in frase


def test_gli_altri_rifiuti():
    spiega = lichess_organizza.spiega_il_rifiuto
    # Il rifiuto di tutto il modulo Lichess lo chiama global (CtrlErrors).
    insieme = rete.ErroreDiRete("Lichess ha rifiutato la richiesta: global: 15s and 0+1", 400, "global: 15s and 0+1", {"global": "15s and 0+1"})
    assert spiega(insieme) == ("valido", "Lichess non accetta il campo Vale per l'Elo: 15s and 0+1")
    # Un campo che qui non c'e': la frase resta quella della rete.
    ignoto = rete.ErroreDiRete("Lichess ha rifiutato la richiesta: chatFor: no", 400, "chatFor: no", {"chatFor": "no"})
    assert spiega(ignoto) == (None, "Lichess ha rifiutato la richiesta: chatFor: no")
    guida = rete.ErroreDiRete("Lichess ha rifiutato la richiesta", 404, "You're not a leader of that team")
    assert spiega(guida) == (None, "Per creare tornei devi guidare la squadra e avere il permesso dei tornei.")
    freno = rete.ErroreDiRete("Lichess sta limitando le richieste.", 429)
    assert "dodici tornei nuovi al giorno" in spiega(freno)[1]
    assert "tournament:write" in spiega(rete.ErroreDiRete("respinto", 403))[1]


# L'invio e il giro.


class Lichess:
    """Lichess finto: risponde coi valori in coda, e si segna le richieste."""

    def __init__(self):
        self.risposte = [({"id": "AbCdEfGh"}, None)]
        self.richieste = []

    def leggi_json(self, url, token=None, metodo="GET", dati=None, timeout=None):
        self.richieste.append((metodo, url, token, dict(dati or {})))
        return self.risposte.pop(0)


@pytest.fixture
def giro(monkeypatch):
    """Il giro della voce crea coi pezzi finti: i moduli restituiti dalla
    finestra, le risposte alle domande, e quello che si vede e si sente."""

    class Giro:
        def __init__(self):
            self.lichess = Lichess()
            self.moduli = []
            self.aperti = []
            self.domande = []
            self.risposte = []
            self.suoni = []
            self.schede = []
            self.svuotate = 0

        def svuota(self):
            self.svuotate += 1

        def modulo(self, torneo, campo=None):
            self.aperti.append((torneo, campo))
            risposta = self.moduli.pop(0)
            return torneo if risposta == "com'e'" else risposta

        def conferma(self, prompt):
            self.domande.append(prompt)
            # Ogni domanda butta prima i tasti rimasti.
            assert self.svuotate == len(self.domande)
            return self.risposte.pop(0)

        def crea(self):
            lichess_organizza.crea_un_torneo(SQUADRA, {}, "gettone", "Capo")

    giro = Giro()
    monkeypatch.setattr(rete, "leggi_json", giro.lichess.leggi_json)
    monkeypatch.setattr(rete, "manca_il_permesso", lambda _token, _permesso: None)
    monkeypatch.setattr(strato, "svuota_tastiera", giro.svuota)
    monkeypatch.setattr(strato, "modulo_dello_svizzero", giro.modulo)
    monkeypatch.setattr(lichess_organizza, "enter_escape", giro.conferma)
    monkeypatch.setattr(lichess_svizzeri, "scheda", lambda *argomenti: giro.schede.append(argomenti))
    muto = type("Muto", (), {"__call__": lambda *_a, **_o: giro.suoni.append("rifiuto"), "play": staticmethod(lambda nome, **_o: giro.suoni.append(nome))})
    monkeypatch.setattr(lichess_organizza, "Acusticator", muto())
    monkeypatch.setattr(lichess_svizzeri, "Acusticator", muto())
    return giro


def _fra_un_giorno(**campi):
    return Torneo(inizio=datetime.datetime.now() + datetime.timedelta(days=1), **campi)


def test_il_torneo_si_crea_e_si_apre_la_sua_scheda(giro, capsys):
    torneo = _fra_un_giorno(nome="Natale")
    giro.moduli, giro.risposte = [torneo], [True]
    giro.crea()
    assert giro.lichess.richieste == [("POST", "https://lichess.org/api/swiss/new/prova", "gettone", lichess_organizza.modulo(torneo))]
    assert giro.schede == [("AbCdEfGh", {}, SQUADRA, "gettone", "Capo")]
    assert giro.suoni == ["orologic_svizzero_creato"]
    uscita = capsys.readouterr().out
    # Prima la rilettura, poi l'esito.
    assert uscita.index("Natale") < uscita.index("Torneo creato.")


def test_chi_rinuncia_al_modulo_non_manda_niente(giro):
    giro.moduli = [None]
    giro.crea()
    assert giro.lichess.richieste == [] and giro.domande == [] and giro.schede == []


def test_dalla_rilettura_si_torna_al_modulo_coi_dati(giro):
    torneo = _fra_un_giorno(nome="Natale")
    giro.moduli, giro.risposte = [torneo, None], [False]
    giro.crea()
    assert giro.aperti[1] == (torneo, None) and giro.lichess.richieste == []


def test_dopo_un_rifiuto_il_modulo_si_riapre_sul_campo(giro, capsys):
    torneo = _fra_un_giorno(nome="Natale")
    giro.moduli, giro.risposte = [torneo, "com'e'"], [True, True, True]
    rifiuto = rete.ErroreDiRete("Lichess ha rifiutato la richiesta", 400, "name: no", {"name": "no"})
    giro.lichess.risposte.insert(0, (None, rifiuto))
    giro.crea()
    assert giro.aperti[1] == (torneo, "nome")
    assert len(giro.lichess.richieste) == 2 and len(giro.schede) == 1
    assert giro.suoni == ["rifiuto", "orologic_svizzero_creato"]
    assert "Torneo non creato. Lichess non accetta il campo Nome del torneo" in capsys.readouterr().out


def test_dopo_un_rifiuto_si_puo_smettere(giro):
    giro.moduli, giro.risposte = [_fra_un_giorno()], [True, False]
    giro.lichess.risposte = [(None, rete.ErroreDiRete("no", 404, "You're not a leader of that team"))]
    giro.crea()
    assert len(giro.aperti) == 1 and giro.schede == []


def test_l_ora_passata_mentre_si_rilegge(giro, capsys):
    """Fra il modulo e la conferma l'inizio puo' essere passato: non si manda
    niente, e il modulo si riapre sull'ora."""
    vecchio = Torneo(inizio=datetime.datetime.now() - datetime.timedelta(minutes=1))
    giro.moduli, giro.risposte = [vecchio, None], [True, True]
    giro.crea()
    assert giro.lichess.richieste == [] and giro.aperti[1] == (vecchio, "inizio")
    assert "Torneo non creato. L'inizio deve essere nel futuro." in capsys.readouterr().out


@pytest.mark.parametrize(
    "risposta",
    [(None, "Nessuna risposta entro 15 secondi."), (None, rete.ErroreDiRete("problema momentaneo", 502)), ({}, None)],
)
def test_quando_non_si_sa_se_il_torneo_c_e(giro, capsys, risposta):
    """La risposta che si perde: rifare la richiesta alla cieca creerebbe un
    secondo torneo."""
    giro.moduli, giro.risposte = [_fra_un_giorno()], [True, False]
    giro.lichess.risposte = [risposta]
    giro.crea()
    uscita = capsys.readouterr().out
    assert "prima di riprovare guarda fra i tornei in arrivo della squadra" in uscita
    # E non si dice che non c'e'.
    assert "Torneo non creato" not in uscita


def test_quando_la_richiesta_non_e_partita_il_dubbio_non_c_e(giro, capsys):
    giro.moduli, giro.risposte = [_fra_un_giorno()], [True, False]
    giro.lichess.risposte = [(None, rete.ErroreDiRete("Server non raggiungibile.", non_partita=True))]
    giro.crea()
    uscita = capsys.readouterr().out
    assert "Torneo non creato. Server non raggiungibile." in uscita and "prima di riprovare guarda" not in uscita


def test_senza_il_permesso_il_modulo_non_si_apre(giro, capsys, monkeypatch):
    monkeypatch.setattr(rete, "manca_il_permesso", lambda _token, permesso: f"manca {permesso}")
    giro.crea()
    assert giro.aperti == [] and capsys.readouterr().out.strip() == "manca tournament:write"


# La finestra.


@pytest.fixture
def aperta(app, monkeypatch):
    """La finestra aperta senza ShowModal, sul desktop nascosto."""
    aperte = []
    suoni = []
    monkeypatch.setattr(finestra_svizzero, "suona", suoni.append)

    def apri(torneo=None, campo=None):
        avvisi, chiusure = [], []
        dialogo = finestra_svizzero.FinestraSvizzero(None, torneo or Torneo(), lambda _genitore, testo: avvisi.append(testo), campo)
        dialogo.EndModal = chiusure.append
        aperte.append(dialogo)
        dialogo.Show()
        pompa(lambda: False, 0.05)
        return dialogo, avvisi, chiusure, suoni

    yield apri
    for dialogo in reversed(aperte):
        dialogo.Destroy()
    pompa(lambda: False, 0.05)


PIENO = {
    "nome": "Natale", "tempo": 900, "incremento": 10, "turni": 9, "intervallo": 172800, "variante": "chess960", "valido": False,
    "elo_minimo": 1200, "elo_massimo": 2000, "partite": 20, "eta": 730, "solo_titolati": True, "gioca_le_tue": True, "descrizione": "Prima riga\nseconda", **PAROLA,
}


def test_la_finestra_restituisce_i_dati_che_ha_ricevuto(aperta):
    """Dopo un rifiuto il modulo si riapre: nessun campo si perde."""
    inizio = (datetime.datetime.now() + datetime.timedelta(days=30)).replace(hour=21, minute=35, second=0, microsecond=0)
    torneo = Torneo(inizio=inizio, **PIENO)
    dialogo, avvisi, chiusure, suoni = aperta(torneo)
    assert dialogo.dati() == torneo
    dialogo.conferma()
    assert dialogo.esito == torneo and chiusure == [wx.ID_OK] and avvisi == [] and suoni == []


def test_ogni_controllo_ha_la_sua_etichetta(aperta):
    """Il testo subito prima del controllo, da cui NVDA prende il nome; le
    caselle e i giorni ce l'hanno loro."""
    dialogo, *_resto = aperta()
    nomi = lichess_organizza.nomi_dei_campi()
    for campo, controllo in dialogo.campi.items():
        assert controllo.GetName() == nomi[campo]
        if isinstance(controllo, wx.CheckBox):
            assert controllo.GetLabel() == nomi[campo]
            continue
        fratelli = list(controllo.GetParent().GetChildren())
        prima = fratelli[fratelli.index(controllo) - 1]
        assert isinstance(prima, wx.StaticText) and prima.GetLabel() == nomi[campo], campo
    riquadro = dialogo.pulsanti_dei_giorni[0].GetParent()
    assert isinstance(riquadro, wx.StaticBox) and riquadro.GetLabel() == "Giorno d'inizio"
    assert dialogo.campi["elo_minimo"].GetParent().GetLabel() == "Condizioni per iscriversi"


def test_l_ordine_del_tab(aperta):
    dialogo, *_resto = aperta()
    assert list(dialogo.campi) == [
        "nome", "tempo", "incremento", "turni", "intervallo", "ora", "minuti", "variante", "valido",
        "elo_minimo", "elo_massimo", "partite", "eta", "solo_titolati", "gioca_le_tue", "password", "descrizione",
    ]
    fratelli = list(dialogo.pannello.GetChildren())
    giorni = dialogo.pulsanti_dei_giorni[0].GetParent()
    assert fratelli.index(dialogo.campi["intervallo"]) < fratelli.index(giorni) < fratelli.index(dialogo.campi["ora"])
    assert dialogo.GetDefaultItem() is dialogo.pulsante_crea or dialogo.pannello.GetDefaultItem() is dialogo.pulsante_crea


def test_i_giorni_e_le_ore(aperta):
    dialogo, *_resto = aperta()
    assert len(dialogo.pulsanti_dei_giorni) == 31 and sum(p.GetValue() for p in dialogo.pulsanti_dei_giorni) == 1
    assert dialogo.campi["ora"].GetStrings() == [f"{n:02d}" for n in range(24)]
    assert dialogo.campi["minuti"].GetStrings() == [f"{n:02d}" for n in range(0, 60, 5)]
    dialogo.pulsanti_dei_giorni[3].SetValue(True)
    dialogo.campi["ora"].SetStringSelection("08")
    dialogo.campi["minuti"].SetStringSelection("55")
    inizio = dialogo.dati().inizio
    assert inizio.date() == dialogo.giorni[3] and (inizio.hour, inizio.minute) == (8, 55)


def test_un_giorno_che_non_si_propone_piu(aperta, monkeypatch):
    """Il modulo riaperto dopo mezzanotte: la stessa ora di oggi sposterebbe
    il torneo di quasi un giorno, e si riparte dall'inizio proposto."""
    domani = datetime.datetime.combine(datetime.datetime.now().date() + datetime.timedelta(days=1), datetime.time(1, 0))
    monkeypatch.setattr(lichess_organizza, "inizio_proposto", lambda: domani)
    dialogo, *_resto = aperta(Torneo(inizio=datetime.datetime(2020, 1, 1, 23, 55)))
    assert dialogo.dati().inizio == domani


def _freccia(pulsanti, da, avanti, monkeypatch, dal_tab=False):
    """La freccia come la manda wx, dal riquadro, col fuoco sulla voce da."""
    fuochi = []
    monkeypatch.setattr(wx.Window, "FindFocus", lambda: pulsanti[da])
    monkeypatch.setattr(wx.RadioButton, "SetFocus", lambda self: fuochi.append(pulsanti.index(self)))
    evento = wx.NavigationKeyEvent()
    evento.SetDirection(avanti)
    evento.SetFromTab(dal_tab)
    evento.SetEventObject(pulsanti[da].GetParent())
    pulsanti[da].GetParent().ProcessEvent(evento)
    return fuochi


def test_le_frecce_girano_fra_i_giorni(aperta, monkeypatch):
    dialogo, *_resto = aperta()
    giorni = dialogo.pulsanti_dei_giorni
    assert _freccia(giorni, 0, False, monkeypatch) == [30] and giorni[30].GetValue()
    assert _freccia(giorni, 30, True, monkeypatch) == [0] and giorni[0].GetValue()
    assert _freccia(giorni, 4, True, monkeypatch) == [5] and giorni[5].GetValue()
    # Il tabulatore prosegue per la sua strada.
    assert _freccia(giorni, 5, True, monkeypatch, dal_tab=True) == [] and giorni[5].GetValue()


def _col_fuoco(monkeypatch, dialogo):
    """I campi che ricevono il fuoco, nell'ordine."""
    fuochi = []
    for campo, controllo in dialogo.campi.items():
        monkeypatch.setattr(controllo, "SetFocus", lambda campo=campo: fuochi.append(campo))
    return fuochi


def _premi_crea(dialogo):
    dialogo.pulsante_crea.GetEventHandler().ProcessEvent(wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_OK))


def test_un_valore_che_non_va_si_dice_e_il_fuoco_ci_torna(aperta, monkeypatch):
    dialogo, avvisi, chiusure, suoni = aperta()
    fuochi = _col_fuoco(monkeypatch, dialogo)
    dialogo.campi["nome"].SetValue("Natale!")
    _premi_crea(dialogo)
    dialogo.campi["nome"].SetValue("  Natale ")
    dialogo.pulsanti_dei_giorni[1].SetValue(True)
    dialogo.campi["elo_minimo"].SetStringSelection("2000")
    dialogo.campi["elo_massimo"].SetStringSelection("1500")
    dialogo.conferma()
    assert fuochi == ["nome", "elo_minimo"] and suoni == ["no", "no"] and len(avvisi) == 2
    assert dialogo.esito is None and chiusure == []
    dialogo.campi["elo_massimo"].SetSelection(0)
    _premi_crea(dialogo)
    assert dialogo.esito.nome == "Natale" and chiusure == [wx.ID_OK]


class NumeroScritto:
    """Un campo numerico con dentro un testo che i suoi limiti non vogliono,
    prima che wx lo corregga."""

    def __init__(self, vero, testo):
        self.vero, self.testo = vero, testo

    def GetTextValue(self):
        return self.testo

    def __getattr__(self, nome):
        return getattr(self.vero, nome)


@pytest.mark.parametrize(("campo", "testo", "limiti"), [("turni", "200", "da 3 a 100"), ("turni", "2", "da 3 a 100"), ("turni", "", "da 3 a 100"), ("incremento", "121", "da 0 a 120")])
def test_un_numero_fuori_dai_limiti_non_si_cambia_in_silenzio(aperta, monkeypatch, campo, testo, limiti):
    dialogo, avvisi, chiusure, _suoni = aperta()
    fuochi = _col_fuoco(monkeypatch, dialogo)
    dialogo.campi[campo] = NumeroScritto(dialogo.campi[campo], testo)
    _premi_crea(dialogo)
    assert limiti in avvisi[0] and chiusure == [] and dialogo.esito is None
    assert fuochi == [campo]


def test_un_numero_giusto_scritto_a_mano_passa(aperta):
    dialogo, avvisi, chiusure, _suoni = aperta(_fra_un_giorno())
    dialogo.campi["turni"].SetValue("09")
    _premi_crea(dialogo)
    assert avvisi == [] and chiusure == [wx.ID_OK] and dialogo.esito.turni == 9


def test_un_inizio_passato_porta_all_ora(aperta, monkeypatch):
    dialogo, avvisi, _chiusure, _suoni = aperta()
    fuochi = _col_fuoco(monkeypatch, dialogo)
    monkeypatch.setattr(lichess_organizza, "controlla", lambda _torneo: ("inizio", "L'inizio deve essere nel futuro."))
    dialogo.conferma()
    assert fuochi == ["ora"] and avvisi == ["L'inizio deve essere nel futuro."]


def _invio(dialogo):
    evento = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    evento.SetKeyCode(wx.WXK_RETURN)
    evento.Skip(False)
    dialogo.GetEventHandler().ProcessEvent(evento)
    return evento.GetSkipped()


def test_l_invio_tenuto_giu_non_preme_crea(aperta, monkeypatch):
    dialogo, *_resto = aperta()
    monkeypatch.setattr(wx.Window, "FindFocus", lambda: dialogo.campi["nome"])
    dialogo.guardia.riparti()
    assert not _invio(dialogo)
    # Nella descrizione Invio va a capo, anche ripetuto.
    monkeypatch.setattr(wx.Window, "FindFocus", lambda: dialogo.campi["descrizione"])
    assert _invio(dialogo)
    dialogo.guardia.ultimo -= 10
    monkeypatch.setattr(wx.Window, "FindFocus", lambda: dialogo.campi["nome"])
    assert _invio(dialogo)
    # Subito dopo un altro tasto e' un'altra pressione, e vale.
    assert not _invio(dialogo)
    evento = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    evento.SetKeyCode(wx.WXK_DOWN)
    dialogo.GetEventHandler().ProcessEvent(evento)
    assert _invio(dialogo) and not _invio(dialogo)


def test_dal_nucleo(finestra, monkeypatch):
    """La richiesta del nucleo apre la finestra coi dati e il campo, e riporta
    quello che si e' scritto, o None con Annulla."""
    aperte, esiti, fuochi = [], [], []
    uscite = [wx.ID_OK, wx.ID_CANCEL]
    monkeypatch.setattr(finestra_svizzero.FinestraSvizzero, "_fuoco_sul_campo", lambda _dialogo, campo: fuochi.append(campo))

    def mostra(dialogo):
        aperte.append(dialogo.campi["nome"].GetValue())
        uscita = uscite.pop(0)
        if uscita == wx.ID_OK:
            dialogo.esito = dialogo.dati()
        return uscita

    monkeypatch.setattr(finestra_svizzero.FinestraSvizzero, "ShowModal", mostra)
    torneo = Torneo(nome="Natale")

    def nucleo():
        esiti.append(strato.modulo_dello_svizzero(torneo, "tempo"))
        esiti.append(strato.modulo_dello_svizzero(torneo))

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: len(esiti) == 2)
    assert aperte == ["Natale", "Natale"] and esiti == [torneo, None]
    assert fuochi == ["tempo", "nome"]


def _invio_nell_area(finestra):
    evento = wx.KeyEvent(wx.wxEVT_CHAR)
    evento.SetKeyCode(wx.WXK_RETURN)
    evento.SetUnicodeKey(wx.WXK_RETURN)
    finestra._carattere(evento)


def test_l_invio_del_modulo_non_risponde_alla_conferma(finestra, monkeypatch):
    """L'Invio tenuto giu' su Crea il torneo arrivava alla domanda, e creava
    un torneo vero prima della rilettura."""
    from GBUtils import enter_escape

    def mostra(dialogo):
        dialogo.esito = dialogo.dati()
        return wx.ID_OK

    monkeypatch.setattr(finestra_svizzero.FinestraSvizzero, "ShowModal", mostra)
    esiti = []

    def nucleo():
        strato.modulo_dello_svizzero(Torneo())
        esiti.append(enter_escape("Creo il torneo? "))

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: finestra.attesa.tipo == "sino" and finestra.guardia_del_modulo is not None)
    finestra.guardia_del_modulo.riparti()
    _invio_nell_area(finestra)
    pompa(lambda: False, 0.2)
    assert esiti == [] and finestra.guardia_del_modulo is not None
    # Rilasciato e ripremuto, vale, e la guardia se ne va.
    finestra.guardia_del_modulo.ultimo -= 10
    _invio_nell_area(finestra)
    assert pompa(lambda: esiti == [True]) and finestra.guardia_del_modulo is None


def test_nel_terminale_il_modulo_non_c_e():
    assert strato.FacciaTerminale().modulo_dello_svizzero(Torneo(), None) is None


def test_la_finestra_non_ha_separatori_grafici():
    for modulo in (finestra_svizzero, lichess_organizza):
        assert not re.search(r"[-=_]{4,}", pathlib.Path(modulo.__file__).read_text(encoding="utf-8"))
