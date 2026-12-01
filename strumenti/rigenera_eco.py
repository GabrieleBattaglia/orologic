# Orologic, sviluppo: rigenera resources/eco.pgn dalle aperture di Lichess.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Rigenera l'eco.pgn del pacchetto dalle aperture di Lichess (issue 78).

Scarica i cinque file di lichess-org/chess-openings, li converte e li
controlla come il controllo mensile di Orologic: i dati guasti, e un calo
delle linee oltre il 10% rispetto all'eco.pgn di prima, fermano tutto senza
scrivere niente; il file scritto si rilegge, e se non ha le linee convertite
si toglie. Prima il calo non si guardava e il file non si rileggeva (R202).
Poi stampa il riepilogo dei cambiamenti rispetto a quello di prima. Si
lancia a ogni release, cosi' un'installazione nuova parte con le aperture
fresche; dal sito di David Barnes eco.pgn non si prende piu'.

Uso: python -B strumenti/rigenera_eco.py [--forza]
--forza scrive anche con un calo delle linee oltre il 10%, quando si sa che
Lichess ha tolto davvero delle aperture.
"""

import datetime
import os
import sys

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RADICE not in sys.path:
    sys.path.insert(0, RADICE)

from orologic_modules import aperture_lichess, archivio_pgn, board_utils  # noqa: E402


def _linee(voci_per_posizione):
    return sum(len(voci) for voci in voci_per_posizione.values())


def main(argomenti=None):
    forza = "--forza" in (sys.argv[1:] if argomenti is None else argomenti)
    destinazione = os.path.join(RADICE, "resources", "eco.pgn")
    try:
        scaricati = aperture_lichess.scarica_da_lichess()
        if scaricati is None:
            print("Lichess non ha dato i cinque file: riprova piu' tardi.")
            return 1
        testi, impronte = scaricati
        voci = aperture_lichess.converti(testi)
    except aperture_lichess.DatiGuasti as guasto:
        print(f"I file di Lichess non passano i controlli: {guasto}.")
        return 1
    vecchio = board_utils.leggi_eco(destinazione) if os.path.isfile(destinazione) else {}
    prima = _linee(vecchio)
    if len(voci) < prima * aperture_lichess.QUANTO_POSSONO_CALARE and not forza:
        print(f"Le linee scenderebbero da {prima} a {len(voci)}: non scrivo niente. Se e' voluto, rilancia con --forza.")
        return 1
    quando = datetime.datetime.now().replace(microsecond=0)
    archivio_pgn.scrivi_il_file(destinazione, aperture_lichess.testo_di_eco_pgn(voci, impronte, quando))
    rilette = _linee(board_utils.leggi_eco(destinazione))
    if rilette != len(voci):
        print(f"Il file scritto ha {rilette} linee invece di {len(voci)}: lo rimetto com'era con git checkout resources/eco.pgn.")
        return 1
    print(f"Scritto {destinazione}: {len(voci)} linee.")
    cambi = aperture_lichess.confronta(vecchio, aperture_lichess.per_posizione(voci))
    righe = aperture_lichess.righe_del_riepilogo(cambi, quando)
    # Il dettaglio dei nomi puo' essere lungo: a schermo i conteggi.
    for riga in righe[:4]:
        print(riga)
    return 0


if __name__ == "__main__":
    sys.exit(main())
