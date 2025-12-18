"""
Script per sincronizzare TUTTI i turni da Factorial API a PostgreSQL
Sincronizza tutti i turni nella tabella budget_planning.turni_factorial
Elimina dal DB i turni che non sono più presenti in Factorial
"""
import psycopg2
import psycopg2.extras
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from datetime import datetime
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


def create_shifts_table(conn):
    """Crea la tabella turni_factorial nello schema budget_planning se non esiste"""
    cursor = conn.cursor()

    # Crea schema se non esiste
    cursor.execute("CREATE SCHEMA IF NOT EXISTS budget_planning;")

    # Tabella turni
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS budget_planning.turni_factorial (
            id INTEGER PRIMARY KEY,
            company_id INTEGER,
            name VARCHAR(255),
            state VARCHAR(50),
            location_id INTEGER,
            locations_work_area_id INTEGER,
            employee_id INTEGER,
            start_at TIMESTAMP,
            end_at TIMESTAMP,
            notes TEXT,
            extra_hours BOOLEAN,
            default_shift_title VARCHAR(255),
            timezone VARCHAR(100),
            local_start_at TIMESTAMP,
            local_end_at TIMESTAMP,
            synced_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)

    # Crea indici per migliorare le performance
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_turni_factorial_start_at
        ON budget_planning.turni_factorial(start_at);
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_turni_factorial_employee_id
        ON budget_planning.turni_factorial(employee_id);
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_turni_factorial_location_id
        ON budget_planning.turni_factorial(location_id);
    """)

    conn.commit()
    cursor.close()


def make_api_request_paginated(session, base_url):
    """Effettua richieste GET all'API Factorial con paginazione automatica"""
    all_data = []
    page = 1
    limit = 100  # Limite massimo per performance

    while True:  # Loop infinito, si ferma quando finiscono i dati
        try:
            separator = '&' if '?' in base_url else '?'
            current_url = f"{base_url}{separator}limit={limit}&page={page}"
            print(f"Chiamata API pagina {page}: {current_url}")

            resp = session.get(current_url)
            resp.raise_for_status()
            data = resp.json()

            if 'data' in data and data['data']:
                current_count = len(data['data'])
                all_data.extend(data['data'])
                print(f"Pagina {page}: {current_count} record")

                # Se riceve meno record del limite, è l'ultima pagina
                if current_count < limit:
                    print(f"Fine paginazione: ricevuti {current_count} record < limite {limit}")
                    break
            else:
                print(f"Nessun dato nella pagina {page}")
                break

            page += 1

        except requests.exceptions.RequestException as e:
            print(f"Errore nella richiesta API {current_url}: {e}")
            break

    print(f"Totale record recuperati: {len(all_data)}")
    return {'data': all_data} if all_data else None


def sync_shifts(conn, session):
    """Sincronizza TUTTI i turni da Factorial"""
    print("Sincronizzando TUTTI i turni da Factorial")

    # URL senza filtro temporale - scarica tutto
    url = "https://api.factorialhr.com/api/2025-07-01/resources/shift-management/shifts"
    data = make_api_request_paginated(session, url)

    if not data or 'data' not in data:
        print("Nessun dato turni ricevuto")
        return

    cursor = conn.cursor()

    # Raccoglie gli ID dall'API
    api_ids = [shift.get('id') for shift in data['data'] if shift.get('id')]

    # Bulk UPSERT di tutti i turni
    rows = []
    for shift in data['data']:
        rows.append((
            shift.get('id'),
            shift.get('company_id'),
            shift.get('name'),
            shift.get('state'),
            shift.get('location_id'),
            shift.get('locations_work_area_id'),
            shift.get('employee_id'),
            shift.get('start_at'),
            shift.get('end_at'),
            shift.get('notes'),
            shift.get('extra_hours'),
            shift.get('default_shift_title'),
            shift.get('timezone'),
            shift.get('local_start_at'),
            shift.get('local_end_at')
        ))

    if rows:
        upsert_sql = """
            INSERT INTO budget_planning.turni_factorial
            (id, company_id, name, state, location_id, locations_work_area_id, employee_id,
             start_at, end_at, notes, extra_hours, default_shift_title, timezone,
             local_start_at, local_end_at)
            VALUES %s
            ON CONFLICT (id) DO UPDATE SET
                company_id = EXCLUDED.company_id,
                name = EXCLUDED.name,
                state = EXCLUDED.state,
                location_id = EXCLUDED.location_id,
                locations_work_area_id = EXCLUDED.locations_work_area_id,
                employee_id = EXCLUDED.employee_id,
                start_at = EXCLUDED.start_at,
                end_at = EXCLUDED.end_at,
                notes = EXCLUDED.notes,
                extra_hours = EXCLUDED.extra_hours,
                default_shift_title = EXCLUDED.default_shift_title,
                timezone = EXCLUDED.timezone,
                local_start_at = EXCLUDED.local_start_at,
                local_end_at = EXCLUDED.local_end_at,
                synced_at = CURRENT_TIMESTAMP
        """
        psycopg2.extras.execute_values(cursor, upsert_sql, rows, page_size=1000)
        print(f"Inseriti/aggiornati {len(rows)} turni")

    # Elimina TUTTI i turni nel DB che non sono più presenti nell'API
    if api_ids:
        cursor.execute("CREATE TEMP TABLE tmp_shift_ids(id INTEGER PRIMARY KEY) ON COMMIT DROP;")
        psycopg2.extras.execute_values(cursor, "INSERT INTO tmp_shift_ids (id) VALUES %s",
                                       [(i,) for i in api_ids], page_size=1000)
        cursor.execute("""
            DELETE FROM budget_planning.turni_factorial t
            WHERE NOT EXISTS (SELECT 1 FROM tmp_shift_ids s WHERE s.id = t.id)
        """)
        deleted_count = cursor.rowcount
    else:
        # Se non ci sono turni dall'API, svuota la tabella
        cursor.execute("DELETE FROM budget_planning.turni_factorial")
        deleted_count = cursor.rowcount

    conn.commit()
    cursor.close()

    print(f"Sincronizzati {len(data['data'])} turni totali")
    print(f"Eliminati {deleted_count} turni non più presenti in Factorial")


@functions_framework.http
def main(request):
    """Funzione principale per Google Cloud Function"""
    print(f"Avvio sincronizzazione turni Factorial - {datetime.now()}")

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
        create_shifts_table(conn)
        print("Tabella budget_planning.turni_factorial creata/verificata")

        # Sincronizzazione turni
        sync_shifts(conn, session)

        conn.close()
        print("Sincronizzazione turni completata con successo")
        return "Sincronizzazione turni completata con successo", 200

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
