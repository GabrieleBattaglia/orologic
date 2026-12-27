# Orologic, prove dei cataloghi delle traduzioni.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Ogni traduzione delle quattro lingue tiene la forma della frase italiana:
gli stessi segnaposto fra graffe, che format riempie e che una traduzione
rotta farebbe cadere; gli stessi codici del prompt di gioco; la stessa e
commerciale degli acceleratori; gli stessi spazi ai bordi e gli stessi a
capo, che reggono la console e il display braille. Sono i guasti che il
traduttore automatico faceva un tempo, e che qui non devono tornare. I .mo
compilati devono esserci e dire quello che dicono i .po."""

import gettext
import os
import re

import polib
import pytest
from babel.messages.pofile import read_po

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINGUE = ("en", "es", "fr", "pt", "tr")
# Alla 9.27.0 ogni lingua ha 3544 voci tradotte. Il numero scende quando dal
# codice spariscono frasi tradotte, e allora si abbassa anche questo; un calo
# grosso e improvviso vuol dire invece che l'aggiornamento le ha perse.
TRADOTTE_ALMENO = 3400
GRAFFE = re.compile(r"\{[^{}]*\}")
CODICI = re.compile(r"%(?:%|\d+|[a-zA-Z][vVpP]?)")


def _catalogo(lingua):
    return polib.pofile(os.path.join(RADICE, "locales", lingua, "LC_MESSAGES", "messages.po"))


def _bordi(testo):
    return testo[: len(testo) - len(testo.lstrip())], testo[len(testo.rstrip()) :]


def _guasti(originale, tradotta):
    guai = []
    if sorted(GRAFFE.findall(originale)) != sorted(GRAFFE.findall(tradotta)):
        guai.append("segnaposto")
    # Solo dove l'originale ha dei codici, cioe' nei modelli del prompt: in
    # turco il segno di percento va prima del numero, e il "0%" di una frase
    # che si legge e basta diventa giustamente "%0" (Yeter Orhan, 9.13.10).
    if CODICI.findall(originale) and sorted(CODICI.findall(originale)) != sorted(CODICI.findall(tradotta)):
        guai.append("codici del prompt")
    if originale.replace("&&", "").count("&") != tradotta.replace("&&", "").count("&"):
        guai.append("e commerciale")
    if _bordi(originale) != _bordi(tradotta):
        guai.append("spazi ai bordi")
    if originale.count("\n") != tradotta.count("\n"):
        guai.append("a capo")
    return guai


@pytest.mark.parametrize("lingua", LINGUE)
def test_le_traduzioni_tengono_la_forma(lingua):
    rotte = []
    controllate = 0
    for voce in _catalogo(lingua):
        if voce.obsolete or not voce.msgstr:
            continue
        controllate += 1
        guai = _guasti(voce.msgid, voce.msgstr)
        if guai:
            rotte.append(f"{', '.join(guai)}: {voce.msgid!r} -> {voce.msgstr!r}")
    assert not rotte, "\n".join(rotte)
    # Tutto il catalogo, non un pezzo: alla 9.0.0 sono piu' di duemila voci.
    assert controllate > 2000


@pytest.mark.parametrize("lingua", LINGUE)
def test_babel_non_trova_errori(lingua):
    """Il controllo che pybabel compile fa prima di scrivere il .mo. Una frase
    con le graffe e un percento seguito da una lettera, come "% del", Babel la
    prendeva anche per una frase col formato vecchio, %d, e confrontava
    segnaposto che non esistono: il .mo usciva lo stesso, ma il resoconto
    diceva errore (issue 75)."""
    with open(os.path.join(RADICE, "locales", lingua, "LC_MESSAGES", "messages.po"), "rb") as file:
        catalogo = read_po(file, locale=lingua)
    errori = [f"{messaggio.id!r}: {'; '.join(str(errore) for errore in guai)}" for messaggio, guai in catalogo.check()]
    assert not errori, "\n".join(errori)


@pytest.mark.parametrize("lingua", LINGUE)
def test_il_catalogo_e_compilato_e_le_frasi_nuove_escono_in_italiano(lingua):
    """Dalla 9.27.0 le frasi nuove non si traducono piu', le traduzioni che ci
    sono restano (regola di Gabriele del 23 dicembre 2026, nel prontuario
    alla fase 4): nel .po una frase nuova resta vuota, mai accostata per
    somiglianza a un'altra, e nel .mo non c'e', cosi' esce in italiano. Il
    .mo ha tutte e sole le voci tradotte del .po: uno vecchio si vede."""
    catalogo = _catalogo(lingua)
    assert catalogo.fuzzy_entries() == []
    tradotte = {(voce.msgctxt, voce.msgid): voce.msgstr for voce in catalogo.translated_entries()}
    assert len(tradotte) >= TRADOTTE_ALMENO
    compilato = polib.mofile(os.path.join(RADICE, "locales", lingua, "LC_MESSAGES", "messages.mo"))
    assert {(voce.msgctxt, voce.msgid): voce.msgstr for voce in compilato} == tradotte
    traduzione = gettext.translation("messages", os.path.join(RADICE, "locales"), languages=[lingua])
    for voce in catalogo.translated_entries()[:: max(1, len(catalogo.translated_entries()) // 200)]:
        assert traduzione.gettext(voce.msgid) == voce.msgstr or voce.msgctxt, voce.msgid
    # Le chiavi dei menu, col loro contesto (chiavi_dei_menu): tutte.
    for voce in catalogo.translated_entries():
        if voce.msgctxt:
            assert traduzione.pgettext(voce.msgctxt, voce.msgid) == voce.msgstr, voce.msgid


def _stringhe_del_codice():
    """Le stringhe di orologic.py e dei moduli, docstring escluse, coi loro
    pezzi delle f-string: (file:riga, testo)."""
    import ast
    import pathlib

    radice = pathlib.Path(RADICE)
    for percorso in [radice / "orologic.py", *sorted((radice / "orologic_modules").rglob("*.py"))]:
        albero = ast.parse(percorso.read_text(encoding="utf-8"))
        docstring = set()
        for nodo in ast.walk(albero):
            if isinstance(nodo, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and nodo.body:
                primo = nodo.body[0]
                if isinstance(primo, ast.Expr) and isinstance(primo.value, ast.Constant):
                    docstring.add(id(primo.value))
        for nodo in ast.walk(albero):
            if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str) and id(nodo) not in docstring:
                yield f"{percorso.relative_to(radice)}:{nodo.lineno}", nodo.value


def test_le_frasi_del_codice_senza_barre_fra_i_campi():
    """R142, scelta di Gabriele del 26 novembre 2026: la barra verticale fra
    i campi diventa una virgola, un punto o una parola, e il prompt dei tre
    segni di maggiore di Tempo dice che cosa fanno i tasti. Nessuna stringa
    del codice ha piu' una barra fra due spazi, ne' i tre segni di
    maggiore."""
    trovate = [dove for dove, testo in _stringhe_del_codice() if " | " in testo or ">>>" in testo]
    assert trovate == []


def test_le_voci_nuove_tengono_il_registro_del_catalogo():
    """R178: due voci nuove in francese e due in portoghese davano del tu
    in cataloghi che danno del voi e del lei, e il portoghese aveva base de
    dados accanto a banco de dados."""
    import polib

    from orologic_modules import config

    def tradotte(lingua):
        po = polib.pofile(os.path.join(config.CARTELLA_LOCALES, lingua, "LC_MESSAGES", "messages.po"))
        return [voce.msgstr for voce in po if not voce.obsolete]

    francese = [testo for testo in tradotte("fr") if "Choisis " in testo or "choisis-en" in testo]
    portoghese = [testo for testo in tradotte("pt") if "Escolhe " in testo or "escolhe outro" in testo or "base de dados" in testo]
    assert francese == [] and portoghese == []
    # R225: la prova guardava solo le cinque parole corrette allora, e nel
    # francese restavano nove voci col tu. Ora guarda le spie del tu in
    # tutto il catalogo francese; il portoghese resta com'e', per decisione
    # di Gabriele del 1 dicembre 2026.
    spie = re.compile(r"\b(?:tu|toi|ton|tes)\b|-toi\b|\bVeux-tu\b|\bpeux\b", re.IGNORECASE)
    assert [testo for testo in tradotte("fr") if spie.search(testo)] == []
