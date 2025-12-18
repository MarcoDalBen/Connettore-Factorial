"""
Script di test per vedere tutti i campi restituiti dall'API Factorial shifts
"""
import requests
import json
from datetime import datetime, timedelta

# API token
API_TOKEN = "eyJraWQiOiJmYWN0b3JpYWwtaWQiLCJhbGciOiJFUzI1NiJ9.eyJpYXQiOjE3NTU3NjMwOTksImV4cCI6MjA3MTMzMjYxOSwianRpIjoiNGJhZWM4NzgtZGQwMi00OWVkLTgwNTEtMDFhZDE1N2E5YTQ2IiwiY2VsbCI6ImF3cy1wcm9kLWV1Y2VudHJhbDEtZ2xvYjAxIiwiY29tcGFueV9pZCI6Mjk0MTY0fQ.WIl3UnCqkJIH0UbYpdVyaNaGeNWN7kO8_nzlo9IrHxfuSCMQ4iD64fFb1xkYyznzmmRo06yFbYRmw_XCzNlOkA"

# Calcola data 15 giorni fa
fifteen_days_ago = datetime.now() - timedelta(days=15)
start_date = fifteen_days_ago.strftime('%Y-%m-%d')

# URL API
url = f"https://api.factorialhr.com/api/2025-07-01/resources/shift-management/shifts?start_date={start_date}&limit=1"

# Headers
headers = {
    'x-api-key': API_TOKEN,
    'accept': 'application/json',
    'accept-encoding': 'gzip'
}

print(f"Chiamata API: {url}\n")

try:
    response = requests.get(url, headers=headers)
    response.raise_for_status()

    data = response.json()

    print("=" * 80)
    print("RISPOSTA API COMPLETA:")
    print("=" * 80)
    print(json.dumps(data, indent=2, ensure_ascii=False))

    if 'data' in data and len(data['data']) > 0:
        print("\n" + "=" * 80)
        print("CAMPI DEL PRIMO TURNO:")
        print("=" * 80)
        first_shift = data['data'][0]

        for key in sorted(first_shift.keys()):
            value = first_shift[key]
            value_type = type(value).__name__
            print(f"{key:30} | {value_type:15} | {value}")

        print("\n" + "=" * 80)
        print("LISTA CAMPI (per SQL):")
        print("=" * 80)
        for key in sorted(first_shift.keys()):
            print(f"- {key}")
    else:
        print("\nNessun turno trovato negli ultimi 15 giorni")

except requests.exceptions.RequestException as e:
    print(f"Errore nella richiesta: {e}")
