# Orologic, modulo stockfish_installer: scarica e aggiorna il motore.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5, modalita' auto).

import os
import re
import shutil
import time
import zipfile

from . import config, rete, storage
from .config import _

API_RELEASE = (
    "https://api.github.com/repos/official-stockfish/Stockfish/releases/latest"
)
# Il download del motore e' un file di parecchi megabyte: serve piu' respiro
# della normale interrogazione di un'API.
TIMEOUT_DOWNLOAD = 120.0
# I secondi per cui si riprova a spostare la cartella del motore: l'antivirus
# puo' tenere un po' l'eseguibile appena estratto, che pesa decine di
# megabyte, e l'installazione si fermava a scaricamento fatto.
ATTESA_DELLA_CARTELLA = 5.0
# I pacchetti per Windows a 64 bit, in ordine di preferenza. Dalla 19
# Stockfish pubblica un solo eseguibile universale, che riconosce da se' le
# istruzioni del processore; fino alla 18 le varianti erano separate e si
# sceglieva AVX2. Cercare soltanto avx2 ha reso la 19 invisibile.
PACCHETTI_WINDOWS = ("windows-x86-64-universal", "windows-x86-64-avx2")


def _asset_windows(dati):
    """Cerca fra gli allegati della release il pacchetto per Windows a 64 bit."""
    allegati = [
        (asset.get("name", "").lower(), asset.get("browser_download_url"))
        for asset in dati.get("assets", [])
    ]
    for cercato in PACCHETTI_WINDOWS:
        for nome, url in allegati:
            if cercato in nome and nome.endswith(".zip") and url:
                return url, nome
    return None, None


def _nome_release(dati):
    """Il nome leggibile della release, Stockfish 19, invece del tag sf_19."""
    return dati.get("name") or dati.get("tag_name") or "?"


def GetLatestStockfishURL():
    """Indirizzo dell'ultima versione di Stockfish per Windows a 64 bit."""
    print(_("Controllo ultima versione su GitHub..."))
    dati, errore = rete.leggi_json(API_RELEASE)
    if errore:
        print(
            _("Controllo della versione non riuscito. {motivo}").format(motivo=errore)
        )
        return None
    print(_("Ultima versione trovata: {v}").format(v=_nome_release(dati)))
    url, nome = _asset_windows(dati)
    if not url:
        print(_("Nessun pacchetto compatibile nell'ultima release."))
        return None
    print(_("Trovato pacchetto: {n}").format(n=nome))
    return url


def _estrai_in_sicurezza(archivio, destinazione):
    """Estrae lo zip rifiutando i percorsi che uscirebbero dalla cartella.

    Un archivio confezionato male, o malevolo, puo' contenere nomi con
    percorsi risalenti e scrivere altrove nel disco.
    """
    radice = os.path.abspath(destinazione)
    for elemento in archivio.namelist():
        completo = os.path.abspath(os.path.join(radice, elemento))
        if not completo.startswith(radice + os.sep) and completo != radice:
            raise ValueError(
                _("L'archivio contiene un percorso non valido: {p}").format(p=elemento)
            )
    archivio.extractall(radice)


def _scarica_file(url, destinazione):
    """Scarica a blocchi mostrando l'avanzamento a scatti radi.

    Niente barre disegnate con caratteri ripetuti: solo qualche riga di
    avanzamento, leggibile dalla sintesi vocale senza diventare invadente.
    Il ciclo a blocchi e' scarica di GBUtils, che controlla anche la
    lunghezza dichiarata: prima un archivio arrivato a meta' lo scopriva
    solo l'estrazione (R94, issue 80). Lo scaricamento a pezzi troncato e
    una lunghezza dichiarata che non e' un numero non fanno cadere
    l'installazione (R168).
    """
    from GBUtils import scarica

    risposta, errore = rete.apri(url, timeout=TIMEOUT_DOWNLOAD)
    if errore:
        return errore
    prossimo_avviso = [25]

    def avanza(arrivati, dichiarati):
        if dichiarati and arrivati * 100 // dichiarati >= prossimo_avviso[0]:
            print(_("Scaricato il {p}%.").format(p=prossimo_avviso[0]))
            prossimo_avviso[0] += 25

    esito = scarica(risposta, destinazione, avanzamento=avanza)
    if esito.motivo == "lunghezza":
        return _("Scaricamento troncato: arrivati {arrivati} byte su {dichiarati}.").format(arrivati=esito.arrivati, dichiarati=esito.dichiarati)
    if not esito:
        return _("Scaricamento interrotto: {motivo}").format(motivo=esito.errore)
    return None


def DownloadAndInstallEngine():
    """Scarica Stockfish e lo installa, restituendo (cartella, eseguibile).

    Il motore gia' presente viene sostituito soltanto quando il nuovo e'
    scaricato ed estratto: se qualcosa va storto per strada, quello vecchio
    resta al suo posto e continua a funzionare.
    """
    url = GetLatestStockfishURL() or config.STOCKFISH_DOWNLOAD_URL
    destinazione = config.percorso_salvataggio("engine")
    lavorazione = destinazione + ".nuovo"
    archivio = os.path.join(lavorazione, "stockfish.zip")

    try:
        shutil.rmtree(lavorazione, ignore_errors=True)
        os.makedirs(lavorazione, exist_ok=True)
    except OSError as e:
        print(
            _("Impossibile preparare la cartella di lavoro: {motivo}").format(motivo=e)
        )
        return None, None

    print(_("Scaricamento di Stockfish in corso, attendere."))
    errore = _scarica_file(url, archivio)
    if errore:
        print(_("Motore non aggiornato. {motivo}").format(motivo=errore))
        print(_("Il motore gia' installato resta invariato."))
        shutil.rmtree(lavorazione, ignore_errors=True)
        return None, None

    print(_("Scaricamento completato, estrazione in corso."))
    try:
        with zipfile.ZipFile(archivio, "r") as zip_ref:
            _estrai_in_sicurezza(zip_ref, lavorazione)
    except (zipfile.BadZipFile, ValueError, OSError) as e:
        print(_("Archivio non utilizzabile: {motivo}").format(motivo=e))
        print(_("Il motore gia' installato resta invariato."))
        shutil.rmtree(lavorazione, ignore_errors=True)
        return None, None

    try:
        os.remove(archivio)
    except OSError:
        pass
    # L'elenco dei file dell'archivio, accanto al programma: al prossimo
    # aggiornamento dice che cosa e' del programma e che cosa dell'utente
    # (R109).
    try:
        scrivi_l_elenco(lavorazione)
    except OSError:
        pass

    eseguibile = None
    for radice, _cartelle, file_presenti in os.walk(lavorazione):
        for nome in file_presenti:
            if _e_di_stockfish(nome):
                eseguibile = (radice, nome)
                break
        if eseguibile:
            break

    if not eseguibile:
        print(_("Nell'archivio non c'e' l'eseguibile di Stockfish."))
        print(_("Il motore gia' installato resta invariato."))
        shutil.rmtree(lavorazione, ignore_errors=True)
        return None, None

    # Solo adesso, a nuovo motore pronto, si sostituisce il vecchio.
    cartella_relativa = os.path.relpath(eseguibile[0], lavorazione)
    vecchio = destinazione + ".vecchio"
    configurato = _eseguibile_configurato(destinazione)
    # La cartella di un aggiornamento passato che non si lascia mettere da
    # parte resta com'e', coi file dell'utente, e l'aggiornamento si ferma:
    # prima l'errore si ingoiava e la cartella si cancellava lo stesso
    # (R168).
    if os.path.exists(vecchio) and not _rimetti_la_cartella_rimasta(vecchio, destinazione):
        print(_("La cartella di un aggiornamento passato, {cartella}, non si lascia mettere da parte: l'aggiornamento si ferma, e i suoi file restano.").format(cartella=vecchio))
        print(_("Il motore gia' installato resta invariato."))
        shutil.rmtree(lavorazione, ignore_errors=True)
        return None, None
    try:
        if os.path.exists(destinazione):
            storage.sposta(destinazione, vecchio, ATTESA_DELLA_CARTELLA)
        storage.sposta(lavorazione, destinazione, ATTESA_DELLA_CARTELLA)
    except OSError as e:
        print(_("Sostituzione non riuscita: {motivo}").format(motivo=e))
        if os.path.exists(vecchio) and not os.path.exists(destinazione):
            storage.sposta(vecchio, destinazione, ATTESA_DELLA_CARTELLA)
            print(_("Ripristinato il motore precedente."))
        shutil.rmtree(lavorazione, ignore_errors=True)
        return None, None

    # Gli altri motori, i pesi e i libri dell'utente restano, anche nelle
    # sottocartelle: della cartella di prima se ne va solo il programma
    # vecchio, cioe' i file del suo archivio (R36, R109). Senza l'elenco,
    # per un'installazione di prima, resta tutto quello che il programma
    # nuovo non sostituisce, tranne l'eseguibile della configurazione, che
    # restava come file dell'utente e la ricerca del motore trovava per
    # primo (R150); ma solo se e' Stockfish: prima si toglieva qualunque
    # motore fosse, e un lc0 configurato nella cartella engine si
    # cancellava, coi suoi pesi rimasti (R168).
    di_prima = leggi_l_elenco(vecchio)
    cartella_di_stockfish = os.path.normcase(os.path.normpath(cartella_relativa))

    def del_programma(relativo):
        if relativo == ELENCO:
            return True
        if di_prima is not None:
            return relativo in di_prima
        if configurato is not None and os.path.normcase(relativo) == os.path.normcase(configurato) and _e_di_stockfish(configurato):
            return True
        # Senza l'elenco anche gli Stockfish non configurati, nella cartella
        # dove l'archivio nuovo mette il suo: restavano per sempre accanto al
        # nuovo, presentati come file che non sono di Stockfish (R209).
        return _e_di_stockfish(relativo) and os.path.normcase(os.path.normpath(os.path.dirname(relativo) or ".")) == cartella_di_stockfish

    # Con l'elenco, un file dell'utente con lo stesso nome di uno del
    # programma nuovo, ma diverso, tiene ferma la cartella di prima (R211).
    riportati, rimasti = storage.riporta_i_file_dell_utente(vecchio, destinazione, del_programma, diversi_restano=di_prima is not None)
    if riportati:
        # Con la forma per uno (R178).
        if len(riportati) == 1:
            print(_("Nella cartella del motore resta anche un file che non e' di Stockfish: {nomi}.").format(nomi=_in_breve(riportati)))
        else:
            print(_("Nella cartella del motore restano anche {n} file che non sono di Stockfish: {nomi}.").format(n=len(riportati), nomi=_in_breve(riportati)))
    if rimasti:
        print(_riga_dei_non_riportati(rimasti, vecchio))
    else:
        shutil.rmtree(vecchio, ignore_errors=True)
    cartella_finale = os.path.normpath(os.path.join(destinazione, cartella_relativa))
    print(_("Installazione di Stockfish completata."))
    return cartella_finale, eseguibile[1]


# L'elenco dei file venuti dall'archivio di Stockfish, nella cartella del
# motore, un percorso relativo per riga (R109).
ELENCO = "orologic_file_di_stockfish.txt"
# Quanti nomi di primo livello dice al massimo la riga dei file
# dell'utente, prima di dire quanti altri ce ne sono (R150).
NOMI_IN_BREVE = 8


def _in_breve(relativi):
    """I file dell'utente detti in breve: i nomi di primo livello, al massimo
    NOMI_IN_BREVE, e quanti altri. Prima la riga li nominava uno per uno, e
    con 290 file erano 5840 caratteri per la voce e la barra (R150)."""
    primi = sorted({relativo.split(os.sep)[0] for relativo in relativi}, key=str.lower)
    return config.con_gli_altri(", ".join(primi[:NOMI_IN_BREVE]), len(primi) - NOMI_IN_BREVE)


def _riga_dei_non_riportati(rimasti, vecchio):
    """La riga dei file dell'utente che non si sono riportati, con la forma
    per uno (R178)."""
    if len(rimasti) == 1:
        return _("Non sono riuscita a riportare un file: {nomi}. La cartella di prima resta in {cartella}.").format(nomi=_in_breve(rimasti), cartella=vecchio)
    return _("Non sono riuscita a riportare {n} file: {nomi}. La cartella di prima resta in {cartella}.").format(n=len(rimasti), nomi=_in_breve(rimasti), cartella=vecchio)


def _e_di_stockfish(nome):
    """Vero per l'eseguibile di Stockfish, riconosciuto dal nome, come
    nell'archivio scaricato (R168)."""
    nome = os.path.basename(nome).lower()
    return nome.startswith("stockfish") and nome.endswith(".exe")


def _eseguibile_configurato(cartella):
    """Il percorso, relativo a cartella, dell'eseguibile del motore che la
    configurazione indica, se sta dentro cartella; altrimenti None (R150).
    Anche per un percorso che non e' testo, da un database ritoccato: prima
    faceva cadere l'installazione a scaricamento fatto (R168)."""
    impostazioni = storage.LoadDB().get("engine_config", {})
    percorso = impostazioni.get("engine_path") if isinstance(impostazioni, dict) else None
    if not isinstance(percorso, str) or not percorso:
        return None
    assoluto = os.path.abspath(config.percorso_salvataggio(percorso) if impostazioni.get("engine_is_relative") else percorso)
    try:
        relativo = os.path.relpath(assoluto, os.path.abspath(cartella))
    # Su un altro disco.
    except ValueError:
        return None
    return None if relativo.startswith(os.pardir) else relativo


def _rimetti_la_cartella_rimasta(vecchio, destinazione):
    """La cartella di prima rimasta da un aggiornamento che non aveva potuto
    riportare tutto, con dentro file dell'utente: prima si cancellava senza
    riportarli (R150). Con l'elenco del suo programma, i file dell'utente
    tornano nella cartella del motore; senza, o se qualcosa non si sposta,
    la cartella si mette da parte col nome e l'ora, e lo si dice. Vero se
    la cartella non c'e' piu'; falso se resta, perche' non si e' lasciata
    mettere da parte (R168)."""
    elenco = leggi_l_elenco(vecchio)
    if elenco is not None:
        _riportati, rimasti = storage.riporta_i_file_dell_utente(vecchio, destinazione, lambda relativo: relativo == ELENCO or relativo in elenco, diversi_restano=True)
        if not rimasti:
            shutil.rmtree(vecchio, ignore_errors=True)
            if not os.path.exists(vecchio):
                return True
    da_parte = "{cartella}-{ora}".format(cartella=vecchio, ora=time.strftime("%Y%m%d-%H%M%S"))
    try:
        storage.sposta(vecchio, da_parte, ATTESA_DELLA_CARTELLA)
    except OSError:
        return False
    print(_("La cartella di un aggiornamento passato resta in {cartella}, con i file che conteneva.").format(cartella=da_parte))
    return True


def scrivi_l_elenco(cartella):
    """L'elenco dei file della cartella appena estratta, accanto a loro."""
    nomi = sorted(os.path.relpath(os.path.join(radice, nome), cartella) for radice, _cartelle, file_presenti in os.walk(cartella) for nome in file_presenti)
    with open(os.path.join(cartella, ELENCO), "w", encoding="utf-8") as file:
        file.write("".join(f"{nome}\n" for nome in nomi))


def leggi_l_elenco(cartella):
    """I file del programma secondo l'elenco della cartella, o None se
    l'elenco non c'e', come in un'installazione di prima."""
    try:
        with open(os.path.join(cartella, ELENCO), encoding="utf-8") as file:
            return {os.path.normpath(riga.strip()) for riga in file if riga.strip()}
    except OSError:
        return None


def _versione(testo):
    """Estrae la versione dal nome del motore, per esempio 17.1 da Stockfish 17.1.

    Prende il primo gruppo numerico: sommando tutte le cifre del nome, come si
    faceva prima, Stockfish 16 AVX2 64bit diventava 1664 e nessun
    aggiornamento risultava mai disponibile.
    """
    trovato = re.search(r"(\d+(?:\.\d+)*)", testo or "")
    if not trovato:
        return ()
    return tuple(int(x) for x in trovato.group(1).split("."))


def CheckForStockfishUpdatesSilent():
    """Se esiste una versione piu' recente di Stockfish, propone di installarla."""
    from GBUtils import enter_escape

    from . import engine, storage

    if not engine.ENGINE or "stockfish" not in engine.ENGINE_NAME.lower():
        return

    locale = _versione(engine.ENGINE_NAME)
    if not locale:
        return

    dati, errore = rete.leggi_json(API_RELEASE, timeout=5)
    if errore:
        # Controllo di cortesia all'avvio: non vale un allarme, ma nemmeno il
        # silenzio totale di prima, che nascondeva anche gli errori veri.
        print(
            _("Aggiornamenti del motore non verificati. {motivo}").format(motivo=errore)
        )
        return

    tag = dati.get("tag_name", "")
    remota = _versione(tag)
    if not remota or remota <= locale:
        return

    nuova = _nome_release(dati)
    url, _nome = _asset_windows(dati)
    if not url:
        # Senza un pacchetto riconosciuto l'aggiornamento non si puo'
        # proporre, ma va detto: e' questo silenzio che ha nascosto la 19,
        # pubblicata con un nome di pacchetto nuovo.
        print(
            _("E' uscito {nuova}, ma non riconosco il suo pacchetto per Windows.").format(
                nuova=nuova
            )
        )
        return

    print(_("Aggiornamento del motore disponibile."))
    print(
        _("Versione nuova: {new}. Installata: {curr}.").format(
            new=nuova, curr=engine.ENGINE_NAME
        )
    )
    if not enter_escape(
        _("Desideri aggiornare il motore ora? (INVIO per si', ESC per ignorare): ")
    ):
        return

    engine.CloseEngine()
    cartella, eseguibile = DownloadAndInstallEngine()
    if not (cartella and eseguibile):
        print(_("Aggiornamento non riuscito, riavvio il motore precedente."))
        engine.InitEngine()
        return

    percorso = os.path.join(cartella, eseguibile)
    base = config.percorso_salvataggio("")

    def aggiorna_motore(db):
        cfg = db.get("engine_config", {})
        try:
            cfg["engine_path"] = os.path.relpath(percorso, base)
            cfg["engine_is_relative"] = True
        except ValueError:
            cfg["engine_path"] = percorso
            cfg["engine_is_relative"] = False
        db["engine_config"] = cfg

    storage.UpdateDB(aggiorna_motore)
    print(_("Aggiornamento completato."))
    engine.InitEngine()
