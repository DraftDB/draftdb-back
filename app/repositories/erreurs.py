"""Erreurs de la base que les services interceptent, sans importer SQLAlchemy.

Ce sont les erreurs de SQLAlchemy, sous des noms du domaine : les services (qui ne doivent rien savoir de la
technologie de persistance) les attrapent depuis ce module. Changer de pilote ou de bibliothèque ne touchera que lui.
"""

from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError

ValeurRefusee = DataError  # la base refuse une valeur (caractère NUL, texte trop long…)
ContrainteViolee = IntegrityError  # une contrainte du schéma est violée (clé primaire, unicité, clé étrangère…)
ErreurBase = SQLAlchemyError  # toute autre erreur technique de la base (parente des deux précédentes)
