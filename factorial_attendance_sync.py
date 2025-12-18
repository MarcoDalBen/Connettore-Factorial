"""
Script per sincronizzare le timbrature degli ULTIMI 7 GIORNI da Factorial API a PostgreSQL
Sincronizza le presenze nella tabella budget_planning.timbrature_factorial
Elimina dal DB solo le timbrature degli ultimi 7 giorni che non sono più presenti in Factorial
I record più vecchi di 7 giorni rimangono invariati
"""
import psycopg2
import psycopg2.extras
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from datetime import datetime, timedelta
import time
import functions_framework


def get_db_connection(credentials):
    """Crea connessione al database PostgreSQL"""
    db_config = credentials['postgresql']
    return psycopg2.connect(
        host=db_config['host'],
        port=db_config['port'],
        dbname=db_config['dbname'],
        user=db_config['user'],
        password=db_config['password']
    )


def get_http_session(api_token):
    """Return a configured requests.Session with retries, keep-alive and gzip"""
    session = requests.Session()
    # Retries for transient network/server errors
    retries = Retry(total=5, backoff_factor=0.5,
                    status_forcelist=(429, 500, 502, 503, 504),
                    allowed_methods=("GET",))
    adapter = HTTPAdapter(max_retries=retries, pool_connections=20, pool_maxsize=50)
    session.mount('http://', adapter)
    session.mount('https://', adapter)
    # Default headers for all requests
    session.headers.update({
        'x-api-key': api_token,
        'accept': 'application/json',
        'accept-encoding': 'gzip'
    })
    return session


def create_attendance_table(conn):
    """Crea la tabella timbrature_factorial nello schema budget_planning se non esiste"""
    cursor = conn.cursor()

    # Crea schema se non esiste
    cursor.execute("CREATE SCHEMA IF NOT EXISTS budget_planning;")

    # Tabella timbrature
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS budget_planning.timbrature_factorial (
            id BIGINT PRIMARY KEY,
            employee_id INTEGER,
            date DATE,
            reference_date DATE,
            clock_in VARCHAR(10),
            clock_out VARCHAR(10),
            in_source VARCHAR(50),
            out_source VARCHAR(50),
            observations TEXT,
            location_type VARCHAR(50),
            half_day BOOLEAN,
            in_location_latitude DECIMAL(10, 7),
            in_location_longitude DECIMAL(10, 7),
            in_location_accuracy DECIMAL(10, 3),
            out_location_latitude DECIMAL(10, 7),
            out_location_longitude DECIMAL(10, 7),
            out_location_accuracy DECIMAL(10, 3),
            workable BOOLEAN,
            created_at TIMESTAMP,
            workplace_id INTEGER,
            time_settings_break_configuration_id INTEGER,
            company_id INTEGER,
            updated_at TIMESTAMP,
            minutes INTEGER,
            clock_in_with_seconds VARCHAR(15),
            synced_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)

    # Crea indici per migliorare le performance
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_timbrature_factorial_date
        ON budget_planning.timbrature_factorial(date);
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_timbrature_factorial_employee_id
        ON budget_planning.timbrature_factorial(employee_id);
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_timbrature_factorial_workplace_id
        ON budget_planning.timbrature_factorial(workplace_id);
    """)

    conn.commit()
    cursor.close()


def sync_attendance(conn, session):
    """Sincronizza le timbrature degli ultimi 7 giorni da Factorial"""
    print("Sincronizzando timbrature degli ultimi 7 giorni da Factorial")

    # Calcola intervallo temporale (ultimi 7 giorni)
    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=7)

    print(f"Periodo sincronizzazione: da {start_date} a {end_date}")

    # L'API supporta solo start_on (senza end_on), filtreremo lato client
    url = f"https://api.factorialhr.com/api/2025-10-01/resources/attendance/shifts?start_on={start_date}&half_day=false&sort_created_at_asc=true"
    cursor = conn.cursor()

    # Prepara SQL per UPSERT
    upsert_sql = """
        INSERT INTO budget_planning.timbrature_factorial
        (id, employee_id, date, reference_date, clock_in, clock_out, in_source, out_source,
         observations, location_type, half_day, in_location_latitude, in_location_longitude,
         in_location_accuracy, out_location_latitude, out_location_longitude, out_location_accuracy,
         workable, created_at, workplace_id, time_settings_break_configuration_id, company_id,
         updated_at, minutes, clock_in_with_seconds)
        VALUES %s
        ON CONFLICT (id) DO UPDATE SET
            employee_id = EXCLUDED.employee_id,
            date = EXCLUDED.date,
            reference_date = EXCLUDED.reference_date,
            clock_in = EXCLUDED.clock_in,
            clock_out = EXCLUDED.clock_out,
            in_source = EXCLUDED.in_source,
            out_source = EXCLUDED.out_source,
            observations = EXCLUDED.observations,
            location_type = EXCLUDED.location_type,
            half_day = EXCLUDED.half_day,
            in_location_latitude = EXCLUDED.in_location_latitude,
            in_location_longitude = EXCLUDED.in_location_longitude,
            in_location_accuracy = EXCLUDED.in_location_accuracy,
            out_location_latitude = EXCLUDED.out_location_latitude,
            out_location_longitude = EXCLUDED.out_location_longitude,
            out_location_accuracy = EXCLUDED.out_location_accuracy,
            workable = EXCLUDED.workable,
            created_at = EXCLUDED.created_at,
            workplace_id = EXCLUDED.workplace_id,
            time_settings_break_configuration_id = EXCLUDED.time_settings_break_configuration_id,
            company_id = EXCLUDED.company_id,
            updated_at = EXCLUDED.updated_at,
            minutes = EXCLUDED.minutes,
            clock_in_with_seconds = EXCLUDED.clock_in_with_seconds,
            synced_at = CURRENT_TIMESTAMP
    """

    # Conta i record esistenti nel periodo prima della sincronizzazione
    cursor.execute("""
        SELECT COUNT(*) FROM budget_planning.timbrature_factorial
        WHERE date >= %s AND date <= %s
    """, (start_date, end_date))
    records_before = cursor.fetchone()[0]
    print(f"Record esistenti nel DB per il periodo: {records_before}")

    # Crea temp table per tracking IDs (fatto una volta sola)
    cursor.execute("CREATE TEMP TABLE tmp_attendance_ids(id BIGINT PRIMARY KEY);")

    page = 1
    limit = 100
    total_processed = 0

    while True:
        try:
            separator = '&' if '?' in url else '?'
            current_url = f"{url}{separator}limit={limit}&page={page}"
            print(f"Processando pagina {page}: {current_url}")

            resp = session.get(current_url)
            resp.raise_for_status()
            data = resp.json()

            if 'data' not in data or not data['data']:
                print(f"Nessun dato nella pagina {page}")
                break

            current_count = len(data['data'])
            print(f"Pagina {page}: {current_count} record dall'API")

            # Estrae ID e prepara rows per questa pagina (filtra per intervallo di date)
            page_ids = []
            rows = []
            filtered_count = 0
            for record in data['data']:
                record_id = record.get('id')
                record_date_str = record.get('date')

                # Filtra solo record nell'intervallo desiderato (ultimi 7 giorni)
                if record_date_str:
                    try:
                        record_date = datetime.strptime(record_date_str, '%Y-%m-%d').date()
                        # Salta record fuori dall'intervallo
                        if record_date > end_date:
                            filtered_count += 1
                            continue
                    except (ValueError, TypeError):
                        pass  # Se parsing fallisce, mantieni il record

                if record_id:
                    page_ids.append((record_id,))
                    rows.append((
                        record_id,
                        record.get('employee_id'),
                        record_date_str,
                        record.get('reference_date'),
                        record.get('clock_in'),
                        record.get('clock_out'),
                        record.get('in_source'),
                        record.get('out_source'),
                        record.get('observations'),
                        record.get('location_type'),
                        record.get('half_day'),
                        record.get('in_location_latitude'),
                        record.get('in_location_longitude'),
                        record.get('in_location_accuracy'),
                        record.get('out_location_latitude'),
                        record.get('out_location_longitude'),
                        record.get('out_location_accuracy'),
                        record.get('workable'),
                        record.get('created_at'),
                        record.get('workplace_id'),
                        record.get('time_settings_break_configuration_id'),
                        record.get('company_id'),
                        record.get('updated_at'),
                        record.get('minutes'),
                        record.get('clock_in_with_seconds')
                    ))

            # Log filtro
            if filtered_count > 0:
                print(f"  → Filtrati {filtered_count} record fuori intervallo (date > {end_date})")
            print(f"  → Record validi da processare: {len(rows)}")

            # Early exit: se una pagina contiene solo record filtrati, ferma la paginazione
            if current_count > 0 and len(rows) == 0:
                print(f"Pagina {page} contiene solo record fuori intervallo. Interrompo paginazione.")
                break

            # UPSERT batch corrente con retry per deadlock
            if rows:
                max_retries = 3
                for attempt in range(max_retries):
                    try:
                        psycopg2.extras.execute_values(cursor, upsert_sql, rows, page_size=50)
                        total_processed += len(rows)
                        print(f"  → UPSERT completato: {len(rows)} record (totale: {total_processed})")
                        break
                    except psycopg2.errors.DeadlockDetected:
                        if attempt < max_retries - 1:
                            print(f"  ⚠️  Deadlock rilevato, retry {attempt + 1}/{max_retries}...")
                            conn.rollback()
                            time.sleep(0.5)  # Attendi mezzo secondo prima di riprovare
                        else:
                            print(f"  ❌ Deadlock persistente dopo {max_retries} tentativi")
                            raise

            # Aggiungi IDs alla temp table
            if page_ids:
                psycopg2.extras.execute_values(cursor,
                    "INSERT INTO tmp_attendance_ids (id) VALUES %s ON CONFLICT DO NOTHING",
                    page_ids, page_size=50)

            # Commit ogni pagina per liberare memoria
            conn.commit()

            # Libera memoria
            del rows
            del page_ids
            del data

            # Se riceve meno record del limite, è l'ultima pagina
            if current_count < limit:
                print(f"Fine paginazione: ricevuti {current_count} record < limite {limit}")
                break

            page += 1

        except requests.exceptions.RequestException as e:
            print(f"Errore nella richiesta API {current_url}: {e}")
            conn.rollback()
            break

    # Elimina SOLO le timbrature degli ultimi 7 giorni che non sono più presenti in Factorial
    print("Rimozione timbrature obsolete (solo ultimi 7 giorni)...")
    cursor.execute("""
        DELETE FROM budget_planning.timbrature_factorial t
        WHERE t.date >= %s AND t.date <= %s
          AND NOT EXISTS (SELECT 1 FROM tmp_attendance_ids a WHERE a.id = t.id)
    """, (start_date, end_date))
    deleted_count = cursor.rowcount

    # Conta i record finali nel periodo
    cursor.execute("""
        SELECT COUNT(*) FROM budget_planning.timbrature_factorial
        WHERE date >= %s AND date <= %s
    """, (start_date, end_date))
    records_after = cursor.fetchone()[0]

    conn.commit()
    cursor.close()

    # Report finale
    print("\n" + "="*80)
    print("REPORT SINCRONIZZAZIONE COMPLETATA")
    print("="*80)
    print(f"Periodo sincronizzato: da {start_date} a {end_date}")
    print(f"Record recuperati dall'API: {total_processed}")
    print(f"Record presenti prima: {records_before}")
    print(f"Record presenti dopo: {records_after}")
    print(f"Record inseriti/aggiornati: {total_processed}")
    print(f"Record eliminati: {deleted_count}")
    print("="*80)


@functions_framework.http
def main(request):
    """Funzione principale per Google Cloud Function"""
    print(f"Avvio sincronizzazione timbrature Factorial - {datetime.now()}")

    try:
        # Credenziali
        credentials = {
            "postgresql": {
                "host": "/cloudsql/dalbendatabase:europe-west3:dalben-postgre",
                "port": 5432,
                "dbname": "postgres",
                "user": "postgres",
                "password": "DalBen2025!"
            },
            "factorial": {
                "api_token": "eyJraWQiOiJmYWN0b3JpYWwtaWQiLCJhbGciOiJFUzI1NiJ9.eyJpYXQiOjE3NTU3NjMwOTksImV4cCI6MjA3MTMzMjYxOSwianRpIjoiNGJhZWM4NzgtZGQwMi00OWVkLTgwNTEtMDFhZDE1N2E5YTQ2IiwiY2VsbCI6ImF3cy1wcm9kLWV1Y2VudHJhbDEtZ2xvYjAxIiwiY29tcGFueV9pZCI6Mjk0MTY0fQ.WIl3UnCqkJIH0UbYpdVyaNaGeNWN7kO8_nzlo9IrHxfuSCMQ4iD64fFb1xkYyznzmmRo06yFbYRmw_XCzNlOkA"
            }
        }

        api_token = credentials["factorial"]["api_token"]
        session = get_http_session(api_token)

        # Connessione al database
        conn = get_db_connection(credentials)
        print("Connesso al database PostgreSQL")

        # Crea tabella
        create_attendance_table(conn)
        print("Tabella budget_planning.timbrature_factorial creata/verificata")

        # Sincronizzazione timbrature
        sync_attendance(conn, session)

        conn.close()
        print("Sincronizzazione timbrature completata con successo")
        return "Sincronizzazione timbrature completata con successo", 200

    except Exception as e:
        print(f"Errore durante la sincronizzazione: {e}")
        import traceback
        traceback.print_exc()
        return f"Errore durante la sincronizzazione: {e}", 500


if __name__ == "__main__":
    # Per test locali
    class MockRequest:
        pass
    main(MockRequest())
