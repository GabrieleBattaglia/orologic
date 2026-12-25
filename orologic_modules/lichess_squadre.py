# Orologic, Orolichess: le squadre di Lichess.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, modalita' auto).

"""Le squadre di Lichess: elenchi, ricerca, scheda, ingresso, uscita, tornei.

Issue 57: Lichess non elenca i tornei svizzeri da soli, ma solo attraverso
le squadre che li organizzano. Qui si trova una squadra e se ne legge la
scheda. Solo nella finestra: ci arriva la voce squadre di Orolichess.

La ricerca e la scheda di una squadra sono pubbliche. Per dire se si fa
parte di una squadra, e per l'elenco delle proprie, Lichess vuole un token
col permesso team:read; un token che non ce l'ha viene respinto anche dalla
scheda, che allora si legge senza token e non dice niente di chi la legge.

Si entra e si esce da due indirizzi del sito, fuori da /api, col permesso
team:write: si legge la risposta JSON, perche' una pagina qualunque
passerebbe per una riuscita. Se una squadra ha una password la scheda non lo
dice: si scopre dal rifiuto, e allora la si chiede e si riprova.

I tornei di una squadra, svizzeri e arene, si leggono senza token, per stato.
Lichess li manda dal piu' lontano al piu' vicino e ne scrive una ventina al
secondo: quelli in arrivo si chiedono tutti e si riordinano qui, con l'attesa
detta prima.

Chi guida una squadra trova anche organizza, per creare uno svizzero e
scrivere ai membri (lichess_organizza). Lichess dice soltanto chi ha creato la squadra e chi la
guida in modo visibile: gli altri non si riconoscono.
"""

import functools
import re
import urllib.parse
import webbrowser

from GBUtils import Acusticator, dgt, enter_escape, menu

from . import (
    config,
    frequenze_dei_menu,
    lichess_organizza,
    lichess_svizzeri,
    lichess_tornei,
    rete,
    strato,
    ui,
)
from .config import _

URL_SQUADRA = "https://lichess.org/api/team/{id}"
URL_DELL_UTENTE = "https://lichess.org/api/team/of/{utente}"
URL_RICERCA = "https://lichess.org/api/team/search?{domanda}"
URL_PAGINA = "https://lichess.org/team/{id}"
URL_NUOVA = "https://lichess.org/team/new"
URL_INGRESSO = "https://lichess.org/team/{id}/join"
URL_USCITA = "https://lichess.org/team/{id}/quit"
# Il messaggio per chi guida una squadra chiusa, contato da Lichess.
MESSAGGIO_MINIMO, MESSAGGIO_MASSIMO = 30, 2000
# Gli stati dei tornei: il nome che hanno per Lichess e quanti chiederne. Di
# quelli in arrivo Lichess manda prima i piu' lontani, e fermarsi presto
# perderebbe i piu' vicini: Lichess Swiss ne ha fra 140 e 190. Dei finiti
# bastano gli ultimi.
STATI = {"in_corso": ("started", 100), "in_arrivo": ("created", 300), "finiti": ("finished", 50)}
# Oltre questo numero di tornei si sceglie prima la cadenza.
TANTI_TORNEI = 20
# Oltre questa pagina la ricerca di Lichess non va.
PAGINE_DELLA_RICERCA = 40
# Per prima la squadra ufficiale degli svizzeri, poi nove squadre di
# giocatori ciechi trovate il 22 novembre 2026. Gli identificativi vengono
# dalla ricerca pubblica di Lichess del 22 dicembre 2026; il resto si legge
# al momento.
PROPOSTE = (
    ("lichess-swiss", "Lichess Swiss"),
    ("aicfb-online", "AICFB online"),
    ("tnbca", "TNBCA"),
    ("gesf-satranc-turkish-blind-sport-federation-chess", "GESF"),
    ("club-de-ajedrez-once-alicante-y-elche", "Club de Ajedrez ONCE Alicante y Elche"),
    ("deutscher-blinden-undsehbehinderten-schachbund-ev-dbsb", "DBSB"),
    ("taller-ciegos-ulp", "Taller ciegos ULP"),
    ("chess-exclusive-for-the-blind-philippines", "Chess Exclusive For The Blind"),
    ("sharp-chess-federation-for-blind", "Sharp Chess Federation for Blind"),
)
# Le chiavi degli elenchi che non sono squadre.
VOCI_DELL_ELENCO = ("avanti", "indietro", ".")


def testo_semplice(markdown):
    """Il testo di una descrizione, che su Lichess e' in Markdown, senza i
    segni che uno screen reader leggerebbe uno per uno: i titoli e i punti
    degli elenchi, il grassetto, le righe di trattini, le barre delle
    tabelle. Dei collegamenti restano il testo e l'indirizzo, delle immagini
    la descrizione, se c'e'. Restituisce le righe non vuote."""
    righe = []
    for riga in str(markdown or "").replace("\r\n", "\n").split("\n"):
        riga = riga.strip()
        riga = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", riga)
        riga = re.sub(r"\[([^\]]*)\]\(\s*([^)\s]*)[^)]*\)", lambda m: m[1] if m[1] == m[2] else f"{m[1]} ({m[2]})", riga)
        if riga.startswith("|"):
            riga = ", ".join(cella.strip() for cella in riga.strip("|").split("|") if cella.strip(" -:"))
        riga = re.sub(r"^(?:#{1,6}\s+|>\s*|[-*+]\s+)+", "", riga)
        riga = re.sub(r"\*\*|`", "", riga)
        # L'asterisco e il doppio trattino basso soltanto attorno alle parole:
        # stanno anche nelle moltiplicazioni, nei nomi e negli indirizzi.
        riga = re.sub(r"(?<!\w)(\*|__)(\S(?:.*?\S)?)\1(?!\w)", r"\2", riga)
        if riga.strip(" -=_*|:~"):
            righe.append(riga.strip())
    return righe


def _membri(n):
    return _("1 membro") if n == 1 else _("{n} membri").format(n=n)


def righe_scheda(squadra, connesso=False, con_descrizione=True):
    """La scheda di una squadra, una riga per informazione. Se se ne fa
    parte si dice solo quando la scheda e' stata letta col token: senza,
    Lichess risponde sempre di no."""
    righe = [squadra.get("name") or squadra.get("id", "?")]
    righe.append(_membri(squadra.get("nbMembers", 0)) + ".")
    guide = [g.get("name", "?") for g in squadra.get("leaders") or ()]
    if len(guide) == 1:
        righe.append(_("La guida {nomi}.").format(nomi=guide[0]))
    elif guide:
        righe.append(_("La guidano {nomi}.").format(nomi=", ".join(guide)))
    if squadra.get("open"):
        righe.append(_("Squadra aperta: si entra subito."))
    else:
        righe.append(_("Squadra chiusa: chi la guida decide chi entra."))
    if connesso and squadra.get("joined"):
        righe.append(_("Fai parte di questa squadra."))
    elif connesso and squadra.get("requested"):
        # Lichess lo dice anche dopo un rifiuto.
        righe.append(_("Hai gia' chiesto di entrare: la richiesta aspetta, o non e' stata accettata."))
    if con_descrizione:
        # Ai membri Lichess mostra la descrizione riservata, se c'e'.
        righe += testo_semplice(squadra.get("descriptionPrivate") or squadra.get("description"))
    return righe


def _leggi_squadra(id_squadra, token):
    """La squadra riletta adesso, con (squadra, connesso, errore). connesso
    e' vero se l'ha data a un token che puo' leggere le squadre."""
    indirizzo = URL_SQUADRA.format(id=id_squadra)
    if token and not rete.manca_il_permesso(token, "team:read"):
        squadra, errore = rete.leggi_json(indirizzo, token=token)
        if getattr(errore, "codice", None) not in (401, 403):
            return squadra, True, errore
    squadra, errore = rete.leggi_json(indirizzo)
    return squadra, False, errore


def _riletta(squadra, connesso, token):
    """La squadra riletta e se la lettura sa chi legge; se la lettura non
    riesce, quello che si sapeva."""
    nuova, sa_chi_legge, errore = _leggi_squadra(squadra["id"], token)
    return (squadra, connesso) if errore else (nuova, sa_chi_legge)


def _non_riuscito(frase, errore):
    Acusticator([400.0, 0.2, 0, config.VOLUME], kind=1)
    print(frase.format(motivo=errore))
    return False


def _chiedi_il_messaggio():
    """Il messaggio per chi guida la squadra, o None se si rinuncia."""
    while True:
        # Il tetto di dgt e' piu' largo di quello di Lichess: dgt taglia senza
        # dirlo, e di serie si ferma a 256 caratteri.
        messaggio = dgt(
            _("Questa squadra chiede un messaggio per chi la guida, da 30 a 2000 caratteri, INVIO per rinunciare: "),
            kind="s",
            smax=MESSAGGIO_MASSIMO * 5,
            default="",
        ).strip()
        if not messaggio:
            return None
        if len(messaggio) < MESSAGGIO_MINIMO:
            print(_("Il messaggio ha {n} caratteri: ne servono almeno 30.").format(n=len(messaggio)))
        elif len(messaggio) > MESSAGGIO_MASSIMO:
            print(_("Il messaggio ha {n} caratteri: al massimo sono 2000.").format(n=len(messaggio)))
        else:
            return messaggio


def _chiede(errore, campo, frase):
    """Vero se Lichess ha rifiutato per quel campo del modulo, o con la frase
    che usa quando il campo manca del tutto."""
    return campo in getattr(errore, "campi", {}) or getattr(errore, "motivo", "").lower().startswith(frase)


def entra(squadra, token):
    """Chiede di entrare nella squadra. Restituisce vero se Lichess ha
    accettato la richiesta: risponde allo stesso modo a chi entra subito e a
    chi dovra' aspettare, e lo dice soltanto la scheda riletta."""
    non_riuscito = _("Ingresso non riuscito. {motivo}")
    manca = rete.manca_il_permesso(token, "team:write")
    if manca:
        return _non_riuscito(non_riuscito, manca)
    dati = {}
    serve_il_messaggio = not squadra.get("open")
    while True:
        if serve_il_messaggio:
            dati["message"] = _chiedi_il_messaggio()
            if not dati["message"]:
                return False
            serve_il_messaggio = False
        _esito, errore = rete.leggi_json(URL_INGRESSO.format(id=squadra["id"]), token=token, metodo="POST", dati=dati)
        if not errore:
            return True
        if _chiede(errore, "password", "this team requires a password"):
            if "password" in dati:
                print(_("La password non e' giusta."))
            dati["password"] = dgt(_("Password della squadra, INVIO per rinunciare: "), kind="s", default="").strip()
            if not dati["password"]:
                return False
        elif "message" not in dati and _chiede(errore, "message", "this team requires confirmation"):
            # La squadra si e' chiusa dopo che la scheda e' stata letta.
            serve_il_messaggio = True
        else:
            return _non_riuscito(non_riuscito, errore)


def esci(squadra, token):
    """Lascia la squadra, dopo una conferma, o cancella la richiesta
    d'ingresso, che poi si puo' rifare. Restituisce vero se Lichess ha
    accettato: rifiuta chi e' il solo ad amministrare la squadra."""
    nome = squadra.get("name") or squadra["id"]
    membro = squadra.get("joined")
    if membro:
        # Un Invio tenuto giu' sulla voce del menu risponderebbe da se'.
        strato.solo_i_tasti_nuovi()
        if not enter_escape(_("\rVuoi lasciare la squadra {nome}? Sarai ritirato anche dai suoi tornei svizzeri (Invio = Si', Esc = No)\r").format(nome=nome)):
            return False
    non_riuscito = _("Uscita non riuscita. {motivo}")
    manca = rete.manca_il_permesso(token, "team:write")
    if manca:
        return _non_riuscito(non_riuscito, manca)
    _esito, errore = rete.leggi_json(URL_USCITA.format(id=squadra["id"]), token=token, metodo="POST")
    if errore:
        return _non_riuscito(non_riuscito, errore)
    Acusticator.play("orologic_squadra_uscita", volume=config.VOLUME)
    print(_("Hai lasciato la squadra {nome}.").format(nome=nome) if membro else _("Richiesta cancellata."))
    return True


def la_guida(squadra, username):
    """Vero se il giocatore ha creato la squadra o la guida in modo visibile."""
    guide = [squadra.get("leader") or {}, *(squadra.get("leaders") or ())]
    return bool(username) and username.lower() in {str(guida.get("id") or guida.get("name", "")).lower() for guida in guide}


def voci_scheda(squadra, token=None, connesso=False, username=None):
    """Le voci della scheda di una squadra. Entrare e uscire solo a chi ha
    fatto il login; se il token non puo' leggere le squadre non si sa se ne
    fa parte, e la voce entra dira' quale permesso manca. Organizza solo a
    chi la guida."""
    voci = {}
    if token and connesso and squadra.get("joined"):
        voci["esci"] = _("Lascia la squadra")
    elif token and connesso and squadra.get("requested"):
        # Con una richiesta gia' fatta, rifarla non cambia niente.
        voci["esci"] = _("Cancella la richiesta d'ingresso")
    elif token:
        voci["entra"] = _("Entra nella squadra")
    voci["svizzeri"] = _("I tornei svizzeri della squadra")
    voci["arene"] = _("I tornei arena della squadra")
    if token and la_guida(squadra, username):
        voci["organizza"] = _("Crea tornei e scrivi ai membri della squadra")
    voci["link"] = _("L'indirizzo della squadra negli appunti")
    voci["."] = _("Torna all'elenco")
    return voci


def _di_l_ingresso(squadra, connesso):
    """Dopo un ingresso accettato, quello che si sa dalla scheda riletta."""
    entrato = connesso and squadra.get("joined")
    Acusticator.play("orologic_squadra_ingresso" if entrato else "orologic_squadra_richiesta", volume=config.VOLUME)
    if entrato:
        print(_("Sei entrato nella squadra {nome}.").format(nome=squadra.get("name") or squadra["id"]))
    elif connesso and squadra.get("requested"):
        print(_("Richiesta inviata: decide chi guida la squadra."))
    else:
        print(_("Lichess ha ricevuto la richiesta."))


def entra_e_dillo(squadra, token):
    """Entra nella squadra e dice com'e' andata. Vero se adesso se ne fa
    parte: lo usa anche l'iscrizione a uno svizzero, che e' solo per i
    membri. La squadra si rilegge prima, per sapere se e' chiusa."""
    squadra, connesso = _riletta(squadra, False, token)
    if connesso and squadra.get("joined"):
        return True
    if connesso and squadra.get("requested") and not squadra.get("open"):
        # Rifarla non cambia niente, e chiederebbe un altro messaggio.
        print(_("Hai gia' chiesto di entrare: la richiesta aspetta, o non e' stata accettata."))
        return False
    if not entra(squadra, token):
        return False
    squadra, connesso = _riletta(squadra, connesso, token)
    _di_l_ingresso(squadra, connesso)
    return bool(connesso and squadra.get("joined"))


def _scegli_un_torneo(tornei, tipo, squadra, db, token, username):
    """L'elenco dei tornei, da cui si apre la scheda. Uno svizzero che cambia
    mentre se ne guarda la scheda cambia subito la sua riga, e uno che non
    c'e' piu' esce dall'elenco (Gabriele, prova dal vivo del 25 dicembre
    2026). tornei e' la lista di chi chiama, e si tiene aggiornata."""
    riga = lichess_svizzeri.riga_elenco if tipo == "svizzeri" else lambda torneo: lichess_tornei.riga_elenco(torneo, segna=True)
    voci, scelti = lichess_tornei.voci_per_riga(tornei, riga)

    def cambiato(id_torneo, torneo):
        nonlocal voci, scelti
        posto = next((i for i, t in enumerate(tornei) if t["id"] == id_torneo), None)
        if posto is None:
            return
        tornei[posto : posto + 1] = [torneo] if torneo else []
        prima = {t["id"]: chiave for chiave, t in scelti.items()}
        voci, scelti = lichess_tornei.voci_per_riga(tornei, riga)
        nuove = {prima[t["id"]]: chiave for chiave, t in scelti.items() if prima[t["id"]] != chiave}
        if nuove:
            strato.voci_cambiate(nuove)

    print(_("1 torneo.") if len(tornei) == 1 else _("{n} tornei.").format(n=len(tornei)))
    while tornei:
        voci["."] = _("Torna indietro")
        scelta = menu(voci, show=True, keyslist=True, ordered=False, p=_("\nScegli un torneo: "))
        if scelta in (".", None):
            return
        if tipo == "svizzeri":
            aperto = scelti[scelta]["id"]
            lichess_svizzeri.scheda(aperto, db, squadra, token, username, functools.partial(cambiato, aperto))
        else:
            lichess_tornei._scheda(scelti[scelta], token, db, username)


def _scegli_la_cadenza(tornei, tipo, squadra, db, token, username):
    """Quando i tornei sono tanti, prima la cadenza, fra quelle che ci sono."""
    while tornei:
        presenti = {lichess_tornei.cadenza(torneo) for torneo in tornei}
        voci = {chiave: testo for chiave, testo in lichess_tornei._cadenze_del_menu().items() if chiave in presenti}
        voci["tutte"] = _("Senza filtro di cadenza")
        voci["."] = _("Torna indietro")
        scelta = menu(
            voci,
            show=True,
            keyslist=True,
            p=_("\nScegli la cadenza: "),
            numbered=db.get("menu_numerati", False),
            ordered=frequenze_dei_menu.ordine("tornei", db.get("menu_numerati", False)),
        )
        if scelta in (".", None):
            return
        scelti = [torneo for torneo in tornei if scelta in ("tutte", lichess_tornei.cadenza(torneo))]
        guardati = {torneo["id"] for torneo in scelti}
        _scegli_un_torneo(scelti, tipo, squadra, db, token, username)
        # Quelli cambiati, e senza quelli spariti.
        restano = {torneo["id"]: torneo for torneo in scelti}
        tornei = [restano.get(torneo["id"], torneo) for torneo in tornei if torneo["id"] in restano or torneo["id"] not in guardati]


def _tornei(tipo, squadra, db, token, username):
    """I tornei della squadra, svizzeri o arene, divisi per stato."""
    voci = {
        "in_corso": _("Tornei in corso"),
        "in_arrivo": _("Tornei in arrivo"),
        "finiti": _("Tornei finiti"),
        ".": _("Torna alla scheda della squadra"),
    }
    modulo = lichess_svizzeri if tipo == "svizzeri" else lichess_tornei
    while True:
        scelta = menu(voci, show=True, keyslist=True, ordered=False, p=_("\nScegli: "), numbered=db.get("menu_numerati", False))
        if scelta in (".", None):
            return
        print(_("Leggo i tornei della squadra, aspetta qualche secondo."))
        stato, quanti = STATI[scelta]
        tornei, errore = rete.leggi_righe_json(modulo.URL_DELLA_SQUADRA.format(id=squadra["id"], stato=stato, quanti=quanti))
        if errore:
            print(_("Elenco dei tornei non scaricato. {motivo}").format(motivo=errore))
            continue
        if not tornei:
            print(_("Nessun torneo di questo tipo."))
            continue
        # Quelli in arrivo dal piu' vicino; gli altri dal piu' recente, com'e'
        # l'ordine di Lichess. startsAt e' un numero nelle arene e una data
        # ISO negli svizzeri: si ordinano bene tutti e due.
        if scelta == "in_arrivo":
            tornei.sort(key=lambda torneo: torneo["startsAt"])
        sfoglia = _scegli_la_cadenza if len(tornei) > TANTI_TORNEI else _scegli_un_torneo
        sfoglia(tornei, tipo, squadra, db, token, username)


def _organizza(squadra, db, token, username):
    """Quello che puo' fare chi guida la squadra."""
    voci = {
        "crea": _("Crea un torneo svizzero per la squadra"),
        "messaggio": _("Scrivi a tutti i membri della squadra"),
        ".": _("Torna indietro"),
    }
    while True:
        scelta = menu(
            voci,
            show=True,
            keyslist=True,
            p=_("\nScegli: "),
            numbered=db.get("menu_numerati", False),
            ordered=frequenze_dei_menu.ordine("organizza", db.get("menu_numerati", False)),
        )
        if scelta in (".", None):
            return
        if scelta == "crea":
            lichess_organizza.crea_un_torneo(squadra, db, token, username)
        elif scelta == "messaggio":
            lichess_organizza.scrivi_alla_squadra(squadra, db, token)


def _scheda(id_squadra, db, token=None, username=None):
    """La scheda di una squadra e il suo menu. Si rilegge dopo un ingresso o
    un'uscita, che la cambiano, senza ridirla: lo dice gia' la conferma."""
    squadra, connesso, errore = _leggi_squadra(id_squadra, token)
    if errore:
        if getattr(errore, "codice", None) == 404:
            errore = _("Non trovato: l'indirizzo richiesto non esiste su Lichess.")
        print(_("Squadra non scaricata. {motivo}").format(motivo=errore))
        return
    for riga in righe_scheda(squadra, connesso):
        print(riga)
    while True:
        scelta = menu(
            voci_scheda(squadra, token, connesso, username),
            show=True,
            keyslist=True,
            p=_("\nScegli: "),
            numbered=db.get("menu_numerati", False),
            ordered=frequenze_dei_menu.ordine("scheda_della_squadra", db.get("menu_numerati", False)),
        )
        if scelta in (".", None):
            return
        if scelta == "link":
            ui.copia_negli_appunti(URL_PAGINA.format(id=id_squadra), _("Link della squadra copiato negli appunti."))
        elif scelta in ("svizzeri", "arene"):
            _tornei(scelta, squadra, db, token, username)
        elif scelta == "organizza":
            _organizza(squadra, db, token, username)
        elif scelta == "entra":
            if entra(squadra, token):
                squadra, connesso = _riletta(squadra, connesso, token)
                _di_l_ingresso(squadra, connesso)
        elif scelta == "esci" and esci(squadra, token):
            squadra, connesso = _riletta({**squadra, "joined": False, "requested": False}, connesso, token)


def voci_elenco(squadre):
    """Le squadre come voci di menu, e l'identificativo di ognuna per la sua
    chiave. La chiave e' il nome, che cosi' e' la prima cosa che si legge;
    due squadre con lo stesso nome si distinguono dall'identificativo."""
    voci, identificativi = {}, {}
    for squadra in squadre:
        chiave = squadra.get("name") or squadra["id"]
        if chiave in voci or chiave in VOCI_DELL_ELENCO:
            chiave = f"{chiave} ({squadra['id']})"
        voci[chiave] = _membri(squadra["nbMembers"]) if "nbMembers" in squadra else ""
        identificativi[chiave] = squadra["id"]
    return voci, identificativi


def _elenco(squadre, db, token, username, pagina=1, pagine=1, da_organizzare=False):
    """L'elenco delle squadre, da cui si apre la scheda, o con da_organizzare
    il menu di chi le guida. Restituisce di quante pagine spostarsi, o 0 per
    tornare al menu delle squadre."""
    voci, identificativi = voci_elenco(squadre)
    if pagina < pagine:
        voci["avanti"] = _("Pagina {p} di {n}").format(p=pagina + 1, n=pagine)
    if pagina > 1:
        voci["indietro"] = _("Pagina {p} di {n}").format(p=pagina - 1, n=pagine)
    voci["."] = _("Torna al menu delle squadre")
    while True:
        scelta = menu(voci, show=True, keyslist=True, ordered=False, p=_("\nScegli una squadra: "))
        if scelta in (".", None):
            return 0
        if scelta == "avanti":
            return 1
        if scelta == "indietro":
            return -1
        if da_organizzare:
            _organizza(next(s for s in squadre if s["id"] == identificativi[scelta]), db, token, username)
        else:
            _scheda(identificativi[scelta], db, token, username)


def _leggi_le_mie(token, username):
    """Le squadre di chi gioca, in ordine di nome, o None se non si leggono:
    il motivo e' gia' detto."""
    if not token or not username:
        print(_("Devi prima effettuare il login per vedere le tue squadre."))
        return None
    manca = rete.manca_il_permesso(token, "team:read")
    if manca:
        print(manca)
        return None
    squadre, errore = rete.leggi_json(URL_DELL_UTENTE.format(utente=username), token=token)
    if errore:
        print(_("Squadre non scaricate. {motivo}").format(motivo=errore))
        return None
    return sorted(squadre, key=lambda s: s.get("name", "").casefold())


def _mie(db, token, username):
    squadre = _leggi_le_mie(token, username)
    if squadre:
        _elenco(squadre, db, token, username)
    elif squadre is not None:
        print(_("Non fai parte di nessuna squadra: guarda in cerca o in proposte."))


def _da_organizzare(db, token, username):
    """Le squadre che si guidano; a chi non ne guida nessuna, la pagina del
    sito per crearne una: le API non lo permettono."""
    squadre = _leggi_le_mie(token, username)
    if squadre is None:
        return
    guidate = [squadra for squadra in squadre if la_guida(squadra, username)]
    if guidate:
        _elenco(guidate, db, token, username, da_organizzare=True)
        return
    # Chi guida una squadra senza comparire non si riconosce: glielo si dice.
    print(
        _(
            "Per organizzare un torneo devi guidare una squadra, e Lichess non ti nomina fra chi guida le tue. Se ne guidi una "
            "senza comparire, fatti rendere visibile da chi la amministra. Le squadre si creano sul sito di Lichess."
        )
    )
    if enter_escape(_("\rApro la pagina per crearne una? (INVIO per si', ESC per no)\r")) and not webbrowser.open(URL_NUOVA):
        print(_("Impossibile aprire il browser automaticamente. Vai manualmente su: {indirizzo}").format(indirizzo=URL_NUOVA))


def _cerca(db, token, username):
    nome = dgt(_("Nome della squadra da cercare, INVIO per rinunciare: "), kind="s", default="").strip()
    if not nome:
        return
    pagina = 1
    while True:
        domanda = urllib.parse.urlencode({"text": nome, "page": pagina})
        dati, errore = rete.leggi_json(URL_RICERCA.format(domanda=domanda))
        if errore:
            print(_("Squadre non scaricate. {motivo}").format(motivo=errore))
            return
        squadre = dati.get("currentPageResults") or []
        if not squadre:
            print(_("Nessuna squadra trovata."))
            return
        pagine = min(dati.get("nbPages") or 1, PAGINE_DELLA_RICERCA)
        if pagine > 1:
            print(_("Pagina {p} di {n}").format(p=pagina, n=pagine))
        spostamento = _elenco(squadre, db, token, username, pagina, pagine)
        if not spostamento:
            return
        pagina += spostamento


def menu_squadre(db, token=None, username=None):
    """Voce squadre di Orolichess: le proprie, che chiedono il login, la
    ricerca per nome e le proposte, che sono pubbliche."""
    voci = {
        "mie": _("Le squadre di cui fai parte"),
        "cerca": _("Cerca una squadra per nome"),
        "proposte": _("Squadre che ti proponiamo, anche di giocatori ciechi"),
        "organizza": _("Crea tornei e scrivi ai membri nelle squadre che guidi"),
        ".": _("Torna al menu di Orolichess"),
    }
    while True:
        scelta = menu(
            voci,
            show=True,
            keyslist=True,
            p=_("\nScegli un'azione: "),
            numbered=db.get("menu_numerati", False),
            ordered=frequenze_dei_menu.ordine("squadre", db.get("menu_numerati", False)),
        )
        if scelta in (".", None):
            return
        if scelta == "mie":
            _mie(db, token, username)
        elif scelta == "cerca":
            _cerca(db, token, username)
        elif scelta == "organizza":
            _da_organizzare(db, token, username)
        elif scelta == "proposte":
            _elenco([{"id": identificativo, "name": nome} for identificativo, nome in PROPOSTE], db, token, username)
