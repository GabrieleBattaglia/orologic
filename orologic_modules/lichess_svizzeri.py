# Orologic, Orolichess: i tornei svizzeri di Lichess, da consultare.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, modalita' auto).

"""I tornei svizzeri di Lichess: riga, scheda e classifica.

Issue 57, tappa 4 del piano del 22 dicembre 2026; per giocarli si aspetta la
tappa 6. Lichess non ha un elenco di tutti gli svizzeri: stanno dentro le
squadre, e da li' si aprono (lichess_squadre). La scheda che Lichess manda non
dice di quale squadra e' il torneo, ne' quanto passa fra un turno e l'altro:
la squadra la passa chi apre la scheda, l'intervallo non si puo' sapere.

La forma e' diversa da quella delle arene: il nome sta in name, l'inizio e'
una data ISO e non i millisecondi, lo stato e' una parola, la variante e' la
sola chiave. L'orologio invece e' lo stesso, e cadenza, tempo, variante e
giocabilita' vengono da lichess_tornei.
"""

import datetime

from GBUtils import menu

from . import frequenze_dei_menu, lichess_tornei, rete, tempo, ui
from .config import _

URL_DELLA_SQUADRA = "https://lichess.org/api/team/{id}/swiss?status={stato}&max={quanti}"
URL_TORNEO = "https://lichess.org/api/swiss/{id}"
URL_CLASSIFICA = "https://lichess.org/api/swiss/{id}/results?nb={nb}"
URL_PAGINA = "https://lichess.org/swiss/{id}"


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


def _righe_dello_stato(torneo):
    """A che punto e' il torneo: l'inizio, il turno, o la fine."""
    prossimo = (torneo.get("nextRound") or {}).get("in")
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


def righe_scheda(torneo, squadra=None):
    """La scheda di uno svizzero, una riga per informazione. squadra e' il
    nome della squadra, quando si sa. Le condizioni si leggono senza dire se
    sono soddisfatte: Lichess qui le da' per buone a tutti."""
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
    righe += _righe_dello_stato(torneo)
    posizione = torneo.get("position") or {}
    if posizione.get("name"):
        righe.append(_("Apertura obbligata: {nome}.").format(nome=posizione["name"]))
    elif posizione:
        righe.append(_("La partita comincia da una posizione scelta da chi organizza."))
    if torneo.get("status") != "finished":
        righe += [_("Condizione: {c}.").format(c=v.get("condition")) for v in (torneo.get("verdicts") or {}).get("list", [])]
        righe.append(_("Per iscriverti devi far parte della squadra."))
        if torneo.get("password"):
            righe.append(_("Per iscriverti serve una password."))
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


def voci_scheda():
    """Le voci della scheda di uno svizzero."""
    return {
        "classifica": _("I punteggi dei giocatori, dal primo"),
        "link": _("L'indirizzo del torneo negli appunti"),
        ".": _("Torna all'elenco"),
    }


def scheda(id_torneo, db, squadra=None):
    """La scheda di uno svizzero e il suo menu. Lichess la tiene uguale per un
    minuto: rileggerla prima non serve."""
    torneo, errore = rete.leggi_json(URL_TORNEO.format(id=id_torneo))
    if errore:
        print(_("Torneo non scaricato. {motivo}").format(motivo=errore))
        return
    for riga in righe_scheda(torneo, squadra):
        print(riga)
    while True:
        scelta = menu(
            voci_scheda(),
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
