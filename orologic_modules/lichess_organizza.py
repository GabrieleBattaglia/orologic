# Orologic, Orolichess: creare un torneo svizzero per una squadra.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""Organizzare uno svizzero di Lichess: valori, controlli, invio.

Issue 57, tappa 7 del piano del 22 dicembre 2026. Uno svizzero si crea per una
squadra che si guida; la squadra si crea soltanto sul sito. Qui non c'e' wx:
il modulo sta in finestra_svizzero, e ci si arriva da lichess_squadre.

I valori sono tutti quelli che Lichess accetta, in ogni combinazione che
accetta (Gabriele, 24 dicembre 2026). Vengono dalla specifica delle API e da
SwissForm, SwissCondition e ConditionForm nel sorgente di Lichess, letti lo
stesso giorno: il tempo, l'intervallo, l'Elo e le partite classificate stanno
in elenchi chiusi, e un numero fuori elenco viene rifiutato. Dove le due fonti
non concordano vale il sorgente: la specifica non nomina 35 e 45 minuti, che
Lichess accetta, ne' le condizioni sui titolati e sull'eta' dell'account. Restano
fuori, per scelta del 22 dicembre 2026, i turni a mano, le coppie vietate, la
lista degli iscritti, la posizione di partenza e la chat: si impostano dal sito.

Un rifiuto di Lichess nomina i campi del suo modulo: si traduce nel campo di
qui, cosi' il modulo si riapre sul punto da correggere, coi dati di prima.
"""

import dataclasses
import datetime
import unicodedata

from GBUtils import Acusticator, enter_escape

from . import config, lichess_svizzeri, lichess_tornei, rete, strato, tempo, varianti
from .config import _

URL_NUOVO = "https://lichess.org/api/swiss/new/{squadra}"
# Le durate sono in secondi, come le vuole Lichess.
TEMPI = (0, 15, 30, 45, 60, 90, *range(120, 481, 60), *range(600, 2701, 300), *range(3000, 10801, 600))
INCREMENTO_MASSIMO = 120
TURNI_MINIMI, TURNI_MASSIMI = 3, 100
AUTOMATICO = -1
UN_GIORNO = 86400
INTERVALLI = (AUTOMATICO, 5, 10, 20, 30, 45, 60, 120, 180, 300, 600, 900, 1200, 1800, 2700, 3600, UN_GIORNO, 2 * UN_GIORNO, 7 * UN_GIORNO)
VARIANTI = ("standard", "chess960", *varianti.CLASSI)
# Zero vuol dire nessun limite, e a Lichess non si manda.
ELO_MINIMI = (0, *range(1000, 2601, 100))
ELO_MASSIMI = (0, *range(800, 2201, 100))
PARTITE = (0, 5, 10, 15, 20, 30, 40, 50, 75, 100, 150, 200)
# L'eta' minima dell'account, in giorni.
ETA = (0, 1, 3, 7, 14, 30, 60, 90, 180, 365, 730)
NOME_MINIMO, NOME_MASSIMO = 2, 30
SEGNI_DEL_NOME = "-:.,;'°ª+"
# Il giorno e l'ora si scelgono come nella programmazione di Tornello
# (Gabriele, 24 dicembre 2026): trentuno giorni da oggi, e i minuti di cinque
# in cinque.
GIORNI_PROPOSTI = 31
PASSO_DEI_MINUTI = 5


def inizio_proposto(adesso=None):
    """La prima ora intera fra almeno mezz'ora: il tempo di dirlo a chi gioca."""
    momento = (adesso or datetime.datetime.now()) + datetime.timedelta(minutes=30)
    intera = momento.replace(minute=0, second=0, microsecond=0)
    return intera if intera == momento else intera + datetime.timedelta(hours=1)


@dataclasses.dataclass
class Torneo:
    """I dati del modulo. Parte dal classico 30+0 di cinque turni, come quelli
    di Lichess Swiss. inizio e' nell'ora di questo computer."""

    nome: str = ""
    tempo: int = 1800
    incremento: int = 0
    turni: int = 5
    intervallo: int = AUTOMATICO
    inizio: datetime.datetime = dataclasses.field(default_factory=inizio_proposto)
    variante: str = "standard"
    valido: bool = True
    elo_minimo: int = 0
    elo_massimo: int = 0
    partite: int = 0
    eta: int = 0
    solo_titolati: bool = False
    gioca_le_tue: bool = False
    password: str = ""
    descrizione: str = ""


def nomi_dei_campi():
    """L'etichetta di ogni campo: la usano il modulo e le frasi dei rifiuti."""
    return {
        "nome": _("Nome del torneo, vuoto per un nome scelto da Lichess"),
        "tempo": _("Tempo di riflessione"),
        "incremento": _("Incremento in secondi"),
        "turni": _("Numero di turni"),
        "intervallo": _("Intervallo fra i turni"),
        "inizio": _("Giorno d'inizio"),
        "ora": _("Ora d'inizio"),
        "minuti": _("Minuti dell'inizio"),
        "variante": _("Variante"),
        "valido": _("Vale per l'Elo"),
        "elo_minimo": _("Elo minimo"),
        "elo_massimo": _("Elo massimo"),
        "partite": _("Partite classificate richieste"),
        "eta": _("Eta' minima dell'account"),
        "solo_titolati": _("Solo giocatori con un titolo"),
        "gioca_le_tue": _("Solo chi ha giocato il suo ultimo svizzero"),
        "password": _("Password per iscriversi, vuota se non serve"),
        "descrizione": _("Descrizione"),
    }


# Le parole delle scelte.


def nome_del_giorno(giorno):
    return config.format_date_italian(giorno, include_time=False)


def giorni_proposti(oggi=None):
    primo = oggi or datetime.datetime.now().date()
    return [primo + datetime.timedelta(days=n) for n in range(GIORNI_PROPOSTI)]


def nome_dell_intervallo(secondi):
    if secondi == AUTOMATICO:
        return _("automatico")
    return _giorni(secondi // UN_GIORNO) if secondi >= UN_GIORNO else tempo.parlato(secondi)


def _giorni(n):
    return _("1 giorno") if n == 1 else _("{n} giorni").format(n=n)


def nome_della_variante(chiave):
    return lichess_tornei._variante({"variant": chiave})[1]


def nome_del_limite(numero):
    """Un Elo o un numero di partite; lo zero e' l'assenza del limite."""
    return str(numero) if numero else _("nessun limite")


def nome_dell_eta(giorni):
    return _giorni(giorni) if giorni else nome_del_limite(0)


# I controlli.


def _come_scheda(torneo):
    """Il torneo nella forma delle schede di Lichess, per chi le legge gia'."""
    return {"clock": {"limit": torneo.tempo, "increment": torneo.incremento}, "variant": torneo.variante}


def _stima(torneo):
    """La durata stimata di una partita, per un giocatore: decide la cadenza."""
    return torneo.tempo + 40 * torneo.incremento


def intervallo_automatico(torneo):
    """I secondi che Lichess mette da se' fra un turno e l'altro."""
    for sotto, secondi in ((30, 5), (180, 10), (300, 20), (480, 30), (1500, 60)):
        if _stima(torneo) < sotto:
            return secondi
    return 300


def puo_valere_per_l_elo(torneo):
    """Con una variante, Lichess non fa valere per l'Elo le partite che durano
    pochi secondi: 15+0 e 0+1."""
    return torneo.variante == "standard" or (torneo.tempo > 0 and _stima(torneo) >= 30) or torneo.incremento > 1


def _il_nome_non_va(nome):
    """Perche' Lichess rifiuterebbe il nome, o None. Vuoto va bene: ne sceglie
    uno lui, di un grande maestro."""
    if not nome:
        return None
    if not NOME_MINIMO <= len(nome) <= NOME_MASSIMO:
        return _("Il nome va da 2 a 30 caratteri: questo ne ha {n}.").format(n=len(nome))
    vietati = [c for c in nome if unicodedata.category(c)[0] not in "LN" and not c.isspace() and c not in SEGNI_DEL_NOME]
    if vietati:
        return _("Nel nome Lichess non accetta questi segni: {segni}").format(segni=" ".join(dict.fromkeys(vietati)))
    if "lichess" in nome.lower():
        return _("Nel nome non puo' esserci la parola Lichess.")
    return None


def controlla(torneo, adesso=None):
    """Quello che Lichess rifiuterebbe, prima di mandarglielo: (campo, frase),
    o (None, None) se va tutto bene."""
    motivo = _il_nome_non_va(torneo.nome)
    if motivo:
        return "nome", motivo
    if not torneo.tempo and not torneo.incremento:
        return "tempo", _("Il tempo e l'incremento non possono essere tutti e due zero.")
    if torneo.inizio <= (adesso or datetime.datetime.now()):
        return "inizio", _("L'inizio deve essere nel futuro.")
    if torneo.valido and not puo_valere_per_l_elo(torneo):
        return "valido", _("Con una variante e un tempo cosi' breve il torneo non puo' valere per l'Elo.")
    if torneo.elo_minimo and torneo.elo_massimo and torneo.elo_minimo >= torneo.elo_massimo:
        return "elo_minimo", _("L'Elo minimo deve essere piu' basso dell'Elo massimo.")
    return None, None


# La rilettura e l'invio.


def righe_del_riepilogo(torneo, squadra):
    """Il torneo in parole, una riga per informazione, da rileggere prima di
    crearlo."""
    righe = [torneo.nome or _("Il nome lo sceglie Lichess.")]
    righe.append(_("Torneo svizzero della squadra {nome}.").format(nome=squadra.get("name") or squadra["id"]))
    scheda = _come_scheda(torneo)
    righe.append(
        _("{cadenza} {orologio}, {turni}.").format(
            cadenza=lichess_tornei._nomi_delle_cadenze()[lichess_tornei.cadenza(scheda)],
            orologio=lichess_tornei._orologio(scheda),
            turni=lichess_svizzeri._turni(torneo.turni),
        )
    )
    if torneo.variante != "standard":
        righe.append(_("Variante: {v}.").format(v=nome_della_variante(torneo.variante)))
    righe.append(_("Valido per il punteggio.") if torneo.valido else _("Amichevole."))
    # Il giorno sempre, anche oggi: e' l'ultima occasione per accorgersi di
    # averne scelto un altro.
    righe.append(_("Inizia {giorno} alle {ora}").format(giorno=nome_del_giorno(torneo.inizio), ora=f"{torneo.inizio:%H:%M}") + ".")
    if torneo.intervallo == AUTOMATICO:
        righe.append(_("Fra un turno e l'altro, automatico: {t}.").format(t=nome_dell_intervallo(intervallo_automatico(torneo))))
    else:
        righe.append(_("Fra un turno e l'altro: {t}.").format(t=nome_dell_intervallo(torneo.intervallo)))
    if torneo.elo_minimo:
        righe.append(_("Elo minimo: {n}.").format(n=torneo.elo_minimo))
    if torneo.elo_massimo:
        righe.append(_("Elo massimo: {n}.").format(n=torneo.elo_massimo))
    if torneo.partite:
        righe.append(_("Partite classificate richieste: {n}.").format(n=torneo.partite))
    if torneo.eta:
        righe.append(_("Eta' minima dell'account: {t}.").format(t=nome_dell_eta(torneo.eta)))
    if torneo.solo_titolati:
        righe.append(_("Si iscrivono solo i giocatori con un titolo."))
    if torneo.gioca_le_tue:
        righe.append(_("Si iscrive solo chi ha giocato il suo ultimo svizzero."))
    if torneo.password:
        righe.append(_("Password per iscriversi: {p}").format(p=torneo.password))
    if torneo.descrizione:
        righe.append(_("Descrizione: {testo}").format(testo=torneo.descrizione))
    if lichess_tornei.cadenza(scheda) not in lichess_tornei.CADENZE_GIOCABILI:
        righe.append(
            _("Attenzione: con questa cadenza su Orologic non si gioca. Il tempo, piu' quaranta volte l'incremento, deve arrivare a 8 minuti.")
        )
    return righe


def modulo(torneo):
    """I campi come li vuole Lichess. Quelli vuoti non si mandano."""
    campi = {
        "name": torneo.nome,
        "clock.limit": torneo.tempo,
        "clock.increment": torneo.incremento,
        "nbRounds": torneo.turni,
        "startsAt": int(torneo.inizio.timestamp() * 1000),
        "roundInterval": torneo.intervallo,
        "variant": torneo.variante,
        "rated": "true" if torneo.valido else "false",
        "password": torneo.password,
        "description": torneo.descrizione,
    }
    for campo, valore in (
        ("conditions.minRating.rating", torneo.elo_minimo),
        ("conditions.maxRating.rating", torneo.elo_massimo),
        ("conditions.nbRatedGame.nb", torneo.partite),
        ("conditions.accountAge", torneo.eta),
        ("conditions.titled", "true" if torneo.solo_titolati else ""),
        ("conditions.playYourGames", "true" if torneo.gioca_le_tue else ""),
    ):
        if valore:
            campi[campo] = valore
    return {campo: valore for campo, valore in campi.items() if valore != ""}


# I campi del modulo di Lichess e quelli di qui. clock e conditions sono i
# rifiuti dell'insieme, tempo con incremento e i due Elo fra loro; global e'
# quello di tutto il modulo, che e' uno solo: la variante troppo breve per
# valere per l'Elo.
CAMPI_DI_LICHESS = {
    "name": "nome",
    "clock": "tempo",
    "clock.limit": "tempo",
    "clock.increment": "incremento",
    "nbRounds": "turni",
    "startsAt": "inizio",
    "roundInterval": "intervallo",
    "variant": "variante",
    "rated": "valido",
    "password": "password",
    "description": "descrizione",
    "conditions": "elo_minimo",
    "conditions.minRating.rating": "elo_minimo",
    "conditions.maxRating.rating": "elo_massimo",
    "conditions.nbRatedGame.nb": "partite",
    "conditions.accountAge": "eta",
    "conditions.titled": "solo_titolati",
    "conditions.playYourGames": "gioca_le_tue",
    "global": "valido",
}


def spiega_il_rifiuto(errore):
    """Un torneo non creato: (campo da correggere o None, frase)."""
    codice = getattr(errore, "codice", None)
    for chiave, motivo in getattr(errore, "campi", {}).items():
        campo = CAMPI_DI_LICHESS.get(chiave)
        if campo == "inizio":
            return campo, _("L'inizio deve essere nel futuro.")
        if campo:
            return campo, _("Lichess non accetta il campo {campo}: {motivo}").format(campo=nomi_dei_campi()[campo], motivo=motivo)
    if codice == 404 and getattr(errore, "motivo", "").lower().startswith("you're not a leader"):
        return None, _("Per creare tornei devi guidare la squadra e avere il permesso dei tornei.")
    if codice == 429:
        return None, _("{motivo} Una causa possibile: Lichess accetta dodici tornei nuovi al giorno.").format(motivo=errore)
    return None, lichess_tornei.spiega_errore(errore)


def _non_creato(motivo):
    return _("Torneo non creato. {motivo}").format(motivo=motivo)


def crea(torneo, squadra, token):
    """Crea il torneo: (scheda di Lichess, None, None), oppure (None, campo da
    correggere o None, la frase che dice com'e' andata)."""
    scheda, errore = rete.leggi_json(URL_NUOVO.format(squadra=squadra["id"]), token=token, metodo="POST", dati=modulo(torneo))
    if not errore and isinstance(scheda, dict) and scheda.get("id"):
        return scheda, None, None
    codice = getattr(errore, "codice", None)
    if getattr(errore, "non_partita", False):
        return None, None, _non_creato(errore)
    if codice is None or codice >= 500:
        # La richiesta puo' essere arrivata, e la risposta no: rifarla
        # creerebbe un secondo torneo uguale. Non si dice che non c'e'.
        dubbio = _("Non so se Lichess ha creato il torneo: prima di riprovare guarda fra i tornei in arrivo della squadra.")
        motivo = errore or _("La risposta del server non e' comprensibile.")
        return None, None, f"{motivo} {dubbio}"
    campo, frase = spiega_il_rifiuto(errore)
    return None, campo, _non_creato(frase)


def _domanda(prompt):
    """Una conferma a cui rispondono solo i tasti premuti da adesso: un Invio
    dato mentre si aspettava Lichess risponderebbe a una domanda non ancora
    sentita, e creerebbe un torneo vero."""
    strato.svuota_tastiera()
    return enter_escape(prompt)


def crea_un_torneo(squadra, db, token, username):
    """La voce crea: il modulo, la rilettura, l'invio, e la scheda del torneo
    nuovo, da cui ci si iscrive e si copia il link. Con ESC dalla rilettura, o
    dopo un rifiuto, si torna al modulo coi dati di prima."""
    manca = rete.manca_il_permesso(token, "tournament:write")
    if manca:
        lichess_svizzeri._non_riuscito("{motivo}", manca)
        return
    torneo, campo = Torneo(), None
    while True:
        torneo = strato.modulo_dello_svizzero(torneo, campo)
        if torneo is None:
            return
        campo = None
        for riga in righe_del_riepilogo(torneo, squadra):
            print(riga)
        if not _domanda(_("\rCreo il torneo? (INVIO lo crea, ESC torna al modulo)\r")):
            continue
        # Fra il modulo e la conferma l'ora puo' essere passata.
        campo, motivo = controlla(torneo)
        scheda, frase = None, _non_creato(motivo)
        if motivo is None:
            scheda, campo, frase = crea(torneo, squadra, token)
        if scheda:
            break
        lichess_svizzeri._non_riuscito("{motivo}", frase)
        if not _domanda(_("\rTorno al modulo, coi tuoi dati? (INVIO per si', ESC per no)\r")):
            return
    Acusticator.play("orologic_svizzero_creato", volume=config.VOLUME)
    print(_("Torneo creato."))
    lichess_svizzeri.scheda(scheda["id"], db, squadra, token, username)
