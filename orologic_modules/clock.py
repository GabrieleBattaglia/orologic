# Orologic, orologi: creazione e modifica dei controlli di tempo.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5, modalita' auto).

import datetime

from GBUtils import Acusticator, dgt, enter_escape, key, menu

from . import config, controlli, frequenze_dei_menu, storage, tempo
from .config import _
from .orologio import blocco as blocco_dei_tempi

# Sotto i due secondi una fase non e' giocabile: la bandierina cadrebbe
# prima che l'orologio parta.
TEMPO_MINIMO_FASE = 2
TEMPO_MINIMO_ALLARME = 1
# Tre orologi per schermata: di piu' scorrerebbero via prima che lo
# screen reader finisca di leggerli.
OROLOGI_PER_SCHERMATA = 3

# Volume gestito via config.VOLUME


def generate_time_control_string(clock_config):
    """Il tag TimeControl del PGN: per ogni fase le mosse, il tempo e
    l'incremento, che il PGN scrive uguale prima e dopo la mossa; la
    clessidra con l'asterisco, come vuole lo standard. Ritardi e tempi
    supplementari il PGN non li sa dire: resta il tempo."""
    phases = clock_config["phases"]
    tc_list = []
    for phase in phases:
        moves = phase["moves"]
        base_time = int(phase["white_time"])
        codice = controlli.codice_di(phase)
        inc = int(controlli.valore(phase, "inc", "white")) if codice in ("dopo", "prima") else 0
        if codice == "clessidra":
            tc = f"*{base_time}"
        else:
            tc = f"{base_time}+{inc}" if inc > 0 else f"{base_time}"
        if moves:
            tc = f"{moves}/{tc}"
        tc_list.append(tc)
    # Lo standard PGN separa i periodi coi due punti, 40/5400+30:1800+30:
    # prima uscivano con virgola e spazio (R50).
    return ":".join(tc_list)


def differenze_dal_tempo(orologio, secondi, incremento):
    """Perche' l'orologio non ha il tempo di un torneo, cioe' tanti secondi
    a testa e l'incremento a ogni mossa, come frasi; nessuna se ce l'ha. Il
    torneo vuole una fase sola, per tutte le mosse, e lo stesso tempo per i due
    colori. Di quando arriva l'incremento, prima o dopo la mossa, decide chi
    arbitra; le altre tipologie cambiano il tempo, e il valore
    dell'incremento, che resta nella fase anche se la tipologia non lo usa,
    da solo non basta (issue 115 di Tornello)."""
    fasi = orologio["phases"]
    if len(fasi) != 1:
        return [_("Le fasi sono {n}: il torneo ne ha una sola.").format(n=len(fasi))]
    fase = fasi[0]
    differenze = []
    if controlli.codice_di(fase) not in ("dopo", "prima"):
        differenze.append(_("La tipologia e' {nome}: il torneo vuole l'incremento, prima o dopo la mossa.").format(nome=controlli.tipo(fase.get("tipo")).nome))
    for colore, del_tempo, dell_incremento in (
        ("white", _("Il Bianco ha {t}: il torneo vuole {voluto}."), _("L'incremento del Bianco e' {t}: il torneo vuole {voluto}.")),
        ("black", _("Il Nero ha {t}: il torneo vuole {voluto}."), _("L'incremento del Nero e' {t}: il torneo vuole {voluto}.")),
    ):
        if fase[f"{colore}_time"] != secondi:
            differenze.append(del_tempo.format(t=tempo.parlato(fase[f"{colore}_time"]), voluto=tempo.parlato(secondi)))
        if controlli.valore(fase, "inc", colore) != incremento:
            differenze.append(dell_incremento.format(t=tempo.parlato(controlli.valore(fase, "inc", colore)), voluto=tempo.parlato(incremento)))
    if fase.get("moves"):
        differenze.append(_("La fase e' di {n} mosse: il torneo vuole 0, cioe' tutte.").format(n=fase["moves"]))
    return differenze


class ClockConfig:
    def __init__(self, name, same_time, phases, alarms, note, beeps=True):
        self.name = name
        self.same_time = same_time
        # I bip di fine tempo: dal terminale, che
        # riceve solo correzioni, accesi sempre; li decide la finestra.
        self.beeps = beeps
        self.phases = phases
        self.alarms = alarms
        self.note = note
        # Data di creazione e tachimetro li scrive il programma: l'utente
        # non li sceglie e non li modifica, li legge soltanto nella scheda.
        self.created = storage.data_di_adesso()
        self.run_seconds = 0

    def to_dict(self):
        return {
            "name": self.name,
            "same_time": self.same_time,
            "beeps": self.beeps,
            "phases": self.phases,
            "alarms": self.alarms,
            "note": self.note,
            "created": self.created,
            "run_seconds": self.run_seconds,
        }


def registra_corsa(stato):
    """Somma al tachimetro dell'orologio salvato il tempo corso in partita.

    Il conto della partita si azzera mentre lo si prende, sotto il
    lucchetto dei tempi: se la partita passa da qui una seconda volta, non
    aggiunge niente. Se la partita non usa un orologio salvato, o se
    l'orologio nel frattempo e' stato eliminato, il database non si tocca.
    """
    with blocco_dei_tempi():
        corsa = getattr(stato, "tempo_corso", 0.0)
        stato.tempo_corso = 0.0
    secondi = round(corsa)
    nome = (getattr(stato, "clock_config", None) or {}).get("name")
    if secondi <= 0 or not nome:
        return
    if not any(c["name"] == nome for c in storage.LoadDB().get("clocks", [])):
        return

    def somma(db_aggiornato):
        for orologio_salvato in db_aggiornato.get("clocks", []):
            if orologio_salvato["name"] == nome:
                orologio_salvato["run_seconds"] += secondi
                return

    storage.UpdateDB(somma)


def _chiedi_durata(prompt, minimo=TEMPO_MINIMO_FASE):
    """Chiede una durata e insiste finche' non e' utilizzabile.

    Restituisce i secondi, oppure nulla se l'utente scrive un punto per
    rinunciare. Prima bastava un errore di battitura per creare un
    orologio con una fase da nessun secondo: il controllo cercava il
    valore meno uno, che il modulo tempo non produce piu' da quando le
    durate sono state unificate, e quindi non scattava mai.
    """
    while True:
        risposta = dgt(prompt, kind="s").strip()
        if risposta == ".":
            return None
        secondi = tempo.da_testo(risposta)
        if secondi is None:
            print(
                _(
                    "Tempo non riconosciuto: scrivilo come ore:minuti:secondi, minuti:secondi o secondi."
                )
            )
            continue
        if secondi < minimo:
            print(
                _("Tempo troppo breve: il minimo e' {quanto}.").format(
                    quanto=tempo.parlato(minimo)
                )
            )
            continue
        return secondi


def CreateClock():
    print(_("Creazione orologi"))
    name = dgt(_("Nome dell'orologio: "), kind="s", smin=1)
    Acusticator(["f7", 0.09, 0, config.VOLUME, "d4", 0.07, 0, config.VOLUME], sync=True)
    db = storage.LoadDB()
    if any(c["name"] == name for c in db.get("clocks", [])):
        print(_("Un orologio con questo nome esiste gia'."))
        Acusticator(["a3", 1, 0, config.VOLUME], kind=2)
        return
    same = dgt(
        _("Bianco e Nero partono con lo stesso tempo? (Invio per si', 'n' per no): "),
        kind="s",
    )
    Acusticator(["f7", 0.09, 0, config.VOLUME, "d4", 0.07, 0, config.VOLUME])
    # Vale si' anche chi lo scrive invece di premere Invio: prima solo la
    # riga vuota contava, e rispondere s dava due tempi diversi.
    same_time = same.strip().lower() not in ("n", "no")
    phases = []
    phase_count = 0
    while phase_count < 4:
        phase = {}
        if same_time:
            total_seconds = _chiedi_durata(
                _("Tempo (hh:mm:ss) per fase {num}, punto per annullare: ").format(
                    num=phase_count + 1
                )
            )
            if total_seconds is None:
                print(_("Creazione dell'orologio annullata."))
                return
            inc = dgt(
                _("Incremento in secondi per fase {num}: ").format(num=phase_count + 1),
                kind="i",
                imin=0,
            )
            phase["white_time"] = phase["black_time"] = total_seconds
            phase["white_inc"] = phase["black_inc"] = inc
        else:
            total_seconds_w = _chiedi_durata(
                _(
                    "Tempo per il bianco (hh:mm:ss) fase {num}, punto per annullare: "
                ).format(num=phase_count + 1)
            )
            if total_seconds_w is None:
                print(_("Creazione dell'orologio annullata."))
                return
            inc_w = dgt(
                _("Incremento per il bianco fase {num}: ").format(num=phase_count + 1),
                kind="i",
                imin=0,
            )
            total_seconds_b = _chiedi_durata(
                _(
                    "Tempo per il nero (hh:mm:ss) fase {num}, punto per annullare: "
                ).format(num=phase_count + 1)
            )
            if total_seconds_b is None:
                print(_("Creazione dell'orologio annullata."))
                return
            inc_b = dgt(
                _("Incremento per il nero fase {num}: ").format(num=phase_count + 1),
                kind="i",
                imin=0,
            )
            phase["white_time"] = total_seconds_w
            phase["black_time"] = total_seconds_b
            phase["white_inc"] = inc_w
            phase["black_inc"] = inc_b
        Acusticator(["f7", 0.09, 0, config.VOLUME, "d4", 0.07, 0, config.VOLUME])
        moves = dgt(
            _("Numero di mosse per fase {num} (0 per terminare): ").format(
                num=phase_count + 1
            ),
            kind="i",
            imin=0,
        )
        phase["moves"] = moves
        phases.append(phase)
        if moves == 0:
            break
        phase_count += 1
    alarms = []
    num_alarms = dgt(
        _("Numero di allarmi da inserire (max 5, 0 per nessuno): "),
        kind="i",
        imax=5,
        imin=0,
        default=0,
    )
    for i in range(num_alarms):
        sec = _chiedi_durata(
            _(
                "Inserisci il tempo (mm:ss) per l'allarme {num}, punto per annullare: "
            ).format(num=i + 1),
            minimo=TEMPO_MINIMO_ALLARME,
        )
        if sec is None:
            print(_("Creazione dell'orologio annullata."))
            return
        alarms.append(sec)
        Acusticator(["f7", 0.09, 0, config.VOLUME, "d4", 0.07, 0, config.VOLUME])
    note = dgt(
        _("Inserisci una nota per l'orologio (opzionale): "), kind="s", default=""
    )
    # Il controllo finale sui dati non serve piu': ogni durata viene
    # verificata quando la si inserisce, e chi sbaglia se la vede
    # richiedere subito invece di perdere tutto alla fine.
    Acusticator(
        [
            "f7",
            0.09,
            0,
            config.VOLUME,
            "d5",
            0.07,
            0,
            config.VOLUME,
            "p",
            0.1,
            0,
            0,
            "d5",
            0.07,
            0,
            config.VOLUME,
            "f7",
            0.09,
            0,
            config.VOLUME,
        ]
    )
    new_clock = ClockConfig(name, same_time, phases, alarms, note)

    def aggiungi(db_aggiornato):
        db_aggiornato.setdefault("clocks", []).append(new_clock.to_dict())

    storage.UpdateDB(aggiungi)
    # Salvato solo se lo e' (R136).
    if storage.salvataggio_riuscito():
        print(_("Orologio creato e salvato."))


def _durata_con_incremento(secondi, incremento):
    """Durata detta a parole, con l'incremento se c'e'."""
    if incremento:
        return _("{t} piu' {i} di incremento").format(
            t=tempo.parlato(secondi), i=tempo.parlato(incremento)
        )
    return tempo.parlato(secondi)


def descrivi_orologio(numero, orologio):
    """Righe che descrivono un orologio, pensate per essere ascoltate: nel
    terminale, e nella scheda della finestra degli orologi.

    Prima era una tabella con sigle e abbreviazioni, B=N F1:01:30:00+30,
    che alla sintesi vocale non diceva quasi nulla e taceva del tutto il
    numero di mosse per fase.
    """
    righe = [f"{numero}. {orologio['name']}"]
    nota = (orologio.get("note") or "").strip()
    if nota:
        righe.append(f"  {nota}")
    stesso_tempo = orologio.get("same_time", True)
    righe.append(
        _("  Tempo uguale per i due colori")
        if stesso_tempo
        else _("  Tempi distinti per bianco e nero")
    )
    for indice, fase in enumerate(orologio.get("phases", []), 1):
        if stesso_tempo:
            righe.append(
                _("  fase {n}: {t}").format(
                    n=indice,
                    t=controlli.sommario_fase(fase, "white"),
                )
            )
        else:
            righe.append(
                _("  fase {n}, bianco: {t}").format(
                    n=indice,
                    t=controlli.sommario_fase(fase, "white"),
                )
            )
            righe.append(
                _("  fase {n}, nero: {t}").format(
                    n=indice,
                    t=controlli.sommario_fase(fase, "black"),
                )
            )
        righe += ["  " + riga for riga in controlli.spiegazione(fase)]
        mosse = fase.get("moves", 0)
        righe.append(
            _("  per: {n} mosse").format(n=mosse)
            if mosse
            else _("  per: tutte le mosse restanti")
        )
    allarmi = orologio.get("alarms") or []
    if allarmi:
        righe.append(
            _("  allarmi a: {elenco}").format(
                elenco=", ".join(tempo.parlato(a) for a in allarmi)
            )
        )
    else:
        righe.append(_("  nessun allarme"))
    righe.append(
        _("  bip negli ultimi secondi")
        if orologio.get("beeps", True)
        else _("  senza bip negli ultimi secondi")
    )
    try:
        creato = datetime.datetime.fromisoformat(orologio.get("created") or "")
    except (TypeError, ValueError):
        creato = None
    if creato is not None:
        # Come Orologic dice la propria eta' all'avvio: la data per esteso
        # e, a parole, quanto tempo e' passato da allora.
        adesso = datetime.datetime.now()
        righe.append(
            _("  creato {data}, ha {eta}").format(
                data=config.format_date_italian(creato),
                eta=tempo.fra_date(min(creato, adesso), adesso),
            )
        )
    corsa = orologio.get("run_seconds", 0)
    righe.append(
        _("  Tachimetro: questo orologio ha corso per 1 secondo.")
        if corsa == 1
        else _("  Tachimetro: questo orologio ha corso per {n} secondi.").format(
            n=corsa
        )
    )
    return righe


def _scorri_a_blocchi(blocchi, quanti=OROLOGI_PER_SCHERMATA):
    """Mostra i blocchi qualche pezzo per volta, aspettando un tasto.

    Il pager di menu conta le voci a una riga e separa le pagine con una
    fila di trattini: qui ogni orologio occupa piu' righe e i separatori
    grafici non si leggono, quindi si contano i blocchi e lo si dice a
    parole. Restituisce vero se si e' arrivati in fondo, falso se si e'
    usciti con ESC.
    """
    totale = len(blocchi)
    mostrati = 0
    while mostrati < totale:
        gruppo = blocchi[mostrati : mostrati + quanti]
        for righe in gruppo:
            for riga in righe:
                print(riga)
        primo = mostrati + 1
        mostrati += len(gruppo)
        if mostrati >= totale:
            return True
        # Il ritorno carrello in apertura e in chiusura porta il cursore
        # di sistema su questa riga, cosi' lo screen reader e il display
        # braille ci restano sopra mentre si decide se continuare.
        avviso = _(
            "Orologi {a} a {b} di {n}, ESC per uscire, un altro tasto continua"
        ).format(a=primo, b=mostrati, n=totale)
        if key("\r" + avviso + "\r") == "\x1b":
            return False
    return True


def ViewClocks():
    print(_("Orologi salvati"))
    db = storage.LoadDB()
    if not db.get("clocks"):
        print(_("Nessun orologio salvato."))
        return
    blocchi = [
        descrivi_orologio(numero, orologio)
        for numero, orologio in enumerate(db["clocks"], 1)
    ]
    # Chi esce con ESC ha gia' detto di voler tornare al menu: chiedergli
    # un altro tasto sarebbe una domanda in piu' per niente.
    if _scorri_a_blocchi(blocchi):
        key(_("\nPremi un tasto per tornare al menu..."))
    Acusticator(["f7", 0.013, 0, config.VOLUME])


def SelectClock(db=None):
    if not db:
        db = storage.LoadDB()
    if not db.get("clocks"):
        Acusticator(["c3", 0.72, 0, config.VOLUME], kind=2)
        print(_("Nessun orologio salvato."))
        return None
    choices = {}
    STILE_MENU_NUMERICO = db.get("menu_numerati", False)
    for c in db["clocks"]:
        # A parole, come nell'elenco degli orologi: la forma di prima,
        # B=N F1:00:05:00+0, alla sintesi non diceva quasi niente (R99).
        fasi = ", ".join(controlli.sommario_fase(p, "white") for p in c["phases"])
        choices[c["name"]] = fasi if c["same_time"] else _("{fasi}, tempi distinti per bianco e nero").format(fasi=fasi)
    choice = menu(choices, show=True, keyslist=True, numbered=STILE_MENU_NUMERICO, ordered=frequenze_dei_menu.ordine("scelta_dell_orologio", STILE_MENU_NUMERICO))
    if choice:
        Acusticator(["f7", 0.013, 0, config.VOLUME])
        return next((c for c in db["clocks"] if c["name"] == choice), None)
    return None


def DeleteClock(db=None):
    print(_("Eliminazione di un orologio salvato"))
    Acusticator(["b4", 0.02, 0, config.VOLUME, "d4", 0.2, 0, config.VOLUME])
    orologio = SelectClock(db)
    if orologio and enter_escape(
        _("Sei sicuro di voler eliminare {name}? (INVIO per si', ESC per no): ").format(
            name=orologio["name"]
        )
    ):
        nome = orologio["name"]

        def elimina(db_aggiornato):
            db_aggiornato["clocks"] = [
                c for c in db_aggiornato.get("clocks", []) if c.get("name") != nome
            ]

        storage.UpdateDB(elimina)
        # Eliminato solo se lo e': SaveDB dice da se' perche' no (R163).
        if storage.salvataggio_riuscito():
            Acusticator(["c4", 0.025, 0, config.VOLUME])
            print(_("Orologio eliminato."))
