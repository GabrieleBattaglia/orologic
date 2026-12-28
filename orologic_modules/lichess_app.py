# Orologic, Orolichess: menu, profilo e sfide.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

import contextlib
import glob
import http.client
import json
import os
import queue
import sys
import threading
import time
import webbrowser

import chess
import chess.pgn
from GBUtils import Acusticator, dgt, enter_escape, key, menu

from . import (
    board_utils,
    chiavi_dei_menu,
    config,
    cruscotto,
    frequenze_dei_menu,
    lichess_board,
    lichess_eventi,
    lichess_profiler,
    lichess_tornei,
    rete,
    storage,
    strato,
    ui,
    varianti,
)
from .config import _, percorso_salvataggio

SECRETS_FILE = percorso_salvataggio(os.path.join("settings", "secrets.json"))


def _leggi_i_segreti():
    # utf-8-sig: un file salvato dal Blocco note con la marca BOM si
    # prendeva per guasto, e andava da parte col token dentro (R106).
    with open(SECRETS_FILE, encoding="utf-8-sig") as f:
        dati = json.load(f)
    return dati if isinstance(dati, dict) else {}


def togli_le_copie_dei_segreti():
    """Le copie di secrets.json messe da parte perche' guaste tengono il
    token in chiaro: al logout se ne vanno anche loro (R106), coi file
    provvisori di una scrittura interrotta, che restavano (R163).
    Restituisce quante ne ha tolte."""
    tolte = 0
    copie = glob.glob(glob.escape(SECRETS_FILE) + ".danneggiato-*") + glob.glob(glob.escape(SECRETS_FILE) + ".*.tmp")
    for copia in copie:
        try:
            os.remove(copia)
            tolte += 1
        except OSError:
            continue
    return tolte


def load_secrets():
    """Le credenziali di Lichess. Un file che manca da' un dizionario vuoto;
    uno che non si lascia leggere si dice; uno guasto va da parte, invece di
    sparire coperto dal primo salvataggio. Prima ogni errore si inghiottiva
    (R38)."""
    try:
        return _leggi_i_segreti()
    except FileNotFoundError:
        return {}
    except OSError as e:
        print(_("Le credenziali di Lichess non si leggono: {e}").format(e=e))
        return {}
    except ValueError:
        copia = storage.metti_da_parte(SECRETS_FILE)
        if copia:
            print(_("Le credenziali di Lichess erano guaste: le ho messe da parte in {p}. Rifai il login.").format(p=copia))
        return {}


def save_secrets(secrets):
    """Le credenziali in modo atomico, e solo se cambiano: prima si
    riscrivevano a ogni ingresso in Orolichess, e un'interruzione durante la
    scrittura faceva perdere il token (R38). Vero se il file dice quello
    che deve (R163)."""
    try:
        if _leggi_i_segreti() == secrets:
            return True
    except (OSError, ValueError):
        pass
    try:
        storage.scrivi_json(SECRETS_FILE, secrets)
    except (OSError, TypeError, ValueError) as e:
        print(_("Errore salvataggio segreti: {e}").format(e=e))
        return False
    return True


def fetch_profile_info(token, silenzioso=True):
    """Recupera le info del profilo dal server Lichess.

    Con silenzioso a falso, il motivo del mancato recupero viene detto
    all'utente invece di restituire soltanto nulla.
    """
    dati, errore = rete.leggi_json("https://lichess.org/api/account", token=token)
    if errore:
        if not silenzioso:
            print(_("Profilo non recuperato. {motivo}").format(motivo=errore))
        return None
    return dati


def format_ratings(perfs):
    """Formatta i punteggi Elo dai dati perfs dell'API."""
    if not perfs:
        return ""
    ratings = []
    # Mostriamo Rapid, Blitz, Classical e Correspondence se l'utente ha giocato almeno una partita
    for mode in ["rapid", "blitz", "classical", "correspondence"]:
        if mode in perfs and "rating" in perfs[mode]:
            games = perfs[mode].get("games", 0)
            if games > 0:
                ratings.append(
                    _("{mode}: {rating}").format(
                        mode=_(mode.capitalize()), rating=perfs[mode]["rating"]
                    )
                )
    if ratings:
        return _(" - Elo [{ratings}]").format(ratings=", ".join(ratings))
    return ""


# I permessi che Orologic usa, uno per ogni cosa che fa su Lichess: sfide,
# partite, problemi, amici, messaggi, tornei e, dalla issue 57, squadre.
# team:lead, che serve solo a chi organizza, qui non c'e': permette anche di
# allontanare i membri (Gabriele, 22 dicembre 2026). Lo chiede in piu' chi
# scrive ai membri di una squadra, la prima volta. La pagina di creazione del
# token li riceve gia' spuntati, con la descrizione Orologic (Gabriele, 4
# dicembre 2026): prima si apriva l'elenco dei token, e le caselle si
# cercavano a mano fra una ventina.
PERMESSI_DEL_TOKEN = (
    "challenge:read",
    "challenge:write",
    "board:play",
    "puzzle:read",
    "puzzle:write",
    "follow:read",
    "follow:write",
    "msg:write",
    "tournament:write",
    "team:read",
    "team:write",
)


def indirizzo_del_token(in_piu=()):
    """La pagina di Lichess che crea il token, gia' compilata, con i permessi
    di tutti e quelli in piu'."""
    permessi = "&".join(f"scopes%5B%5D={permesso}" for permesso in (*PERMESSI_DEL_TOKEN, *in_piu))
    return f"https://lichess.org/account/oauth/token/create?{permessi}&description=Orologic"


def menu_login(db, in_piu=()):
    """Gestisce il login e il salvataggio del token di Lichess. in_piu sono i
    permessi da chiedere oltre a quelli di tutti."""
    print(_("Login a Lichess"))
    print(_("Per collegare Orologic a Lichess serve un token personale, che si crea sul sito di Lichess."))
    print(
        _(
            "Si apre la pagina di Lichess col modulo gia' pronto: i permessi sono "
            "spuntati e la descrizione e' Orologic. Premi il pulsante in fondo "
            "alla pagina per creare il token."
        )
    )
    print(
        _(
            "Attenzione: Lichess mostra il token una volta sola. Copialo subito, "
            "prima di lasciare la pagina, e incollalo qui."
        )
    )

    indirizzo = indirizzo_del_token(in_piu)
    key(_("Premi un tasto per aprire il browser e generare il token su Lichess..."))
    try:
        webbrowser.open(indirizzo)
    # Le risposte di Lichess possono cambiare forma: si rinuncia a
    # questo dato e si prosegue.
    except Exception:  # noqa: BLE001
        print(
            _(
                "Impossibile aprire il browser automaticamente. Vai manualmente su: {indirizzo}"
            ).format(indirizzo=indirizzo)
        )

    # Il token si digita mascherato: e' una credenziale e non deve restare
    # leggibile a schermo ne' nella cronologia del terminale.
    token = dgt(
        _("Incolla qui il tuo token personale, INVIO per annullare: "),
        kind="s",
        pwd=True,
    ).strip()

    if token:
        print(_("Verifica del token in corso..."))
        profile = fetch_profile_info(token)
        if profile:
            username = profile.get("username", _("Sconosciuto"))
            secrets = load_secrets()
            secrets["lichess_token"] = token
            secrets["lichess_username"] = username
            save_secrets(secrets)
            print(_("Token valido! Benvenuto, {username}!").format(username=username))
            # Un token creato a mano, o prima che la pagina chiedesse tutto:
            # quello che non potra' fare si sa subito (issue 57).
            permessi, _errore = rete.permessi_del_token(token)
            mancanti = [p for p in (*PERMESSI_DEL_TOKEN, *in_piu) if p not in permessi] if permessi is not None else []
            if mancanti:
                print(_("A questo token mancano dei permessi: {elenco}.").format(elenco=", ".join(mancanti)))
            # Ritorniamo il profile per aggiornare l'interfaccia subito
            return profile
        else:
            print(
                _(
                    "Errore: Il token inserito non e' valido, e' scaduto, oppure c'e' un problema di connessione."
                )
            )
    else:
        print(_("Login annullato."))
    return None


def menu_logout(db):
    """Gestisce il logout rimuovendo il token."""
    print(_("Logout da Lichess"))
    secrets = load_secrets()
    if "lichess_token" in secrets:
        if enter_escape(
            _(
                "Sei sicuro di voler effettuare il logout e cancellare il token salvato? (Invio = Si, Esc = No): "
            )
        ):
            del secrets["lichess_token"]
            if "lichess_username" in secrets:
                del secrets["lichess_username"]
            # Riuscito solo se il file non ha piu' il token: prima si diceva
            # anche quando il salvataggio falliva (R163).
            if not save_secrets(secrets):
                print(_("Logout non riuscito: il token resta nel file {file}.").format(file=SECRETS_FILE))
                return False
            print(_("Logout effettuato con successo. Token rimosso."))
            _di_le_copie_tolte(togli_le_copie_dei_segreti())
            return True
        else:
            print(_("Logout annullato."))
    else:
        print(_("Non sei attualmente loggato (nessun token presente)."))
        _di_le_copie_tolte(togli_le_copie_dei_segreti())
    return False


def _di_le_copie_tolte(tolte):
    if tolte:
        print(_("Tolte anche le copie delle credenziali messe da parte: {n}.").format(n=tolte))


def format_playtime(seconds):
    if not seconds:
        return _("0 secondi")
    days = seconds // 86400
    hours = (seconds % 86400) // 3600
    minutes = (seconds % 3600) // 60
    parts = []
    if days > 0:
        parts.append(_("{n} giorni").format(n=days) if days != 1 else _("1 giorno"))
    if hours > 0:
        parts.append(_("{n} ore").format(n=hours) if hours != 1 else _("1 ora"))
    if minutes > 0:
        parts.append(
            _("{n} minuti").format(n=minutes) if minutes != 1 else _("1 minuto")
        )
    return ", ".join(parts) if parts else _("< 1 minuto")


def menu_profilo(db):
    secrets = load_secrets()
    token = secrets.get("lichess_token")
    if not token:
        print(_("\nDevi prima effettuare il login per vedere il tuo profilo."))
        return

    print(_("\nRecupero dati del profilo in corso..."))
    profile = fetch_profile_info(token)
    if not profile:
        print(
            _(
                "Impossibile recuperare il profilo. Controlla la tua connessione o il token."
            )
        )
        return

    print(lichess_profiler.format_profile(profile))

    enter_escape(_("\nPremi Invio per tornare al menu Lichess..."))


def fetch_perf_info(username, perf):
    """Recupera le statistiche dettagliate di una variante."""
    dati, errore = rete.leggi_json(
        f"https://lichess.org/api/user/{username}/perf/{perf}"
    )
    if errore:
        print(_("Statistiche non recuperate. {motivo}").format(motivo=errore))
        return None
    return dati


def format_iso_date(iso_str):
    """Formatta una stringa ISO 8601 di Lichess."""
    if not iso_str:
        return _("Sconosciuto")
    import datetime

    try:
        # Rimuove millisecondi e Z per la compatibilità con le vecchie versioni di Python
        iso_str = iso_str.split(".")[0].replace("Z", "")
        dt = datetime.datetime.fromisoformat(iso_str)
        return config.format_date_italian(dt)
    # Le risposte di Lichess possono cambiare forma: si rinuncia a
    # questo dato e si prosegue.
    except Exception:  # noqa: BLE001
        return iso_str


def menu_statistiche(db):
    secrets = load_secrets()
    token = secrets.get("lichess_token")
    username = secrets.get("lichess_username")

    if not token or not username:
        print(_("\nDevi prima effettuare il login per vedere le statistiche."))
        return

    print(_("\nRecupero dati utente in corso..."))
    profile = fetch_profile_info(token)
    if not profile:
        print(_("Impossibile recuperare il profilo. Controlla la tua connessione."))
        return

    perfs = profile.get("perfs", {})
    if not perfs:
        print(_("Nessuna statistica disponibile."))
        return

    valid_modes = {}
    for mode, data in perfs.items():
        if isinstance(data, dict) and data.get("games", 0) > 0:
            valid_modes[mode] = _("Partite: {g}").format(g=data["games"])

    if not valid_modes:
        print(_("\nNon hai ancora giocato nessuna partita."))
        return

    while True:
        # Ricostruiamo il menu iterativamente per permettere di tornare indietro
        scelte_mod = dict(valid_modes)
        scelte_mod["."] = _("Torna al menu Lichess")

        scelta = menu(
            scelte_mod,
            show=True,
            keyslist=True,
            p=_("\nScegli una modalita' per le statistiche: "),
            numbered=db.get("menu_numerati", False),
            ordered=frequenze_dei_menu.ordine("statistiche_di_lichess", db.get("menu_numerati", False)),
        )

        # Esc, o Invio a vuoto, vale come la voce punto.
        if scelta in (".", None):
            break

        if scelta == "puzzle":
            print(_("     STATISTICHE: PUZZLE").strip())
            puzzle_perf = perfs.get("puzzle", {})
            print(_("Elo Attuale: {r}").format(r=puzzle_perf.get("rating", "N/A")))
            print(_("Puzzle giocati: {g}").format(g=puzzle_perf.get("games", 0)))
            if puzzle_perf.get("prov"):
                print(_("Stato: Provvisorio"))
            print(_("Progressione (recente): {p}").format(p=puzzle_perf.get("prog", 0)))
            print(
                _(
                    "\nNota: Le statistiche avanzate (es. Win/Loss/Streak) per i puzzle non sono esposte dall'API di base di Lichess."
                )
            )
            enter_escape(_("\nPremi Invio per continuare..."))
            continue

        print(
            _("\nRecupero statistiche dettagliate per {m}...").format(
                m=scelta.capitalize()
            )
        )
        perf_data = fetch_perf_info(username, scelta)
        if not perf_data or "stat" not in perf_data:
            print(_("Impossibile recuperare le statistiche per questa modalita'."))
            continue

        stat = perf_data["stat"]
        perf = perf_data.get("perf", {})

        print(_("     STATISTICHE: {m}").format(m=scelta.upper()).strip())

        glicko = perf.get("glicko", {})
        print(
            _("Elo Attuale: {r} (Deviazione: {d})").format(
                r=glicko.get("rating", "N/A"), d=glicko.get("deviation", "N/A")
            )
        )
        print(
            _("Progressione (ultime 12 partite): {p}").format(p=perf.get("progress", 0))
        )
        percentile = perf_data.get("percentile")
        if percentile is not None:
            print(
                # Il simbolo prima di una virgola: "{p}% dei", cioe' % e d,
                # pybabel lo prendeva per un segnaposto % d.
                _("Percentile: {p}%, la quota di giocatori che hai superato.").format(
                    p=percentile
                )
            )

        count = stat.get("count", {})
        total = count.get("all", 0)
        rated = count.get("rated", 0)
        wins = count.get("win", 0)
        losses = count.get("loss", 0)
        draws = count.get("draw", 0)

        print(
            _("\n[Risultati su {t} partite ({r} classificate)]").format(
                t=total, r=rated
            )
        )
        if total > 0:
            p_win = (wins / total) * 100
            p_loss = (losses / total) * 100
            p_draw = (draws / total) * 100
            print(_("Vittorie: {w} ({p:.2f}%)").format(w=wins, p=p_win))
            print(_("Sconfitte: {l} ({p:.2f}%)").format(l=losses, p=p_loss))
            print(_("Patte: {d} ({p:.2f}%)").format(d=draws, p=p_draw))
        else:
            print(
                _("Vittorie: {w}\nSconfitte: {l}\nPatte: {d}").format(
                    w=wins, l=losses, d=draws
                )
            )

        berserk = count.get("berserk", 0)
        if berserk > 0 and total > 0:
            p_berserk = (berserk / total) * 100
            print(
                _("Volte in cui sei andato Berserk: {b} ({p:.2f}%)").format(
                    b=berserk, p=p_berserk
                )
            )

        opAvg = count.get("opAvg")
        if opAvg is not None:
            print(_("Elo medio avversari: {avg}").format(avg=opAvg))

        disconnects = count.get("disconnects", 0)
        if disconnects > 0:
            print(_("Disconnessioni: {d}").format(d=disconnects))

        highest = stat.get("highest", {})
        lowest = stat.get("lowest", {})
        if highest.get("int") or lowest.get("int"):
            print(_("\n[Record Elo]"))
            if highest.get("int"):
                print(
                    _("Piu' alto: {r} (il {d})").format(
                        r=highest["int"], d=format_iso_date(highest.get("at"))
                    )
                )
            if lowest.get("int"):
                print(
                    _("Piu' basso: {r} (il {d})").format(
                        r=lowest["int"], d=format_iso_date(lowest.get("at"))
                    )
                )

        streaks = stat.get("resultStreak", {})
        win_streak = streaks.get("win", {}).get("max", {}).get("v", 0)
        loss_streak = streaks.get("loss", {}).get("max", {}).get("v", 0)
        if win_streak > 0 or loss_streak > 0:
            print(_("\n[Serie]"))
            print(_("Vittorie consecutive piu' lunga: {w}").format(w=win_streak))
            print(_("Sconfitte consecutive piu' lunga: {l}").format(l=loss_streak))

        time_seconds = count.get("seconds", 0)
        if time_seconds > 0:
            print(
                _("\nTempo speso in questa modalita': {t}").format(
                    t=format_playtime(time_seconds)
                )
            )

        enter_escape(_("\nPremi Invio per continuare..."))


def fetch_following(token):
    utenti, errore = rete.leggi_righe_json(
        "https://lichess.org/api/rel/following", token=token
    )
    if errore:
        print(_("Elenco dei seguiti non recuperato. {motivo}").format(motivo=errore))
        return []
    # L'elenco dei seguiti non porta il campo online, e tutti risultavano
    # Offline: lo stato si chiede a parte, cento alla volta (R82).
    for inizio in range(0, len(utenti), 100):
        gruppo = [u for u in utenti[inizio : inizio + 100] if isinstance(u, dict) and u.get("id")]
        if not gruppo:
            continue
        stati, errore = rete.leggi_json("https://lichess.org/api/users/status?withGameIds=true&ids=" + ",".join(u["id"] for u in gruppo), token=token)
        if errore or not isinstance(stati, list):
            continue
        per_id = {s.get("id"): s for s in stati if isinstance(s, dict)}
        for utente in gruppo:
            stato = per_id.get(utente["id"]) or {}
            utente["online"] = bool(stato.get("online"))
            # La partita in corso nella forma del campo playing dei profili,
            # l'indirizzo, che Guarda un amico sa aprire.
            if stato.get("playingId") and not utente.get("playing"):
                utente["playing"] = f"https://lichess.org/{stato['playingId']}"
    return utenti


def menu_amici(db):
    secrets = load_secrets()
    token = secrets.get("lichess_token")
    if not token:
        print(_("\nDevi prima effettuare il login per gestire gli amici."))
        return

    while True:
        print(_("          GESTIONE AMICI").strip())

        scelte_amici = {
            "vedi": _("Le persone che segui"),
            "cerca": _("Trova un giocatore e aggiungilo"),
            ".": _("Torna al menu Lichess"),
        }

        scelta = menu(
            scelte_amici,
            show=True,
            keyslist=True,
            p=_("\nScegli un'azione: "),
            numbered=db.get("menu_numerati", False),
            ordered=frequenze_dei_menu.ordine("amici", db.get("menu_numerati", False)),
        )

        if scelta == ".":
            break
        elif scelta == "vedi":
            print(_("\nRecupero lista dei giocatori seguiti..."))
            following = fetch_following(token)
            if not following:
                print(
                    _("Non stai seguendo nessuno o e' impossibile recuperare la lista.")
                )
                enter_escape(_("\nPremi Invio per continuare..."))
            else:
                sorted_following = sorted(
                    following,
                    key=lambda x: (
                        1 if x.get("online") else 0,
                        x.get("username", "").lower(),
                    ),
                    reverse=True,
                )
                amici_menu = {}
                for u in sorted_following:
                    username = u.get("username", _("Sconosciuto"))
                    title = u.get("title", "")
                    title_str = f"[{title}] " if title else ""
                    online = _("ONLINE") if u.get("online") else _("Offline")
                    amici_menu[username] = f"{title_str}{online}"
                amici_menu["."] = _("Indietro")

                scelta_amico = menu(
                    amici_menu,
                    show=True,
                    keyslist=True,
                    p=_("\nScegli un amico per visualizzare le azioni: "),
                    numbered=db.get("menu_numerati", False),
                    ordered=frequenze_dei_menu.ordine("elenco_degli_amici", db.get("menu_numerati", False)),
                )
                # Esc, o Invio a vuoto, vale come la voce punto.
                if scelta_amico not in (".", None):
                    lichess_profiler.show_player_menu(scelta_amico, secrets)

        elif scelta == "cerca":
            lichess_profiler.run_profiler(secrets)


def describe_board(board, last_move_san=None):
    turn = (
        _("Tocca al Bianco muovere.")
        if board.turn == chess.WHITE
        else _("Tocca al Nero muovere.")
    )

    castling = []
    if board.has_kingside_castling_rights(chess.WHITE):
        castling.append(_("Corto Bianco"))
    if board.has_queenside_castling_rights(chess.WHITE):
        castling.append(_("Lungo Bianco"))
    if board.has_kingside_castling_rights(chess.BLACK):
        castling.append(_("Corto Nero"))
    if board.has_queenside_castling_rights(chess.BLACK):
        castling.append(_("Lungo Nero"))
    castling_str = (
        _("Diritti di arrocco: {c}").format(c=", ".join(castling))
        if castling
        else _("Nessun diritto di arrocco.")
    )

    ep_str = ""
    if board.ep_square:
        ep_sq = chess.square_name(board.ep_square)
        ep_str = _("Presa en passant possibile in {sq}.").format(sq=ep_sq)

    last_str = (
        _("Ultima mossa giocata: {m}").format(m=last_move_san) if last_move_san else ""
    )

    return "\n".join(filter(None, [turn, castling_str, ep_str, last_str]))


def handle_exploration_command(user_input, game_state):
    """Comandi di esplorazione, piu' i due che valgono solo qui."""
    if ui.esplora_scacchiera(user_input, game_state):
        return True

    if user_input.lower() == ".b":
        Acusticator(
            [
                "c4",
                0.2,
                -1,
                config.VOLUME,
                "g4",
                0.2,
                -0.3,
                config.VOLUME,
                "c5",
                0.2,
                0.3,
                config.VOLUME,
                "e5",
                0.2,
                1,
                config.VOLUME,
            ],
            kind=1,
            adsr=[5, 5, 80, 10],
        )
        # Il puzzle passa la scacchiera nuda, senza lo stato di partita
        # attorno: game_state.board faceva cadere il programma (R21).
        print(ui.scacchiera_di(game_state))
        return True

    if user_input == ".?":
        Acusticator(
            [440.0, 0.3, 0, config.VOLUME, 880.0, 0.3, 0, config.VOLUME],
            kind=1,
            adsr=[10, 0, 100, 20],
        )
        menu(
            chiavi_dei_menu.aiuto(comandi_del_puzzle(aiuto=True)),
            show_only=True,
            p=_("Comandi di esplorazione disponibili:"),
            ordered=False,
        )
        return True

    return False


def comandi_del_puzzle(aiuto=False):
    """I comandi del puzzle: quelli dell'aiuto, .?, e per la plancia della
    finestra anche la soluzione."""
    comandi = {
        "-": _("Riepilogo dei pezzi Bianchi"),
        "+": _("Riepilogo dei pezzi Neri"),
        "-[a-h]": _("Esplora colonna"),
        "-[1-8]": _("Esplora traversa"),
        "-[casa]": _("Dettagli su una casa (es. -e4)"),
        "/[a-h]": _("Diagonale ascendente destra"),
        "\\[a-h]": _("Diagonale ascendente sinistra"),
        ",[P,N,B,R,Q,K]": _("Posizioni di un pezzo specifico"),
        ".b": _("Mostra la scacchiera grafica"),
        ".": _("Arrenditi o esci dal puzzle"),
    }
    if not aiuto:
        comandi["s"] = _("Soluzione del Puzzle")
    return comandi


class StatoDelPuzzle:
    """Lo stato che il puzzle da' al cruscotto della finestra: la
    scacchiera, dal lato di chi risolve, i giocatori della partita da cui
    viene, e le righe del puzzle, con le mosse trovate."""

    def __init__(self, board, puz, game_info):
        self.scacchiera_del_cruscotto = board
        self.human_color = board.turn
        giocatori = {giocatore.get("color"): giocatore.get("name") for giocatore in game_info.get("players", []) if isinstance(giocatore, dict)}
        self.white_player = giocatori.get("white") or ""
        self.black_player = giocatori.get("black") or ""
        self.puz = puz
        self.righe_in_piu = []

    def aggiorna(self, trovate, totale):
        self.righe_in_piu = [
            _("Puzzle {id}").format(id=self.puz.get("id")),
            _("Difficolta' (Rating Lichess): {r}").format(r=self.puz.get("rating")),
            _("Tema: {t}").format(t=", ".join(self.puz.get("themes", []))),
            _("Mosse trovate: {n} di {tot}.").format(n=trovate, tot=totale),
        ]


def fetch_puzzle(token=None, daily=False, difficulty=None, angle=None):
    url = (
        "https://lichess.org/api/puzzle/daily"
        if daily
        else "https://lichess.org/api/puzzle/next"
    )
    if difficulty or angle:
        params = []
        if difficulty:
            params.append(f"difficulty={difficulty}")
        if angle:
            params.append(f"angle={angle}")
        if params:
            url += "?" + "&".join(params)

    dati, errore = rete.leggi_json(url, token=None if daily else token)
    if errore:
        print(_("Puzzle non recuperato. {motivo}").format(motivo=errore))
        return None
    return dati


def da_matto(board, mossa):
    """Vero se la mossa, legale, da' matto: nei puzzle vale come la mossa
    della soluzione, come su Lichess. Prima un matto diverso era un errore,
    e a Lichess partiva una sconfitta (R79)."""
    if not board.is_legal(mossa):
        return False
    prova = board.copy(stack=False)
    prova.push(mossa)
    return prova.is_checkmate()


def send_puzzle_result(token, puzzle_id, win):
    if not token or not puzzle_id:
        return
    # L'esito del puzzle e' un dato accessorio: se non arriva a destinazione
    # non vale la pena interrompere il gioco, ma un avviso breve ci sta.
    riuscito, errore = rete.invia(
        "https://lichess.org/api/puzzle/batch/mix",
        token=token,
        dati_json={"solutions": [{"id": puzzle_id, "win": win, "rated": True}]},
    )
    if not riuscito:
        print(
            _("Esito del puzzle non inviato a Lichess. {motivo}").format(motivo=errore)
        )


def calcola_difficolta(user_elo, puzzle_elo_richiesto):
    diff = puzzle_elo_richiesto - user_elo
    if diff <= -400:
        return "easiest"
    if diff <= -150:
        return "easier"
    if diff <= 150:
        return "normal"
    if diff <= 400:
        return "harder"
    return "hardest"


def get_puzzle_themes():
    return {
        "advancedPawn": _("Pedone avanzato"),
        "advantage": _("Vantaggio"),
        "attraction": _("Attrazione"),
        "backRankMate": _("Matto del corridoio"),
        "bishopEndgame": _("Finale di Alfieri"),
        "castling": _("Arrocco"),
        "capturingDefender": _("Cattura del difensore"),
        "clearance": _("Sgombero"),
        "crushing": _("Schiacciante"),
        "deflection": _("Deviazione"),
        "discoveredAttack": _("Attacco di scoperta"),
        "doubleCheck": _("Scacco doppio"),
        "endgame": _("Finale"),
        "enPassant": _("Presa in Passant"),
        "equality": _("Parita'"),
        "exposedKing": _("Re esposto"),
        "fork": _("Forchetta/Attacco doppio"),
        "hangingPiece": _("Pezzo in presa"),
        "interference": _("Interferenza"),
        "intermezzo": _("Mossa intermedia (Zwischenzug)"),
        "kingsideAttack": _("Attacco sull'ala di Re"),
        "knightEndgame": _("Finale di Cavalli"),
        "long": _("Lungo (3 mosse)"),
        "master": _("Partite di Maestri"),
        "mate": _("Scacco matto"),
        "mateIn1": _("Matto in 1"),
        "mateIn2": _("Matto in 2"),
        "mateIn3": _("Matto in 3"),
        "mateIn4": _("Matto in 4"),
        "mateIn5": _("Matto in 5+"),
        "middlegame": _("Medio gioco"),
        "oneMove": _("Una mossa"),
        "opening": _("Apertura"),
        "pawnEndgame": _("Finale di Pedoni"),
        "pin": _("Inchiodatura"),
        "promotion": _("Promozione"),
        "queenEndgame": _("Finale di Donne"),
        "queenRookEndgame": _("Finale Donna e Torre"),
        "queensideAttack": _("Attacco sull'ala di Donna"),
        "quietMove": _("Mossa silenziosa"),
        "rookEndgame": _("Finale di Torri"),
        "sacrifice": _("Sacrificio"),
        "short": _("Corto (2 mosse)"),
        "skewer": _("Infilata"),
        "smotheredMate": _("Matto affogato"),
        "trappedPiece": _("Pezzo intrappolato"),
        "underPromotion": _("Sottopromozione"),
        "veryLong": _("Molto lungo (4+ mosse)"),
        "zugzwang": _("Zugzwang"),
        "vuoto": _("Casuale (Nessun filtro)"),
    }


def get_last_moves_san(board, num=5):
    if not board.move_stack:
        return ""
    moves = board.move_stack[-num:]
    temp_board = board.copy()
    for _mossa in range(len(moves)):
        temp_board.pop()
    parts = []
    for m in moves:
        san = temp_board.san(m)
        if temp_board.turn == chess.WHITE:
            parts.append(f"{temp_board.fullmove_number}. {san}")
        elif not parts:
            parts.append(f"{temp_board.fullmove_number}... {san}")
        else:
            parts.append(san)
        temp_board.push(m)
    return " ".join(parts)


def menu_puzzle(db):
    secrets = load_secrets()
    token = secrets.get("lichess_token")

    while True:
        print(_("             PUZZLE LICHESS").strip())

        scelte_puzzle = {
            "giorno": _("Il problema di oggi, uguale per tutti"),
            "nuovo": _("Un problema scelto da Lichess per te"),
            ".": _("Torna al menu Lichess"),
        }

        scelta = menu(
            scelte_puzzle,
            show=True,
            keyslist=True,
            p=_("\nScegli un'opzione: "),
            numbered=db.get("menu_numerati", False),
            ordered=frequenze_dei_menu.ordine("puzzle", db.get("menu_numerati", False)),
        )

        # Esc, o Invio a vuoto, vale come la voce punto.
        if scelta in (".", None):
            break

        difficulty = None
        angle = None
        if scelta == "nuovo":
            # Calcolo Elo Puzzle dell'utente
            user_puzzle_elo = 1500
            if token:
                profile = fetch_profile_info(token)
                if profile and "perfs" in profile and "puzzle" in profile["perfs"]:
                    user_puzzle_elo = profile["perfs"]["puzzle"].get("rating", 1500)

            print(
                _("\nIl tuo punteggio puzzle stimato e': {elo}").format(
                    elo=user_puzzle_elo
                )
            )
            scelta_elo = dgt(
                _(
                    "A quale Elo vuoi esercitarti? (es. 1800, oppure invio per mantenere il tuo): "
                )
            ).strip()

            if config.e_un_numero(scelta_elo):
                target_elo = int(scelta_elo)
                difficulty = calcola_difficolta(user_puzzle_elo, target_elo)
                print(
                    _("Lichess adattera' la ricerca alla difficolta': {d}").format(
                        d=difficulty
                    )
                )

            themes = get_puzzle_themes()
            print(_("\nScegli la categoria di puzzle:"))
            angle_scelto = menu(
                themes,
                show=False,
                keyslist=True,
                p=_("Seleziona il tema: "),
                numbered=db.get("menu_numerati", False),
                ordered=frequenze_dei_menu.ordine("temi_dei_puzzle", db.get("menu_numerati", False)),
            )
            if angle_scelto != "vuoto":
                angle = angle_scelto

        print(_("\nRecupero puzzle in corso..."))
        puzzle_data = fetch_puzzle(
            token, daily=(scelta == "giorno"), difficulty=difficulty, angle=angle
        )

        if not puzzle_data or "puzzle" not in puzzle_data:
            print(_("Impossibile caricare il puzzle."))
            continue

        risolvi_il_puzzle(token, puzzle_data)


def risolvi_il_puzzle(token, puzzle_data):
    """Un puzzle di Lichess: la posizione, la soluzione mossa per mossa, il
    risultato a Lichess. Nella finestra sul cruscotto, con la scacchiera
    interattiva dal lato di chi risolve."""
    puz = puzzle_data["puzzle"]
    game_info = puzzle_data.get("game", {})

    import io

    last_move_san = None
    board = board_utils.CustomBoard()

    if "pgn" in game_info and "initialPly" in puz:
        try:
            pgn_game = chess.pgn.read_game(io.StringIO(game_info["pgn"]))
            node = pgn_game
            ply = 0
            initial_ply = puz["initialPly"]

            board = board_utils.CustomBoard()
            moves_to_push = []
            while node.variations and ply <= initial_ply:
                node = node.variations[0]
                moves_to_push.append(node.move)
                ply += 1

            for m in moves_to_push:
                board.push(m)

            if node.move and node.parent:
                last_move_san = board_utils.DescribeMove(
                    node.move, node.parent.board()
                )
        # Le risposte di Lichess possono cambiare forma: si rinuncia a
        # questo dato e si prosegue.
        except Exception as e:  # noqa: BLE001
            print(_("Errore nel parsing del PGN: {e}").format(e=e))
            # Fallback
            if puz.get("fen"):
                board = board_utils.CustomBoard(puz["fen"])
                last_move_san = puz.get("lastMove")
    elif puz.get("fen"):
        board = board_utils.CustomBoard(puz["fen"])
        last_move_san = puz.get("lastMove")

    # La zona di una partita: nella finestra l'area diventa il cruscotto,
    # con la scacchiera dal lato di chi risolve, e il prompt vale come
    # quello delle mosse.
    with strato.partita():
        soluzione = puz.get("solution", [])
        stato = StatoDelPuzzle(board, puz, game_info)
        totale = (len(soluzione) + 1) // 2
        stato.aggiorna(0, totale)
        strato.fornisci(lambda: cruscotto.dati_di(stato), comandi_del_puzzle())
        # Nella finestra la descrizione si legge in una finestra sua; nel
        # cruscotto restano le righe del puzzle.
        with strato.da_leggere(_("Puzzle {id}").format(id=puz.get("id"))):
            print(_("Puzzle {id}").format(id=puz.get("id")))
            print(_("Difficolta' (Rating Lichess): {r}").format(r=puz.get("rating")))
            print(_("Tema: {t}").format(t=", ".join(puz.get("themes", []))))
            print("\n" + describe_board(board, last_move_san))
            ui.report_all_pieces(board, not board.turn)
            ui.report_all_pieces(board, board.turn)
        Acusticator(
            [
                "c5",
                0.05,
                0,
                config.VOLUME,
                "e5",
                0.05,
                0,
                config.VOLUME,
                "g5",
                0.05,
                0,
                config.VOLUME,
            ],
            kind=1,
            adsr=[0, 0, 100, 5],
        )

        print(
            _("\nSuggerimento: digita . per uscire, .? per l'aiuto sulle esplorazioni")
        )

        mossa_idx = 0
        risolto = False
        result_sent = False
        start_time = time.time()

        while mossa_idx < len(soluzione):
            mossa_corretta_uci = soluzione[mossa_idx]
            mossa_corretta_move = chess.Move.from_uci(mossa_corretta_uci)

            last_5 = get_last_moves_san(board, 5)
            prompt_text = f"\n{last_5} > " if last_5 else "\n> "
            stato.aggiorna((mossa_idx + 1) // 2, totale)
            strato.fornisci(lambda: cruscotto.dati_di(stato), comandi_del_puzzle())
            with strato.prompt_di_gioco():
                user_input = dgt(prompt_text).strip()
            if not user_input:
                continue

            # L'aiuto e la scacchiera, nella finestra, si leggono a parte.
            titolo = {".?": _("Comandi di esplorazione disponibili:").rstrip(":"), ".b": _("Scacchiera")}.get(user_input.lower())
            with strato.da_leggere(titolo) if titolo else contextlib.nullcontext():
                gestito = handle_exploration_command(user_input, board)
            if gestito:
                if user_input.lower() != ".b" and user_input != ".?":
                    continue

            if user_input == "." or user_input.lower() == "s":
                if user_input == ".":
                    if enter_escape(
                        _(
                            "Vuoi vedere la soluzione del puzzle? (Invio = Si', Esc = No): "
                        )
                    ):
                        user_input = "s"
                    else:
                        print(_("Puzzle interrotto."))
                        if not result_sent:
                            send_puzzle_result(token, puz.get("id"), win=False)
                            result_sent = True
                        end_time = time.time()
                        elapsed = int(end_time - start_time)
                        mins = elapsed // 60
                        secs = elapsed % 60
                        time_str = f"{mins}m {secs}s" if mins > 0 else f"{secs}s"
                        print(_("Tempo impiegato: {t}").format(t=time_str))
                        break

                if user_input.lower() == "s":
                    if not result_sent:
                        send_puzzle_result(token, puz.get("id"), win=False)
                        result_sent = True
                    print(_("Soluzione del Puzzle"))
                    temp_board = board.copy()
                    for i in range(mossa_idx, len(soluzione)):
                        sol_move = chess.Move.from_uci(soluzione[i])
                        desc = board_utils.DescribeMove(sol_move, temp_board)
                        if i % 2 == mossa_idx % 2:
                            print(_("Il tuo tratto: {m}").format(m=desc))
                        else:
                            print(_("L'avversario risponde con: {m}").format(m=desc))
                        temp_board.push(sol_move)
                    end_time = time.time()
                    elapsed = int(end_time - start_time)
                    mins = elapsed // 60
                    secs = elapsed % 60
                    time_str = f"{mins}m {secs}s" if mins > 0 else f"{secs}s"
                    print(_("Tempo impiegato: {t}").format(t=time_str))
                break

            if user_input.startswith((".", "/", "\\", "-", ",")) or user_input == "+":
                continue

            try:
                raw_input = board_utils.NormalizeMove(user_input)
                move = board.parse_san(raw_input)
            except ValueError:
                try:
                    move = board.parse_uci(raw_input)
                except ValueError:
                    Acusticator([600.0, 0.6, 0, config.VOLUME], adsr=[5, 0, 35, 90])
                    print(
                        _(
                            "Mossa non valida. Digita . per uscire, .? per l'aiuto sulle esplorazioni"
                        )
                    )
                    continue

            if move == mossa_corretta_move or da_matto(board, move):
                Acusticator(["f5", 0.01, 0, config.VOLUME], kind=1, adsr=[0, 0, 100, 0])
                desc_move = board_utils.DescribeMove(move, board)
                print(_("Corretto! Hai giocato: {m}").format(m=desc_move))
                board.push(move)
                mossa_idx += 1
                # Un matto chiude il puzzle anche prima della fine della
                # soluzione (R79).
                if board.is_checkmate():
                    risolto = True
                    break

                if mossa_idx < len(soluzione):
                    avv_uci = soluzione[mossa_idx]
                    avv_move = chess.Move.from_uci(avv_uci)
                    desc_avv = board_utils.DescribeMove(avv_move, board)
                    print(_("L'avversario risponde con: {m}").format(m=desc_avv))
                    board.push(avv_move)
                    mossa_idx += 1
                    Acusticator(
                        [
                            "c5",
                            0.05,
                            0,
                            config.VOLUME,
                            "e5",
                            0.05,
                            0,
                            config.VOLUME,
                            "g5",
                            0.05,
                            0,
                            config.VOLUME,
                        ],
                        kind=1,
                        adsr=[0, 0, 100, 5],
                    )
                else:
                    risolto = True
            else:
                if not result_sent:
                    send_puzzle_result(token, puz.get("id"), win=False)
                    result_sent = True
                Acusticator(["a3", 0.15, 0, config.VOLUME], kind=2, adsr=[5, 20, 0, 75])
                print(_("Mossa errata, riprova."))

    if risolto:
        if not result_sent:
            send_puzzle_result(token, puz.get("id"), win=True)
            result_sent = True
        # Il suono di tutte le fini (R167).
        board_utils.suona_la_fine()
        print(_("\nCongratulazioni! Hai risolto il puzzle!"))
        end_time = time.time()
        elapsed = int(end_time - start_time)
        mins = elapsed // 60
        secs = elapsed % 60
        time_str = f"{mins}m {secs}s" if mins > 0 else f"{secs}s"
        print(_("Tempo impiegato: {t}").format(t=time_str))
        enter_escape(_("Premi Invio per continuare..."))


def fetch_user_profile(username, token=None):
    dati, errore = rete.leggi_json(
        f"https://lichess.org/api/user/{username}", token=token
    )
    if errore:
        print(
            _("Profilo di {u} non recuperato. {motivo}").format(
                u=username, motivo=errore
            )
        )
        return None
    return dati


def id_della_partita(indirizzo):
    """L'id di una partita da un suo indirizzo, come
    https://lichess.org/ID/black: il primo pezzo dopo lichess.org, di otto
    caratteri. Il campo playing di Lichess finisce col colore, e l'ultimo
    pezzo dava white o black al posto dell'id (R22)."""
    return indirizzo.split("lichess.org/")[-1].split("/")[0].split("?")[0].split("#")[0][:8]


def watch_player(username, token):
    import sys

    print(_("Controllo se l'utente e' in gioco..."))
    profile = fetch_user_profile(username, token)
    if profile:
        if "playing" in profile:
            game_url = profile["playing"]
            game_id = id_della_partita(game_url)
            lichess_board.spectate_game(game_id, token)
            return True
        else:
            print(_("L'utente non ha partite in corso in questo momento."))
            if enter_escape(
                _(
                    "Desideri attendere l'inizio di una partita? (Invio = Si', Esc = No): "
                )
            ):
                start_time = time.time()
                timeout = 30 * 60  # 30 minuti
                polling_interval = 10  # 10 secondi

                print(
                    _(
                        "\nIn attesa che {u} inizi a giocare... (Premi ESC o digita . per annullare)"
                    ).format(u=username)
                )

                while time.time() - start_time < timeout:
                    elapsed = time.time() - start_time
                    remaining = int(timeout - elapsed)
                    rem_min = remaining // 60
                    rem_sec = remaining % 60

                    sys.stdout.write(
                        _("\rAttesa in corso... Tempo residuo: {m:02d}:{s:02d}").format(
                            m=rem_min, s=rem_sec
                        )
                    )
                    sys.stdout.flush()

                    interrupted = False
                    for _idx in range(polling_interval * 10):
                        if strato.kbhit():
                            c = strato.getwch()
                            if c in ("\x1b", "."):
                                interrupted = True
                                break
                        time.sleep(0.1)

                    if interrupted:
                        print(_("\nAttesa annullata."))
                        return False

                    profile = fetch_user_profile(username, token)
                    if profile and "playing" in profile:
                        game_url = profile["playing"]
                        game_id = id_della_partita(game_url)
                        sys.stdout.write("\n")
                        print(_("Partita iniziata! Connessione in corso..."))
                        lichess_board.spectate_game(game_id, token)
                        return True

                print(
                    _(
                        "\nTempo massimo di attesa (30 minuti) superato. Ritorno al menu."
                    )
                )
    else:
        print(_("Utente non trovato o errore di connessione."))
    return False


def menu_guarda(db):
    secrets = load_secrets()
    token = secrets.get("lichess_token")

    while True:
        print(_("          GUARDA PARTITA").strip())
        scelte = {
            "id": _("Scrivi il codice o l'indirizzo della partita"),
            "giocatore": _("Scrivi il suo nome utente su Lichess"),
            "amico": _("Fra le persone che segui"),
            "tv": _("Le partite migliori in corso adesso"),
            ".": _("Torna al menu Lichess"),
        }

        scelta = menu(
            scelte,
            show=True,
            keyslist=True,
            p=_("\nScegli un'opzione: "),
            numbered=db.get("menu_numerati", False),
            ordered=frequenze_dei_menu.ordine("guarda", db.get("menu_numerati", False)),
        )

        if scelta == ".":
            break

        elif scelta == "id":
            val = dgt(_("\nID o URL della partita: ")).strip()
            if not val:
                continue
            if "lichess.org/@/" in val:
                username = val.split("lichess.org/@/")[-1].split("/")[0]
                watch_player(username, token)
            elif "lichess.org/" in val:
                lichess_board.spectate_game(id_della_partita(val), token)
            else:
                lichess_board.spectate_game(val, token)

        elif scelta == "giocatore":
            val = dgt(_("\nNome Utente: ")).strip()
            if not val:
                continue
            watch_player(val, token)

        elif scelta == "amico":
            if not token:
                print(_("Devi aver fatto il login per vedere gli amici."))
                continue
            print(_("Recupero lista degli amici in corso..."))
            following = fetch_following(token)
            if not following:
                print(
                    _("Non stai seguendo nessuno o e' impossibile recuperare la lista.")
                )
                enter_escape(_("\nPremi Invio per continuare..."))
                continue

            sorted_friends = sorted(
                following,
                key=lambda x: (1 if "playing" in x else 0, 1 if x.get("online") else 0),
                reverse=True,
            )

            scelte_amici = {}
            for f in sorted_friends:
                username = f.get("username", f.get("id"))
                title = f.get("title", "")
                title_str = f"[{title}] " if title else ""
                status = ""
                if "playing" in f:
                    status = _("IN GIOCO")
                elif f.get("online"):
                    status = _("ONLINE")
                else:
                    status = _("Offline")
                scelte_amici[username] = f"{title_str}{status}"
            scelte_amici["."] = _("Indietro")

            amico_scelto = menu(
                scelte_amici,
                show=True,
                keyslist=True,
                p=_("\nScegli un amico da guardare: "),
                numbered=db.get("menu_numerati", False),
                ordered=frequenze_dei_menu.ordine("amico_da_guardare", db.get("menu_numerati", False)),
            )
            # Esc, o Invio a vuoto, vale come la voce punto.
            if amico_scelto not in (".", None):
                f_obj = next(
                    f
                    for f in following
                    if f.get("username", f.get("id")) == amico_scelto
                )
                if "playing" in f_obj:
                    game_url = f_obj["playing"]
                    game_id = id_della_partita(game_url)
                    lichess_board.spectate_game(game_id, token)
                else:
                    watch_player(amico_scelto, token)

        elif scelta == "tv":
            print(_("Recupero canali TV in corso..."))
            data, errore = rete.leggi_json("https://lichess.org/api/tv/channels")
            if errore:
                print(_("Canali TV non recuperati. {motivo}").format(motivo=errore))
                continue

            scelte_tv = {}
            for k, v in data.items():
                user_name = v.get("user", {}).get("name", _("Anonimo"))
                rating = v.get("rating", "?")
                scelte_tv[k] = _("{channel} ({user} - Elo: {rating})").format(
                    channel=varianti.nome_della_chiave(k) or _(k.capitalize()), user=user_name, rating=rating
                )
            scelte_tv["."] = _("Indietro")

            canale_scelto = menu(
                scelte_tv,
                show=True,
                keyslist=True,
                p=_("\nScegli canale: "),
                numbered=db.get("menu_numerati", False),
                ordered=frequenze_dei_menu.ordine("canali_tv", db.get("menu_numerati", False)),
            )
            # Esc, o Invio a vuoto, vale come la voce punto.
            if canale_scelto not in (".", None):
                game_id = data[canale_scelto].get("gameId")
                if not game_id:
                    print(_("Lichess non ha indicato quale partita: riprova."))
                    continue
                lichess_board.spectate_game(game_id, token)


# Le due domande che il menu fa a Lichess a ogni giro. La risposta resta
# buona per qualche secondo: senza questo, tornando al menu dopo ogni voce
# si aspettava la rete ogni volta.
_DURATA_CACHE = 5.0
_cache_rete = {}


def _da_cache(chiave):
    """Risposta ancora fresca per quella domanda, oppure nulla."""
    voce = _cache_rete.get(chiave)
    if voce and time.time() - voce[0] < _DURATA_CACHE:
        return voce[1]
    return None


def _in_cache(chiave, valore):
    _cache_rete[chiave] = (time.time(), valore)
    return valore


def scorda_cache_rete():
    """Da usare quando la situazione e' cambiata di sicuro: login, logout,
    partita appena accettata o abbandonata."""
    _cache_rete.clear()


def get_active_games(token, silenzioso=True, usa_cache=True):
    """Partite in corso. Interrogata a ogni giro di menu, quindi per scelta
    tace sugli errori se non le si chiede il contrario."""
    if not token:
        return []
    if usa_cache:
        pronte = _da_cache(("partite", token))
        if pronte is not None:
            return pronte
    partite, errore = leggi_le_partite_attive(token)
    if errore:
        if not silenzioso:
            print(_("Partite in corso non recuperate. {motivo}").format(motivo=errore))
        return []
    return _in_cache(("partite", token), partite)


# Le partite in corso che si chiedono a Lichess: senza il numero ne manda
# nove, e con piu' partite in corso, per esempio per corrispondenza, la
# ricerca di un avversario prendeva una partita vecchia per quella nuova
# (R123).
PARTITE_IN_CORSO = 50
# Quante volte, un secondo l'una dall'altra, si cerca la partita abbinata
# dopo che il flusso della richiesta si e' chiuso, prima di ripubblicarla
# (R162).
SONDAGGI_DOPO_LA_CHIUSURA = 5


def leggi_le_partite_attive(token):
    """(partite, errore) delle partite in corso, senza la cache: None e il
    motivo se la lettura fallisce, cosi' l'errore non si confonde con
    l'elenco vuoto (R123)."""
    dati, errore = rete.leggi_json(
        f"https://lichess.org/api/account/playing?nb={PARTITE_IN_CORSO}", token=token
    )
    if errore:
        return None, errore
    return (dati or {}).get("nowPlaying", []), None


def get_challenges(token, silenzioso=True, usa_cache=True):
    """Le sfide in attesa, come coppia (ricevute, inviate), con la stessa
    regola di silenzio delle partite attive. Lichess le manda insieme: in
    sono quelle rivolte a te, out quelle che hai lanciato tu. Con silenzioso
    falso, una lettura fallita si dice e restituisce None."""
    if not token:
        return [], []
    if usa_cache:
        pronte = _da_cache(("sfide", token))
        if pronte is not None:
            return pronte
    dati, errore = rete.leggi_json("https://lichess.org/api/challenge", token=token)
    if errore:
        if not silenzioso:
            print(_("Sfide in attesa non recuperate. {motivo}").format(motivo=errore))
            # Gia' detto: chi chiede a voce alta non deve aggiungere che non ci
            # sono sfide.
            return None
        return [], []
    return _in_cache(
        ("sfide", token), (dati.get("in") or [], dati.get("out") or [])
    )


def accept_challenge(token, challenge_id):
    riuscito, errore = rete.invia(
        f"https://lichess.org/api/challenge/{challenge_id}/accept", token=token
    )
    if not riuscito:
        print(_("Sfida non accettata. {motivo}").format(motivo=errore))
    return riuscito


def decline_challenge(token, challenge_id, motivo=None):
    """Rifiuta una sfida ricevuta. motivo, se c'e', e' uno di quelli della
    specifica, come variant o tooFast: Lichess lo dice allo sfidante nella
    sua lingua (R125)."""
    riuscito, errore = rete.invia(
        f"https://lichess.org/api/challenge/{challenge_id}/decline", token=token, dati={"reason": motivo} if motivo else None
    )
    if not riuscito:
        print(_("Sfida non rifiutata. {motivo}").format(motivo=errore))
    return riuscito


def cancel_challenge(token, challenge_id):
    """Ritira una sfida lanciata da te."""
    riuscito, errore = rete.invia(
        f"https://lichess.org/api/challenge/{challenge_id}/cancel", token=token
    )
    if not riuscito:
        print(_("Sfida non annullata. {motivo}").format(motivo=errore))
    return riuscito


def _velocita(chiave):
    nomi = {
        "ultraBullet": _("ultrabullet"),
        "bullet": _("bullet"),
        "blitz": _("blitz"),
        "rapid": _("rapida"),
        "classical": _("classica"),
        "correspondence": _("corrispondenza"),
    }
    return nomi.get(chiave, chiave or "")


def dettagli_della_sfida(sfida):
    """La sfida in poche parole: la variante se non e' la standard, la
    cadenza e se e' classificata, per esempio blitz 5+3, classificata."""
    parti = []
    variante = sfida.get("variant") or {}
    if variante.get("key") not in (None, "standard"):
        parti.append(variante.get("name", ""))
    controllo = sfida.get("timeControl") or {}
    if controllo.get("type") == "clock":
        parti.append(
            "{v} {c}".format(
                v=_velocita(sfida.get("speed")), c=controllo.get("show", "")
            ).strip()
        )
    elif controllo.get("type") == "correspondence":
        parti.append(
            _("corrispondenza, {n} giorni per mossa").format(
                n=controllo.get("daysPerTurn", "?")
            )
        )
    else:
        parti.append(_("senza limite di tempo"))
    parti.append(_("classificata") if sfida.get("rated") else _("amichevole"))
    return ", ".join(p for p in parti if p)


def _avversario_della_sfida(sfida, ricevuta):
    """Chi ti sfida, se la sfida e' ricevuta; chi hai sfidato, se e' tua.
    Una sfida aperta non ha destinatario."""
    if ricevuta:
        return (sfida.get("challenger") or {}).get("name") or _("Anonimo")
    return (sfida.get("destUser") or {}).get("name") or _("chiunque")


def descrivi_sfida(sfida, ricevuta):
    """Una riga per l'elenco delle sfide: verso, avversario e dettagli."""
    nome = _avversario_della_sfida(sfida, ricevuta)
    dettagli = dettagli_della_sfida(sfida)
    if ricevuta:
        return _("ricevuta da {u}, {d}").format(u=nome, d=dettagli)
    return _("inviata a {u}, {d}").format(u=nome, d=dettagli)


def _elenca_nomi(nomi):
    """Fino a tre nomi, uniti come si dice: Cris, Luca e Mario. Oltre i tre
    nessun nome, e resta il solo numero."""
    if not nomi or len(nomi) > 3:
        return ""
    if len(nomi) == 1:
        return nomi[0]
    return _("{a} e {b}").format(a=", ".join(nomi[:-1]), b=nomi[-1])


def voce_delle_sfide(ricevute, inviate):
    """La voce sfide del menu principale: 1 ricevuta da Mario, 2 inviate a
    Cris e Luca. Issue 72."""
    parti = []
    for elenco, ricevuta in ((ricevute, True), (inviate, False)):
        if not elenco:
            continue
        n = len(elenco)
        # Due sfide di Mario sono due sfide, ma un nome solo.
        nomi = _elenca_nomi(
            list(dict.fromkeys(_avversario_della_sfida(s, ricevuta) for s in elenco))
        )
        if ricevuta:
            if n == 1:
                parti.append(_("1 ricevuta da {u}").format(u=nomi))
            elif nomi:
                parti.append(_("{n} ricevute da {u}").format(n=n, u=nomi))
            else:
                parti.append(_("{n} ricevute").format(n=n))
        elif n == 1:
            parti.append(_("1 inviata a {u}").format(u=nomi))
        elif nomi:
            parti.append(_("{n} inviate a {u}").format(n=n, u=nomi))
        else:
            parti.append(_("{n} inviate").format(n=n))
    return ", ".join(parti)


def perche_non_si_gioca(sfida):
    """(frase, motivo per Lichess) se Orologic non sa giocare la sfida
    ricevuta, o None: una variante che Orologic non conosce (R20), o una
    cadenza che la Board API non gioca, come il bullet (R75).
    Prima le sfide ricevute si accettavano senza guardare, e la partita
    partiva su una scacchiera che non la sapeva giocare (R125)."""
    variante = sfida.get("variant") or {}
    if not lichess_board.variante_giocabile(variante.get("key")):
        nome = variante.get("name") or variante.get("key")
        return _("Orologic non conosce la variante {variante}: la sfida non si può accettare.").format(variante=nome), "variant"
    controllo = sfida.get("timeControl") or {}
    if controllo.get("type") == "clock":
        motivo = motivo_della_cadenza(controllo.get("limit") or 0, controllo.get("increment") or 0, False)
        if motivo:
            return motivo, "tooFast"
    return None


def motivo_della_cadenza(limite, incremento, pubblica):
    """Perche' Lichess non gioca la cadenza con la Board API, o None se la
    gioca. Il tempo stimato, come lo conta Lichess, e' la base piu'
    quaranta incrementi: sotto gli otto minuti e' blitz, sotto i tre bullet.
    pubblica, per la ricerca di un avversario, vuole almeno il rapid; le
    sfide dirette e contro il computer ammettono anche il blitz (R75)."""
    stimato = limite + 40 * incremento
    if pubblica and stimato < 480:
        return _("Lichess, con le app come Orologic, nella ricerca di un avversario gioca solo rapid, classica e corrispondenza: almeno 8 minuti, contando la base piu' 40 incrementi.")
    if stimato < 180:
        return _("Lichess, con le app come Orologic, non gioca il bullet: almeno 3 minuti, contando la base piu' 40 incrementi.")
    return None


def scegli_la_variante():
    """La chiave della variante da giocare, fuori dagli scacchi standard:
    Chess960 e le sette di varianti.py (issue 77). None con Esc o col punto,
    che tornano alla domanda di prima."""
    voci = {
        "chess960": _("I pezzi della prima traversa in un ordine a caso"),
        "crazyhouse": _("I pezzi presi si rimettono in gioco"),
        "antichess": _("Vince chi perde tutti i pezzi"),
        "atomic": _("Ogni presa esplode"),
        "horde": _("Trentasei pedoni bianchi contro l'esercito nero"),
        "kingofthehill": _("Vince anche il re al centro"),
        "racingkings": _("Vince il re che arriva in ottava traversa"),
        "threecheck": _("Vince anche il terzo scacco"),
        ".": _("Indietro"),
    }
    # Le chiavi del menu sono minuscole, perche' si possano scrivere cosi'.
    chiavi = {chiave.lower(): chiave for chiave in lichess_board.VARIANTI_GIOCABILI}
    numerati = storage.LoadDB().get("menu_numerati", False)
    scelta = menu(
        voci,
        show=True,
        keyslist=True,
        p=_("\nScegli la variante: "),
        numbered=numerati,
        ordered=frequenze_dei_menu.ordine("varianti_da_giocare", numerati),
    )
    if scelta in (None, "."):
        return None
    chiave = chiavi[scelta]
    print(_("Variante: {variante}.").format(variante=varianti.nome_della_chiave(chiave) or _("Chess960")))
    return chiave


def get_game_params(for_seek=False, for_bot=False):
    limit = None
    inc = None
    days = None
    while True:
        tempo = dgt(
            _(
                "Tempo di gioco (minuti+incremento, es. 5+3, oppure invio per Corrispondenza): "
            )
        ).strip()
        if not tempo:
            days_str = dgt(
                _("Giorni per mossa (es. 1, 2, 3... o invio per 1): ")
            ).strip()
            days = int(days_str) if config.e_un_numero(days_str) else 1
            break
        if "+" in tempo:
            parts = tempo.split("+")
            if len(parts) == 2 and config.e_un_numero(parts[0]) and config.e_un_numero(parts[1]):
                limit = int(parts[0]) * 60
                inc = int(parts[1])
                # La Board API gioca solo rapid, classica e corrispondenza; il
                # blitz anche nelle sfide dirette e contro il computer (la
                # specifica, Restrictions). Prima nessun controllo (R75).
                motivo = motivo_della_cadenza(limit, inc, for_seek)
                if motivo is None:
                    break
                print(motivo)
                limit = inc = None
                continue
        print(_("Formato non valido. Usa minuti+secondi, ad esempio 10+0 o 5+3."))

    # Dall'elenco delle varianti si torna alla domanda: chi ci ripensa non
    # si ritrova una partita che non ha scelto.
    variant = None
    while variant is None:
        if enter_escape(
            _("\nVuoi giocare una partita Standard? (Invio = Si', Esc = No): ")
        ):
            variant = "standard"
        else:
            variant = scegli_la_variante()

    rated = False
    if not for_bot:
        rated = enter_escape(
            _("\nPartita classificata (Rated)? (Invio = Si', Esc = No): ")
        )

    color_scelte = {"1": _("Bianco"), "2": _("Nero"), "3": _("Casuale")}
    color_key = menu(color_scelte, show=True, keyslist=True, p=_("Scegli il colore: "), ordered=frequenze_dei_menu.ordine("colore", False))

    color_map = {"1": "white", "2": "black", "3": "random"}
    color = color_map.get(color_key, "random")

    rating_range = ""
    if for_seek and rated:
        print(
            _(
                "\nRange Elo avversario (es. 1500-1800). Lascia vuoto per qualsiasi avversario."
            )
        )
        rating_range = dgt(_("Range Elo: ")).strip()

    return {
        "clock_limit": limit,
        "clock_increment": inc,
        "days": days,
        "variant": variant,
        "rated": rated,
        "color": color,
        "rating_range": rating_range,
    }


def challenge_ai(token, level, params_dict):
    payload = {
        "level": level,
        "color": params_dict["color"],
        "variant": params_dict["variant"],
    }
    if params_dict["clock_limit"] is not None:
        payload["clock.limit"] = params_dict["clock_limit"]
        payload["clock.increment"] = params_dict["clock_increment"]
    else:
        payload["days"] = params_dict.get("days", 1)

    dati, errore = rete.leggi_json(
        "https://lichess.org/api/challenge/ai", token=token, metodo="POST", dati=payload
    )
    if errore:
        print(
            _("Partita contro il computer non creata. {motivo}").format(motivo=errore)
        )
        return None
    return dati


def _parametri_della_sfida(params_dict):
    payload = {
        "color": params_dict["color"],
        "variant": params_dict["variant"],
        "rated": "true" if params_dict["rated"] else "false",
    }
    if params_dict["clock_limit"] is not None:
        payload["clock.limit"] = params_dict["clock_limit"]
        payload["clock.increment"] = params_dict["clock_increment"]
    else:
        payload["days"] = params_dict.get("days", 1)
    return payload


def challenge_user(token, username, params_dict):
    """Lancia una sfida e restituisce la sfida creata, come la manda
    Lichess: l'oggetto della sfida, con il suo id, senza involucri."""
    dati, errore = rete.leggi_json(
        f"https://lichess.org/api/challenge/{username}",
        token=token,
        metodo="POST",
        dati=_parametri_della_sfida(params_dict),
    )
    if errore:
        print(_("Sfida non inviata. {motivo}").format(motivo=errore))
        return None
    return dati


# Quanto si aspetta, al massimo, la risposta a una sfida a tempo reale: e'
# anche il tempo massimo di silenzio sul collegamento che la tiene viva.
ATTESA_DELLA_SFIDA = 3600


def _motivo_del_rifiuto(token, id_sfida):
    """Il motivo che l'avversario ha scelto rifiutando, se Lichess lo dice."""
    dati, errore = rete.leggi_json(
        f"https://lichess.org/api/challenge/{id_sfida}/show", token=token
    )
    if errore or not isinstance(dati, dict):
        return ""
    motivo = dati.get("declineReason")
    return _("Motivo: {m}").format(m=motivo) if motivo else ""


def _stato_della_sfida(token, id_sfida):
    """Lo stato di una sfida secondo Lichess, per esempio accepted, oppure
    None se non si riesce a saperlo."""
    dati, errore = rete.leggi_json(
        f"https://lichess.org/api/challenge/{id_sfida}/show", token=token
    )
    if errore or not isinstance(dati, dict):
        return None
    return dati.get("status")


def _chiudi_senza_aspettare(risposta):
    """Chiude il collegamento della sfida in un thread a parte: chiuderlo da
    qui aspetterebbe il lettore, fermo finche' Lichess non manda qualcosa."""

    def chiudi():
        try:
            risposta.close()
        # Il lettore puo' averlo gia' chiuso, o lasciato a meta'.
        except Exception:  # noqa: BLE001, S110
            pass

    threading.Thread(target=chiudi, daemon=True).start()


def sfida_e_aspetta(token, username, params_dict, mio_nome):
    """Lancia la sfida e ne dice l'esito. Issue 72: prima, dopo l'invio, non
    si sentiva niente, perche' Orologic cercava la sfida dentro un involucro
    che Lichess non manda; e la sfida a tempo reale scadeva comunque dopo 20
    secondi, mentre Orologic ne aspettava 60.

    A tempo reale la sfida resta viva finche' il collegamento e' aperto, con
    keepAliveStream: Orologic aspetta, dice se l'avversario accetta, ed entra
    in partita, o se rifiuta, col motivo; ESC la ritira. Il collegamento lo
    apre e lo legge un thread, cosi' ESC vale anche mentre si apre; se cade
    senza esito, la sfida si ritira, o si entra in partita se intanto era
    stata accettata. Per corrispondenza la sfida resta su Lichess e si
    ritrova in Sfide, fra le inviate."""
    print(_("\nInvio sfida in corso..."))
    if params_dict["clock_limit"] is None:
        sfida = challenge_user(token, username, params_dict)
        if sfida is None:
            return
        scorda_cache_rete()
        if isinstance(sfida, dict) and sfida.get("id"):
            print(
                _(
                    "Sfida per corrispondenza inviata a {u}: resta su Lichess finche' "
                    "non risponde, e la trovi in Sfide, fra le inviate."
                ).format(u=username)
            )
        else:
            print(_("Lichess non ha confermato la sfida."))
        return
    dati = _parametri_della_sfida(params_dict)
    dati["keepAliveStream"] = "true"
    coda = queue.Queue()
    collegamento = {}
    fermo = threading.Event()

    def leggi():
        risposta, errore = rete.apri(
            f"https://lichess.org/api/challenge/{username}",
            token=token,
            metodo="POST",
            dati=dati,
            timeout=ATTESA_DELLA_SFIDA,
            accetta="application/x-ndjson",
        )
        if errore:
            coda.put({"errore": errore})
            return
        collegamento["risposta"] = risposta
        if fermo.is_set():
            _chiudi_senza_aspettare(risposta)
            return
        try:
            for riga in risposta:
                riga = riga.strip()
                if not riga:
                    continue
                try:
                    coda.put(json.loads(riga))
                except ValueError:
                    continue
        # La chiusura del collegamento interrompe la lettura in modi diversi,
        # anche con un AttributeError di http.client: nessuno e' un guasto da
        # mostrare, la fine si dice dal thread principale.
        except Exception:  # noqa: BLE001
            coda.put({"interrotto": True})
        coda.put({"finito": True})

    threading.Thread(target=leggi, daemon=True).start()
    id_sfida = None
    try:
        while True:
            try:
                evento = coda.get(timeout=0.1)
            except queue.Empty:
                if strato.kbhit() and strato.getwch() == "\x1b":
                    if id_sfida is None:
                        print(
                            _(
                                "Sfida ritirata prima che Lichess la confermasse: se "
                                "era gia' partita, scade da sola entro 20 secondi."
                            )
                        )
                    elif cancel_challenge(token, id_sfida):
                        print(_("Sfida annullata."))
                    return
                continue
            if "errore" in evento:
                print(_("Sfida non inviata. {motivo}").format(motivo=evento["errore"]))
                return
            if id_sfida is None and evento.get("id"):
                id_sfida = evento["id"]
                print(
                    _("Sfida inviata a {u}: aspetto la risposta, ESC la annulla.").format(
                        u=username
                    )
                )
                continue
            esito = evento.get("done")
            if esito == "accepted":
                print(_("{u} ha accettato la sfida!").format(u=username))
                scorda_cache_rete()
                lichess_board.play_game(id_sfida, token, mio_nome)
                return
            if esito == "declined":
                motivo = _motivo_del_rifiuto(token, id_sfida)
                riga = _("{u} ha rifiutato la sfida.").format(u=username)
                print(riga + (" " + motivo if motivo else ""))
                return
            if esito:
                print(_("La sfida e' stata annullata."))
                return
            if "interrotto" in evento or "finito" in evento:
                # Senza il collegamento la sfida resta accettabile ancora per
                # qualche secondo: o e' gia' stata accettata, e si gioca, o si
                # ritira, perche' non parta una partita che nessuno apre.
                if id_sfida and _stato_della_sfida(token, id_sfida) == "accepted":
                    print(_("{u} ha accettato la sfida!").format(u=username))
                    scorda_cache_rete()
                    lichess_board.play_game(id_sfida, token, mio_nome)
                    return
                if id_sfida and cancel_challenge(token, id_sfida):
                    print(
                        _(
                            "Il collegamento con Lichess si e' chiuso: la sfida e' "
                            "stata ritirata."
                        )
                    )
                else:
                    print(
                        _(
                            "Il collegamento con Lichess si e' chiuso: la sfida non e' "
                            "piu' attiva."
                        )
                    )
                return
    finally:
        fermo.set()
        scorda_cache_rete()
        if "risposta" in collegamento:
            _chiudi_senza_aspettare(collegamento["risposta"])


def seek_game(token, params_dict):
    import sys
    import threading

    payload = {
        "color": params_dict["color"],
        "variant": params_dict["variant"],
        "rated": "true" if params_dict["rated"] else "false",
    }
    if params_dict["clock_limit"] is not None:
        # Lichess accetta i minuti anche con la mezza unita': la divisione
        # intera faceva diventare un minuto e mezzo un minuto secco.
        payload["time"] = params_dict["clock_limit"] / 60
        payload["increment"] = params_dict["clock_increment"]
    else:
        payload["days"] = params_dict.get("days", 1)

    if params_dict.get("rating_range"):
        payload["ratingRange"] = params_dict["rating_range"]

    if "days" in payload:
        # Per corrispondenza la richiesta non e' un flusso: Lichess risponde
        # subito e la tiene attiva finche' qualcuno non la accetta. Prima il
        # ciclo la ripubblicava ogni secondo, con centinaia di richieste,
        # il blocco per troppe richieste e piu' seek aperti (R23).
        riuscito, errore = rete.invia("https://lichess.org/api/board/seek", token=token, dati=payload)
        if not riuscito:
            print(_("Ricerca interrotta. {motivo}").format(motivo=errore))
            return None
        print(
            _(
                "Richiesta per corrispondenza pubblicata: resta attiva su Lichess finche' qualcuno non la accetta, e la partita comparira' fra quelle in corso."
            )
        )
        return None

    stop_seek = threading.Event()
    problemi = []

    def do_seek():
        """Tiene aperta la richiesta di avversario finche' non arriva una
        partita. Se il server rifiuta piu' volte di seguito, si arrende e
        lascia detto perche': prima girava all'infinito in silenzio."""
        errori_di_fila = 0
        while not stop_seek.is_set():
            risposta, errore = rete.apri(
                "https://lichess.org/api/board/seek",
                token=token,
                metodo="POST",
                dati=payload,
                timeout=rete.TIMEOUT_STREAM,
            )
            if errore:
                errori_di_fila += 1
                if errori_di_fila >= 3:
                    problemi.append(errore)
                    stop_seek.set()
                    return
                time.sleep(2)
                continue
            errori_di_fila = 0
            try:
                with risposta:
                    for _riga in risposta:
                        if stop_seek.is_set():
                            break
            # Anche il flusso tagliato a meta' blocco, IncompleteRead: prima
            # faceva morire il filo della ricerca in silenzio (R120).
            except (OSError, http.client.HTTPException):
                pass
            if not stop_seek.is_set():
                # Il flusso si chiude quando Lichess abbina la partita: la si
                # cerca subito, prima di ripubblicare la richiesta, che
                # altrimenti poteva aprirne un'altra (R123); e per qualche
                # secondo, perche' la partita puo' comparire fra quelle in
                # corso con un po' di ritardo (R162).
                for _volta in range(SONDAGGI_DOPO_LA_CHIUSURA):
                    nuova = partita_nuova()
                    if nuova:
                        trovate.append(nuova)
                        stop_seek.set()
                        return
                    if stop_seek.wait(1):
                        return

    # Le partite gia' attive si leggono prima che la richiesta parta: dopo,
    # un abbinamento immediato finiva fra quelle di prima, e non si
    # riconosceva mai (R74). Se non si leggono, non si cerca: un elenco vuoto
    # per errore faceva prendere una partita vecchia per quella nuova (R123).
    attive, errore = leggi_le_partite_attive(token)
    if attive is None:
        print(_("Ricerca non partita: le partite in corso non si leggono. {motivo}").format(motivo=errore))
        return None
    initial_games = {g["gameId"] for g in attive}
    trovate = []

    def partita_nuova():
        """La partita in corso che prima non c'era, o None; una lettura
        fallita non trova niente. Quella di un torneo, che comincia mentre
        si cerca, non e' la partita cercata: la annuncia il flusso degli
        eventi, e si trova in riprendi (issue 57)."""
        partite, _motivo = leggi_le_partite_attive(token)
        return next(
            (g["gameId"] for g in partite or () if g["gameId"] not in initial_games and not g.get("tournamentId") and not g.get("swissId")),
            None,
        )

    t = threading.Thread(target=do_seek, daemon=True)
    t.start()

    print(_("\nRicerca avversario in corso... (Premi ESC per annullare)"))

    game_found = False
    game_id = None

    start_time = time.time()
    last_poll = start_time
    last_print = start_time

    while t.is_alive() or not stop_seek.is_set():
        if problemi:
            ui.pulisci_riga()
            print(_("Ricerca interrotta. {motivo}").format(motivo=problemi[0]))
            return None
        if strato.kbhit() and strato.getwch() == "\x1b":
            stop_seek.set()
            ui.pulisci_riga()
            print(_("Ricerca annullata."))
            return None

        now = time.time()

        # 30 seconds feedback
        if now - last_print >= 30:
            elapsed = int(now - start_time)
            mins = elapsed // 60
            secs = elapsed % 60
            ui.pulisci_riga()
            sys.stdout.write(
                _(
                    "Ricerca avversario in corso da {m:02d}:{s:02d}... (Premi ESC per annullare)"
                ).format(m=mins, s=secs)
            )
            sys.stdout.flush()
            last_print = now

        # 5 seconds poll
        if not trovate and now - last_poll > 5:
            nuova = partita_nuova()
            if nuova:
                trovate.append(nuova)
                stop_seek.set()
            last_poll = now

        if trovate:
            break
        time.sleep(0.1)

    # La partita trovata dal filo della richiesta, appena il suo flusso si
    # e' chiuso, o dal sondaggio.
    if trovate:
        game_found = True
        game_id = trovate[0]

    if game_found:
        sys.stdout.write("\n")
        Acusticator(
            [
                "c5",
                0.1,
                0,
                config.VOLUME,
                "e5",
                0.1,
                0,
                config.VOLUME,
                "g5",
                0.1,
                0,
                config.VOLUME,
                "c6",
                0.2,
                0,
                config.VOLUME,
                "e6",
                0.4,
                0,
                config.VOLUME,
            ],
            kind=1,
            adsr=[10, 10, 80, 20],
        )
        print(_("Avversario trovato!"))
        return game_id
    else:
        ui.pulisci_riga()
        print(_("Ricerca terminata o interrotta."))
        return None


def riprendi_la_partita(game_id, partite, token, username, db):
    """Riapre una partita in corso, scelta fra partite. Quella di uno
    svizzero, nella finestra, si riapre dalla sua attesa: finita la partita si
    resta li' ad aspettare il turno dopo, invece di tornare al menu. Nel
    terminale l'attesa non c'e', e si riapre la partita sola (issue 57)."""
    svizzero = next((g.get("swissId") for g in partite if g.get("gameId") == game_id), None)
    if svizzero and strato.con_la_plancia():
        from . import lichess_attesa_svizzera

        lichess_attesa_svizzera.dalla_partita(svizzero, game_id, token, username, db)
        return
    lichess_board.play_game(game_id, token, username, svizzero=svizzero)


def menu_gioca(db):
    secrets = load_secrets()
    token = secrets.get("lichess_token")
    if not token:
        print(_("\nDevi prima effettuare il login per giocare."))
        return

    while True:
        print(_("          GIOCA PARTITA").strip())

        scelte = {
            "cerca": _("Un avversario a caso, con la cadenza che scegli"),
            "bot": _("Gioca contro il computer"),
            "amico": _("Manda una sfida a un giocatore che conosci"),
            "accetta": _("Sfide in attesa, ricevute e inviate"),
            "riprendi": _("Torna alla partita in corso"),
            ".": _("Torna al menu Lichess"),
        }

        scelta = menu(
            scelte,
            show=True,
            keyslist=True,
            p=_("\nScegli un'opzione: "),
            numbered=db.get("menu_numerati", False),
            ordered=frequenze_dei_menu.ordine("gioca_su_lichess", db.get("menu_numerati", False)),
        )

        if scelta == ".":
            break

        elif scelta == "cerca":
            print(_("\nImpostazioni per la ricerca dell'avversario:"))
            params = get_game_params(for_seek=True, for_bot=False)
            game_id = seek_game(token, params)
            if game_id:
                lichess_board.play_game(game_id, token, secrets.get("lichess_username"))

        elif scelta == "bot":
            level_str = dgt(
                _("Livello di Stockfish (da 1 a 8, predefinito 3): ")
            ).strip()
            level = (
                int(level_str)
                if config.e_un_numero(level_str) and 1 <= int(level_str) <= 8
                else 3
            )
            print(_("\nImpostazioni della partita:"))
            params = get_game_params(for_seek=False, for_bot=True)

            print(_("\nAvvio partita in corso..."))
            game_info = challenge_ai(token, level, params)
            if game_info:
                print(
                    _("Partita avviata! ID: {id}").format(
                        id=game_info.get("id", _("sconosciuto"))
                    )
                )
                lichess_board.play_game(
                    game_info["id"], token, secrets.get("lichess_username")
                )

        elif scelta == "amico":
            print(_("Recupero lista degli amici..."))
            following = fetch_following(token)
            if not following:
                print(
                    _(
                        "Non stai seguendo nessun amico. Usa il Profilatore per cercare e seguire altri giocatori."
                    )
                )
                continue

            scelte_amici = {}
            for f in following:
                online = _("ONLINE") if f.get("online") else _("Offline")
                scelte_amici[f["id"]] = _("{u} ({o})").format(u=f["username"], o=online)
            scelte_amici["."] = _("Annulla")

            amico_scelto = menu(
                scelte_amici,
                show=True,
                keyslist=True,
                p=_("\nScegli un amico da sfidare: "),
                numbered=db.get("menu_numerati", False),
                ordered=frequenze_dei_menu.ordine("amico_da_sfidare", db.get("menu_numerati", False)),
            )
            # Esc, o Invio a vuoto, vale come la voce punto.
            if amico_scelto in (".", None):
                continue

            print(_("\nImpostazioni della sfida:"))
            params = get_game_params(for_seek=False, for_bot=False)

            sfida_e_aspetta(token, amico_scelto, params, secrets.get("lichess_username"))

        elif scelta == "accetta":
            rispondi_alle_sfide(token, secrets.get("lichess_username"))

        elif scelta == "riprendi":
            print(_("Cerco partite in corso..."))
            games = get_active_games(token, usa_cache=False)
            if not games:
                print(_("Non hai partite attive."))
                continue

            scelte_games = {}
            for g in games:
                opp = g.get("opponent", {}).get("username", _("Anonimo"))
                color = _("Bianco") if g.get("color") == "white" else _("Nero")
                scelte_games[g["gameId"]] = _("Contro {o} (Sei il {c})").format(
                    o=opp, c=color
                )
            scelte_games["."] = _("Annulla")

            game_scelto = menu(
                scelte_games,
                show=True,
                keyslist=True,
                p=_("\nScegli la partita da riprendere: "),
                numbered=db.get("menu_numerati", False),
            )
            # Esc, o Invio a vuoto, vale come la voce punto.
            if game_scelto not in (".", None):
                riprendi_la_partita(game_scelto, games, token, secrets.get("lichess_username"), db)


def run():
    """Entry point principale di Orolichess integrato in orologic."""
    db = storage.LoadDB()
    secrets = load_secrets()

    # Fetch iniziale del profilo per ottenere Elo aggiornato se già loggati
    rating_info = ""
    puzzle_games = None
    token = secrets.get("lichess_token")
    if token:
        print(_("Connessione a Lichess in corso..."))
        profile = fetch_profile_info(token)
        if profile:
            username = profile.get(
                "username", secrets.get("lichess_username", _("Utente"))
            )
            secrets["lichess_username"] = username
            rating_info = format_ratings(profile.get("perfs", {}))
            if "perfs" in profile and "puzzle" in profile["perfs"]:
                puzzle_games = profile["perfs"]["puzzle"].get("games")
            save_secrets(secrets)

    while True:
        # Costruiamo il menu dinamicamente in base allo stato del login
        MENU_CHOICES = {}

        secrets = load_secrets()
        # Il token va riletto a ogni giro insieme ai segreti: dopo un login
        # o un logout fatti in questa stessa sessione, quello tenuto in
        # memoria non e' piu' quello buono.
        token = secrets.get("lichess_token")
        is_logged = "lichess_token" in secrets
        # Con il token si ascoltano gli avvisi di Lichess, in sottofondo: le
        # sfide arrivano subito, ovunque si sia in Orolichess.
        if is_logged:
            lichess_eventi.avvia(token, secrets.get("lichess_username"))
        else:
            lichess_eventi.ferma()

        active_games = []
        ricevute, inviate = [], []
        if is_logged:
            MENU_CHOICES["logout"] = _("Esci da Lichess e togli il token")
            active_games = get_active_games(token)
            if active_games:
                if len(active_games) == 1:
                    MENU_CHOICES["riprendi"] = _(
                        "La partita in sospeso, 1 attiva"
                    )
                else:
                    MENU_CHOICES["riprendi"] = _(
                        "Le partite in sospeso, {n} attive"
                    ).format(n=len(active_games))

            # Le sfide in attesa, ricevute e inviate.
            try:
                ricevute, inviate = get_challenges(token)
            # Le risposte di Lichess possono cambiare forma: si rinuncia a
            # questo dato e si prosegue.
            except Exception:  # noqa: BLE001
                ricevute, inviate = [], []
        else:
            MENU_CHOICES["login"] = _("Entra su Lichess col tuo token")

        testo_puzzle = _("Problemi tattici da risolvere")
        if puzzle_games is not None:
            testo_puzzle += _(" (Partite: {p})").format(p=puzzle_games)

        MENU_CHOICES.update(
            {
                "profilo": _("I tuoi dati su Lichess"),
                "statistiche": _("I tuoi punteggi e le partite, cadenza per cadenza"),
                "storia": _("L'andamento del tuo Elo, anche in suoni"),
                "amici": _("Le persone che segui, e come trovarne di nuove"),
                "puzzle": testo_puzzle,
                "cerca": _("Trova un giocatore e leggi il suo profilo"),
                "guarda": _("Segui dal vivo la partita di altri, anche in TV"),
                "gioca": _("Contro un avversario a caso, un amico o il computer"),
                "tornei": _("Le arene di Lichess, per iscriverti e giocare"),
            }
        )
        # L'explorer delle aperture, solo nella finestra (issue 84): i
        # Maestri anche senza login, Tutto Lichess col token.
        if strato.con_la_plancia():
            MENU_CHOICES["consulta"] = _("Le mosse e le partite dei Maestri e di tutto Lichess")
            MENU_CHOICES["broadcast"] = _("I tornei veri trasmessi da Lichess, scaricati sul tuo computer")
            MENU_CHOICES["squadre"] = _("Le tue squadre e i loro tornei")

        if is_logged:
            MENU_CHOICES["messaggi"] = _("La tua posta su Lichess")
            if ricevute or inviate:
                MENU_CHOICES["sfide"] = voce_delle_sfide(ricevute, inviate)

        MENU_CHOICES["."] = _("Torna al menu principale di Orologic")

        if is_logged:
            username = secrets.get("lichess_username", _("Utente"))
            print(
                # I tre trattini erano l'ultimo separatore grafico rimasto
                # nel programma: lo screen reader li legge uno per uno.
                _("Orolichess, connesso come: {username}{rating}").format(
                    username=username, rating=rating_info
                )
            )
        else:
            print(_("Orolichess, non connesso: scegli Login per iniziare"))

        scelta = scegli_ascoltando_le_sfide(
            MENU_CHOICES, db, _("\nScegli un'azione: ")
        )
        if scelta is None:
            continue

        if scelta == ".":
            print(_("Uscita da Orolichess in corso. Ritorno a orologic..."))
            lichess_eventi.ferma()
            break
        elif scelta == "riprendi":
            scelte_games = {}
            for g in active_games:
                opp = g.get("opponent", {}).get("username", _("Anonimo"))
                color = _("Bianco") if g.get("color") == "white" else _("Nero")
                my_turn = g.get("isMyTurn", False)
                # Notare che `isMyTurn` viene fornito dall'API playing
                turn_str = (
                    _("Tocca a TE!") if my_turn else _("In attesa dell'avversario")
                )
                scelte_games[g["gameId"]] = _("Contro {o} (Sei il {c}) - {t}").format(
                    o=opp, c=color, t=turn_str
                )
            scelte_games["."] = _("Annulla")

            game_scelto = menu(
                scelte_games,
                show=True,
                keyslist=True,
                p=_("\nScegli la partita da riprendere: "),
                numbered=db.get("menu_numerati", False),
            )
            # Esc, o Invio a vuoto, vale come la voce punto.
            if game_scelto not in (".", None):
                riprendi_la_partita(game_scelto, active_games, token, secrets.get("lichess_username"), db)
        elif scelta == "login":
            scorda_cache_rete()
            new_profile = menu_login(db)
            if new_profile:
                rating_info = format_ratings(new_profile.get("perfs", {}))
        elif scelta == "logout":
            if menu_logout(db):
                scorda_cache_rete()
                rating_info = ""
        elif scelta == "profilo":
            menu_profilo(db)
        elif scelta == "statistiche":
            menu_statistiche(db)
        elif scelta == "storia":
            if is_logged:
                from . import lichess_stats

                lichess_stats.run_stats(secrets.get("lichess_username"), secrets)
            else:
                print(_("\nDevi prima effettuare il login per vedere la storia Elo."))
                enter_escape(_("\nPremi Invio per continuare..."))
        elif scelta == "amici":
            menu_amici(db)
        elif scelta == "puzzle":
            menu_puzzle(db)
        elif scelta == "cerca":
            lichess_profiler.run_profiler(secrets)
        elif scelta == "guarda":
            menu_guarda(db)
        elif scelta == "gioca":
            menu_gioca(db)
        elif scelta == "tornei":
            lichess_tornei.menu_tornei(db, token, secrets.get("lichess_username"))
        elif scelta == "consulta":
            from . import explorer

            explorer.run(token)
        elif scelta == "broadcast":
            # Il database del Broadcast e' anonimo: il token non serve.
            from . import broadcast

            broadcast.run()
        elif scelta == "squadre":
            from . import lichess_squadre

            lichess_squadre.menu_squadre(db, token, secrets.get("lichess_username"))
        elif scelta == "messaggi":
            print(_("Apertura della casella postale nel browser..."))
            try:
                webbrowser.open("https://lichess.org/inbox")
            # Le risposte di Lichess possono cambiare forma: si rinuncia a
            # questo dato e si prosegue.
            except Exception as e:  # noqa: BLE001
                print(_("Impossibile aprire il browser: {e}").format(e=e))
        elif scelta == "sfide":
            rispondi_alle_sfide(token, secrets.get("lichess_username"))


def _prompt_del_menu(voci, numerati, p):
    """Il prompt che menu di GBUtils scrivera' per queste voci: le iniziali
    possibili fra parentesi, o p con i menu a numeri."""
    if numerati:
        testo = p if p != "> " else f"(1-{len(voci)})"
        return testo if testo.strip().endswith(">") else testo + "> "
    iniziali = []
    for chiave in sorted(voci):
        lettera = chiave[:1].upper()
        if lettera and lettera not in iniziali:
            iniziali.append(lettera)
    if len(voci) <= 1 or not iniziali:
        return ">"
    return f"({', '.join(iniziali)})>"


def _sfida_arrivata():
    """E' arrivata una sfida mentre si sceglieva: si chiede se andare alle
    sfide in attesa. Restituisce sfide, o None perche' il menu si ridisegni."""
    lichess_eventi.sfida_arrivata.clear()
    # Il conto delle sfide va riletto, non preso dalla cache.
    scorda_cache_rete()
    if enter_escape(
        _("\rVuoi rispondere ora? INVIO per le sfide in attesa, ESC per restare nel menu\r")
    ):
        return "sfide"
    return None


def scegli_ascoltando_le_sfide(voci, db, p):
    """Il menu principale di Orolichess, che si accorge delle sfide in arrivo.

    menu di GBUtils resta fermo sul tasto finche' non lo si preme, e la voce
    Sfide in attesa compariva solo al giro dopo. Qui l'elenco si stampa
    subito, poi si aspetta il primo tasto senza consumarlo: se intanto
    arriva una sfida, dopo l'annuncio si chiede se andare alle sfide in
    attesa. Restituisce la scelta, sfide in quel caso, oppure None perche'
    il menu si ridisegni con la voce aggiornata.
    """
    numerati = db.get("menu_numerati", False)
    prompt = p.lstrip("\n")
    if strato.con_la_plancia():
        # Nella finestra le voci vanno alla plancia, e una sfida che arriva
        # interrompe l'attesa della scelta.
        lichess_eventi.sfida_arrivata.clear()
        with strato.scelta_interrompibile(lichess_eventi.sfida_arrivata):
            scelta = menu(voci, show=False, keyslist=True, p=prompt, numbered=numerati, ordered=frequenze_dei_menu.ordine("lichess", numerati))
        if scelta is not strato.SCELTA_INTERROTTA:
            return scelta
        return _sfida_arrivata()
    menu(voci, show_only=True, numbered=numerati)
    lichess_eventi.sfida_arrivata.clear()
    sys.stdout.write(_prompt_del_menu(voci, numerati, prompt))
    sys.stdout.flush()
    while not strato.kbhit():
        if lichess_eventi.sfida_arrivata.is_set():
            return _sfida_arrivata()
        time.sleep(0.1)
    # Il tasto resta nella coda della console: menu lo legge come sempre,
    # e riscrive il suo prompt sulla riga pulita.
    ui.pulisci_riga()
    return menu(voci, show=False, keyslist=True, p=prompt, numbered=numerati)


def rispondi_alle_sfide(token, username):
    """Le sfide in attesa, ricevute e inviate, in un elenco unico, ognuna con
    verso, avversario e dettagli. Una ricevuta: INVIO accetta ed entra in
    partita, r rifiuta, ESC torna all'elenco. Una tua: INVIO la ritira, ESC
    la lascia. Issue 72: prima c'erano solo le ricevute, una dopo l'altra."""
    while True:
        print(_("Controllo le sfide in attesa..."))
        try:
            esito = get_challenges(token, silenzioso=False, usa_cache=False)
        # Le risposte di Lichess possono cambiare forma: si rinuncia a
        # questo dato e si prosegue.
        except Exception:  # noqa: BLE001
            esito = [], []
        if esito is None:
            return
        ricevute, inviate = esito
        if not ricevute and not inviate:
            print(_("Non hai sfide in attesa."))
            return
        voci = {}
        sfide = {}
        # Chiavi della stessa larghezza, 01 e 10: con 1 e 10 menu aspetterebbe
        # INVIO sulla prima, e le metterebbe in ordine di testo, 1, 10, 2.
        larghezza = len(str(len(ricevute) + len(inviate)))
        for elenco, ricevuta in ((ricevute, True), (inviate, False)):
            for sfida in elenco:
                chiave = str(len(sfide) + 1).zfill(larghezza)
                voci[chiave] = descrivi_sfida(sfida, ricevuta)
                sfide[chiave] = (ricevuta, sfida)
        voci["."] = _("Torna indietro")
        scelta = menu(
            voci, show=True, keyslist=True, ordered=False, p=_("\nScegli una sfida: ")
        )
        if scelta not in sfide:
            return
        ricevuta, sfida = sfide[scelta]
        c_id = sfida.get("id")
        scorda_cache_rete()
        if ricevuta:
            risposta = key(_("\rINVIO accetta, r la rifiuta, ESC torna all'elenco\r"))
            print()
            rifiuto = perche_non_si_gioca(sfida) if risposta == "\r" else None
            if rifiuto:
                frase, motivo = rifiuto
                print(frase)
                print(_("Rifiuto la sfida..."))
                lichess_eventi.dimentica(c_id)
                decline_challenge(token, c_id, motivo)
            elif risposta == "\r":
                print(_("Accetto la sfida..."))
                lichess_eventi.dimentica(c_id)
                if accept_challenge(token, c_id):
                    print(_("Sfida accettata!"))
                    lichess_board.play_game(c_id, token, username)
                    return
                print(
                    _("Impossibile accettare la sfida (potrebbe essere stata annullata).")
                )
            elif risposta.lower() == "r":
                print(_("Rifiuto la sfida..."))
                lichess_eventi.dimentica(c_id)
                decline_challenge(token, c_id)
        elif enter_escape(
            _("\rVuoi annullare questa sfida? INVIO la annulla, ESC la lascia\r")
        ):
            if cancel_challenge(token, c_id):
                print(_("Sfida annullata."))


if __name__ == "__main__":
    run()
