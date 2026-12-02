# Orologic: il report del PGN, indice e statistiche di un archivio.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Il report del PGN, dalla 9.11.0: PGNIndex di Gabriele, la versione 3.0
del 26 luglio 2026, portato dentro Orologic e collegato al pulsante Crea
report del PGN della finestra di ricerca, che si accende con almeno cento
partite.

Lavora sulle partite che la finestra ha gia' caricato, intestazioni, mosse
e varianti, invece di rileggere il file con python-chess: bastano pochi
secondi anche per decine di migliaia di partite, e vale per ogni sorgente,
file, appunti o indirizzo. I commenti si cercano nel testo di ogni partita.

Scrive in txt, dove la pulizia li trova quando invecchiano, il rapporto
HTML e il JSON coi numeri principali, che il rapporto dopo confronta coi
suoi. Rispetto a PGNIndex, per scelta di Gabriele del 2 dicembre 2026, ci
sono le statistiche Elo e di finale, le varianti contano come annotazioni,
e i giocatori e gli eventi ignoti restano fuori da conteggi e classifiche.
Le correzioni: le date col solo anno contano, i comandi [%clk] e [%eval]
non sono commenti, i nomi si raggruppano senza guardare le maiuscole e
tengono la grafia piu' frequente, il testo e' protetto per l'HTML, le
mosse di una partita sono le semimosse piu' una diviso due."""

import datetime
import html
import json
import os
import re
import time
import unicodedata
from collections import Counter

from . import config, lettura_pgn, tempo, version
from .config import _

# Il pulsante si accende da questo numero di partite in su.
MINIMO_DI_PARTITE = 100
# Una partita e' commentata con almeno tre commenti lunghi in tutto piu' di
# cinquanta caratteri, la regola di PGNIndex.
MINIMO_DI_COMMENTI = 3
LUNGHEZZA_DEI_COMMENTI = 50
IN_CLASSIFICA = 20
OGNI_QUANTO = 3.0
FASCIA_ELO = 200
# Le fasce della differenza di Elo: 1-99, 100-199, 200-299, 300-399, 400 e
# oltre.
DIFFERENZE = (100, 200, 300, 400)
# I nomi che non dicono nessuno, confrontati in minuscolo.
# Anche Bianco e Nero, e White e Black: i segnaposto di chi non ha scritto
# i nomi, che nell'archivio di Gabriele facevano la prima rivalita'.
IGNOTI = frozenset(("", "?", "??", "-", "unknown", "nn", "n.n.", "n.n", "n. n.", "bianco", "nero", "white", "black"))
COMMENTO = re.compile(r"\{([^}]*)\}?|;([^\n]*)")
COMANDO = re.compile(r"\[%[^\]]*\]")
ECO_VALIDO = re.compile(r"[A-E][0-9]{2}")
RISULTATI = {"1-0": "w", "1/2-1/2": "d", "0-1": "b"}


def nome_della_sorgente(tipo, sorgente):
    """Il nome che il report da' all'archivio: il file senza estensione,
    l'ultimo pezzo dell'indirizzo, o appunti."""
    if tipo == "file":
        nome = os.path.splitext(os.path.basename(sorgente))[0]
    elif tipo == "url":
        indirizzo = sorgente.split("?", 1)[0].split("#", 1)[0].rstrip("/")
        pezzi = [pezzo for pezzo in indirizzo.split("/") if pezzo]
        nome = pezzi[-1] if len(pezzi) > 1 else _("indirizzo")
    else:
        nome = _("appunti")
    return config.sanitize_filename(nome)


def chiave(nome):
    """Il nome per i raggruppamenti: senza spazi doppi, in minuscolo."""
    return " ".join((nome or "").split()).casefold()


def ignoto(nome):
    return chiave(nome) in IGNOTI


def commenti(testo):
    """I commenti di una partita, varianti comprese, senza i comandi come
    [%clk] e [%eval]: le partite di Lichess con gli orologi ne hanno uno a
    mossa, e per PGNIndex erano tutte commentate."""
    trovati = []
    for graffe, punto_e_virgola in COMMENTO.findall(testo_delle_mosse(testo)):
        pulito = COMANDO.sub("", graffe or punto_e_virgola).strip()
        if pulito:
            trovati.append(pulito)
    return trovati


def commentata(testo):
    trovati = commenti(testo)
    return len(trovati) >= MINIMO_DI_COMMENTI and sum(map(len, trovati)) > LUNGHEZZA_DEI_COMMENTI


def testo_delle_mosse(testo):
    """La partita senza le intestazioni, dove le graffe non sono commenti."""
    inizio = 0
    while inizio < len(testo):
        fine = testo.find("\n", inizio)
        if fine < 0:
            fine = len(testo)
        riga = testo[inizio:fine].strip()
        if riga and not riga.startswith(("[", "%")):
            break
        inizio = fine + 1
    return testo[inizio:]


def parti_della_data(testo):
    """(anno, mese, giorno) della data del PGN, con None per le parti che
    non si sanno; None senza anno. PGNIndex voleva la data intera, e le
    partite col solo anno finivano fra quelle senza data."""
    if not lettura_pgn.data_valida(testo or "") or testo.startswith("?"):
        return None
    anno, mese, giorno = testo.split(".")
    if int(anno) <= 0:
        return None
    mese = None if "?" in mese else int(mese)
    giorno = None if mese is None or "?" in giorno else int(giorno)
    return int(anno), mese, giorno


def data_detta(parti):
    anno, mese, giorno = parti
    if mese is None:
        return f"{anno:04d}"
    if giorno is None:
        return f"{anno:04d}-{mese:02d}"
    return f"{anno:04d}-{mese:02d}-{giorno:02d}"


def _ordinabile(parti):
    anno, mese, giorno = parti
    return anno, mese or 0, giorno or 0


def _momento(parti):
    anno, mese, giorno = parti
    try:
        return datetime.datetime(anno, mese or 1, giorno or 1)
    except ValueError:
        return datetime.datetime(anno, mese or 1, 1)


def pct(n, totale):
    return n / totale * 100 if totale else 0.0


def mosse_di(semimosse):
    return (semimosse + 1) // 2


def partite_dette(n):
    return _("1 partita") if n == 1 else _("{n} partite").format(n=n)


def mosse_dette(n):
    return _("1 mossa") if n == 1 else _("{n} mosse").format(n=n)


def _elo(valore):
    return valore if isinstance(valore, int) and valore > 0 else None


def _fascia_della_differenza(differenza):
    for limite in DIFFERENZE:
        if differenza < limite:
            return limite
    return None


class Giocatore:
    __slots__ = ("bianco", "elo_massimo", "nero")

    def __init__(self):
        # [partite, vinte, patte, perse]
        self.bianco = [0, 0, 0, 0]
        self.nero = [0, 0, 0, 0]
        self.elo_massimo = None

    def partite(self):
        return self.bianco[0] + self.nero[0]


def _segna(colore, esito):
    colore[0] += 1
    if esito is not None:
        colore[("v", "p", "s").index(esito) + 1] += 1


def calcola(archivio, avanzamento=None, fermato=None):
    """Le statistiche dell'archivio, o None se fermato() diventa vero.
    avanzamento(n), al piu' ogni tre secondi, dice le partite guardate."""
    inizio = time.time()
    ultima = inizio
    totale = len(archivio)
    s = {
        "totale": totale,
        "risultati": Counter(),
        "commentate": 0,
        "con_varianti": 0,
        "annotate": 0,
        "senza_data": 0,
        "senza_evento": 0,
        "con_ignoti": 0,
        "matto": 0,
        "stallo": 0,
        "promozione": 0,
        "anni": Counter(),
        "decadi": Counter(),
        "piu_vecchia": None,
        "piu_recente": None,
        "semimosse": 0,
        "con_mosse": 0,
        "piu_lunga": None,
        "piu_corta": None,
        "somma_elo": 0,
        "presenze_elo": 0,
        "fasce": Counter(),
        "differenze": {},
        "elo_uguali": 0,
        "con_elo": 0,
    }
    giocatori = {}
    grafie = {}
    eventi = Counter()
    grafie_eventi = {}
    rivalita = Counter()
    eco = {}
    senza_eco = []
    partite = []
    for indice in range(totale):
        if fermato is not None and indice % 500 == 0 and fermato():
            return None
        adesso = time.time()
        if avanzamento is not None and adesso - ultima >= OGNI_QUANTO:
            avanzamento(indice)
            ultima = adesso
        info = archivio.info[indice]
        scheda = archivio.schede[indice]
        risultato = info.get("Result", "*")
        segno = RISULTATI.get(risultato, "o")
        s["risultati"][segno] += 1
        nomi = []
        for colore in ("White", "Black"):
            nome = " ".join((info.get(colore) or "").split())
            if ignoto(nome):
                nomi.append(None)
                continue
            k = chiave(nome)
            grafie.setdefault(k, Counter())[nome] += 1
            nomi.append(k)
        bianco, nero = nomi
        if bianco is None or nero is None:
            s["con_ignoti"] += 1
        elo_bianco, elo_nero = _elo(info.get("WhiteElo")), _elo(info.get("BlackElo"))
        esiti = {"w": ("v", "s"), "d": ("p", "p"), "b": ("s", "v")}.get(segno, (None, None))
        for k, colore, elo, esito in ((bianco, "bianco", elo_bianco, esiti[0]), (nero, "nero", elo_nero, esiti[1])):
            if k is None:
                continue
            giocatore = giocatori.get(k)
            if giocatore is None:
                giocatore = giocatori[k] = Giocatore()
            _segna(getattr(giocatore, colore), esito)
            if elo is not None and (giocatore.elo_massimo is None or elo > giocatore.elo_massimo):
                giocatore.elo_massimo = elo
        if bianco is not None and nero is not None and bianco != nero:
            rivalita[tuple(sorted((bianco, nero)))] += 1
        evento = " ".join((info.get("Event") or "").split())
        if ignoto(evento):
            s["senza_evento"] += 1
        else:
            k = chiave(evento)
            eventi[k] += 1
            grafie_eventi.setdefault(k, Counter())[evento] += 1
        parti = parti_della_data(info.get("Date"))
        if parti is None:
            s["senza_data"] += 1
        else:
            s["anni"][parti[0]] += 1
            s["decadi"][parti[0] // 10 * 10] += 1
            if s["piu_vecchia"] is None or _ordinabile(parti) < _ordinabile(s["piu_vecchia"]):
                s["piu_vecchia"] = parti
            if s["piu_recente"] is None or _ordinabile(parti) > _ordinabile(s["piu_recente"]):
                s["piu_recente"] = parti
        semimosse = len(scheda.mosse)
        if semimosse:
            s["semimosse"] += semimosse
            s["con_mosse"] += 1
            if s["piu_lunga"] is None or semimosse > s["piu_lunga"][0]:
                s["piu_lunga"] = (semimosse, indice)
            if s["piu_corta"] is None or semimosse < s["piu_corta"][0]:
                s["piu_corta"] = (semimosse, indice)
        commenti_si = commentata(archivio.testo_della_partita(indice))
        varianti_si = bool(scheda.linee)
        s["commentate"] += commenti_si
        s["con_varianti"] += varianti_si
        s["annotate"] += commenti_si or varianti_si
        s["matto"] += bool(info.get("Matto"))
        s["stallo"] += bool(info.get("Stallo"))
        s["promozione"] += bool(info.get("Promozione"))
        for elo in (elo_bianco, elo_nero):
            if elo is not None:
                s["somma_elo"] += elo
                s["presenze_elo"] += 1
        if elo_bianco is not None and elo_nero is not None:
            s["con_elo"] += 1
            s["fasce"][(elo_bianco + elo_nero) // 2 // FASCIA_ELO * FASCIA_ELO] += 1
            if segno != "o":
                differenza = abs(elo_bianco - elo_nero)
                if differenza == 0:
                    s["elo_uguali"] += 1
                else:
                    forte = "w" if elo_bianco > elo_nero else "b"
                    esito = "patta" if segno == "d" else ("forte" if segno == forte else "debole")
                    s["differenze"].setdefault(_fascia_della_differenza(differenza), Counter())[esito] += 1
        codice = (info.get("ECO") or "").strip().upper()
        if ECO_VALIDO.fullmatch(codice):
            if codice not in eco:
                eco[codice] = {"partite": [], "esiti": Counter()}
            eco[codice]["partite"].append(indice)
            eco[codice]["esiti"][segno] += 1
        else:
            codice = None
            senza_eco.append(indice)
        partite.append((bianco, nero, evento, info.get("Date") or "????.??.??", risultato, codice))
    nome = {k: conte.most_common(1)[0][0] for k, conte in grafie.items()}
    s.update(
        giocatori=giocatori,
        nome=nome,
        eventi=[(grafie_eventi[k].most_common(1)[0][0], n) for k, n in eventi.items()],
        rivalita=rivalita,
        eco=eco,
        senza_eco=senza_eco,
        partite=partite,
        secondi=time.time() - inizio,
    )
    return s


def numeri(s):
    """I numeri che il report dopo confronta: vanno nel JSON."""
    return {
        "partite": s["totale"],
        "commentate": s["commentate"],
        "con_varianti": s["con_varianti"],
        "annotate": s["annotate"],
        "giocatori": len(s["giocatori"]),
        "eventi": len(s["eventi"]),
    }


def differenza(nuovo, vecchio):
    """Il confronto col report di prima: (+5, +0.13%), o niente."""
    if vecchio is None or nuovo == vecchio:
        return ""
    segno = "+" if nuovo > vecchio else ""
    if not vecchio:
        return f" ({segno}{nuovo - vecchio})"
    return f" ({segno}{nuovo - vecchio}, {segno}{pct(nuovo - vecchio, vecchio):.2f}%)"


def _e(testo):
    return html.escape(str(testo), quote=False)


def _p(testo):
    return f"<p>{_e(testo)}</p>"


def _titolo(livello, testo):
    return f"<h{livello}>{_e(testo)}</h{livello}>"


def _tabella(righe, intestazioni):
    pezzi = ["<table>", "<tr>" + "".join(f'<th scope="col">{_e(t)}</th>' for t in intestazioni) + "</tr>"]
    pezzi.extend("<tr>" + "".join(f"<td>{_e(c)}</td>" for c in riga) + "</tr>" for riga in righe)
    pezzi.append("</table>")
    return pezzi


def _elenco(voci):
    return ["<ul>", *(f"<li>{_e(voce)}</li>" for voce in voci), "</ul>"]


def _nome(s, k):
    return s["nome"].get(k, "?") if k is not None else "?"


def _voce_della_partita(s, indice):
    bianco, nero, evento, data, risultato, _codice = s["partite"][indice]
    return f"{indice + 1}. {_nome(s, bianco)}-{_nome(s, nero)}, {evento or '?'}, {data}, {risultato}"


def _esiti(conte):
    """(Bianco, patte, Nero) in percentuale delle partite concluse."""
    concluse = conte["w"] + conte["d"] + conte["b"]
    return tuple(pct(conte[segno], concluse) for segno in ("w", "d", "b"))


def _iniziale(nome):
    lettera = unicodedata.normalize("NFD", nome)[:1].upper()
    return lettera if lettera.isalpha() else "#"


def _ordine(nome):
    senza_accenti = "".join(c for c in unicodedata.normalize("NFD", nome) if not unicodedata.combining(c))
    return senza_accenti.casefold(), nome


def _percentuali_del_colore(colore):
    concluse = colore[1] + colore[2] + colore[3]
    return tuple(pct(n, concluse) for n in colore[1:])


def html_del_report(s, sorgente, precedenti=None, modificato=None):
    """Il rapporto HTML. sorgente e' come si chiama l'archivio, precedenti i
    numeri del report di prima, modificato la data del file."""
    totale = s["totale"]
    numeri_di_ora = numeri(s)
    precedenti = precedenti or {}

    def confronto(chiave):
        return differenza(numeri_di_ora[chiave], precedenti.get(chiave))

    oggi = datetime.datetime.now().strftime("%Y-%m-%d")
    h = [
        "<!DOCTYPE html>",
        f'<html lang="{_e(config.lingua_rilevata or "it")}">',
        "<head>",
        '<meta charset="utf-8">',
        f"<title>{_e(_('Indice e statistiche di {nome}').format(nome=sorgente))}</title>",
        "<style>",
        "body { font-family: 'Segoe UI', Tahoma, Verdana, sans-serif; max-width: 960px; margin: 0 auto; padding: 20px; line-height: 1.6; }",
        "h1 { border-bottom: 2px solid #333; padding-bottom: 8px; }",
        "h2 { border-bottom: 1px solid #999; padding-bottom: 4px; margin-top: 30px; }",
        "table { border-collapse: collapse; margin: 10px 0; }",
        "th, td { border: 1px solid #ccc; padding: 6px 12px; text-align: left; }",
        "th { background-color: #f0f0f0; }",
        "</style>",
        "</head>",
        "<body>",
        f"<h1>{_e(_('Orologic {versione}, indice e statistiche del PGN, {data}').format(versione=version.VERSION, data=oggi))}</h1>",
    ]
    if modificato is not None:
        h.append(f"<p>{_e(_('Archivio: {nome}, del {data}').format(nome=sorgente, data=modificato.strftime('%Y-%m-%d %H:%M:%S')))}</p>")
    else:
        h.append(f"<p>{_e(_('Archivio: {nome}').format(nome=sorgente))}</p>")
    secondi = s["secondi"]
    durata = _("meno di un secondo") if secondi < 1 else tempo.parlato(secondi)
    h.append(_p(_("Tempo dell'analisi: {durata}").format(durata=durata)))

    h.append(f"<h2>{_e(_('Riepilogo generale'))}</h2>")
    riepilogo = [
        _("Totale partite: {n}").format(n=totale) + confronto("partite"),
        _("Partite commentate: {n} ({p:.2f}%)").format(n=s["commentate"], p=pct(s["commentate"], totale)) + confronto("commentate"),
        _("Partite con varianti: {n} ({p:.2f}%)").format(n=s["con_varianti"], p=pct(s["con_varianti"], totale)) + confronto("con_varianti"),
        _("Partite annotate, con commenti o varianti: {n} ({p:.2f}%)").format(n=s["annotate"], p=pct(s["annotate"], totale)) + confronto("annotate"),
        _("Totale giocatori: {n}").format(n=len(s["giocatori"])) + confronto("giocatori"),
        _("Totale eventi: {n}").format(n=len(s["eventi"])) + confronto("eventi"),
    ]
    if s["con_ignoti"]:
        riepilogo.append(_("Partite con un giocatore ignoto: {n} ({p:.2f}%)").format(n=s["con_ignoti"], p=pct(s["con_ignoti"], totale)))
    if s["senza_evento"]:
        riepilogo.append(_("Partite senza evento: {n} ({p:.2f}%)").format(n=s["senza_evento"], p=pct(s["senza_evento"], totale)))
    if s["senza_data"]:
        riepilogo.append(_("Partite senza data: {n} ({p:.2f}%)").format(n=s["senza_data"], p=pct(s["senza_data"], totale)))
    h.extend(_elenco(riepilogo))

    r = s["risultati"]
    h.append(f"<h2>{_e(_('Distribuzione dei risultati'))}</h2>")
    voci = [
        _("Vittorie del Bianco (1-0): {n} ({p:.2f}%)").format(n=r["w"], p=pct(r["w"], totale)),
        _("Patte (1/2-1/2): {n} ({p:.2f}%)").format(n=r["d"], p=pct(r["d"], totale)),
        _("Vittorie del Nero (0-1): {n} ({p:.2f}%)").format(n=r["b"], p=pct(r["b"], totale)),
    ]
    if r["o"]:
        voci.append(_("Risultato indefinito (*): {n} ({p:.2f}%)").format(n=r["o"], p=pct(r["o"], totale)))
    h.extend(_elenco(voci))
    concluse = r["w"] + r["d"] + r["b"]
    decisive = r["w"] + r["b"]
    h.append(_p(_("Indice di decisivita': {p:.2f}% ({n} partite decisive su {m} concluse)").format(p=pct(decisive, concluse), n=decisive, m=concluse)))

    h.append(f"<h2>{_e(_('Lunghezza delle partite'))}</h2>")
    if s["con_mosse"]:
        media = s["semimosse"] / s["con_mosse"]
        voci = [_("Lunghezza media: {m:.1f} mosse ({s:.1f} semimosse), sulle {n} partite con mosse").format(m=media / 2, s=media, n=s["con_mosse"])]
        for chiave_, testo in (("piu_lunga", _("Partita piu' lunga: {mosse}, {partita}")), ("piu_corta", _("Partita piu' corta: {mosse}, {partita}"))):
            semimosse, indice = s[chiave_]
            voci.append(testo.format(mosse=mosse_dette(mosse_di(semimosse)), partita=_voce_della_partita(s, indice)))
        h.extend(_elenco(voci))
    else:
        h.append(f"<p>{_e(_('Nessuna partita ha mosse.'))}</p>")

    h.append(f"<h2>{_e(_('Statistiche di finale'))}</h2>")
    h.extend(_elenco([
        _("Finite col matto: {n} ({p:.2f}%)").format(n=s["matto"], p=pct(s["matto"], totale)),
        _("Finite con lo stallo: {n} ({p:.2f}%)").format(n=s["stallo"], p=pct(s["stallo"], totale)),
        _("Con una promozione: {n} ({p:.2f}%)").format(n=s["promozione"], p=pct(s["promozione"], totale)),
    ]))

    h.append(f"<h2>{_e(_('Arco temporale'))}</h2>")
    if s["piu_vecchia"] is not None:
        periodo = tempo.fra_date(_momento(s["piu_vecchia"]), _momento(s["piu_recente"]))
        h.extend(_elenco([
            _("Partita piu' vecchia: {data}").format(data=data_detta(s["piu_vecchia"])),
            _("Partita piu' recente: {data}").format(data=data_detta(s["piu_recente"])),
            _("Periodo coperto: {durata}").format(durata=periodo),
        ]))
        h.append(f"<h2>{_e(_('Decadi'))}</h2>")
        h.extend(_elenco(_("{da}-{a}: {partite} ({p:.2f}%)").format(da=d, a=d + 9, partite=partite_dette(n), p=pct(n, totale)) for d, n in sorted(s["decadi"].items())))
        h.append(f"<h2>{_e(_('Anni'))}</h2>")
        h.extend(_elenco(_("{anno}: {partite} ({p:.2f}%)").format(anno=a, partite=partite_dette(n), p=pct(n, totale)) for a, n in sorted(s["anni"].items())))
    else:
        h.append(f"<p>{_e(_('Nessuna partita ha la data.'))}</p>")

    h.append(f"<h2>{_e(_('Elo'))}</h2>")
    if s["presenze_elo"]:
        h.extend(_elenco([
            _("Partite con l'Elo di entrambi: {n} ({p:.2f}%)").format(n=s["con_elo"], p=pct(s["con_elo"], totale)),
            _("Elo medio dei giocatori nelle partite: {m:.0f}").format(m=s["somma_elo"] / s["presenze_elo"]),
        ]))
        if s["fasce"]:
            h.append(f"<h3>{_e(_('Partite per fascia di Elo medio'))}</h3>")
            h.extend(_elenco(_("{da}-{a}: {partite} ({p:.2f}%)").format(da=f, a=f + FASCIA_ELO - 1, partite=partite_dette(n), p=pct(n, s["con_elo"])) for f, n in sorted(s["fasce"].items())))
        if s["differenze"]:
            h.append(f"<h3>{_e(_('Risultati per differenza di Elo'))}</h3>")
            righe = []
            precedente = 1
            for limite in (*DIFFERENZE, None):
                conte = s["differenze"].get(limite)
                fascia = f"{precedente}-{limite - 1}" if limite is not None else _("{n} e oltre").format(n=precedente)
                precedente = limite
                if not conte:
                    continue
                n = sum(conte.values())
                righe.append((fascia, n, f"{pct(conte['forte'], n):.1f}%", f"{pct(conte['patta'], n):.1f}%", f"{pct(conte['debole'], n):.1f}%"))
            h.extend(_tabella(righe, (_("Differenza"), _("Partite"), _("Vince il piu' forte"), _("Patte"), _("Vince il piu' debole"))))
            if s["elo_uguali"]:
                h.append(f"<p>{_e(_('Partite concluse fra Elo uguali, fuori dalla tabella: {n}').format(n=s['elo_uguali']))}</p>")
        migliori = sorted(((g.elo_massimo, k) for k, g in s["giocatori"].items() if g.elo_massimo is not None), key=lambda c: (-c[0], _ordine(s["nome"][c[1]])))[:IN_CLASSIFICA]
        if migliori:
            h.append(f"<h3>{_e(_('I primi {n} giocatori per Elo massimo').format(n=len(migliori)))}</h3>")
            righe = [(i, s["nome"][k], elo, s["giocatori"][k].partite()) for i, (elo, k) in enumerate(migliori, 1)]
            h.extend(_tabella(righe, ("#", _("Giocatore"), _("Elo massimo"), _("Partite"))))
    else:
        h.append(_p(_("Nessuna partita ha l'Elo.")))

    giocatori = s["giocatori"]
    primi = sorted(giocatori, key=lambda k: (-giocatori[k].partite(), _ordine(s["nome"][k])))[:IN_CLASSIFICA]
    if primi:
        h.append(f"<h2>{_e(_('I primi {n} giocatori per partite').format(n=len(primi)))}</h2>")
        righe = [(i, s["nome"][k], giocatori[k].partite(), f"{pct(giocatori[k].partite(), totale):.2f}%") for i, k in enumerate(primi, 1)]
        h.extend(_tabella(righe, ("#", _("Giocatore"), _("Partite"), _("Dell'archivio"))))

    rivalita = sorted(s["rivalita"].items(), key=lambda c: (-c[1], _ordine(s["nome"][c[0][0]]), _ordine(s["nome"][c[0][1]])))[:IN_CLASSIFICA]
    if rivalita:
        h.append(_titolo(2, _("Le prime {n} rivalita'").format(n=len(rivalita))))
        righe = [(i, s["nome"][a], s["nome"][b], n) for i, ((a, b), n) in enumerate(rivalita, 1)]
        h.extend(_tabella(righe, ("#", _("Giocatore 1"), _("Giocatore 2"), _("Incontri"))))

    eco = s["eco"]
    prime = sorted(eco, key=lambda c: (-len(eco[c]["partite"]), c))[:IN_CLASSIFICA]
    if prime:
        h.append(f"<h2>{_e(_('Le prime {n} aperture').format(n=len(prime)))}</h2>")
        righe = []
        for i, codice in enumerate(prime, 1):
            bianco, patta, nero = _esiti(eco[codice]["esiti"])
            righe.append((i, codice, len(eco[codice]["partite"]), f"{bianco:.1f}%", f"{patta:.1f}%", f"{nero:.1f}%"))
        h.extend(_tabella(righe, ("#", _("ECO"), _("Partite"), _("Bianco"), _("Patte"), _("Nero"))))

    h.append(f"<h2>{_e(_('Indice delle aperture'))}</h2>")
    gruppi = {}
    for codice in eco:
        gruppi.setdefault(codice[0], []).append(codice)
    for lettera in sorted(gruppi):
        codici = sorted(gruppi[lettera])
        n = sum(len(eco[c]["partite"]) for c in codici)
        h.append(_titolo(3, _("{gruppo} ({partite}, {p:.2f}%)").format(gruppo=f"{lettera}00-{lettera}99", partite=partite_dette(n), p=pct(n, totale))))
        for codice in codici:
            indici = eco[codice]["partite"]
            bianco, patta, nero = _esiti(eco[codice]["esiti"])
            titolo = _("{codice} ({partite}, {p:.2f}%, Bianco {bianco:.0f}%, patte {patte:.0f}%, Nero {nero:.0f}%)").format(codice=codice, partite=partite_dette(len(indici)), p=pct(len(indici), totale), bianco=bianco, patte=patta, nero=nero)
            h.append(f"<h4>{_e(titolo)}</h4>")
            h.extend(_elenco(_voce_della_partita(s, indice) for indice in indici))
    if s["senza_eco"]:
        n = len(s["senza_eco"])
        h.append(_titolo(3, _("Senza codice ECO valido ({partite}, {p:.2f}%)").format(partite=partite_dette(n), p=pct(n, totale))))
        h.extend(_elenco(_voce_della_partita(s, indice) for indice in s["senza_eco"]))

    if s["eventi"]:
        h.append(f"<h2>{_e(_('Eventi'))}</h2>")
        eventi = sorted(s["eventi"], key=lambda e: (-e[1], _ordine(e[0])))
        h.extend(_elenco(_("{i}. {evento}, {partite} ({p:.2f}%)").format(i=i, evento=evento, partite=partite_dette(n), p=pct(n, totale)) for i, (evento, n) in enumerate(eventi, 1)))

    if giocatori:
        h.append(f"<h2>{_e(_('Giocatori'))}</h2>")
        h.append(f"<p>{_e(_('TP le partite, B col Bianco, N col Nero; V, P e S vittorie, patte e sconfitte, sulle partite concluse.'))}</p>")
        lettera = None
        for k in sorted(giocatori, key=lambda k: _ordine(s["nome"][k])):
            nome = s["nome"][k]
            iniziale = _iniziale(nome)
            if iniziale != lettera:
                if lettera is not None:
                    h.append("</ul>")
                h.append(f"<h3>{_e(_('Lettera {lettera}').format(lettera=iniziale))}</h3>")
                h.append("<ul>")
                lettera = iniziale
            g = giocatori[k]
            tp = g.partite()
            bv, bp, bs = _percentuali_del_colore(g.bianco)
            nv, np_, ns = _percentuali_del_colore(g.nero)
            voce = _("{nome}, TP: {tp}, B: {b} ({pb:.2f}%) - V:{bv:.2f}%, P:{bp:.2f}%, S:{bs:.2f}%; N: {n} ({pn:.2f}%) - V:{nv:.2f}%, P:{np:.2f}%, S:{ns:.2f}%").format(
                nome=nome, tp=tp, b=g.bianco[0], pb=pct(g.bianco[0], tp), bv=bv, bp=bp, bs=bs, n=g.nero[0], pn=pct(g.nero[0], tp), nv=nv, np=np_, ns=ns,
            )
            h.append(f"<li>{_e(voce)}</li>")
        if lettera is not None:
            h.append("</ul>")
    h.extend(("</body>", "</html>"))
    return "\n".join(h)


def scrivi(archivio, sorgente, cartella=None, avanzamento=None, fermato=None):
    """Il report dell'archivio in txt, o in cartella: (percorso dell'HTML,
    None), o (None, motivo), o None se fermato. sorgente e' il nome di
    nome_della_sorgente. Il JSON dei numeri si legge prima e si riscrive
    dopo, accanto."""
    statistiche = calcola(archivio, avanzamento, fermato)
    if statistiche is None:
        return None
    cartella = cartella or config.percorso_salvataggio("txt")
    percorso_json = os.path.join(cartella, f"{sorgente.upper()} PGNIndex.json")
    precedenti = None
    try:
        with open(percorso_json, encoding="utf-8") as file:
            letti = json.load(file)
        if isinstance(letti, dict):
            precedenti = letti
    except (OSError, ValueError):
        pass
    modificato = None
    if archivio.percorso:
        try:
            modificato = datetime.datetime.fromtimestamp(os.path.getmtime(archivio.percorso))
        except OSError:
            pass
    pagina = html_del_report(statistiche, sorgente, precedenti, modificato)
    adesso = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    percorso = os.path.join(cartella, config.sanitize_filename(_("{nome} Indice e statistiche - {data}.html").format(nome=sorgente.upper(), data=adesso)))
    try:
        os.makedirs(cartella, exist_ok=True)
        with open(percorso, "w", encoding="utf-8") as file:
            file.write(pagina)
        with open(percorso_json, "w", encoding="utf-8") as file:
            json.dump(numeri(statistiche), file, ensure_ascii=False)
    except OSError as e:
        return None, _("Non riesco a scrivere il report: {motivo}").format(motivo=e)
    return percorso, None
