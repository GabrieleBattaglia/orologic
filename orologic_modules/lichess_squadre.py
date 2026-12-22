# Orologic, Orolichess: le squadre di Lichess.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, modalita' auto).

"""Le squadre di Lichess: le proprie, la ricerca, le proposte e la scheda.

Issue 57: Lichess non elenca i tornei svizzeri da soli, ma solo attraverso
le squadre che li organizzano. Qui si trova una squadra e se ne legge la
scheda. Solo nella finestra: ci arriva la voce squadre di Orolichess.

La ricerca e la scheda di una squadra sono pubbliche. Per dire se si fa
parte di una squadra, e per l'elenco delle proprie, Lichess vuole un token
col permesso team:read; un token che non ce l'ha viene respinto anche dalla
scheda, che allora si legge senza token e non dice niente di chi la legge.
"""

import re
import urllib.parse

from GBUtils import dgt, menu

from . import frequenze_dei_menu, rete, ui
from .config import _

URL_SQUADRA = "https://lichess.org/api/team/{id}"
URL_DELL_UTENTE = "https://lichess.org/api/team/of/{utente}"
URL_RICERCA = "https://lichess.org/api/team/search?{domanda}"
URL_PAGINA = "https://lichess.org/team/{id}"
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
    ("the-blind-bishops", "The Blind Bishops"),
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


def voci_scheda():
    """Le voci della scheda di una squadra."""
    return {
        "link": _("L'indirizzo della squadra negli appunti"),
        ".": _("Torna all'elenco"),
    }


def _scheda(id_squadra, db, token=None):
    """La scheda di una squadra e il suo menu."""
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
            voci_scheda(),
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


def _elenco(squadre, db, token, pagina=1, pagine=1):
    """L'elenco delle squadre, da cui si apre la scheda. Restituisce di
    quante pagine spostarsi, o 0 per tornare al menu delle squadre."""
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
        _scheda(identificativi[scelta], db, token)


def _mie(db, token, username):
    if not token or not username:
        print(_("Devi prima effettuare il login per vedere le tue squadre."))
        return
    manca = rete.manca_il_permesso(token, "team:read")
    if manca:
        print(manca)
        return
    squadre, errore = rete.leggi_json(URL_DELL_UTENTE.format(utente=username), token=token)
    if errore:
        print(_("Squadre non scaricate. {motivo}").format(motivo=errore))
        return
    if not squadre:
        print(_("Non fai parte di nessuna squadra: guarda in cerca o in proposte."))
        return
    _elenco(sorted(squadre, key=lambda s: s.get("name", "").casefold()), db, token)


def _cerca(db, token):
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
        spostamento = _elenco(squadre, db, token, pagina, pagine)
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
            _cerca(db, token)
        elif scelta == "proposte":
            _elenco([{"id": identificativo, "name": nome} for identificativo, nome in PROPOSTE], db, token)
