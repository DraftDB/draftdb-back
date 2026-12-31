"""Ce qu'une migration ferait perdre (EX-04) : à lister et à confirmer avant de télécharger le script."""

import math

from app.generateur_sql.modele import Colonne, TypeSql
from app.generateur_sql.valeurs import BORNES, precision_decimale

_TEXTES_MYSQL = {"tinytext": 255, "text": 65535, "mediumtext": 2**24}
_FRACTION_PAR_DEFAUT = {"mysql": 0, "postgresql": 6}


def _capacite(type_: TypeSql, dialecte: str) -> tuple[float, ...]:
    """Ce que le type peut contenir, pour comparer deux types d'une même famille : chaque valeur doit croître."""
    capacite: tuple[float, ...]
    match type_.famille:
        case "entier":
            mini, maxi = BORNES[type_.base]
            capacite = (-mini, maxi)
        case "decimal" if type_.base != "decimal" and precision_decimale(type_) is None:
            capacite = (math.inf, math.inf)
        case "decimal":
            precision, echelle = precision_decimale(type_) or (10, 0)
            capacite = (precision - echelle, echelle)
        case "flottant":
            capacite = (float(type_.base in {"double", "double precision"}),)
        case "date_heure" | "heure":
            capacite = (_FRACTION_PAR_DEFAUT[dialecte] if type_.fraction is None else type_.fraction,)
        case _ if type_.taille is not None:
            capacite = (type_.taille,)
        case _:
            texte = type_.base.replace("blob", "text")
            capacite = (_TEXTES_MYSQL.get(texte, math.inf) if dialecte == "mysql" else math.inf,)
    return capacite


def _fuseau_change(avant: TypeSql, apres: TypeSql) -> bool:
    return (avant.base in {"timestamptz", "timetz"}) != (apres.base in {"timestamptz", "timetz"})


def _meme_nature(avant: TypeSql, apres: TypeSql) -> bool:
    """Deux types dont seule la taille diffère."""
    if avant.famille != apres.famille:
        return apres.famille == "texte" and avant.famille == "enumeration"  # une énumération s'écrit comme un texte
    if avant.famille in {"autre", "booleen"}:
        return avant.base == apres.base
    return "money" not in {avant.base, apres.base} and not _fuseau_change(avant, apres)


def perte_de_type(nom: str, avant: Colonne, apres: Colonne, dialecte: str) -> tuple[str, str] | None:
    """(code, message) si des valeurs peuvent être perdues ou refusées en changeant de type ; None sinon."""
    ancien, nouveau = avant.type, apres.type
    if ancien == nouveau:
        return None
    if ancien.famille == nouveau.famille == "enumeration":
        retirees = [valeur for valeur in ancien.valeurs if valeur not in nouveau.valeurs]
        if not retirees:
            return None
        return "VALEUR_RETIREE", f"{nom} n'accepte plus {', '.join(map(repr, retirees))}."
    changement = f"{nom} passe de {ancien.texte} à {nouveau.texte}"
    if not _meme_nature(ancien, nouveau):
        return "TYPE_MODIFIE", f"{changement} : des valeurs peuvent ne pas être converties."
    if ancien.famille == "enumeration":
        reduit = max(map(len, ancien.valeurs), default=0) > _capacite(nouveau, dialecte)[0]
    else:
        reduit = any(a > b for a, b in zip(_capacite(ancien, dialecte), _capacite(nouveau, dialecte), strict=True))
    return ("TAILLE_REDUITE", f"{changement} : les valeurs trop grandes seront refusées.") if reduit else None
