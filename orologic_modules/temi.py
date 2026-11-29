# Orologic: i temi sonori delle voci dei menu.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""I temi sonori delle voci dei menu, spostati da orologic.py con la T5
della GUI: li suonano il menu del terminale e la finestra delle
impostazioni, cosi' la stessa voce ha lo stesso suono nelle due facce."""

from GBUtils import Acusticator

from . import config

# Il suono che accompagna ogni voce del menu. Le sequenze erano scritte
# per esteso dentro i rami, nota per nota, per centinaia di righe.
TEMI_MENU = {
    # Gioca contro il motore: due colpi che salgono e una nota tenuta, come
    # chi si siede alla scacchiera.
    "gioca": lambda: Acusticator(
        ["d4", 0.08, -0.4, config.VOLUME, "a4", 0.08, 0.4, config.VOLUME, "d5", 0.25, 0, config.VOLUME],
        kind=3,
        adsr=[3, 10, 80, 20],
    ),
    ".": lambda: Acusticator(
        [
            "g4",
            0.15,
            -0.5,
            config.VOLUME,
            "g4",
            0.15,
            0.5,
            config.VOLUME,
            "a4",
            0.15,
            -0.5,
            config.VOLUME,
            "g4",
            0.15,
            0.5,
            config.VOLUME,
            "p",
            0.15,
            0,
            0,
            "b4",
            0.15,
            -0.5,
            config.VOLUME,
            "c5",
            0.3,
            0.5,
            config.VOLUME,
        ],
        kind=1,
        adsr=[5, 0, 100, 5],
    ),
    "analizza": lambda: Acusticator(
        [
            "a5",
            0.04,
            0,
            config.VOLUME,
            "e5",
            0.04,
            0,
            config.VOLUME,
            "p",
            0.08,
            0,
            0,
            "g5",
            0.04,
            0,
            config.VOLUME,
            "e6",
            0.12,
            0,
            config.VOLUME,
        ],
        kind=1,
        adsr=[2, 8, 90, 0],
    ),
    "crea": lambda: Acusticator(
        [
            1000.0,
            0.05,
            -1,
            config.VOLUME,
            "p",
            0.05,
            0,
            0,
            900.0,
            0.05,
            1,
            config.VOLUME,
        ],
        kind=1,
        adsr=[0, 0, 100, 0],
    ),
    "easyfish": lambda: Acusticator(
        ["c5", 0.1, -0.5, config.VOLUME, "e5", 0.1, 0.5, config.VOLUME], kind=1
    ),
    "lichess": lambda: Acusticator(
        ["g4", 0.1, 0, config.VOLUME, "c5", 0.2, 0, config.VOLUME], kind=1
    ),
    "memoboard": lambda: Acusticator(
        [
            "g4",
            0.08,
            0,
            config.VOLUME,
            "b4",
            0.08,
            0,
            config.VOLUME,
            "d5",
            0.1,
            0,
            config.VOLUME,
        ],
        kind=1,
    ),
    "motore": lambda: Acusticator(
        [
            "e7",
            0.02,
            0,
            config.VOLUME,
            "a6",
            0.02,
            0,
            config.VOLUME,
            "e7",
            0.02,
            0,
            config.VOLUME,
            "a6",
            0.02,
            0,
            config.VOLUME,
            "e7",
            0.02,
            0,
            config.VOLUME,
            "a6",
            0.02,
            0,
            config.VOLUME,
        ]
    ),
    "ricerca": lambda: Acusticator(
        [
            "d5",
            0.08,
            -0.5,
            config.VOLUME,
            "a5",
            0.08,
            0,
            config.VOLUME,
            "f#5",
            0.08,
            0.5,
            config.VOLUME,
            "d6",
            0.12,
            0,
            config.VOLUME,
        ],
        kind=1,
        adsr=[2, 5, 90, 3],
    ),
    # PGN gestione archivi: parente della ricerca, ma in onda triangolare e
    # a scendere, come chi rimette in ordine gli scaffali.
    "archivi": lambda: Acusticator(
        [
            "e6",
            0.07,
            0.5,
            config.VOLUME,
            "b5",
            0.07,
            0,
            config.VOLUME,
            "g5",
            0.07,
            -0.5,
            config.VOLUME,
            "e5",
            0.14,
            0,
            config.VOLUME,
        ],
        kind=3,
        adsr=[2, 5, 90, 3],
    ),
    # L'albero delle aperture: un piccolo jingle, sette note brevi che
    # salgono e si posano, in sinusoide e piu' piano degli altri temi, con
    # attacco e rilascio dolci (Gabriele: quello in onda quadra era troppo
    # invadente).
    "aperture": lambda: Acusticator(
        [
            "c5",
            0.05,
            -0.6,
            config.VOLUME * 0.6,
            "e5",
            0.05,
            -0.4,
            config.VOLUME * 0.6,
            "g5",
            0.05,
            -0.2,
            config.VOLUME * 0.6,
            "a5",
            0.05,
            0.0,
            config.VOLUME * 0.6,
            "g5",
            0.05,
            0.2,
            config.VOLUME * 0.6,
            "c6",
            0.05,
            0.4,
            config.VOLUME * 0.6,
            "e6",
            0.1,
            0.6,
            config.VOLUME * 0.6,
        ],
        kind=1,
        adsr=[20, 15, 70, 30],
    ),
    "nomi": lambda: Acusticator(
        [
            "c5",
            0.1,
            -1,
            config.VOLUME,
            "e5",
            0.1,
            -0.3,
            config.VOLUME,
            "g5",
            0.1,
            0.3,
            config.VOLUME,
            "c6",
            0.1,
            1,
            config.VOLUME,
        ],
        kind=1,
        adsr=[2, 8, 80, 10],
    ),
    "impostazioni": lambda: Acusticator(
        ["a4", 0.2, 0, config.VOLUME, "c5", 0.2, 0, config.VOLUME],
        kind=1,
        adsr=[5, 5, 80, 10],
    ),
    "arbitra": lambda: Acusticator(
        [
            "c4",
            0.2,
            -1,
            config.VOLUME,
            "e4",
            0.2,
            -0.3,
            config.VOLUME,
            "g4",
            0.2,
            0.3,
            config.VOLUME,
            "c5",
            0.4,
            1,
            config.VOLUME,
        ],
        kind=1,
        adsr=[10, 5, 80, 5],
    ),
    # Parente di arbitra, che aveva lo stesso suono: lo stesso accordo, ma
    # in discesa, piu' breve e in onda triangolare (R100).
    "tempo": lambda: Acusticator(
        ["c5", 0.1, 1, config.VOLUME, "g4", 0.1, 0.3, config.VOLUME, "e4", 0.1, -0.3, config.VOLUME, "c4", 0.2, -1, config.VOLUME],
        kind=3,
        adsr=[5, 5, 80, 10],
    ),
    "manuale": lambda: Acusticator(
        [400.0, 0.2, 0, config.VOLUME, 600.0, 0.2, 0, config.VOLUME],
        kind=1,
        adsr=[10, 10, 80, 10],
    ),
    # Parente del manuale, che aveva lo stesso suono: una nota in piu' che
    # sale, piu' breve e in onda triangolare (R100).
    "novita": lambda: Acusticator(
        [600.0, 0.08, -0.4, config.VOLUME, 800.0, 0.08, 0.4, config.VOLUME, 1200.0, 0.14, 0, config.VOLUME],
        kind=3,
        adsr=[5, 10, 80, 10],
    ),
    "vedi": lambda: Acusticator(
        [1000.0, 0.1, 0, config.VOLUME, "p", 0.1, 0, 0, 1000.0, 0.1, 0, config.VOLUME],
        kind=1,
        adsr=[0, 0, 100, 0],
    ),
    # Onda triangolare e non quadra: la quadra su una nota grave e lunga
    # risultava aggressiva, e questa voce si sente ogni volta che si entra
    # nell'eliminazione, non solo quando si cancella davvero.
    "elimina": lambda: Acusticator(
        [200.0, 0.5, 0, config.VOLUME], kind=3, adsr=[10, 10, 80, 10]
    ),
    "orologi": lambda: Acusticator(
        [
            "c6",
            0.08,
            -0.4,
            config.VOLUME,
            "p",
            0.06,
            0,
            0,
            "g5",
            0.08,
            0.4,
            config.VOLUME,
        ],
        kind=1,
        adsr=[0, 0, 100, 0],
    ),
}


def suona(voce):
    """Esegue il tema sonoro della voce di menu, se ne ha uno."""
    tema = TEMI_MENU.get(voce)
    if tema:
        tema()
