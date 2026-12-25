# Orologic, Orolichess: i tornei svizzeri di Lichess, scheda e iscrizione.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, modalita' auto).

"""I tornei svizzeri di Lichess: riga, scheda, classifica, iscrizione, ritiro.

Issue 57, tappe 4 e 6 del piano del 22 dicembre 2026; si giocano dall'attesa
del torneo, lichess_attesa_svizzera. Lichess non ha un elenco di tutti gli
svizzeri: stanno dentro le squadre, e da li' si aprono (lichess_squadre). La
scheda che Lichess manda non dice di quale squadra e' il torneo, ne' quanto
passa fra un turno e l'altro: la squadra la passa chi apre la scheda. Non dice
nemmeno se chi la legge e' iscritto, e a che posto: lo si cerca nella
classifica, che ha anche gli iscritti prima dell'inizio. La scheda del
giocatore sul sito, fuori da /api, lo direbbe con una richiesta sola, ma li'
Cloudflare a volte ferma i programmi, con un 403 (24 dicembre 2026).

La forma e' diversa da quella delle arene: il nome sta in name, l'inizio e'
una data ISO e non i millisecondi, lo stato e' una parola, la variante e' la
sola chiave. L'orologio invece e' lo stesso, e cadenza, tempo, variante e
giocabilita' vengono da lichess_tornei.
"""

import copy
import datetime
import re
import time

from GBUtils import Acusticator, dgt, enter_escape, menu

from . import config, frequenze_dei_menu, lichess_tornei, rete, strato, tempo, ui
from .config import _

URL_DELLA_SQUADRA = "https://lichess.org/api/team/{id}/swiss?status={stato}&max={quanti}"
URL_TORNEO = "https://lichess.org/api/swiss/{id}"
URL_CLASSIFICA = "https://lichess.org/api/swiss/{id}/results?nb={nb}"
URL_PAGINA = "https://lichess.org/swiss/{id}"
URL_ISCRIZIONE = "https://lichess.org/api/swiss/{id}/join"
URL_RITIRO = "https://lichess.org/api/swiss/{id}/withdraw"
URL_RISULTATI = "https://lichess.org/api/swiss/{id}/results"
URL_PROFILO = "https://lichess.org/api/account"
# Come comincia il rifiuto a chi non soddisfa le condizioni, minuscolo.
CONDIZIONI_NON_SODDISFATTE = "you don't satisfy"
# Sotto questo numero una condizione non parla di Elo, ma di partite.
ELO_PIU_BASSO = 600
# Lichess manda cinquanta giocatori al secondo: oltre questi l'attesa si dice.
TANTI_GIOCATORI = 100
# Per quanti secondi Lichess puo' dare ancora la scheda di prima.
COPIA_DELLA_SCHEDA = 60
# I tornei appena cambiati o chiusi da qui: per identificativo, quando e la
# scheda nuova, o None se il torneo non c'e' piu'.
_appena_cambiati = {}


def ricorda(id_torneo, scheda):
    """La scheda uscita da una modifica, o None per un torneo sparito: la
    copia che Lichess tiene per un minuto direbbe ancora quella di prima."""
    _appena_cambiati[id_torneo] = (time.time(), copy.deepcopy(scheda))


def leggi_il_torneo(id_torneo):
    """La scheda piu' fresca che c'e', con (scheda, errore)."""
    if id_torneo in _appena_cambiati:
        quando, scheda = _appena_cambiati[id_torneo]
        if scheda is None:
            return None, non_c_e_piu()
        if time.time() - quando < COPIA_DELLA_SCHEDA:
            return copy.deepcopy(scheda), None
    scheda, errore = rete.leggi_json(URL_TORNEO.format(id=id_torneo))
    if getattr(errore, "codice", None) == 404:
        ricorda(id_torneo, None)
        return None, non_c_e_piu()
    if errore:
        return None, errore
    return {"id": id_torneo, **scheda}, None


def sparito(id_torneo):
    """Vero se si sa che il torneo non c'e' piu': chiuso da qui, o non
    trovato."""
    return id_torneo in _appena_cambiati and _appena_cambiati[id_torneo][1] is None


def non_c_e_piu():
    return _("Il torneo non c'e' piu'.")


def _inizio(torneo, oggi, altro_giorno):
    """L'inizio dentro la frase giusta, oggi o un altro giorno."""
    momento = datetime.datetime.fromisoformat(torneo["startsAt"])
    return lichess_tornei._quando(momento.timestamp() * 1000, oggi, altro_giorno)


def _turni(n):
    return _("1 turno") if n == 1 else _("{n} turni").format(n=n)


def _turno_di(torneo):
    return _("turno {t} di {n}").format(t=torneo.get("round", 0), n=torneo.get("nbRounds", 0))


def riga_elenco(torneo):
    """Una riga dell'elenco: nome, tempo, variante, turni, giocatori, orario
    e, se non e' finito, se Orologic non lo puo' giocare."""
    parti = [torneo.get("name", "?"), lichess_tornei._orologio(torneo)]
    chiave, nome = lichess_tornei._variante(torneo)
    if chiave != "standard":
        parti.append(nome)
    if not torneo.get("rated", True):
        parti.append(_("amichevole"))
    stato = torneo.get("status")
    parti.append(_turno_di(torneo) if stato == "started" else _turni(torneo.get("nbRounds", 0)))
    parti.append(lichess_tornei._giocatori(torneo.get("nbPlayers", 0)))
    if stato == "finished":
        parti.append(_inizio(torneo, _("finito, iniziato alle {ora}"), _("finito, iniziato {giorno} alle {ora}")))
    elif stato == "started":
        parti.append(_inizio(torneo, _("iniziato alle {ora}"), _("iniziato {giorno} alle {ora}")))
    else:
        parti.append(_inizio(torneo, _("inizia alle {ora}"), _("inizia {giorno} alle {ora}")))
    if stato != "finished" and not lichess_tornei.giocabile(torneo):
        parti.append(_("non si gioca su Orologic"))
    return ", ".join(parti)


def _fra(secondi):
    """Fra quanto, a parole: oltre l'ora i secondi non servono."""
    return tempo.parlato(secondi if secondi < 3600 else secondi // 60 * 60)


def istante(testo):
    """I secondi dall'epoca di una data ISO di Lichess, o None."""
    try:
        return datetime.datetime.fromisoformat(testo).timestamp()
    except (TypeError, ValueError):
        return None


def _al_prossimo_turno(torneo):
    """I secondi al prossimo turno, o None. Lichess li scrive anche gia'
    contati, ma nella copia che tiene per un minuto: nel rapid e' tutto
    l'intervallo. Dall'ora del turno si ricavano adesso."""
    prossimo = torneo.get("nextRound") or {}
    quando = istante(prossimo.get("at"))
    return prossimo.get("in") if quando is None else max(0, int(quando - time.time()))


def _righe_dello_stato(torneo):
    """A che punto e' il torneo: l'inizio, il turno, o la fine."""
    prossimo = _al_prossimo_turno(torneo)
    stato = torneo.get("status")
    if stato == "finished":
        return [_inizio(torneo, _("Finito, iniziato alle {ora}."), _("Finito, iniziato {giorno} alle {ora}."))]
    if stato != "started":
        inizio = _inizio(torneo, _("Inizia alle {ora}"), _("Inizia {giorno} alle {ora}"))
        return [inizio + "." if prossimo is None else _("{inizio}, fra {t}.").format(inizio=inizio, t=_fra(prossimo))]
    turno = _turno_di(torneo)
    righe = [turno[:1].upper() + turno[1:] + "."]
    in_corso = torneo.get("nbOngoing", 0)
    if in_corso:
        righe.append(_("1 partita in corso.") if in_corso == 1 else _("{n} partite in corso.").format(n=in_corso))
    elif prossimo is not None:
        righe.append(_("Prossimo turno fra {t}.").format(t=_fra(prossimo)))
    elif torneo.get("round", 0) < torneo.get("nbRounds", 0):
        righe.append(_("Il prossimo turno lo decide chi organizza."))
    return righe


def iscrizioni_aperte(torneo):
    """Vero se ci si puo' ancora iscrivere: finche' il turno in corso non
    supera la meta' (Swiss.isEnterable nel sorgente di Lichess, 24 dicembre
    2026). Chi e' gia' iscritto rientra sempre."""
    return torneo.get("status") != "finished" and torneo.get("round", 0) <= torneo.get("nbRounds", 0) // 2


# Il giocatore di cui non si sa se e' iscritto, perche' la sua scheda non si e'
# letta: trattarlo da non iscritto gli toglieva l'attesa e la pausa.
NON_SI_SA = {"ignoto": True}


def _righe_dell_iscrizione(torneo, io, connesso):
    """Se si e' iscritti, o che cosa serve per iscriversi."""
    if io and io.get("ignoto"):
        return []
    if io and io.get("absent"):
        return [_("Sei in pausa nel torneo, al posto {r}.").format(r=io.get("rank", "?"))]
    if io and torneo.get("status") == "started":
        return [_("Sei iscritto, al posto {r}.").format(r=io.get("rank", "?"))]
    if io:
        return [_("Sei iscritto.")]
    if connesso and not iscrizioni_aperte(torneo):
        return [_("Le iscrizioni sono chiuse: si entrava fino al turno {t}.").format(t=torneo.get("nbRounds", 0) // 2)]
    righe = [_("Per iscriverti devi far parte della squadra.")]
    if torneo.get("password"):
        righe.append(_("Per iscriverti serve una password."))
    return righe


def righe_scheda(torneo, squadra=None, io=None, connesso=False, dal_vivo=False):
    """La scheda di uno svizzero, una riga per informazione. squadra e' il
    nome della squadra, quando si sa; io e' la scheda del giocatore, se e'
    iscritto. Le condizioni si leggono senza dire se sono soddisfatte: Lichess
    qui le da' per buone a tutti. dal_vivo, per l'attesa: a che punto e' il
    torneo lo dicono gia' le sue righe, che sono piu' fresche."""
    righe = [torneo.get("name", "?")]
    if squadra:
        righe.append(_("Torneo svizzero della squadra {nome}.").format(nome=squadra))
    righe.append(
        _("{cadenza} {orologio}, {turni}.").format(
            cadenza=lichess_tornei._nomi_delle_cadenze()[lichess_tornei.cadenza(torneo)],
            orologio=lichess_tornei._orologio(torneo),
            turni=_turni(torneo.get("nbRounds", 0)),
        )
    )
    chiave, nome = lichess_tornei._variante(torneo)
    if chiave != "standard":
        righe.append(_("Variante: {v}.").format(v=nome))
    righe.append(_("Valido per il punteggio.") if torneo.get("rated", True) else _("Amichevole."))
    righe.append(lichess_tornei._giocatori(torneo.get("nbPlayers", 0)) + ".")
    if not dal_vivo:
        righe += _righe_dello_stato(torneo)
    elif torneo.get("status") == "created":
        righe.append(_inizio(torneo, _("Inizia alle {ora}"), _("Inizia {giorno} alle {ora}")) + ".")
    posizione = torneo.get("position") or {}
    if posizione.get("name"):
        righe.append(_("Apertura obbligata: {nome}.").format(nome=posizione["name"]))
    elif posizione:
        righe.append(_("La partita comincia da una posizione scelta da chi organizza."))
    if torneo.get("status") != "finished":
        righe += [_("Condizione: {c}.").format(c=v.get("condition")) for v in (torneo.get("verdicts") or {}).get("list", [])]
        righe += _righe_dell_iscrizione(torneo, io, connesso)
        motivo = lichess_tornei.perche_non_si_gioca(torneo)
        if motivo:
            righe.append(motivo)
    return righe


def punti_a_parole(punti):
    """I punti di uno svizzero, che vanno di mezzo in mezzo."""
    interi = int(punti)
    if punti == interi:
        return lichess_tornei._punti(interi)
    if not interi:
        return _("mezzo punto")
    return _("1 punto e mezzo") if interi == 1 else _("{n} punti e mezzo").format(n=interi)


def riga_classifica(giocatore, finito=False):
    """Un giocatore in classifica: nome con il titolo, punti, spareggio, Elo,
    e se e' in pausa. A torneo finito l'assenza non e' piu' una pausa."""
    nome = giocatore.get("username", "?")
    if giocatore.get("title"):
        nome = f"{giocatore['title']} {nome}"
    riga = _("{nome}, {punti}, spareggio {s}, Elo {elo}").format(
        nome=nome,
        punti=punti_a_parole(giocatore.get("points", 0)),
        s=f"{giocatore.get('tieBreak', 0):g}",
        elo=giocatore.get("rating", "?"),
    )
    if giocatore.get("absent") and not finito:
        riga = f"{riga}, {_('in pausa')}"
    return riga


def _classifica(torneo):
    giocatori, errore = rete.leggi_righe_json(URL_CLASSIFICA.format(id=torneo["id"], nb=lichess_tornei.POSTI_IN_CLASSIFICA))
    if errore:
        print(_("Classifica non scaricata. {motivo}").format(motivo=errore))
        return
    if not giocatori:
        print(_("La classifica e' ancora vuota."))
        return
    finito = torneo.get("status") == "finished"
    righe = {str(g.get("rank", i)): riga_classifica(g, finito) for i, g in enumerate(giocatori, 1)}
    menu(righe, show_only=True, ordered=False)


def il_giocatore(giocatori, username):
    """La riga di un giocatore in classifica, o None."""
    nome = str(username).lower()
    return next((g for g in giocatori or () if str(g.get("username", "")).lower() == nome), None)


def _il_giocatore_nel_torneo(torneo, username):
    """Il giocatore nel torneo, con (riga della classifica, errore): posto,
    punti e pausa. (None, None) se non e' iscritto."""
    if torneo.get("nbPlayers", 0) > TANTI_GIOCATORI:
        print(_("Cerco la tua iscrizione, aspetta qualche secondo."))
    giocatori, errore = rete.leggi_righe_json(URL_RISULTATI.format(id=torneo["id"]))
    return (None, errore) if errore else (il_giocatore(giocatori, username), None)


def _non_riuscito(frase, errore):
    Acusticator([400.0, 0.2, 0, config.VOLUME], kind=1)
    print(frase.format(motivo=errore))
    return False


def _perche_non_le_soddisfi(torneo, token):
    """Che cosa manca a chi non soddisfa le condizioni. Con una condizione
    sull'Elo Lichess rifiuta sempre un punteggio provvisorio, anche dentro i
    limiti, e non lo dice (Condition.scala nel sorgente; Gabriele, prova dal
    vivo del 25 dicembre 2026). Il profilo non ha le varianti mai giocate, e
    li' il punteggio e' provvisorio. Se il punteggio non c'entra, o non si
    legge, si ripetono le condizioni."""
    condizioni = [str(v.get("condition")) for v in (torneo.get("verdicts") or {}).get("list", [])]
    # Lo stesso segno e' anche di quante partite servono, al massimo 200: un
    # limite sull'Elo e' piu' grande.
    limiti = [int(n) for c in condizioni for n in re.findall(r"[\u2264\u2265]\s*(\d+)", c)]
    if any(n >= ELO_PIU_BASSO for n in limiti):
        io, _errore = rete.leggi_json(URL_PROFILO, token=token)
        chiave, nome = lichess_tornei._variante(torneo)
        if chiave == "standard":
            chiave = lichess_tornei.cadenza(torneo)
            nome = lichess_tornei._nomi_delle_cadenze()[chiave]
        perfs = io.get("perfs") if isinstance(io, dict) else None
        if perfs and perfs.get(chiave, {"prov": True}).get("prov"):
            return _("Il tuo punteggio {nome} e' ancora provvisorio: finche' lo e', Lichess non ti fa entrare dove c'e' una condizione sull'Elo.").format(nome=nome)
    return " ".join(_("Condizione: {c}.").format(c=c) for c in condizioni)


def spiega_il_rifiuto(errore):
    """Il rifiuto di un'iscrizione nella lingua di chi gioca: Lichess lo
    scrive in inglese (SwissApi.join nel sorgente, 24 dicembre 2026). Un
    motivo che non si conosce resta com'e'."""
    motivo = getattr(errore, "motivo", "").lower()
    for inizio, frase in (
        (CONDIZIONI_NON_SODDISFATTE, _("Non soddisfi le condizioni del torneo.")),
        ("this tournament cannot be entered", _("Il torneo non accetta piu' iscritti.")),
        ("you are joining too many", _("Ti sei iscritto a troppi tornei in poco tempo: riprova piu' tardi.")),
        ("you are not in the team", _("Questo svizzero e' solo per i membri della sua squadra.")),
    ):
        if motivo.startswith(inizio):
            return frase
    return lichess_tornei.spiega_errore(errore)


def _entra_nella_squadra(squadra, token):
    """A chi non e' nella squadra del torneo, l'offerta di entrarci da qui.
    Vero se adesso ne fa parte: una squadra chiusa risponde dopo."""
    from . import lichess_squadre

    if not squadra or not squadra.get("id"):
        print(_("Questo svizzero e' solo per i membri della sua squadra."))
        return False
    nome = squadra.get("name") or squadra["id"]
    print(_("Prima entra nella squadra {nome}: lo svizzero e' solo per i suoi membri.").format(nome=nome))
    # Un Invio tenuto giu' sulla voce iscriviti risponderebbe da se'.
    strato.solo_i_tasti_nuovi()
    if not enter_escape(_("\rVuoi entrare adesso nella squadra? (INVIO per si', ESC per no)\r")):
        return False
    return lichess_squadre.entra_e_dillo(squadra, token)


def iscriviti(torneo, token, squadra=None):
    """Iscrive al torneo, o riprende dopo una pausa. Chiede la password se il
    torneo ne ha una, e la squadra a chi non ne fa parte. Vero se Lichess ha
    accettato. Un torneo finito si riconosce prima: Lichess direbbe di si'
    anche li'."""
    non_riuscita = _("Iscrizione non riuscita. {motivo}")
    if torneo.get("status") == "finished":
        return _non_riuscito(non_riuscita, _("Il torneo e' finito: non ci si iscrive piu'."))
    manca = rete.manca_il_permesso(token, "tournament:write")
    if manca:
        return _non_riuscito(non_riuscita, manca)
    dati = {}
    while True:
        if torneo.get("password") and "password" not in dati:
            dati["password"] = dgt(
                _("Il torneo e' privato: scrivi la password, INVIO per rinunciare: "),
                kind="s",
                default="",
            ).strip()
            if not dati["password"]:
                return False
        # Un tipo solo nell'intestazione Accept, application/json: con due
        # Lichess esegue la richiesta e poi risponde 406.
        _esito, errore = rete.leggi_json(URL_ISCRIZIONE.format(id=torneo["id"]), token=token, metodo="POST", dati=dati)
        if not errore:
            return True
        motivo = getattr(errore, "motivo", "").lower()
        if motivo.startswith("wrong entry code"):
            print(_("La password non e' giusta."))
            dati.pop("password", None)
            # Il torneo ha preso una password dopo la lettura della scheda.
            torneo["password"] = True
        elif motivo.startswith("you are not in the team") and squadra is not None:
            if not _entra_nella_squadra(squadra, token):
                return False
            # Una volta sola: se il rifiuto torna, lo si dice.
            squadra = None
        else:
            frase = str(spiega_il_rifiuto(errore))
            if motivo.startswith(CONDIZIONI_NON_SODDISFATTE):
                frase = f"{frase} {_perche_non_le_soddisfi(torneo, token)}".strip()
            return _non_riuscito(non_riuscita, frase)


def _cominciato(torneo):
    """Vero se il torneo e' cominciato, anche se la scheda e' di prima. Conta
    l'ora del primo turno: quando gli iscritti sono meno di due Lichess sposta
    quella, e startsAt resta com'era."""
    inizio = istante((torneo.get("nextRound") or {}).get("at")) or istante(torneo.get("startsAt"))
    return torneo.get("status") == "started" or (inizio is not None and inizio <= time.time())


def _ha_una_partita_in_corso(torneo, token):
    from .lichess_app import leggi_le_partite_attive

    partite, _errore = leggi_le_partite_attive(token)
    return any(partita.get("swissId") == torneo["id"] for partita in partite or ())


def di_che_la_partita_continua():
    return _("La tua partita di questo turno continua: la trovi nel menu gioca di Orolichess, alla voce riprendi.")


def ritirati(torneo, token, dall_attesa=False):
    """Toglie l'iscrizione a un torneo che non e' cominciato, o mette in
    pausa in uno in corso: i punti restano. Vero se Lichess ha accettato. La
    partita gia' cominciata va avanti, e lo si dice; dall'attesa no, perche'
    lei la apre."""
    _esito, errore = rete.leggi_json(URL_RITIRO.format(id=torneo["id"]), token=token, metodo="POST")
    if errore:
        return _non_riuscito(_("Ritiro non riuscito. {motivo}"), lichess_tornei.spiega_errore(errore))
    Acusticator.play("orologic_torneo_ritiro", volume=config.VOLUME)
    if _cominciato(torneo):
        print(_("Sei in pausa: i punti restano, e puoi rientrare dalla scheda del torneo."))
        if not dall_attesa and _ha_una_partita_in_corso(torneo, token):
            print(di_che_la_partita_continua())
    else:
        print(_("Non sei piu' iscritto al torneo."))
    return True


def creato_da(torneo, username):
    """Vero se il torneo lo ha creato il giocatore: solo lui lo puo' cambiare.
    createdBy e' il suo identificativo, sempre minuscolo."""
    return bool(username) and torneo.get("createdBy") == username.lower()


def voci_scheda(torneo=None, io=None, connesso=False, mio=False):
    """Le voci della scheda di uno svizzero: iscrizione, attesa e ritiro solo
    a chi e' connesso, in un torneo non finito che Orologic puo' giocare;
    gestisci solo a chi l'ha creato, finche' non e' finito."""
    voci = {}
    torneo = torneo or {}
    if connesso and torneo.get("status") in ("created", "started") and lichess_tornei.giocabile(torneo):
        iniziato = torneo["status"] == "started"
        if not io:
            if iscrizioni_aperte(torneo):
                voci["iscriviti"] = _("Entra nel torneo e aspetta il prossimo turno") if iniziato else _("Iscriviti e aspetta il primo turno")
        elif io.get("absent"):
            voci["attesa"] = _("Rientra e aspetta il prossimo turno")
        else:
            voci["attesa"] = _("Aspetta il prossimo turno") if iniziato else _("Aspetta il primo turno")
            voci["ritirati"] = _("Mettiti in pausa nel torneo") if iniziato else _("Togli l'iscrizione")
    voci["classifica"] = _("I punteggi dei giocatori, dal primo")
    if connesso and mio and torneo.get("status") in ("created", "started"):
        voci["gestisci"] = _("Cambia, chiudi o annuncia il torneo che hai creato")
    voci["link"] = _("L'indirizzo del torneo negli appunti")
    voci["."] = _("Torna all'elenco")
    return voci


def _in_attesa(torneo, token, username, db, detto=None):
    from . import lichess_attesa_svizzera

    lichess_attesa_svizzera.attesa(torneo, token, username, db, detto=detto)


def _dopo_la_scelta(scelta, torneo, io, squadra, token, username, db):
    """Le voci che cambiano la scheda. Vero se va riletta."""
    if scelta == "ritirati":
        return ritirati(torneo, token)
    detto = None
    # Per chi e' gia' iscritto iscriversi di nuovo e' innocuo, e toglie la
    # pausa: vale anche quando non si sa.
    if scelta == "iscriviti" or (io and (io.get("absent") or io.get("ignoto"))):
        if not iscriviti(torneo, token, squadra or {}):
            return False
        Acusticator.play("orologic_torneo_iscrizione", volume=config.VOLUME)
        # Lo dice l'attesa, fra i suoi messaggi: stampato prima, spariva
        # dall'area appena lei la prende.
        detto = _("Sei iscritto al torneo svizzero {nome}.").format(nome=torneo.get("name", "?"))
        if torneo.get("nbOngoing") and torneo.get("round", 0) < torneo.get("nbRounds", 0):
            detto += " " + _("Il turno {t} e' gia' cominciato: giochi dal prossimo.").format(t=torneo["round"])
    _in_attesa(torneo, token, username, db, detto)
    return True


def _dopo_il_ritiro(torneo, io):
    """Il giocatore dopo un ritiro riuscito. Non si rilegge: Lichess ci mette
    un attimo a rifare la classifica, e quella di prima offrirebbe ancora
    l'attesa a chi non e' piu' iscritto."""
    return {**(io or {}), "ignoto": False, "absent": True} if _cominciato(torneo) else None


def _leggi_scheda(id_torneo, squadra, token, username, dilla=True):
    """La scheda, letta e detta: (torneo, io), o None se non si legge."""
    torneo, errore = leggi_il_torneo(id_torneo)
    if errore:
        print(_("Torneo non scaricato. {motivo}").format(motivo=errore))
        return None
    io = None
    connesso = bool(token and username)
    if connesso and torneo.get("status") != "finished":
        io, errore = _il_giocatore_nel_torneo(torneo, username)
        if errore:
            io = NON_SI_SA
            print(_("Non so se sei iscritto. {motivo}").format(motivo=errore))
    if dilla:
        for riga in righe_scheda(torneo, (squadra or {}).get("name"), io, connesso):
            print(riga)
    return torneo, io


def scheda(id_torneo, db, squadra=None, token=None, username=None, cambiato=None):
    """La scheda di uno svizzero e il suo menu. squadra e' quella da cui e'
    stata aperta, come la da' Lichess. Lichess tiene la scheda uguale per un
    minuto: si rilegge solo dopo un'iscrizione, un'attesa o un ritiro, che la
    cambiano. cambiato e' dell'elenco che l'ha aperta, per la sua riga: riceve
    la scheda quando cambia, e None quando il torneo non c'e' piu'. La prima
    lettura no, perche' puo' essere piu' vecchia dell'elenco."""
    cambiato = cambiato or (lambda _torneo: None)
    letta = _leggi_scheda(id_torneo, squadra, token, username)
    if letta is None:
        if sparito(id_torneo):
            cambiato(None)
        return
    torneo, io = letta
    while True:
        scelta = menu(
            voci_scheda(torneo, io, bool(token and username), creato_da(torneo, username)),
            show=True,
            keyslist=True,
            p=_("\nScegli: "),
            numbered=db.get("menu_numerati", False),
            ordered=frequenze_dei_menu.ordine("scheda_dello_svizzero", db.get("menu_numerati", False)),
        )
        if scelta in (".", None):
            return
        if scelta == "classifica":
            _classifica(torneo)
        elif scelta == "link":
            ui.copia_negli_appunti(URL_PAGINA.format(id=id_torneo), _("Link del torneo copiato negli appunti."))
        elif scelta == "gestisci":
            from . import lichess_organizza

            prima = torneo
            torneo = lichess_organizza.gestisci(torneo, db, token, squadra, cambiato)
            if torneo is None:
                # Chiuso prima dell'inizio, o quando non si sapeva se era
                # cominciato: quello puo' esserci ancora, e resta in elenco.
                if sparito(id_torneo):
                    cambiato(None)
                return
            if torneo is not prima:
                cambiato(torneo)
        elif scelta in ("iscriviti", "attesa", "ritirati") and _dopo_la_scelta(scelta, torneo, io, squadra, token, username, db):
            if scelta == "ritirati":
                io = _dopo_il_ritiro(torneo, io)
                continue
            letta = _leggi_scheda(id_torneo, squadra, token, username, dilla=False)
            if letta is None:
                if sparito(id_torneo):
                    cambiato(None)
                return
            torneo, io = letta
            cambiato(torneo)
