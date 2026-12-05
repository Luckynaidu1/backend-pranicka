-- DBeaver-friendly. Connect to database `platform` as user `platform` / password `platform`.

CREATE ROLE "PRANICKA" LOGIN PASSWORD 'Lucky@7799';

GRANT ALL PRIVILEGES ON DATABASE platform TO "PRANICKA";
GRANT ALL ON SCHEMA public TO "PRANICKA";
GRANT ALL ON ALL TABLES IN SCHEMA public TO "PRANICKA";
GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO "PRANICKA";