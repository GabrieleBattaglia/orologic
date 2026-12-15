# Orologic, Orolichess: statistiche e storia del punteggio.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5, modalita' auto).

import datetime

from GBUtils import dgt, enter_escape, menu, sonify

from . import frequenze_dei_menu, rete, storage, tempo
from .config import _


def fetch_rating_history(username, token=None):
    """La storia Elo di un giocatore. Con il token, se c'e': per alcuni
    giocatori Lichess la manda solo a chi ha fatto l'accesso, e senza
    risponde con un elenco vuoto, come per chi non ha mai giocato. Issue 72:
    Crisolon, con migliaia di partite classificate, risultava senza storia."""
    url = f"https://lichess.org/api/user/{username}/rating-history"
    dati, errore = rete.leggi_json(url, token=token)
    if errore and token:
        # Un token revocato o scaduto fa rispondere 401 anche a questa
        # richiesta pubblica: si riprova senza, come prima della issue 72.
        dati, errore = rete.leggi_json(url)
    if errore:
        print(_("Storia Elo non recuperata. {motivo}").format(motivo=errore))
        return None
    return dati


def calcola_durata_str(dt1, dt2):
    return tempo.fra_date(dt1, dt2)


def calcola_statistiche(sub_history):
    if not sub_history:
        return None

    ratings = [item["rating"] for item in sub_history]
    n = len(ratings)

    min_val = min(ratings)
    max_val = max(ratings)
    mean_val = sum(ratings) / n

    # Varianza, Deviazione Standard e Coefficiente di Variazione
    var_val = sum((x - mean_val) ** 2 for x in ratings) / n
    std_dev = var_val**0.5
    cv_val = (std_dev / mean_val) * 100 if mean_val != 0 else 0.0

    # Tendenza (trend slope di regressione lineare)
    if n > 1:
        x = list(range(n))
        sum_x = sum(x)
        sum_y = sum(ratings)
        sum_xy = sum(x[i] * ratings[i] for i in range(n))
        sum_x2 = sum(i**2 for i in range(n))
        num = n * sum_xy - sum_x * sum_y
        den = n * sum_x2 - sum_x**2
        trend_val = num / den if den != 0 else 0.0
    else:
        trend_val = 0.0

    # Moda
    from collections import Counter

    c = Counter(ratings)
    mode_val = c.most_common(1)[0][0]

    return {
        "min": min_val,
        "max": max_val,
        "mean": mean_val,
        "cv": cv_val,
        "trend": trend_val,
        "mode": mode_val,
        "n": n,
        "start_dt": sub_history[0]["dt"],
        "end_dt": sub_history[-1]["dt"],
        "start_date": sub_history[0]["date"],
        "end_date": sub_history[-1]["date"],
    }


def dividi_in_quartili(sub_history):
    n = len(sub_history)
    if n < 4:
        return sub_history, [], [], []

    n1 = n // 4
    n2 = (2 * n) // 4
    n3 = (3 * n) // 4

    q1 = sub_history[0:n1]
    q2 = sub_history[n1:n2]
    q3 = sub_history[n2:n3]
    q4 = sub_history[n3:]
    return q1, q2, q3, q4


def formatta_stats_globale(title, stats):
    if not stats:
        return _("{title}: N/A").format(title=title)
    line1 = _(
        "{title}: {n} valori, minimo {min}, massimo {max}, media {mean:.0f}"
    ).format(
        title=title,
        n=stats["n"],
        min=stats["min"],
        max=stats["max"],
        mean=stats["mean"],
    )
    line2 = _(
        "Variabilita' {cv:.0f}%, tendenza {trend:.2f} punti a partita, valore piu' frequente {mode}"
    ).format(cv=stats["cv"], trend=stats["trend"], mode=stats["mode"])
    return f"{line1}\n{line2}"


def formatta_stats_quartile(title, stats):
    if not stats:
        return _("{title}: N/A").format(title=title)
    durata_str = calcola_durata_str(stats["start_dt"], stats["end_dt"])
    line1 = _("{title} (N={n}) {start} - {end} (Durata: {durata})").format(
        title=title,
        n=stats["n"],
        start=stats["start_date"],
        end=stats["end_date"],
        durata=durata_str,
    )
    line2 = _(
        "Minimo {min}, massimo {max}, media {mean:.0f}, variabilita' {cv:.0f}%, tendenza {trend:.2f}, piu' frequente {mode}"
    ).format(
        min=stats["min"],
        max=stats["max"],
        mean=stats["mean"],
        cv=stats["cv"],
        trend=stats["trend"],
        mode=stats["mode"],
    )
    return f"{line1}\n{line2}"


def calcola_dea(ratings, emin, emax):
    pri = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    pridiv = len(pri)
    eran = emax - emin
    dea = ""
    for j in ratings:
        w = (j - emin) * (pridiv - 1) / eran if eran > 0 else 0.0
        dea += pri[round(w)]
    return dea


def print_wrapped_dea(label, dea_str):
    if len(dea_str) < 73:
        print(f"{label}: {dea_str}")
    else:
        indent = " " * (len(label) + 2)
        for i in range(0, len(dea_str), 72):
            part = dea_str[i : i + 72]
            if i == 0:
                print(f"{label}: {part}")
            else:
                print(f"{indent}{part}")


_classificate = {}


def _partite_classificate(username, secrets):
    """Quante partite classificate ha il giocatore, dal suo profilo; zero se
    il profilo non arriva. Letto una volta sola per giocatore."""
    if username not in _classificate:
        dati, errore = rete.leggi_json(
            f"https://lichess.org/api/user/{username}",
            token=(secrets or {}).get("lichess_token"),
        )
        conto = (dati or {}).get("count") or {} if not errore else {}
        _classificate[username] = int(conto.get("rated") or 0)
    return _classificate[username]


def run_stats(username, secrets):
    print(_("\nRecupero storia Elo per {u} in corso...").format(u=username))
    history_data = fetch_rating_history(username, (secrets or {}).get("lichess_token"))
    if history_data is None:
        # Il motivo lo ha gia' detto fetch_rating_history, che conosce
        # l'errore vero: qui si lascia solo il tempo di leggerlo.
        enter_escape(_("\nPremi Invio per continuare..."))
        return
    if not history_data and _partite_classificate(username, secrets) > 0:
        # Il giocatore ha partite classificate, ma Lichess non ha mandato la
        # storia: dirgli che non ne ha sarebbe falso.
        print(
            _(
                "Lichess non ha mandato la storia Elo di {u}, che ha {n} partite classificate: riprova piu' tardi."
            ).format(u=username, n=_partite_classificate(username, secrets))
        )
        enter_escape(_("\nPremi Invio per continuare..."))
        return
    if not history_data:
        # Elenco vuoto non vuol dire guasto: Lichess risponde cosi' per chi
        # non ha ancora giocato partite classificate.
        print(
            _(
                "{u} non ha ancora una storia Elo: Lichess non registra partite classificate per questo giocatore."
            ).format(u=username)
        )
        enter_escape(_("\nPremi Invio per continuare..."))
        return

    while True:
        available_variants = {}
        for item in history_data:
            name = item.get("name", "")
            points = item.get("points", [])
            if len(points) >= 1:
                available_variants[name.lower()] = _("{name} ({count} valori)").format(
                    name=name, count=len(points)
                )

        if not available_variants:
            print(_("Nessun dato storico Elo disponibile per questo giocatore."))
            enter_escape(_("\nPremi Invio per continuare..."))
            return

        available_variants["."] = _("Torna indietro")

        db = storage.LoadDB()
        variant_choice = menu(
            available_variants,
            show=True,
            keyslist=True,
            p=_("\nScegli una variante Elo da esaminare: "),
            numbered=db.get("menu_numerati", False),
            ordered=frequenze_dei_menu.ordine("varianti", db.get("menu_numerati", False)),
        )

        if variant_choice == ".":
            break

        selected_item = next(
            (
                item
                for item in history_data
                if item.get("name", "").lower() == variant_choice
            ),
            None,
        )
        if not selected_item:
            continue

        points = selected_item["points"]
        pt_list = [
            {
                "date": f"{pt[2]:02d}/{pt[1] + 1:02d}/{pt[0]}",
                "dt": datetime.datetime(pt[0], pt[1] + 1, pt[2]),
                "rating": pt[3],
            }
            for pt in points
        ]

        start_idx = 0
        end_idx = len(pt_list) - 1

        while True:
            selected_pts = pt_list[start_idx : end_idx + 1]
            stats = calcola_statistiche(selected_pts)
            q1, q2, q3, q4 = dividi_in_quartili(selected_pts)
            stats_q1 = calcola_statistiche(q1)
            stats_q2 = calcola_statistiche(q2)
            stats_q3 = calcola_statistiche(q3)
            stats_q4 = calcola_statistiche(q4)

            print(_("STATISTICHE ELO: {v}").format(v=selected_item.get("name")))
            print(
                _("Periodo: {d1} - {d2} (valori {i1}-{i2} su {tot})").format(
                    d1=pt_list[start_idx]["date"],
                    d2=pt_list[end_idx]["date"],
                    i1=start_idx + 1,
                    i2=end_idx + 1,
                    tot=len(pt_list),
                )
            )

            # Stampa durata totale del periodo selezionato
            durata_totale = calcola_durata_str(
                pt_list[start_idx]["dt"], pt_list[end_idx]["dt"]
            )
            print(_("Durata totale: {d}").format(d=durata_totale))

            print(formatta_stats_globale(_("Globale"), stats))
            if stats_q1:
                print(formatta_stats_quartile("Q1", stats_q1))
            if stats_q2:
                print(formatta_stats_quartile("Q2", stats_q2))
            if stats_q3:
                print(formatta_stats_quartile("Q3", stats_q3))
            if stats_q4:
                print(formatta_stats_quartile("Q4", stats_q4))

            options = {
                "1": _("Scegli valore temporale iniziale"),
                "2": _("Scegli valore temporale finale"),
                "3": _("Tutto il periodo"),
                "4": _("Ascolta sonificazione"),
                "5": _("Leggi stringa DEA tradotta"),
                ".": _("Torna indietro"),
            }

            scelta = menu(
                options,
                show=True,
                keyslist=True,
                p=_("\nScegli un'opzione: "),
                numbered=db.get("menu_numerati", False),
                ordered=frequenze_dei_menu.ordine("periodo_delle_statistiche", db.get("menu_numerati", False)),
            )

            if choix_menu_abort := (scelta == "."):
                break
            elif scelta == "1":
                print(
                    _("Primo valore: 1 - {d} (Elo: {r})").format(
                        d=pt_list[0]["date"], r=pt_list[0]["rating"]
                    )
                )
                print(
                    _("Ultimo valore: {tot} - {d} (Elo: {r})").format(
                        tot=len(pt_list),
                        d=pt_list[-1]["date"],
                        r=pt_list[-1]["rating"],
                    )
                )
                start_idx = (
                    dgt(
                        _("Indice iniziale, da 1 a {tot}: ").format(tot=end_idx + 1),
                        kind="i",
                        imin=1,
                        imax=end_idx + 1,
                        default=start_idx + 1,
                    )
                    - 1
                )
            elif scelta == "2":
                print(
                    _("Primo valore: 1 - {d} (Elo: {r})").format(
                        d=pt_list[0]["date"], r=pt_list[0]["rating"]
                    )
                )
                print(
                    _("Ultimo valore: {tot} - {d} (Elo: {r})").format(
                        tot=len(pt_list),
                        d=pt_list[-1]["date"],
                        r=pt_list[-1]["rating"],
                    )
                )
                end_idx = (
                    dgt(
                        _("Indice finale, da {da} a {tot}: ").format(
                            da=start_idx + 1, tot=len(pt_list)
                        ),
                        kind="i",
                        imin=start_idx + 1,
                        imax=len(pt_list),
                        default=end_idx + 1,
                    )
                    - 1
                )
            elif scelta == "3":
                start_idx = 0
                end_idx = len(pt_list) - 1
            elif scelta == "4":
                ratings_subset = [item["rating"] for item in selected_pts]
                if len(ratings_subset) < 5:
                    print(_("Per la sonificazione sono necessari almeno 5 valori Elo."))
                    continue

                ptm = enter_escape(
                    _("Abilitare il portamento? (Invio = Si', Esc = No): ")
                )

                duration = dgt(
                    _("Durata in secondi, da 1 a 30: "),
                    kind="f",
                    fmin=1.0,
                    fmax=30.0,
                    default=5.0,
                )

                db_data = storage.LoadDB()
                volume = db_data.get("volume", 1.0)
                sonify_vol = 0.2 if volume == 0 else volume

                print(_("Riproduzione sonificazione in corso..."))
                sonify(ratings_subset, duration, ptm=ptm, vol=sonify_vol)
            elif scelta == "5":
                ratings_subset = [item["rating"] for item in selected_pts]
                if not ratings_subset:
                    print(_("Nessun dato Elo disponibile per il periodo selezionato."))
                    continue

                emin_global = min(ratings_subset)
                emax_global = max(ratings_subset)

                span_days = (selected_pts[-1]["dt"] - selected_pts[0]["dt"]).days
                usa_quartili = False
                if len(ratings_subset) >= 20 or (
                    len(ratings_subset) >= 8 and span_days >= 60
                ):
                    usa_quartili = True

                # La stringa DEA e' un grafico disegnato con caratteri: utile
                # a chi guarda, illeggibile con la sintesi vocale. Resta
                # disponibile su richiesta, mentre l'andamento si ascolta con
                # la sonificazione, che porta la stessa informazione.
                if not enter_escape(
                    _(
                        "Vuoi anche la stringa DEA, il grafico in caratteri? (INVIO per si', ESC per no): "
                    )
                ):
                    continue

                if usa_quartili:
                    q1, q2, q3, q4 = dividi_in_quartili(selected_pts)
                    r1 = [item["rating"] for item in q1]
                    r2 = [item["rating"] for item in q2]
                    r3 = [item["rating"] for item in q3]
                    r4 = [item["rating"] for item in q4]

                    dea_q1 = calcola_dea(r1, emin_global, emax_global) if r1 else ""
                    dea_q2 = calcola_dea(r2, emin_global, emax_global) if r2 else ""
                    dea_q3 = calcola_dea(r3, emin_global, emax_global) if r3 else ""
                    dea_q4 = calcola_dea(r4, emin_global, emax_global) if r4 else ""

                    if dea_q1:
                        print_wrapped_dea("DEA-Q1", dea_q1)
                    if dea_q2:
                        print_wrapped_dea("DEA-Q2", dea_q2)
                    if dea_q3:
                        print_wrapped_dea("DEA-Q3", dea_q3)
                    if dea_q4:
                        print_wrapped_dea("DEA-Q4", dea_q4)
                else:
                    dea_unica = calcola_dea(ratings_subset, emin_global, emax_global)
                    print_wrapped_dea("DEA", dea_unica)

                enter_escape(_("\nPremi Invio per continuare..."))

        if choix_menu_abort:
            break
