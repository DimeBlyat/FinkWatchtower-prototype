# FinkWatchtower - прототип (фаза 4)

Веб апликација во Python (Flask) врз PostgreSQL шемата `project`.
Ги имплементира случаите на употреба UseCase003, UseCase006 и UseCase007.

Кратко стартување:

1. Извршете `sql/schema_creation.sql`, па `sql/data_load.sql` врз вашата база.
2. `python -m venv venv`, активирајте ја околината и `pip install -r requirements.txt`.
3. Поставете ја лозинката за базата во `FW_DB_PASSWORD` (по потреба и `FW_DB_HOST`, `FW_DB_PORT`, `FW_DB_NAME`, `FW_DB_USER`).
4. `python app.py` и отворете http://127.0.0.1:5000

Целосното упатство е на wiki страницата BuildInstructions.
