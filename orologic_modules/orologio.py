# Orologic, modulo orologio: il tempo che scorre, in un posto solo.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5, modalita' auto).
#
# Prima esistevano tre thread orologio quasi uguali, uno per l'arbitraggio, uno
# per la modalita' Tempo che lo importava, e uno riscritto dentro Easyfish.
# Nessuno dei tre proteggeva i tempi mentre il resto del programma li
# modificava: aggiunte, sottrazioni e annullamenti potevano incrociarsi con il
# decremento in corso.

import threading
import time

from GBUtils import Acusticator

from . import config, controlli, tempo
from .config import _

# Un solo lucchetto per tutti i tempi di gioco. E' rientrante perche' le
# sezioni protette a volte si chiamano fra loro.
LUCCHETTO = threading.RLock()

# Ogni quanto il thread si sveglia per aggiornare i tempi.
PASSO = 0.1


def blocco():
    """Sezione in cui i tempi non devono cambiare sotto i piedi.

    Da usare con with attorno a ogni modifica dei tempi fatta dal programma
    principale, cosi' non si accavalla con il decremento del thread.
    """
    return LUCCHETTO


def _e_bianco(stato):
    """Vero se tocca al bianco, comunque sia scritto il colore di turno."""
    colore = stato.active_color
    if isinstance(colore, str):
        return colore == "white"
    return bool(colore)


def _residuo(stato, bianco):
    return stato.white_remaining if bianco else stato.black_remaining


def _imposta_residuo(stato, bianco, valore):
    if bianco:
        stato.white_remaining = valore
    else:
        stato.black_remaining = valore


def _deve_scorrere(stato, bianco):
    """Il tempo del colore di turno va consumato?

    In Easyfish il motore puo' giocare senza orologio: in quel caso il tempo
    scorre solo quando tocca all'essere umano.
    """
    if getattr(stato, "engine_has_clock", True):
        return True
    umano = getattr(stato, "human_color", None)
    if umano is None:
        return True
    umano_e_bianco = umano == "white" if isinstance(umano, str) else bool(umano)
    return bianco == umano_e_bianco


def _nome(stato, bianco):
    predefinito = _("Bianco") if bianco else _("Nero")
    return getattr(stato, "white_player" if bianco else "black_player", predefinito)


# Una voce diversa per ciascuno dei cinque allarmi, chiamata per nome da
# Acu_Collection.json di GBUtils. Si distinguono per timbro e andamento e
# non per altezza, cosi' si riconoscono senza doverle contare: due note
# acute, un colpo di timbro, una discesa, un doppio colpo ruvido, una
# salita ripetuta. Le ultime due sono state rifatte dopo il collaudo, e
# nella collezione portano il nome di Orologic. Prima le note stavano
# scritte qui: se Gabriele cambiava un preset con Acu_Maker, l'allarme
# restava quello vecchio, e nella collezione Orologic non poteva firmarli.
VOCI_ALLARME = (
    "notifica_ui_1",
    "timbratura",
    "laser_da_gioco_1",
    "orologic_allarme_4",
    "orologic_allarme_5",
)


def _suona_allarme(numero, bianco):
    """Fa sentire la voce dell'allarme, dal lato di chi lo riceve.

    Prima erano tutti la stessa nota, e con piu' di un allarme non si
    capiva quale fosse suonato. I preset stanno al centro e play li
    sposta del lato chiesto; il volume dell'utente prende il posto della
    base su cui la collezione scrive i suoi scarti, che qui valgono zero.
    """
    voce = VOCI_ALLARME[(numero - 1) % len(VOCI_ALLARME)]
    lato = -0.75 if bianco else 0.75
    Acusticator.play(voce, volume=config.VOLUME, pan=lato)


# I bip di fine tempo, come gli orologi DGT: a dieci secondi il preset
# Mancano_10_secondi della collezione, due impulsi brevi; uno corto per
# ciascuno degli ultimi tre, uno lungo alla bandierina. Al cambio di
# fase niente bip: ha gia' il suo suono, e i dieci secondi suonano prima
# che il tempo di ogni fase finisca. Corti e lunghi hanno la nota, l'onda
# e l'inviluppo del preset, e le durate scelte da Gabriele il 1 dicembre
# 2026, che dopo la prima prova ha voluto i corti a tre, e piu' brevi.
SOGLIA_DIECI = 10
SOGLIE_BIP = (SOGLIA_DIECI, 3, 2, 1)
VOCE_DIECI = "Mancano_10_secondi"
BIP_CORTO = ("d#8", 0.18)
BIP_LUNGO = ("d#8", 1.0)
BIP_ONDA = 1
BIP_ADSR = [0.002, 0, 100, 0.002]


def bip_accesi(stato):
    """Vero se l'orologio della partita vuole i bip: lo decide la casella
    dell'orologio, e un orologio che non ne dice niente li vuole."""
    orologio = getattr(stato, "clock_config", None) or {}
    return bool(orologio.get("beeps", True))


def suona_bip(lungo=False, pan=0.0, sync=False):
    """Un bip, corto o lungo, dal lato chiesto."""
    nota, durata = BIP_LUNGO if lungo else BIP_CORTO
    Acusticator([nota, durata, pan, config.VOLUME], kind=BIP_ONDA, adsr=BIP_ADSR, sync=sync)


def suona_dieci(pan=0.0):
    """L'avviso dei dieci secondi, il preset della collezione, che sta al
    centro: play lo sposta del lato chiesto, come gli allarmi."""
    Acusticator.play(VOCE_DIECI, volume=config.VOLUME, pan=pan)


def _soglia_passata(prima, dopo):
    """La soglia dei bip sotto cui il residuo e' sceso, la piu' bassa se
    in un passo ne sono passate piu' d'una, o None. Si guarda il passaggio
    e non il valore, cosi' il bip suona una volta sola, e risuona se il
    tempo risale sopra la soglia, per l'incremento o per una fase nuova, e
    poi torna a scendere."""
    passate = [soglia for soglia in SOGLIE_BIP if prima > soglia >= dopo]
    return min(passate) if passate else None


def _suona_bandierina():
    Acusticator(
        [
            "e4",
            0.2,
            -0.5,
            config.VOLUME,
            "d4",
            0.2,
            0,
            config.VOLUME,
            "c4",
            0.2,
            0.5,
            config.VOLUME,
        ],
        kind=1,
        adsr=[10, 0, 90, 10],
    )


def _ciclo(stato):
    """Consuma il tempo di chi ha il tratto e avvisa quando serve."""
    # L'orologio monotono non risente delle correzioni all'ora di sistema:
    # con time.time, un aggiustamento di Windows durante la partita entrava
    # nel tempo di chi aveva il tratto.
    ultimo = time.monotonic()
    bip = bip_accesi(stato)
    allarmi = []
    if getattr(stato, "clock_config", None):
        allarmi = stato.clock_config.get("alarms", []) or []
    # Gli allarmi gia' superati alla partenza non hanno senso di suonare.
    with LUCCHETTO:
        suonati = {("white", a) for a in allarmi if stato.white_remaining <= a} | {
            ("black", a) for a in allarmi if stato.black_remaining <= a
        }

    while not stato.game_over:
        adesso = time.monotonic()
        trascorso = adesso - ultimo
        ultimo = adesso
        avvisi = []
        lato_del_bip = None
        soglia_del_bip = None

        with LUCCHETTO:
            in_corso = not stato.paused and not stato.ignore_clock
            if in_corso:
                bianco = _e_bianco(stato)
                if _deve_scorrere(stato, bianco):
                    prima = _residuo(stato, bianco)
                    # Il tempo scorre secondo la tipologia della fase:
                    # ritardi, clessidra e tempi supplementari stanno in
                    # controlli.py.
                    avvisi = controlli.scorri(stato, bianco, trascorso)
                    # Il tachimetro dell'orologio salvato conta il tempo
                    # corso davvero: nel passo in cui cade la bandierina il
                    # residuo scende sotto zero, e quell'avanzo non e' corso.
                    corso = max(0.0, min(trascorso, prima)) if controlli.scaduto(stato, bianco) else trascorso
                    stato.tempo_corso = getattr(stato, "tempo_corso", 0.0) + corso
                    chiave_colore = "white" if bianco else "black"
                    # Col conta in su il tempo risale e non c'e' bip; nel
                    # passo in cui comincia, o in cui entrano i periodi, il
                    # residuo salta in alto e non passa nessuna soglia.
                    soglia_del_bip = _soglia_passata(prima, _residuo(stato, bianco)) if bip else None
                    if soglia_del_bip is not None:
                        lato_del_bip = -0.75 if bianco else 0.75
                    for numero, soglia in enumerate(allarmi, 1):
                        if (chiave_colore, soglia) in suonati:
                            continue
                        if _residuo(stato, bianco) <= soglia:
                            suonati.add((chiave_colore, soglia))
                            print(
                                _("Allarme {n}, {chi} e' sceso a {quanto}").format(
                                    n=numero,
                                    chi=_nome(stato, bianco),
                                    quanto=tempo.mmss_parlato(soglia),
                                )
                            )
                            _suona_allarme(numero, bianco)

            # Col conta in su il tempo finito non fa cadere la bandierina.
            scaduto = not stato.ignore_clock and (
                controlli.scaduto(stato, True) or controlli.scaduto(stato, False)
            )
            primo_avviso = scaduto and not stato.flag_fallen
            if primo_avviso:
                bianco_scaduto = controlli.scaduto(stato, True)
                # Chi ha esaurito il tempo, per chi assegna il risultato:
                # il tratto puo' passare prima che lo si legga.
                stato.bianco_scaduto = bianco_scaduto
                if bianco_scaduto:
                    stato.white_remaining = 0
                else:
                    stato.black_remaining = 0
                stato.flag_fallen = True
                stato.paused = True

        if soglia_del_bip == SOGLIA_DIECI:
            suona_dieci(pan=lato_del_bip)
        elif soglia_del_bip is not None:
            suona_bip(pan=lato_del_bip)

        for testo, suono in avvisi:
            # Fuori dal lucchetto, come la bandierina: byo-yomi, periodi,
            # canadese e conta in su.
            print(testo)
            controlli.suona(suono)

        if primo_avviso:
            # Fuori dal lucchetto: suoni e messaggi non devono trattenere il
            # tempo di gioco. Il messaggio subito, poi il bip lungo, e si
            # aspetta che finisca: i suoni partono insieme, e si sarebbero
            # sovrapposti. La partita e' ferma, l'attesa non toglie niente.
            print(
                _("Bandierina caduta: tempo scaduto per {chi}.").format(
                    chi=_nome(stato, bianco_scaduto)
                )
            )
            if bip:
                suona_bip(lungo=True, pan=-0.75 if bianco_scaduto else 0.75, sync=True)
            _suona_bandierina()

        time.sleep(PASSO)


def avvia(stato):
    """Fa partire l'orologio per la partita indicata e restituisce il thread.

    Segna anche l'istante d'inizio, che serve all'indicatore %g del prompt,
    se la partita non ne ha gia' uno, come una partita ripresa.
    """
    if not getattr(stato, "inizio_partita", None):
        stato.inizio_partita = time.time()
    filo = threading.Thread(target=_ciclo, args=(stato,), daemon=True)
    filo.start()
    return filo


def aggiungi(stato, bianco, secondi):
    """Aggiunge o toglie tempo a un colore, senza interferire col decremento."""
    with LUCCHETTO:
        _imposta_residuo(stato, bianco, _residuo(stato, bianco) + secondi)
        return _residuo(stato, bianco)
