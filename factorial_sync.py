"""
Programma per sincronizzare i dati da Factorial API a PostgreSQL
Recupera dipendenti, luoghi di lavoro, team, aree di lavoro e turni
"""
import json
import psycopg2
import psycopg2.extras
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from datetime import datetime
import requests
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


# --- HTTP session helper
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


def create_tables(conn):
    """Crea le tabelle nello schema personale se non esistono"""
    cursor = conn.cursor()
    
    # Crea schema se non esiste
    cursor.execute("CREATE SCHEMA IF NOT EXISTS personale;")
    
    # Tabella dipendenti
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS personale.dipendenti (
            id INTEGER PRIMARY KEY,
            first_name VARCHAR(255),
            last_name VARCHAR(255),
            full_name VARCHAR(255),
            email VARCHAR(255),
            phone VARCHAR(255),
            birthday DATE,
            start_date DATE,
            terminated_on DATE,
            company_id INTEGER,
            company_identifier VARCHAR(255),
            role VARCHAR(255),
            manager_id INTEGER,
            location_id INTEGER,
            created_at TIMESTAMP,
            updated_at TIMESTAMP
        );
    """)
    
    # Tabella luoghi di lavoro
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS personale.luoghi (
            id INTEGER PRIMARY KEY,
            name VARCHAR(255),
            address TEXT,
            city VARCHAR(255),
            state VARCHAR(255),
            postal_code VARCHAR(50),
            country VARCHAR(255),
            timezone VARCHAR(100),
            created_at TIMESTAMP,
            updated_at TIMESTAMP
        );
    """)
    
    # Tabella team
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS personale.team (
            id INTEGER PRIMARY KEY,
            name VARCHAR(255),
            description TEXT,
            lead_id INTEGER,
            employee_ids INTEGER[],
            created_at TIMESTAMP,
            updated_at TIMESTAMP
        );
    """)
    
    # Tabella aree di lavoro
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS personale.aree_lavoro (
            id INTEGER PRIMARY KEY,
            name VARCHAR(255),
            description TEXT,
            location_id INTEGER,
            created_at TIMESTAMP,
            updated_at TIMESTAMP
        );
    """)
    
    # Tabella turni
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS personale.turni (
            id INTEGER PRIMARY KEY,
            name VARCHAR(255),
            state VARCHAR(50),
            location_id INTEGER,
            locations_work_area_id INTEGER,
            employee_id INTEGER,
            company_id INTEGER,
            start_at TIMESTAMP,
            end_at TIMESTAMP,
            local_start_at TIMESTAMP,
            local_end_at TIMESTAMP,
            notes TEXT,
            extra_hours BOOLEAN,
            timezone VARCHAR(100),
            created_at TIMESTAMP,
            updated_at TIMESTAMP
        );
    """)
    
    conn.commit()
    cursor.close()


def make_api_request_paginated(session, base_url, headers=None):
    """Effettua richieste GET all'API Factorial con paginazione automatica (offset pagination)"""
    all_data = []
    page = 1
    limit = 100  # Limite massimo per performance
    max_pages = 50  # Limite di sicurezza per evitare loop infiniti
    
    while page <= max_pages:
        try:
            separator = '&' if '?' in base_url else '?'
            current_url = f"{base_url}{separator}limit={limit}&page={page}"
            print(f"Chiamata API pagina {page}: {current_url}")
            # Prefer session headers; merge any per-call headers if provided
            resp = session.get(current_url, headers=headers or {})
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
    
    if page > max_pages:
        print(f"Raggiunto limite massimo di {max_pages} pagine")
    
    print(f"Totale record recuperati: {len(all_data)}")
    return {'data': all_data} if all_data else None


def make_api_request(session, url, headers=None):
    """Effettua una richiesta GET all'API Factorial (singola pagina)"""
    try:
        resp = session.get(url, headers=headers or {})
        resp.raise_for_status()
        return resp.json()
    except requests.exceptions.RequestException as e:
        print(f"Errore nella richiesta API {url}: {e}")
        return None


def sync_employees(conn, session):
    """Sincronizza i dipendenti"""
    headers = None
    url = "https://api.factorialhr.com/api/2025-07-01/resources/employees/employees"
    data = make_api_request_paginated(session, url, headers)
    
    if not data or 'data' not in data:
        print("Nessun dato dipendenti ricevuto")
        return
    
    cursor = conn.cursor()
    
    # Raccoglie gli ID dall'API
    api_ids = [employee.get('id') for employee in data['data'] if employee.get('id')]
    
    # UPSERT dei record esistenti/nuovi
    for employee in data['data']:
        cursor.execute("""
            INSERT INTO personale.dipendenti 
            (id, first_name, last_name, full_name, email, phone, birthday, start_date, 
             terminated_on, company_id, company_identifier, role, manager_id, location_id, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                first_name = EXCLUDED.first_name,
                last_name = EXCLUDED.last_name,
                full_name = EXCLUDED.full_name,
                email = EXCLUDED.email,
                phone = EXCLUDED.phone,
                birthday = EXCLUDED.birthday,
                start_date = EXCLUDED.start_date,
                terminated_on = EXCLUDED.terminated_on,
                company_id = EXCLUDED.company_id,
                company_identifier = EXCLUDED.company_identifier,
                role = EXCLUDED.role,
                manager_id = EXCLUDED.manager_id,
                location_id = EXCLUDED.location_id,
                created_at = EXCLUDED.created_at,
                updated_at = CURRENT_TIMESTAMP
        """, (
            employee.get('id'),
            employee.get('first_name'),
            employee.get('last_name'),
            employee.get('full_name'),
            employee.get('email'),
            employee.get('phone'),
            employee.get('birthday'),
            employee.get('start_date'),
            employee.get('terminated_on'),
            employee.get('company_id'),
            employee.get('company_identifier'),
            employee.get('role'),
            employee.get('manager_id'),
            employee.get('location_id'),
            employee.get('created_at'),
            employee.get('updated_at')
        ))
    
    # Elimina i record non più presenti in Factorial
    if api_ids:
        placeholders = ','.join(['%s'] * len(api_ids))
        cursor.execute(f"""
            DELETE FROM personale.dipendenti 
            WHERE id NOT IN ({placeholders})
        """, api_ids)
        deleted_count = cursor.rowcount
    else:
        cursor.execute("DELETE FROM personale.dipendenti")
        deleted_count = cursor.rowcount
    
    conn.commit()
    cursor.close()
    print(f"Sincronizzati {len(data['data'])} dipendenti, eliminati {deleted_count} record obsoleti")


def sync_locations(conn, session):
    """Sincronizza i luoghi di lavoro"""
    headers = None
    url = "https://api.factorialhr.com/api/2025-07-01/resources/locations/locations"
    data = make_api_request_paginated(session, url, headers)
    
    if not data or 'data' not in data:
        print("Nessun dato luoghi ricevuto")
        return
    
    cursor = conn.cursor()
    
    # Raccoglie gli ID dall'API
    api_ids = [location.get('id') for location in data['data'] if location.get('id')]
    
    for location in data['data']:
        cursor.execute("""
            INSERT INTO personale.luoghi 
            (id, name, address, city, state, postal_code, country, timezone, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                name = EXCLUDED.name,
                address = EXCLUDED.address,
                city = EXCLUDED.city,
                state = EXCLUDED.state,
                postal_code = EXCLUDED.postal_code,
                country = EXCLUDED.country,
                timezone = EXCLUDED.timezone,
                created_at = EXCLUDED.created_at,
                updated_at = CURRENT_TIMESTAMP
        """, (
            location.get('id'),
            location.get('name'),
            location.get('address'),
            location.get('city'),
            location.get('state'),
            location.get('postal_code'),
            location.get('country'),
            location.get('timezone'),
            location.get('created_at'),
            location.get('updated_at')
        ))
    
    # Elimina i record non più presenti in Factorial
    if api_ids:
        placeholders = ','.join(['%s'] * len(api_ids))
        cursor.execute(f"""
            DELETE FROM personale.luoghi 
            WHERE id NOT IN ({placeholders})
        """, api_ids)
        deleted_count = cursor.rowcount
    else:
        cursor.execute("DELETE FROM personale.luoghi")
        deleted_count = cursor.rowcount
    
    conn.commit()
    cursor.close()
    print(f"Sincronizzati {len(data['data'])} luoghi, eliminati {deleted_count} record obsoleti")


def sync_teams(conn, session):
    """Sincronizza i team"""
    headers = None
    url = "https://api.factorialhr.com/api/2025-07-01/resources/teams/teams"
    data = make_api_request_paginated(session, url, headers)
    
    if not data or 'data' not in data:
        print("Nessun dato team ricevuto")
        return
    
    cursor = conn.cursor()
    
    # Raccoglie gli ID dall'API
    api_ids = [team.get('id') for team in data['data'] if team.get('id')]
    
    for team in data['data']:
        cursor.execute("""
            INSERT INTO personale.team 
            (id, name, description, lead_id, employee_ids, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                name = EXCLUDED.name,
                description = EXCLUDED.description,
                lead_id = EXCLUDED.lead_id,
                employee_ids = EXCLUDED.employee_ids,
                created_at = EXCLUDED.created_at,
                updated_at = CURRENT_TIMESTAMP
        """, (
            team.get('id'),
            team.get('name'),
            team.get('description'),
            team.get('lead_id'),
            team.get('employee_ids', []),
            team.get('created_at'),
            team.get('updated_at')
        ))
    
    # Elimina i record non più presenti in Factorial
    if api_ids:
        placeholders = ','.join(['%s'] * len(api_ids))
        cursor.execute(f"""
            DELETE FROM personale.team 
            WHERE id NOT IN ({placeholders})
        """, api_ids)
        deleted_count = cursor.rowcount
    else:
        cursor.execute("DELETE FROM personale.team")
        deleted_count = cursor.rowcount
    
    conn.commit()
    cursor.close()
    print(f"Sincronizzati {len(data['data'])} team, eliminati {deleted_count} record obsoleti")


def sync_work_areas(conn, session):
    """Sincronizza le aree di lavoro"""
    headers = None
    url = "https://api.factorialhr.com/api/2025-07-01/resources/locations/work-areas"
    data = make_api_request_paginated(session, url, headers)
    
    if not data or 'data' not in data:
        print("Nessun dato aree di lavoro ricevuto")
        return
    
    cursor = conn.cursor()
    
    # Raccoglie gli ID dall'API
    api_ids = [area.get('id') for area in data['data'] if area.get('id')]
    
    for area in data['data']:
        cursor.execute("""
            INSERT INTO personale.aree_lavoro 
            (id, name, description, location_id, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                name = EXCLUDED.name,
                description = EXCLUDED.description,
                location_id = EXCLUDED.location_id,
                created_at = EXCLUDED.created_at,
                updated_at = CURRENT_TIMESTAMP
        """, (
            area.get('id'),
            area.get('name'),
            area.get('description'),
            area.get('location_id'),
            area.get('created_at'),
            area.get('updated_at')
        ))
    
    # Elimina i record non più presenti in Factorial
    if api_ids:
        placeholders = ','.join(['%s'] * len(api_ids))
        cursor.execute(f"""
            DELETE FROM personale.aree_lavoro 
            WHERE id NOT IN ({placeholders})
        """, api_ids)
        deleted_count = cursor.rowcount
    else:
        cursor.execute("DELETE FROM personale.aree_lavoro")
        deleted_count = cursor.rowcount
    
    conn.commit()
    cursor.close()
    print(f"Sincronizzate {len(data['data'])} aree di lavoro, eliminati {deleted_count} record obsoleti")


def sync_shifts(conn, session):
    """Sincronizza solo i turni degli ultimi 15 giorni, mantenendo quelli più vecchi"""
    # Calcola la data di 15 giorni fa
    from datetime import datetime, timedelta
    fifteen_days_ago = datetime.now() - timedelta(days=15)
    start_date = fifteen_days_ago.strftime('%Y-%m-%d')
    
    print(f"Sincronizzando solo turni dal {start_date} in poi (ultimi 15 giorni)")
    print("I turni più vecchi di 15 giorni verranno mantenuti intatti")
    
    # Aggiunge il filtro per data alla URL
    url = f"https://api.factorialhr.com/api/2025-07-01/resources/shift-management/shifts?start_date={start_date}"
    data = make_api_request_paginated(session, url)
    
    if not data or 'data' not in data:
        print("Nessun dato turni ricevuto")
        return
    
    cursor = conn.cursor()
    
    # Raccoglie gli ID dall'API (solo ultimi 15 giorni)
    api_ids = [shift.get('id') for shift in data['data'] if shift.get('id')]
    
    # Bulk UPSERT dei turni degli ultimi 15 giorni
    rows = []
    for shift in data['data']:
        rows.append((
            shift.get('id'),
            shift.get('name'),
            shift.get('state'),
            shift.get('location_id'),
            shift.get('locations_work_area_id'),
            shift.get('employee_id'),
            shift.get('company_id'),
            shift.get('start_at'),
            shift.get('end_at'),
            shift.get('local_start_at'),
            shift.get('local_end_at'),
            shift.get('notes'),
            shift.get('extra_hours'),
            shift.get('timezone')
        ))
    if rows:
        upsert_sql = """
            INSERT INTO personale.turni 
            (id, name, state, location_id, locations_work_area_id, employee_id, company_id, 
             start_at, end_at, local_start_at, local_end_at, notes, extra_hours, timezone)
            VALUES %s
            ON CONFLICT (id) DO UPDATE SET
                name = EXCLUDED.name,
                state = EXCLUDED.state,
                location_id = EXCLUDED.location_id,
                locations_work_area_id = EXCLUDED.locations_work_area_id,
                employee_id = EXCLUDED.employee_id,
                company_id = EXCLUDED.company_id,
                start_at = EXCLUDED.start_at,
                end_at = EXCLUDED.end_at,
                local_start_at = EXCLUDED.local_start_at,
                local_end_at = EXCLUDED.local_end_at,
                notes = EXCLUDED.notes,
                extra_hours = EXCLUDED.extra_hours,
                timezone = EXCLUDED.timezone,
                updated_at = CURRENT_TIMESTAMP
        """
        psycopg2.extras.execute_values(cursor, upsert_sql, rows, page_size=1000)
    
    # Elimina SOLO i turni degli ultimi 15 giorni assenti nell'API usando una temp table
    if api_ids:
        cursor.execute("CREATE TEMP TABLE tmp_shift_ids(id INTEGER PRIMARY KEY) ON COMMIT DROP;")
        psycopg2.extras.execute_values(cursor, "INSERT INTO tmp_shift_ids (id) VALUES %s", [(i,) for i in api_ids], page_size=1000)
        cursor.execute("""
            DELETE FROM personale.turni t
            WHERE t.start_at >= %s
              AND NOT EXISTS (SELECT 1 FROM tmp_shift_ids s WHERE s.id = t.id)
        """, (start_date,))
        deleted_count = cursor.rowcount
    else:
        cursor.execute("DELETE FROM personale.turni WHERE start_at >= %s", (start_date,))
        deleted_count = cursor.rowcount
    
    conn.commit()
    cursor.close()
    print(f"Sincronizzati {len(data['data'])} turni degli ultimi 15 giorni")
    print(f"Eliminati {deleted_count} turni obsoleti degli ultimi 15 giorni")
    print("Turni più vecchi di 15 giorni: mantenuti intatti")


@functions_framework.http
def main(requests):
    """Funzione principale"""
    print(f"Avvio sincronizzazione Factorial - {datetime.now()}")
    
    try:
        # Credenziali hardcoded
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
        
        # Crea tabelle
        create_tables(conn)
        print("Tabelle create/verificate")
        
        # Sincronizzazione dati
        sync_employees(conn, session)
        sync_locations(conn, session)
        sync_teams(conn, session)
        sync_work_areas(conn, session)
        sync_shifts(conn, session)
        
        conn.close()
        print("Sincronizzazione completata con successo")
        return "Sincronizzazione completata con successo"
        
    except Exception as e:
        print(f"Errore durante la sincronizzazione: {e}")
        return f"Errore durante la sincronizzazione: {e}"