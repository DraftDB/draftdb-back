"""Règles de nommage (RG-10 précisée).

Cahier des charges, § 3.3.1.4 : « les noms respectent les règles de MySQL et de PostgreSQL
(caractères autorisés, longueur, mots réservés) ». Le serveur applique ces règles :

- **refus (422)** pour ce qu'aucun script SQL ne pourrait reprendre proprement : nom vide ou bordé
  d'espaces, caractère de contrôle, guillemet droit ou accent grave (les deux SGBD s'en servent
  pour protéger les noms), plus de 63 octets (limite de PostgreSQL ; MySQL accepte 64) ;

Deux tables d'un même schéma SQL, ou deux colonnes d'une même table, ne peuvent pas porter le même
nom **sans tenir compte de la casse** : « Client » et « client » sont la même table pour PostgreSQL
(noms non protégés) et pour MySQL sous Windows et macOS.
"""

LONGUEUR_MAX_OCTETS = 63
_CARACTERE_CONTROLE_UNICODE = 127
_SEUIL_CARACTERE_UNICODE = 32


def verifier_nom(nom: str) -> str:
    """Validateur Pydantic des noms : lève ValueError (donc 422) si le nom est inutilisable en SQL."""
    if not nom.strip():
        raise ValueError("Le nom ne peut pas être vide (nom vide ou fait d'espaces).")
    if nom != nom.strip():
        raise ValueError(f"Le nom {nom!r} commence ou finit par un espace.")
    if any(ord(c) < _SEUIL_CARACTERE_UNICODE or ord(c) == _CARACTERE_CONTROLE_UNICODE for c in nom):
        raise ValueError(f"Le nom {nom!r} contient un caractère de contrôle.")
    if '"' in nom or "`" in nom:
        raise ValueError(f'Le nom {nom!r} contient un guillemet (" ou `), interdit dans un nom (RG-10).')
    if len(nom.encode("utf-8")) > LONGUEUR_MAX_OCTETS:
        raise ValueError(f"Le nom {nom!r} dépasse {LONGUEUR_MAX_OCTETS} octets (limite de PostgreSQL, RG-10).")
    return nom


def cle_nom(nom: str | None) -> str:
    """Clé de comparaison des noms pour RG-10 : sans tenir compte de la casse (même règle que lower() en SQL)."""
    return (nom or "").lower()
