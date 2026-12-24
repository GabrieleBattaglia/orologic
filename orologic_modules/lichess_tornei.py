# Orologic, Orolichess: i tornei arena di Lichess, da consultare.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""I tornei arena di Lichess: elenco, scheda, classifica, iscrizione e gioco.

Dalla 8.31.0 si consultano; dalla 8.35.0, issue 57, ci si iscrive, ci si
ritira e si gioca. Le arene di una squadra si aprono dalla sua scheda, in
lichess_squadre, e i tornei svizzeri stanno in lichess_svizzeri.

Due vincoli di Lichess decidono come si gioca. Le API di Orologic sono quelle
delle scacchiere elettroniche, che nei tornei ammettono soltanto le cadenze
rapid e classica: ai bullet e ai blitz non ci si iscrive. E Lichess abbina
solo chi sta sulla pagina del torneo, o chi ogni minuto rinnova la richiesta
con pairMeAsap: per questo si gioca dall'attesa del torneo, che rinnova la
richiesta, apre da sola le partite abbinate e, quando la si lascia a torneo
iniziato, mette l'utente in pausa, perche' non venga abbinato mentre e'
altrove.
"""

import datetime
import sys
import time

from GBUtils import Acusticator, dgt, key, menu

from . import (
    config,
    frequenze_dei_menu,
    lichess_eventi,
    rete,
    storage,
    strato,
    tempo,
    ui,
    varianti,
)
from .config import _

URL_ELENCO = "https://lichess.org/api/tournament"
URL_DELLA_SQUADRA = "https://lichess.org/api/team/{id}/arena?status={stato}&max={quanti}"
URL_TORNEO = "https://lichess.org/api/tournament/{id}"
URL_CLASSIFICA = "https://lichess.org/api/tournament/{id}/results?nb={nb}"
URL_PAGINA = "https://lichess.org/tournament/{id}"
URL_ISCRIZIONE = "https://lichess.org/api/tournament/{id}/join"
URL_RITIRO = "https://lichess.org/api/tournament/{id}/withdraw"
# Le sole cadenze che le API delle scacchiere ammettono nei tornei.
CADENZE_GIOCABILI = ("rapid", "classical")
# Lichess lascia valida la richiesta pairMeAsap per un minuto: la si rinnova
# un po' prima.
RINNOVO_RICHIESTA = 50
AGGIORNA_TORNEO = 30
# A ridosso dell'inizio il torneo si rilegge piu' spesso, ma non piu' di
# una volta ogni tre secondi.
RILETTURA_ALL_INIZIO = 3
POSTI_IN_CLASSIFICA = 50
# Gli stati di un torneo arena nelle risposte di Lichess.
IN_ARRIVO, IN_CORSO, FINITO = 10, 20, 30


def cadenza(torneo):
    """La cadenza come la calcola Lichess: la durata stimata di una partita e'
    il tempo base piu' quaranta volte l'incremento. L'ultrabullet sta con il
    bullet, perche' nell'elenco ne compaiono pochi."""
    orologio = torneo.get("clock") or {}
    stima = orologio.get("limit", 0) + 40 * orologio.get("increment", 0)
    if stima < 180:
        return "bullet"
    if stima < 480:
        return "blitz"
    if stima < 1500:
        return "rapid"
    return "classical"


def _nomi_delle_cadenze():
    return {
        "bullet": _("Bullet"),
        "blitz": _("Blitz"),
        "rapid": _("Rapido"),
        "classical": _("Classico"),
    }


def _orologio(torneo):
    """Il tempo come lo scrive Lichess, minuti piu' secondi: 3+2, 0.5+0."""
    orologio = torneo.get("clock") or {}
    return f"{orologio.get('limit', 0) / 60:g}+{orologio.get('increment', 0)}"


def _quando(millisecondi, oggi, altro_giorno):
    """L'ora, e il giorno quando non e' oggi, dentro la frase giusta."""
    # Lichess da' i millisecondi dall'epoca, in UTC: si passa all'ora locale.
    utc = datetime.UTC
    momento = datetime.datetime.fromtimestamp(millisecondi / 1000, tz=utc).astimezone()
    ora = momento.strftime("%H:%M")
    if momento.date() == datetime.datetime.now(tz=utc).astimezone().date():
        return oggi.format(ora=ora)
    giorno = config.format_date_italian(momento, include_time=False)
    return altro_giorno.format(giorno=giorno, ora=ora)


def _giocatori(n):
    return _("1 giocatore") if n == 1 else _("{n} giocatori").format(n=n)


def riga_elenco(torneo, segna=False):
    """Una riga dell'elenco: nome, tempo, variante, giocatori e orario. Con
    segna dice anche se un torneo non finito non si gioca su Orologic. Quelli
    finiti stanno solo negli elenchi delle squadre."""
    parti = [torneo.get("fullName", "?"), _orologio(torneo)]
    chiave, nome = _variante(torneo)
    if chiave != "standard":
        parti.append(nome)
    if not torneo.get("rated", True):
        parti.append(_("amichevole"))
    parti.append(_giocatori(torneo.get("nbPlayers", 0)))
    if torneo.get("status") == IN_CORSO:
        parti.append(
            _quando(
                torneo.get("finishesAt", 0),
                _("in corso fino alle {ora}"),
                _("in corso fino a {giorno} alle {ora}"),
            )
        )
    elif torneo.get("status") == FINITO:
        parti.append(
            _quando(
                torneo.get("finishesAt", 0),
                _("finito alle {ora}"),
                _("finito {giorno} alle {ora}"),
            )
        )
    else:
        parti.append(
            _quando(
                torneo.get("startsAt", 0),
                _("inizia alle {ora}"),
                _("inizia {giorno} alle {ora}"),
            )
        )
    if segna and torneo.get("status") != FINITO and not giocabile(torneo):
        parti.append(_("non si gioca su Orologic"))
    return ", ".join(parti)


def voci_per_riga(tornei, riga):
    """Le voci di un elenco di tornei per la finestra, e il torneo di ognuna.
    La chiave e' la riga intera, che cosi' comincia dal nome: con
    l'identificativo per chiave voce e braille partivano da otto lettere a
    caso (Gabriele, 22 dicembre 2026). Due righe uguali si distinguono
    dall'identificativo, in fondo."""
    voci, scelti = {}, {}
    for torneo in tornei:
        chiave = riga(torneo)
        if chiave in voci:
            chiave = f"{chiave}, {torneo['id']}"
        voci[chiave] = ""
        scelti[chiave] = torneo
    return voci, scelti


def tornei_da_elencare(dati, scelta):
    """I tornei della cadenza scelta, o di tutte con scelta None: prima
    quelli in corso, per ora di fine, poi quelli in arrivo, per ora
    d'inizio. Quelli finiti restano fuori."""
    in_corso = [t for t in dati.get("started", []) if scelta in (None, cadenza(t))]
    in_arrivo = [t for t in dati.get("created", []) if scelta in (None, cadenza(t))]
    in_corso.sort(key=lambda t: t.get("finishesAt", 0))
    in_arrivo.sort(key=lambda t: t.get("startsAt", 0))
    return in_corso + in_arrivo


def _variante(torneo, dall_elenco=None):
    """Chiave e nome della variante. Nell'elenco Lichess la da' come oggetto,
    con il nome; nella scheda solo come chiave, e il nome si prende
    dall'elenco da cui il torneo e' stato scelto."""
    variante = torneo.get("variant") or "standard"
    if isinstance(variante, dict):
        return variante.get("key", "standard"), variante.get("name", "?")
    if dall_elenco:
        return _variante(dall_elenco)
    return variante, varianti.nome_della_chiave(variante) or variante.capitalize()


def righe_scheda(torneo, dall_elenco=None, connesso=False):
    """La scheda di un torneo, una riga per informazione. L'esito delle
    condizioni si dice solo a chi e' connesso: senza token Lichess le da'
    per soddisfatte, e la frase sarebbe falsa."""
    nomi = _nomi_delle_cadenze()
    righe = [torneo.get("fullName", "?")]
    righe.append(
        _("{cadenza} {orologio}, durata {m} minuti.").format(
            cadenza=nomi[cadenza(torneo)],
            orologio=_orologio(torneo),
            m=torneo.get("minutes", 0),
        )
    )
    chiave, nome = _variante(torneo, dall_elenco)
    if chiave != "standard":
        righe.append(_("Variante: {v}.").format(v=nome))
    righe.append(
        _("Valido per il punteggio.") if torneo.get("rated", True) else _("Amichevole.")
    )
    righe.append(_giocatori(torneo.get("nbPlayers", 0)) + ".")
    if torneo.get("isFinished"):
        righe.append(_("Finito."))
    elif torneo.get("isStarted"):
        righe.append(
            _("In corso, finisce fra {t}.").format(
                t=tempo.parlato(torneo.get("secondsToFinish", 0))
            )
        )
    else:
        righe.append(
            _("Inizia fra {t}.").format(t=tempo.parlato(torneo.get("secondsToStart", 0)))
        )
    posizione = torneo.get("position") or {}
    if posizione.get("name"):
        righe.append(_("Apertura obbligata: {nome}.").format(nome=posizione["name"]))
    for verdetto in (torneo.get("verdicts") or {}).get("list", []):
        if not connesso:
            righe.append(_("Condizione: {c}.").format(c=verdetto.get("condition")))
            continue
        esito = (
            _("soddisfatta") if verdetto.get("verdict") == "ok" else _("non soddisfatta")
        )
        righe.append(
            _("Condizione: {c}, {esito}.").format(c=verdetto.get("condition"), esito=esito)
        )
    io = torneo.get("me")
    if io and io.get("withdraw"):
        righe.append(_("Sei in pausa nel torneo, al posto {r}.").format(r=io.get("rank", "?")))
    elif io:
        righe.append(_("Sei iscritto, al posto {r}.").format(r=io.get("rank", "?")))
    podio = torneo.get("podium") or []
    if podio:
        righe.append(
            _("Podio: {nomi}.").format(nomi=", ".join(p.get("name", "?") for p in podio))
        )
    return righe


def giocabile(torneo):
    """Vero se il torneo ha una cadenza e una variante che Orologic puo'
    giocare. Prima contava solo la cadenza, e un'arena rapid in una variante
    offriva l'iscrizione, con partite perse a tempo (R154)."""
    return perche_non_si_gioca(torneo) is None


def perche_non_si_gioca(torneo):
    """La frase della scheda che dice perche' il torneo non si gioca su
    Orologic, o None se si gioca."""
    from . import lichess_board

    if cadenza(torneo) not in CADENZE_GIOCABILI:
        return _(
            "Su Orologic si giocano solo i tornei rapid e classici: Lichess "
            "vieta il bullet e il blitz ai programmi come questo."
        )
    chiave, nome = _variante(torneo)
    if not lichess_board.variante_giocabile(chiave):
        return _("Orologic non conosce la variante {variante}: questo torneo si gioca sul sito.").format(variante=nome)
    return None


def spiega_errore(errore):
    """Il rifiuto di Lichess in parole. Quando Lichess nomina il permesso
    che manca, lo dice gia' la rete; un 403 senza motivo, su un torneo, e' di
    tournament:write. Guarda codice e motivo, non la frase (issue 57)."""
    if getattr(errore, "codice", None) == 403 and not getattr(errore, "motivo", ""):
        return rete.frase_del_permesso("tournament:write")
    return errore


def iscriviti(torneo, token):
    """Iscrive al torneo, o lo riprende dopo una pausa, chiedendo a Lichess
    di abbinare subito. Chiede la password ai tornei privati e la squadra
    alle battaglie a squadre. Restituisce vero se Lichess ha accettato. Un
    token senza il permesso si riconosce prima delle domande (issue 57)."""
    manca = rete.manca_il_permesso(token, "tournament:write")
    if manca:
        Acusticator([400.0, 0.2, 0, config.VOLUME], kind=1)
        print(_("Iscrizione non riuscita. {motivo}").format(motivo=manca))
        return False
    dati = {"pairMeAsap": "true"}
    if torneo.get("private"):
        password = dgt(
            _("Il torneo e' privato: scrivi la password, INVIO per rinunciare: "),
            kind="s",
            default="",
        ).strip()
        if not password:
            return False
        dati["password"] = password
    voci = squadre_del_torneo(torneo)
    if voci:
        squadra = menu(
            voci,
            show=True,
            numbered=True,
            ordered=False,
            p=_("Torneo a squadre: scegli la tua squadra (ESC per rinunciare): "),
        )
        if squadra is None:
            return False
        dati["team"] = squadra
    riuscito, errore = rete.invia(
        URL_ISCRIZIONE.format(id=torneo["id"]), token=token, dati=dati
    )
    if not riuscito:
        Acusticator([400.0, 0.2, 0, config.VOLUME], kind=1)
        print(_("Iscrizione non riuscita. {motivo}").format(motivo=spiega_errore(errore)))
        return False
    return True


def ritirati(torneo, token):
    """Lascia un torneo che non e' cominciato, o si mette in pausa in uno in
    corso: punti e serie restano. Restituisce vero se Lichess ha accettato."""
    riuscito, errore = rete.invia(URL_RITIRO.format(id=torneo["id"]), token=token)
    if not riuscito:
        print(_("Ritiro non riuscito. {motivo}").format(motivo=spiega_errore(errore)))
        return False
    Acusticator.play("orologic_torneo_ritiro", volume=config.VOLUME)
    if torneo.get("isStarted"):
        print(
            _(
                "Sei in pausa nel torneo: punti e serie restano. Per rientrare, "
                "scegli la voce attesa nella scheda del torneo."
            )
        )
    else:
        print(_("Non sei piu' iscritto al torneo."))
    return True


def in_pausa(torneo):
    """Vero se l'utente e' iscritto ma in pausa: Lichess lo dice in me."""
    return bool((torneo.get("me") or {}).get("withdraw"))


def _punti(punti):
    return _("1 punto") if punti == 1 else _("{n} punti").format(n=punti)


def punti_dell_utente(torneo, username=None):
    """I punti dell'utente, dalla classifica che Lichess manda col torneo, o
    None se non c'e'."""
    for giocatore in (torneo.get("standing") or {}).get("players") or ():
        if username and str(giocatore.get("name", "")).lower() == username.lower():
            return giocatore.get("score")
    return None


def riga_attesa(torneo, username=None):
    """La riga che si riscrive nell'attesa: stato, posto, punti, pausa e
    tempo. Prima i punti e la pausa non c'erano, e la voce diceva la riga
    quando cambiavano, senza dirli (R162)."""
    io = torneo.get("me") or {}
    if torneo.get("isFinished"):
        return _("Torneo finito.")
    if not torneo.get("isStarted"):
        return _("Inizia fra {t}").format(
            t=tempo.compatto(max(0, torneo.get("secondsToStart", 0)))
        )
    fine = tempo.compatto(max(0, torneo.get("secondsToFinish", 0)))
    punti = punti_dell_utente(torneo, username)
    if io.get("rank") and punti is not None:
        riga = _("Posto {r}, {punti}, fine fra {t}").format(r=io["rank"], punti=_punti(punti), t=fine)
    elif io.get("rank"):
        riga = _("Posto {r}, fine fra {t}").format(r=io["rank"], t=fine)
    else:
        riga = _("In attesa, fine fra {t}").format(t=fine)
    if io.get("withdraw"):
        riga = _("In pausa. {riga}").format(riga=riga)
    return riga


def stato_dell_attesa(torneo, username=None):
    """Quello per cui la voce dice la riga dell'attesa: lo stato del torneo,
    il posto in classifica e i punti, che si leggono nella classifica di
    Lichess quando ci sei. I secondi no. Scelta di Gabriele del 26 novembre
    2026: prima il confronto toglieva tutte le cifre, e la voce taceva anche
    sul posto (R77, R139)."""
    io = torneo.get("me") or {}
    return (bool(torneo.get("isFinished")), bool(torneo.get("isStarted")), io.get("rank"), punti_dell_utente(torneo, username), bool(io.get("withdraw")))


def _aiuto_attesa():
    print(_("Attesa del torneo. Lichess ti abbina da solo, e la partita si apre qui."))
    print(_("c: classifica dei primi cinquanta"))
    print(_("s: scheda del torneo"))
    print(_("g: riprendi la tua partita in corso nel torneo"))
    print(_("?: questo aiuto"))
    print(_("ESC: esci dall'attesa; a torneo iniziato ti mette in pausa"))


def squadre_del_torneo(torneo):
    """Le squadre di una battaglia a squadre come {id: nome}. Lichess le
    manda come oggetto, come coppie, o, nell'elenco dei tornei, come soli id:
    prima dict di una lista di stringhe sollevava (R81). Nella scheda vera
    l'oggetto va dall'id alla coppia di nome e simbolo, come ["21Community",
    "objects.coin"], e del valore conta il nome (R124)."""
    squadre = (torneo.get("teamBattle") or {}).get("teams") or {}
    if isinstance(squadre, dict):
        return {str(chiave): str(nome[0] if isinstance(nome, (list, tuple)) and nome else nome) for chiave, nome in squadre.items()}
    voci = {}
    for squadra in squadre if isinstance(squadre, list) else ():
        if isinstance(squadra, (list, tuple)) and len(squadra) >= 2:
            voci[str(squadra[0])] = str(squadra[1])
        elif isinstance(squadra, dict) and squadra.get("id"):
            voci[str(squadra["id"])] = str(squadra.get("name") or squadra["id"])
        elif isinstance(squadra, str) and squadra:
            voci[squadra] = squadra
    return voci


def _scrivi_riga(testo):
    ui.pulisci_riga()
    sys.stdout.write("\r" + testo + "\r")
    sys.stdout.flush()


# I giocatori di una pagina della classifica del torneo, per Lichess.
GIOCATORI_PER_PAGINA = 10


def _aggiorna(id_torneo, token, username=None):
    """Rilegge il torneo: i dati nuovi, o None se la lettura non riesce, e
    allora il chiamante tiene quelli che ha, con il loro orologio. Se
    l'utente non sta nella pagina di classifica che Lichess manda, la prima,
    si chiede la sua: prima i suoi punti si vedevano solo li' (R162)."""
    nuovo, errore = rete.leggi_json(URL_TORNEO.format(id=id_torneo), token=token)
    if errore or not isinstance(nuovo, dict):
        return None
    nuovo.setdefault("id", id_torneo)
    posto = (nuovo.get("me") or {}).get("rank")
    if username and posto and punti_dell_utente(nuovo, username) is None:
        pagina = (int(posto) - 1) // GIOCATORI_PER_PAGINA + 1
        if pagina > 1:
            sua, errore = rete.leggi_json(URL_TORNEO.format(id=id_torneo) + f"?page={pagina}", token=token)
            if not errore and isinstance(sua, dict) and sua.get("standing"):
                nuovo["standing"] = sua["standing"]
    return nuovo


def _con_i_punti_di_prima(nuovo, vecchio, username):
    """Se la lettura nuova del torneo non ha i punti dell'utente e il posto
    e' lo stesso, tiene la classifica di prima: i punti arrivano da una
    seconda richiesta, che puo' mancare, e senza la riga li perdeva e la
    voce ripeteva l'annuncio a ogni rilettura, senza cambi (R177)."""
    if punti_dell_utente(nuovo, username) is not None or punti_dell_utente(vecchio, username) is None:
        return
    if (nuovo.get("me") or {}).get("rank") == (vecchio.get("me") or {}).get("rank"):
        nuovo["standing"] = vecchio.get("standing")


def _rinnova(id_torneo, token):
    """Chiede a Lichess di abbinare subito; vale un minuto. A chi e' gia'
    iscritto non servono password ne' squadra. Restituisce (riuscito,
    errore)."""
    return rete.invia(
        URL_ISCRIZIONE.format(id=id_torneo), token=token, dati={"pairMeAsap": "true"}
    )


def _gioca(partita_id, token, username):
    from . import lichess_board

    print()
    lichess_board.play_game(partita_id, token, username)


def _in_vista(torneo, partenza):
    """Il torneo con i secondi che corrono dall'ultima lettura riuscita."""
    trascorsi = int(time.monotonic() - partenza)
    vista = dict(torneo)
    for chiave in ("secondsToStart", "secondsToFinish"):
        if chiave in vista:
            vista[chiave] = max(0, vista[chiave] - trascorsi)
    return vista


def attesa(torneo, token, username, db):
    """L'attesa del torneo: rinnova la richiesta di abbinamento, apre le
    partite che Lichess abbina e si riscrive su una riga con il tempo che
    corre. All'uscita, a torneo iniziato, mette in pausa. I tasti li legge
    key: con kbhit la finestra la prendeva per il prompt delle mosse, che si
    riscrive senza dirlo, e la voce taceva anche sui cambi di posto e di punti
    (issue 96)."""
    id_torneo = torneo["id"]
    if username:
        lichess_eventi.avvia(token, username)
    lichess_eventi.entra_in_attesa(id_torneo)
    _aiuto_attesa()
    letto = time.time()
    partenza = time.monotonic()
    rinnovato = time.time()
    rifiuto_detto = False
    # La forma della riga dell'attesa senza le cifre, per riconoscere il
    # solo scorrere dei secondi (R77).
    ultima_forma = None
    iniziato = bool(torneo.get("isStarted"))
    # Le partite gia' aperte o lasciate non si riaprono da sole: Lichess le
    # rimanda a ogni riapertura del flusso. Le riprende il tasto g.
    giocate = set()
    try:
        while True:
            partita = lichess_eventi.partita_di_torneo()
            if partita and partita.get("gameId") in giocate:
                partita = None
            if partita is None:
                in_corso = (torneo.get("me") or {}).get("gameId")
                if in_corso and in_corso not in giocate:
                    partita = {"gameId": in_corso}
            if partita:
                if not partita.get("suonata"):
                    Acusticator.play("orologic_torneo_abbinamento", volume=config.VOLUME)
                avversario = (partita.get("opponent") or {}).get("username")
                print()
                if avversario:
                    print(_("Abbinamento: giochi contro {u}.").format(u=avversario))
                else:
                    print(_("Hai una partita in corso nel torneo: la riapro."))
                giocate.add(partita["gameId"])
                _gioca(partita["gameId"], token, username)
                print(_("Sei di nuovo nell'attesa del torneo."))
                _rinnova(id_torneo, token)
                rinnovato = time.time()
                letto = time.time()
                nuovo = _aggiorna(id_torneo, token, username)
                if nuovo:
                    _con_i_punti_di_prima(nuovo, torneo, username)
                    torneo, partenza = nuovo, time.monotonic()
            adesso = time.time()
            vista = _in_vista(torneo, partenza)
            # A ridosso dell'inizio si rilegge spesso, ma non a ogni giro:
            # un limite di frequenza di Lichess fermerebbe anche le partite.
            sta_per_iniziare = not vista.get("isStarted") and not vista.get(
                "secondsToStart", 1
            )
            intervallo = RILETTURA_ALL_INIZIO if sta_per_iniziare else AGGIORNA_TORNEO
            if adesso - letto >= intervallo:
                letto = adesso
                nuovo = _aggiorna(id_torneo, token, username)
                if nuovo:
                    _con_i_punti_di_prima(nuovo, torneo, username)
                    torneo, partenza = nuovo, time.monotonic()
                    vista = _in_vista(torneo, partenza)
            if torneo.get("isStarted") and not iniziato:
                # Appena comincia si chiede subito l'abbinamento: prima
                # dell'inizio pairMeAsap non vale.
                iniziato = True
                rinnovato = 0.0
            if torneo.get("isFinished"):
                Acusticator.play("orologic_torneo_finito", volume=config.VOLUME)
                print()
                posto = (torneo.get("me") or {}).get("rank")
                if posto:
                    print(_("Il torneo e' finito: sei arrivato al posto {r}.").format(r=posto))
                else:
                    print(_("Il torneo e' finito."))
                return
            if adesso - rinnovato >= RINNOVO_RICHIESTA and not torneo.get(
                "pairingsClosed"
            ):
                riuscito, errore = _rinnova(id_torneo, token)
                rinnovato = adesso
                if riuscito:
                    rifiuto_detto = False
                elif not rifiuto_detto:
                    rifiuto_detto = True
                    print()
                    print(
                        _("Lichess non ha accettato la richiesta di abbinamento. {motivo}").format(
                            motivo=spiega_errore(errore)
                        )
                    )
            # La riga si riscrive ogni secondo: nella finestra va alla barra
            # braille ma non si annuncia, come il prompt della partita, se
            # non quando cambiano stato, posto o punti (R77, R139).
            riga = riga_attesa(vista, username)
            forma = stato_dell_attesa(vista, username)
            if forma == ultima_forma:
                with strato.rinfresco():
                    _scrivi_riga(riga)
            else:
                ultima_forma = forma
                _scrivi_riga(riga)
            tasto = key(attesa=1).lower()
            # Vuoto se il secondo passa senza tasti; le frecce e gli altri
            # tasti speciali hanno un nome, e qui non servono.
            if len(tasto) != 1:
                continue
            print()
            if tasto in ("\x1b", "."):
                if torneo.get("isStarted") and not torneo.get("isFinished"):
                    ritirati(torneo, token)
                else:
                    print(
                        _(
                            "Resti iscritto. Quando il torneo comincia, torna "
                            "nell'attesa: Lichess abbina solo chi e' presente."
                        )
                    )
                return
            if tasto == "c":
                _classifica(id_torneo, token)
            elif tasto == "s":
                for riga in righe_scheda(vista, connesso=True):
                    print(riga)
            elif tasto == "g":
                in_corso = (torneo.get("me") or {}).get("gameId")
                if in_corso:
                    giocate.discard(in_corso)
                else:
                    print(_("Non hai partite in corso nel torneo."))
            elif tasto == "?":
                _aiuto_attesa()
            else:
                print(_("Tasto non previsto: ? per l'aiuto."))
    finally:
        lichess_eventi.esci_dall_attesa()


def riga_classifica(giocatore):
    """Un giocatore in classifica: nome con il titolo, punti ed Elo."""
    nome = giocatore.get("username", "?")
    if giocatore.get("title"):
        nome = f"{giocatore['title']} {nome}"
    punti = giocatore.get("score", 0)
    testo_punti = _("1 punto") if punti == 1 else _("{n} punti").format(n=punti)
    return _("{nome}, {punti}, Elo {elo}").format(
        nome=nome, punti=testo_punti, elo=giocatore.get("rating", "?")
    )


def _classifica(id_torneo, token):
    giocatori, errore = rete.leggi_righe_json(
        URL_CLASSIFICA.format(id=id_torneo, nb=POSTI_IN_CLASSIFICA), token=token
    )
    if errore:
        print(_("Classifica non scaricata. {motivo}").format(motivo=errore))
        return
    if not giocatori:
        print(_("La classifica e' ancora vuota."))
        return
    # Le chiavi sono i posti, nell'ordine di Lichess: menu le mostra a
    # pagine, e ordinate come stringhe metterebbe il 10 prima del 2.
    righe = {str(g.get("rank", i)): riga_classifica(g) for i, g in enumerate(giocatori, 1)}
    menu(righe, show_only=True, ordered=False)


def voci_scheda(torneo, dall_elenco=None, connesso=False):
    """Le voci della scheda: iscrizione, attesa e ritiro solo a chi e'
    connesso, in un torneo non finito e di una cadenza giocabile. Chi e' in
    pausa puo' solo rientrare."""
    voci = {}
    if connesso and not torneo.get("isFinished") and giocabile(dall_elenco or torneo):
        io = torneo.get("me")
        if not io:
            voci["iscriviti"] = _("Entra nel torneo e aspetta l'abbinamento")
        elif in_pausa(torneo):
            voci["attesa"] = _("Rientra e aspetta l'abbinamento")
        else:
            voci["attesa"] = _("Aspetta il prossimo abbinamento")
            voci["ritirati"] = (
                _("Mettiti in pausa nel torneo")
                if torneo.get("isStarted")
                else _("Togli l'iscrizione")
            )
    voci["classifica"] = _("I punteggi dei giocatori, dal primo")
    voci["link"] = _("L'indirizzo del torneo negli appunti")
    voci["."] = _("Torna all'elenco")
    return voci


def _scheda(dall_elenco, token, db, username=None):
    """La scheda di un torneo e il suo menu. Si rilegge e si ridice solo dopo
    un'iscrizione, un'attesa o un ritiro, che la cambiano."""
    id_torneo = dall_elenco["id"]
    da_leggere = True

    def per_l_attesa(torneo):
        """Il torneo riletto come lo rilegge l'attesa, con la seconda
        richiesta per i punti di chi sta oltre la prima pagina: prima la
        prima riga non li aveva, e alla prima rilettura la voce ripeteva
        l'annuncio senza cambi (R212). Senza rete, quello di prima."""
        nuovo = _aggiorna(id_torneo, token, username) or torneo
        # Rientrato, la pausa e' finita anche se Lichess la dice ancora
        # (R177).
        if isinstance(nuovo.get("me"), dict) and isinstance(torneo.get("me"), dict) and torneo["me"].get("withdraw") is False:
            nuovo["me"]["withdraw"] = False
        return nuovo

    while True:
        if da_leggere:
            torneo, errore = rete.leggi_json(URL_TORNEO.format(id=id_torneo), token=token)
            if errore:
                print(_("Torneo non scaricato. {motivo}").format(motivo=errore))
                return
            torneo.setdefault("id", id_torneo)
            for riga in righe_scheda(torneo, dall_elenco, connesso=bool(token)):
                print(riga)
            motivo = perche_non_si_gioca(dall_elenco)
            if token and not torneo.get("isFinished") and motivo:
                print(motivo)
            da_leggere = False
        scelta = menu(
            voci_scheda(torneo, dall_elenco, connesso=bool(token)),
            show=True,
            keyslist=True,
            p=_("\nScegli: "),
            numbered=db.get("menu_numerati", False),
            ordered=frequenze_dei_menu.ordine("scheda_del_torneo", db.get("menu_numerati", False)),
        )
        if scelta in (".", None):
            return
        if scelta == "classifica":
            _classifica(id_torneo, token)
        elif scelta == "link":
            ui.copia_negli_appunti(
                URL_PAGINA.format(id=id_torneo),
                _("Link del torneo copiato negli appunti."),
            )
        elif scelta == "iscriviti":
            if iscriviti(torneo, token):
                Acusticator.play("orologic_torneo_iscrizione", volume=config.VOLUME)
                print(_("Sei iscritto al torneo."))
                attesa(per_l_attesa(torneo), token, username, db)
            da_leggere = True
        elif scelta == "attesa":
            # Chi e' gia' iscritto rientra con la sola richiesta di
            # abbinamento, che toglie anche la pausa: password e squadra
            # Lichess le ha gia'.
            riuscito, errore = _rinnova(id_torneo, token)
            if riuscito:
                # Rientrato, la pausa e' finita, anche se i dati letti prima
                # la dicono ancora: prima riga e voce dicevano "In pausa."
                # per trenta secondi (R177).
                if isinstance(torneo.get("me"), dict):
                    torneo["me"]["withdraw"] = False
                attesa(per_l_attesa(torneo), token, username, db)
            else:
                Acusticator([400.0, 0.2, 0, config.VOLUME], kind=1)
                print(_("Rientro non riuscito. {motivo}").format(motivo=spiega_errore(errore)))
            da_leggere = True
        elif scelta == "ritirati":
            ritirati(torneo, token)
            da_leggere = True


def _cadenze_del_menu():
    """Le cadenze nel menu dei tornei: la chiave dice gia' il nome, la voce
    dice i minuti (Gabriele, 4 dicembre 2026)."""
    return {
        "bullet": _("Meno di 3 minuti"),
        "blitz": _("Da 3 a 8 minuti"),
        "rapid": _("Da 8 a 25 minuti"),
        "classical": _("Da 25 minuti in su"),
    }


def _tutte_le_arene():
    """Vero se l'elenco ufficiale mostra anche bullet e blitz: nel terminale
    sempre, nella finestra se lo dice l'impostazione. Si rilegge ogni volta,
    perche' le impostazioni si aprono anche da dentro Orolichess."""
    return not strato.con_la_plancia() or bool(storage.LoadDB().get("arene_tutte"))


def _voci_delle_cadenze(tutte_le_arene):
    voci = _cadenze_del_menu()
    if tutte_le_arene:
        voci["tutte"] = _("Senza filtro di cadenza")
    else:
        voci = {chiave: voci[chiave] for chiave in CADENZE_GIOCABILI}
        voci["tutte"] = _("Rapid e classiche insieme")
    voci["."] = _("Torna al menu di Orolichess")
    return voci


def menu_tornei(db, token=None, username=None):
    """Voce Tornei di Orolichess: cadenza, elenco, scheda e classifica; con il
    token anche iscrizione, ritiro e gioco. Nella finestra un'impostazione
    dice se mostrare anche bullet e blitz, che si guardano soltanto e lo
    dicono nella loro riga (issue 57)."""
    dati, errore = rete.leggi_json(URL_ELENCO, token=token)
    if errore:
        print(_("Elenco dei tornei non scaricato. {motivo}").format(motivo=errore))
        return
    while True:
        tutte_le_arene = _tutte_le_arene()
        scelta = menu(
            _voci_delle_cadenze(tutte_le_arene),
            show=True,
            keyslist=True,
            p=_("\nTornei arena, scegli la cadenza: "),
            numbered=db.get("menu_numerati", False),
            ordered=frequenze_dei_menu.ordine("tornei", db.get("menu_numerati", False)),
        )
        if scelta in (".", None):
            return
        tornei = tornei_da_elencare(dati, None if scelta == "tutte" else scelta)
        if not tutte_le_arene:
            tornei = [t for t in tornei if cadenza(t) in CADENZE_GIOCABILI]
        if not tornei:
            print(_("Nessun torneo di questa cadenza in corso o in arrivo."))
            continue
        print(
            _("{n} tornei, prima quelli in corso.").format(n=len(tornei))
            if len(tornei) > 1
            else _("1 torneo.")
        )
        if strato.con_la_plancia():
            elenco, scelti = voci_per_riga(tornei, lambda t: riga_elenco(t, segna=True))
        else:
            elenco = {t["id"]: riga_elenco(t) for t in tornei}
            scelti = {t["id"]: t for t in tornei}
        # Dalla scheda si torna all'elenco, e da qui con ESC alle cadenze.
        while True:
            if len(tornei) == 1:
                # Con una voce sola menu la restituisce subito, senza
                # chiedere: nel ciclo la scheda si riapriva all'infinito, e
                # dalla 8.32.1 non si usciva piu' dai tornei. Qui la scheda si
                # apre una volta, e all'uscita si torna alle cadenze.
                _scheda(tornei[0], token, db, username)
                break
            scelto = menu(
                elenco,
                show=True,
                numbered=True,
                ordered=False,
                p=_("Scegli un torneo (ESC per tornare alle cadenze): "),
            )
            if scelto is None:
                break
            _scheda(scelti[scelto], token, db, username)
