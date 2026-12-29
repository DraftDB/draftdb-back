-- =============================================================================
-- Données de test (développement uniquement). DRAFTDB-40.
-- Exécuté par Docker au premier démarrage du volume pgdata, après 01_schema.sql.
-- Pour le rejouer : docker compose down -v puis docker compose up -d
-- Comptes de DÉVELOPPEMENT (login / mot de passe), publics : ne jamais jouer ce fichier sur un vrai déploiement.
--   responsable / responsable-dev     relecteur / relecteur-dev-1     etranger / etranger-dev-12
-- En test manuel (Swagger) : POST /api/auth/connexion, puis bouton « Authorize » avec le jeton_acces reçu.
-- =============================================================================

INSERT INTO utilisateur (id_utilisateur, login, empreinte_mdp) VALUES
    ('00000000-0000-0000-0000-000000000001', 'responsable', '$argon2id$v=19$m=65536,t=3,p=4$NL9ur6MNtH2b9HzmfxrOqg$iTWmGFMJJ+CuxhQQehMxM58EzCC/ck8rL/pljqVZ/R0'),
    ('00000000-0000-0000-0000-000000000002', 'relecteur',   '$argon2id$v=19$m=65536,t=3,p=4$B7325s6SCoWsO4YYoFOUYA$H+uJsTyZeBp0hHc0wJi6BHLKfzKOaZggyXwVs8+xfm0'),
    ('00000000-0000-0000-0000-000000000003', 'etranger',    '$argon2id$v=19$m=65536,t=3,p=4$NRr56yHs9WeGNOe9KsygRQ$CsUUEsgmruS01PrgSas/CsUBDamYK4p19LnO0KheLzs');

INSERT INTO projet (id_projet, nom, description, id_responsable) VALUES
    ('00000000-0000-0000-0000-0000000000a1', 'Projet de test', 'Projet créé par le seed', '00000000-0000-0000-0000-000000000001');

INSERT INTO participation (id_utilisateur, id_projet, est_concepteur, est_relecteur) VALUES
    ('00000000-0000-0000-0000-000000000001', '00000000-0000-0000-0000-0000000000a1', true,  false),
    ('00000000-0000-0000-0000-000000000002', '00000000-0000-0000-0000-0000000000a1', false, true);
