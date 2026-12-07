# Dashboard de deuda SYGADE

Flask (API) + HTML/Chart.js. Lee directamente de Oracle (DMS1), solo `SELECT` sobre `DMFAS.LOANS`.

## Ejecutar
1. Túnel (desde tu PC): `ssh -L 1521:localhost:1521 sygade@176.16.0.150`
   (o ejecuta la app en el propio servidor y deja `ORACLE_DSN=localhost:1521/dms1`).
2. `cp .env.example .env` y completa `ORACLE_USER` y `ORACLE_PASSWORD`.
3. Con Python 3.15: `python -m venv .venv`, actívalo y `pip install -r requirements.txt` y `python app.py` -> http://127.0.0.1:5000

## Ajustes
- `RATES_XAF`: tipos de cambio a XAF para el total equivalente.
- `labels.json` (opcional): nombres de códigos, p. ej. {"estado": {"0": "Cerrado"}}. Verifica en DMFASREF.
- `DASH_USER` / `DASH_PASS`: acceso al dashboard. Para publicarlo usa HTTPS y gunicorn.

Nota: en Python 3.15 usa pandas 3.0.6 o superior (pandas 2.3.3 falla); el requirements ya lo fija.

## Despliegue en el servidor (Oracle Linux)
1. Copia la carpeta del proyecto al servidor (sin `.env`) y entra en ella.
2. `sudo bash deploy/install.sh` (crea el usuario `sygadedash`, el servicio y nginx).
3. Edita `/opt/sygade-dashboard/.env`: en el servidor usa `ORACLE_DSN=localhost:1521/dms1`
   (no hace falta túnel), tus credenciales y `DASH_USER` / `DASH_PASS`.
4. `sudo systemctl restart sygade-dashboard` y abre `http://sygade-prod.cajautonoma.gq/`.

Logs: `journalctl -u sygade-dashboard -f`. Actualizar: copia `app.py` y `static/` a /opt/sygade-dashboard y reinicia el servicio.
