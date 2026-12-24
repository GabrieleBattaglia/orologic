# Orologic, Orolichess: creare, cambiare e chiudere un torneo svizzero.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""Organizzare uno svizzero di Lichess: valori, controlli, invio.

Issue 57, tappe 7 e 8 del piano del 22 dicembre 2026. Uno svizzero si crea per una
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

Un torneo lo cambia e lo chiude solo chi l'ha creato. La scheda di Lichess non
fa rileggere password, descrizione, intervallo e condizioni: nel modulo quei
campi partono da com'e' adesso, che qui e' None. Una modifica normale toglie
quello che non si rimanda, percio' si usa quella parziale, patch=true, che
cambia solo i campi mandati: sta in bindPatchForm di LilaController nel
sorgente, e non nella specifica. Se dopo una modifica password o condizioni non
ci sono piu', Orologic lo dice e riapre il modulo (Gabriele, 24 dicembre 2026).
"""

import dataclasses
import datetime
import unicodedata

from GBUtils import Acusticator, enter_escape, menu

from . import (
    config,
    frequenze_dei_menu,
    lichess_svizzeri,
    lichess_tornei,
    rete,
    strato,
    tempo,
    varianti,
)
from .config import _

URL_NUOVO = "https://lichess.org/api/swiss/new/{squadra}"
URL_MODIFICA = "https://lichess.org/api/swiss/{id}/edit?patch=true"
URL_CHIUSURA = "https://lichess.org/api/swiss/{id}/terminate"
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
    di Lichess Swiss. inizio e' nell'ora di questo computer. In un torneo da
    cambiare None vuol dire com'e' adesso, per quello che Lichess non fa
    rileggere."""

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


def dalla_scheda(scheda):
    """Un torneo gia' creato, come lo si puo' leggere dalla sua scheda."""
    orologio = scheda.get("clock") or {}
    return Torneo(
        nome=scheda.get("name", ""),
        tempo=orologio.get("limit", 0),
        incremento=orologio.get("increment", 0),
        turni=scheda.get("nbRounds", TURNI_MINIMI),
        intervallo=None,
        inizio=datetime.datetime.fromtimestamp(lichess_svizzeri.istante(scheda.get("startsAt")) or 0),
        variante=lichess_tornei._variante(scheda)[0],
        valido=bool(scheda.get("rated", True)),
        elo_minimo=None,
        elo_massimo=None,
        partite=None,
        eta=None,
        solo_titolati=None,
        gioca_le_tue=None,
        password=None,
        descrizione=None,
    )


def iniziato(scheda):
    """Vero per un torneo gia' cominciato: il tempo, la variante e l'inizio
    non si cambiano piu'."""
    return bool(scheda) and scheda.get("status") == "started"


def turni_minimi(scheda):
    """A torneo cominciato i turni scendono fino a quello in corso. Prima, uno
    accorciato sul sito puo' averne meno di tre, e li tiene."""
    if iniziato(scheda):
        return max(1, scheda.get("round", 1))
    return min(TURNI_MINIMI, (scheda or {}).get("nbRounds") or TURNI_MINIMI)


def nomi_dei_campi(da_cambiare=False):
    """L'etichetta di ogni campo: la usano il modulo e le frasi dei rifiuti.
    In un torneo da cambiare un campo vuoto non cambia niente."""
    nomi = _nomi_dei_campi()
    if da_cambiare:
        nomi["nome"] = _("Nome del torneo")
        nomi["password"] = _("Password nuova, vuota per lasciare com'e' adesso")
        nomi["togli_la_password"] = _("Togli la password")
        nomi["descrizione"] = _("Descrizione nuova, vuota per lasciare quella di adesso")
    return nomi


def _nomi_dei_campi():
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


def come_adesso():
    return _("com'e' adesso")


def si_o_no(valore):
    return come_adesso() if valore is None else _("si'") if valore else _("no")


def nome_dell_intervallo(secondi):
    if secondi is None:
        return come_adesso()
    if secondi == AUTOMATICO:
        return _("automatico")
    return _giorni(secondi // UN_GIORNO) if secondi >= UN_GIORNO else tempo.parlato(secondi)


def _giorni(n):
    return _("1 giorno") if n == 1 else _("{n} giorni").format(n=n)


def nome_della_variante(chiave):
    return lichess_tornei._variante({"variant": chiave})[1]


def nome_del_limite(numero):
    """Un Elo o un numero di partite; lo zero e' l'assenza del limite."""
    if numero is None:
        return come_adesso()
    return str(numero) if numero else _("nessun limite")


def nome_dell_eta(giorni):
    if giorni is None:
        return come_adesso()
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


def controlla(torneo, adesso=None, scheda=None):
    """Quello che Lichess rifiuterebbe, prima di mandarglielo: (campo, frase),
    o (None, None) se va tutto bene. scheda e' quella del torneo da cambiare:
    un nome o un inizio che ci sono gia' non si discutono. L'inizio puo'
    essere passato anche in un torneo non cominciato, che Lichess rimanda per
    un'ora se gli iscritti sono meno di due."""
    motivo = _il_nome_non_va(torneo.nome) if torneo.nome != (scheda or {}).get("name") else None
    inizio_di_adesso = bool(scheda) and torneo.inizio == dalla_scheda(scheda).inizio
    if motivo:
        return "nome", motivo
    if not torneo.tempo and not torneo.incremento:
        return "tempo", _("Il tempo e l'incremento non possono essere tutti e due zero.")
    if not iniziato(scheda) and not inizio_di_adesso and torneo.inizio <= (adesso or datetime.datetime.now()):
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
    return righe + _avviso_della_cadenza(torneo)


def _avviso_della_cadenza(torneo):
    if lichess_tornei.cadenza(_come_scheda(torneo)) in lichess_tornei.CADENZE_GIOCABILI:
        return []
    return [_("Attenzione: con questa cadenza su Orologic non si gioca. Il tempo, piu' quaranta volte l'incremento, deve arrivare a 8 minuti.")]


def _campi_e_valori(torneo):
    """Per ogni campo di qui, quello di Lichess e il suo valore. Il testo
    vuoto e' l'assenza: in una modifica toglie quello che c'era."""
    return {
        "nome": ("name", torneo.nome),
        "tempo": ("clock.limit", torneo.tempo),
        "incremento": ("clock.increment", torneo.incremento),
        "turni": ("nbRounds", torneo.turni),
        "intervallo": ("roundInterval", torneo.intervallo),
        "inizio": ("startsAt", int(torneo.inizio.timestamp() * 1000)),
        "variante": ("variant", torneo.variante),
        "valido": ("rated", "true" if torneo.valido else "false"),
        "elo_minimo": ("conditions.minRating.rating", torneo.elo_minimo or ""),
        "elo_massimo": ("conditions.maxRating.rating", torneo.elo_massimo or ""),
        "partite": ("conditions.nbRatedGame.nb", torneo.partite or ""),
        "eta": ("conditions.accountAge", torneo.eta or ""),
        "solo_titolati": ("conditions.titled", "true" if torneo.solo_titolati else ""),
        "gioca_le_tue": ("conditions.playYourGames", "true" if torneo.gioca_le_tue else ""),
        "password": ("password", torneo.password),
        "descrizione": ("description", torneo.descrizione),
    }


CONDIZIONI = ("elo_minimo", "elo_massimo", "partite", "eta", "solo_titolati", "gioca_le_tue")


def modulo(torneo):
    """I campi di un torneo nuovo come li vuole Lichess. Quelli vuoti non si
    mandano."""
    return {campo: valore for campo, valore in _campi_e_valori(torneo).values() if valore != ""}


def campi_cambiati(prima, dopo):
    """I campi che nel modulo hanno preso un valore nuovo, nel suo ordine."""
    return [campo for campo in _campi_e_valori(dopo) if getattr(dopo, campo) not in (None, getattr(prima, campo))]


def modulo_della_modifica(prima, dopo):
    """Solo i campi cambiati. L'inizio non cambiato si manda vuoto, che per
    Lichess e' quello che ha gia': se no lo ricontrollerebbe, e lo
    rifiuterebbe appena passato."""
    valori = _campi_e_valori(dopo)
    dati = dict(valori[campo] for campo in campi_cambiati(prima, dopo))
    dati.setdefault("startsAt", "")
    return dati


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


def spiega_il_rifiuto(errore, nuovo=True):
    """Un torneo non creato, o non cambiato: (campo da correggere o None,
    frase)."""
    codice = getattr(errore, "codice", None)
    if getattr(errore, "motivo", "").lower().startswith("this user cannot edit"):
        return None, _("Un torneo lo cambia solo chi l'ha creato, e finche' non e' finito.")
    for chiave, motivo in getattr(errore, "campi", {}).items():
        campo = CAMPI_DI_LICHESS.get(chiave)
        if campo == "inizio":
            return campo, _("L'inizio deve essere nel futuro.")
        if campo:
            return campo, _("Lichess non accetta il campo {campo}: {motivo}").format(campo=nomi_dei_campi(da_cambiare=not nuovo)[campo], motivo=motivo)
    if codice == 404 and getattr(errore, "motivo", "").lower().startswith("you're not a leader"):
        return None, _("Per creare tornei devi guidare la squadra e avere il permesso dei tornei.")
    if codice == 429 and nuovo:
        return None, _("{motivo} Una causa possibile: Lichess accetta dodici tornei nuovi al giorno.").format(motivo=errore)
    return None, lichess_tornei.spiega_errore(errore)


def _non_creato(motivo):
    return _("Torneo non creato. {motivo}").format(motivo=motivo)


def _forse_arrivata(errore):
    """Vero se la richiesta puo' essere arrivata a Lichess, e solo la risposta
    si e' persa."""
    codice = getattr(errore, "codice", None)
    return not getattr(errore, "non_partita", False) and (codice is None or codice >= 500)


def crea(torneo, squadra, token):
    """Crea il torneo: (scheda di Lichess, None, None), oppure (None, campo da
    correggere o None, la frase che dice com'e' andata)."""
    scheda, errore = rete.leggi_json(URL_NUOVO.format(squadra=squadra["id"]), token=token, metodo="POST", dati=modulo(torneo))
    if not errore and isinstance(scheda, dict) and scheda.get("id"):
        return scheda, None, None
    if _forse_arrivata(errore):
        # Rifarla creerebbe un secondo torneo uguale. Non si dice che il
        # torneo non c'e'.
        dubbio = _("Non so se Lichess ha creato il torneo: prima di riprovare guarda fra i tornei in arrivo della squadra.")
        motivo = errore or _("La risposta del server non e' comprensibile.")
        return None, None, f"{motivo} {dubbio}"
    campo, frase = spiega_il_rifiuto(errore)
    return None, campo, _non_creato(frase)


def _domanda(prompt):
    """Una conferma a cui rispondono solo i tasti premuti da adesso: un Invio
    dato mentre si aspettava Lichess, o tenuto giu' sulla voce del menu,
    risponderebbe a una domanda non ancora sentita, e creerebbe o chiuderebbe
    un torneo vero."""
    strato.solo_i_tasti_nuovi()
    return enter_escape(prompt)


def _torno_al_modulo():
    return _domanda(_("\rTorno al modulo, coi tuoi dati? (INVIO per si', ESC per no)\r"))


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
        if not _torno_al_modulo():
            return
    Acusticator.play("orologic_svizzero_creato", volume=config.VOLUME)
    print(_("Torneo creato."))
    lichess_svizzeri.scheda(scheda["id"], db, squadra, token, username)


# Un torneo gia' creato: cambiarlo e chiuderlo.


def _a_parole(torneo, campo):
    """Il valore di un campo cambiato, per la rilettura."""
    valore = getattr(torneo, campo)
    if campo in ("tempo", "incremento"):
        return tempo.parlato(valore)
    if campo == "inizio":
        return _("{giorno} alle {ora}").format(giorno=nome_del_giorno(valore), ora=f"{valore:%H:%M}")
    if campo in ("valido", "solo_titolati", "gioca_le_tue"):
        return si_o_no(valore)
    nomi = {"intervallo": nome_dell_intervallo, "variante": nome_della_variante, "eta": nome_dell_eta}
    if campo in ("elo_minimo", "elo_massimo", "partite"):
        nomi[campo] = nome_del_limite
    if campo == "password" and not valore:
        return _("nessuna")
    return nomi.get(campo, str)(valore)


def righe_delle_modifiche(prima, dopo):
    """Quello che cambia, una riga per campo, da rileggere prima di mandarlo."""
    nomi = {**nomi_dei_campi(), "nome": _("Nome del torneo"), "inizio": _("Inizio"), "password": _("Password per iscriversi")}
    cambiati = campi_cambiati(prima, dopo)
    righe = [_("Cambi al torneo {nome}:").format(nome=prima.nome)]
    righe += [_("{etichetta}: {valore}").format(etichetta=nomi[campo], valore=_a_parole(dopo, campo)) for campo in cambiati]
    if "tempo" in cambiati or "incremento" in cambiati:
        if dopo.intervallo is None:
            righe.append(_("L'intervallo fra i turni resta quello di adesso: se era automatico, conviene sceglierlo di nuovo."))
        righe += _avviso_della_cadenza(dopo)
    return righe


def _condizioni_nella_scheda(scheda):
    return [v.get("condition", "?") for v in (scheda.get("verdicts") or {}).get("list", [])]


def che_cosa_e_sparito(prima, dopo, vecchia, nuova):
    """Quello che la modifica ha tolto senza che lo si chiedesse: (campo da
    rimettere, frase), o (None, None). Succederebbe se Lichess smettesse di
    capire la modifica parziale, e si fossero cambiati insieme tempo,
    incremento e turni, che lui vuole sempre: allora toglierebbe tutto in una
    volta, e tutto si dice adesso, perche' dopo la scheda e' gia' quella
    nuova. Le condizioni si contano: il loro testo cambia con la cadenza."""
    campi, frasi = [], []
    if not nuova.get("password") and (dopo.password or (dopo.password is None and vecchia.get("password"))):
        campi.append("password")
        frasi.append(_("Attenzione: adesso il torneo e' senza password. Riscrivila nel modulo."))
    tolte = sum(1 for campo in campi_cambiati(prima, dopo) if campo in CONDIZIONI and not getattr(dopo, campo))
    if len(_condizioni_nella_scheda(nuova)) < len(_condizioni_nella_scheda(vecchia)) - tolte:
        campi.append("elo_minimo")
        frasi.append(
            _("Attenzione: con la modifica Lichess ha tolto delle condizioni. Prima erano: {elenco}. Rimettile nel modulo.").format(
                elenco=", ".join(_condizioni_nella_scheda(vecchia))
            )
        )
    return (campi[0], " ".join(frasi)) if campi else (None, None)


def che_cosa_e_rimasto(prima, dopo, nuova):
    """I nomi dei campi cambiati che nella scheda nuova sono com'erano, fra
    quelli che si rileggono: un torneo cominciato nel frattempo tiene il suo
    tempo e la sua variante, e Lichess risponde bene lo stesso."""
    adesso = dalla_scheda(nuova)
    nomi = nomi_dei_campi(da_cambiare=True)
    rimasti = []
    for campo in campi_cambiati(prima, dopo):
        letto, voluto, vecchio = (getattr(torneo, campo) for torneo in (adesso, dopo, prima))
        if campo == "inizio":
            letto, voluto, vecchio = (momento.replace(second=0, microsecond=0) for momento in (letto, voluto, vecchio))
        # Un nome ripulito da Lichess non e' quello di prima.
        if letto is not None and letto != voluto and letto == vecchio:
            rimasti.append(nomi[campo])
    return rimasti


# I campi che una modifica intera vuole sempre: se Lichess li chiede senza che
# li si sia mandati, non ha capito che la modifica era parziale.
SEMPRE_OBBLIGATORI = {"clock.limit", "clock.increment", "nbRounds"}


def modifica(prima, dopo, scheda, token):
    """Manda i campi cambiati: (scheda nuova, None, None), oppure (None, campo
    da correggere o None, la frase che dice com'e' andata)."""
    dati = modulo_della_modifica(prima, dopo)
    nuova, errore = rete.leggi_json(URL_MODIFICA.format(id=scheda["id"]), token=token, metodo="POST", dati=dati)
    if not errore and isinstance(nuova, dict) and nuova.get("id"):
        lichess_svizzeri.ricorda(scheda["id"], nuova)
        return nuova, None, None
    if SEMPRE_OBBLIGATORI & set(getattr(errore, "campi", {})) - set(dati):
        motivo = _("Lichess non accetta piu' di cambiare solo una parte dei dati: questo torneo si cambia sul sito.")
        return None, None, _("Torneo non modificato. {motivo}").format(motivo=motivo)
    if _forse_arrivata(errore):
        dubbio = _("Non so se Lichess ha ricevuto la modifica: rifarla non fa danni.")
        motivo = errore or _("La risposta del server non e' comprensibile.")
        return None, None, f"{motivo} {dubbio}"
    campo, frase = spiega_il_rifiuto(errore, nuovo=False)
    return None, campo, _("Torneo non modificato. {motivo}").format(motivo=frase)


def cambia_un_torneo(scheda, token):
    """La voce modifica: il modulo coi dati di adesso, la rilettura di quello
    che cambia, l'invio. Restituisce la scheda com'e' alla fine."""
    prima = dalla_scheda(scheda)
    dopo, campo = prima, None
    while True:
        dopo = strato.modulo_dello_svizzero(dopo, campo, scheda)
        if dopo is None:
            return scheda
        campo = None
        if not campi_cambiati(prima, dopo):
            print(_("Non hai cambiato niente."))
            return scheda
        for riga in righe_delle_modifiche(prima, dopo):
            print(riga)
        if not _domanda(_("\rCambio il torneo? (INVIO lo cambia, ESC torna al modulo)\r")):
            continue
        nuova, campo, frase = modifica(prima, dopo, scheda, token)
        if nuova:
            Acusticator.play("orologic_svizzero_modificato", volume=config.VOLUME)
            print(_("Torneo modificato."))
            rimasti = che_cosa_e_rimasto(prima, dopo, nuova)
            if rimasti:
                print(_("Lichess ha lasciato com'era: {elenco}.").format(elenco=", ".join(rimasti)))
            campo, frase = che_cosa_e_sparito(prima, dopo, scheda, nuova)
            # Da qui si riparte dal torneo com'e' adesso.
            scheda, prima = nuova, dalla_scheda(nuova)
            dopo = prima
            if frase is None:
                return scheda
        lichess_svizzeri._non_riuscito("{motivo}", frase)
        if not _torno_al_modulo():
            return scheda


def chiudi_un_torneo(scheda, token):
    """La voce chiudi, dopo una conferma che dice che cosa succede.
    Restituisce la stessa scheda se il torneo resta aperto, quella finita, o
    None se il torneo non c'e' piu' o non si sa."""
    nome = scheda.get("name", "?")
    # La scheda puo' essere vecchia di un minuto. Passata l'ora d'inizio, un
    # torneo che risulta da cominciare puo' essere cominciato, o rimandato
    # perche' ha meno di due iscritti: la domanda dice tutti e due i casi.
    in_dubbio = not iniziato(scheda) and lichess_svizzeri._cominciato(scheda)
    if in_dubbio:
        domanda = _(
            "\rIl torneo {nome} doveva gia' cominciare: se e' cominciato finisce con la classifica di adesso, se no sparisce, "
            "e non si recupera. Lo chiudo? (INVIO per si', ESC per no)\r"
        )
    elif iniziato(scheda):
        domanda = _("\rIl torneo {nome} e' in corso: chiudendolo finisce con la classifica di adesso. Lo chiudo? (INVIO per si', ESC per no)\r")
    else:
        domanda = _("\rIl torneo {nome} non e' cominciato: chiudendolo sparisce, e non si recupera. Lo chiudo? (INVIO per si', ESC per no)\r")
    if not _domanda(domanda.format(nome=nome)):
        return scheda
    _esito, errore = rete.leggi_json(URL_CHIUSURA.format(id=scheda["id"]), token=token, metodo="POST")
    if getattr(errore, "codice", None) == 404:
        # Chiuso da una richiesta di prima, di cui si era persa la risposta.
        print(lichess_svizzeri.non_c_e_piu())
        lichess_svizzeri.ricorda(scheda["id"], None)
        return None
    if errore:
        if _forse_arrivata(errore):
            frase = f"{errore} {_('Non so se Lichess ha chiuso il torneo: riapri la sua scheda fra un minuto per saperlo.')}"
        else:
            frase = _("Torneo non chiuso. {motivo}").format(motivo=spiega_il_rifiuto(errore, nuovo=False)[1])
        lichess_svizzeri._non_riuscito("{motivo}", frase)
        return scheda
    Acusticator.play("orologic_svizzero_chiuso", volume=config.VOLUME)
    print(_("Torneo chiuso."))
    if in_dubbio:
        return None
    finita = {**scheda, "status": "finished", "nbOngoing": 0} if iniziato(scheda) else None
    lichess_svizzeri.ricorda(scheda["id"], finita)
    return finita


def gestisci(scheda, db, token):
    """Quello che puo' fare chi ha creato il torneo. Restituisce la scheda
    com'e' alla fine, o None se il torneo non c'e' piu'."""
    voci = {
        "modifica": _("Cambia i dati del torneo"),
        "chiudi": _("Chiudi il torneo"),
        ".": _("Torna alla scheda del torneo"),
    }
    while True:
        scelta = menu(
            voci,
            show=True,
            keyslist=True,
            p=_("\nScegli: "),
            numbered=db.get("menu_numerati", False),
            ordered=frequenze_dei_menu.ordine("gestisci_lo_svizzero", db.get("menu_numerati", False)),
        )
        if scelta in (".", None):
            return scheda
        manca = rete.manca_il_permesso(token, "tournament:write")
        if manca:
            lichess_svizzeri._non_riuscito("{motivo}", manca)
            continue
        # Mentre la si guardava il torneo puo' essere cominciato, o finito.
        adesso, errore = lichess_svizzeri.leggi_il_torneo(scheda["id"])
        if errore:
            print(_("Torneo non scaricato. {motivo}").format(motivo=errore))
            continue
        scheda = adesso
        if scheda.get("status") == "finished":
            print(_("Il torneo e' finito: non si cambia piu'."))
            return scheda
        if scelta == "modifica":
            scheda = cambia_un_torneo(scheda, token)
        else:
            alla_fine = chiudi_un_torneo(scheda, token)
            if alla_fine is not scheda:
                return alla_fine
