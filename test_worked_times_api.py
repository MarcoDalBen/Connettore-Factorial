"""
Script di test per vedere tutti i campi restituiti dall'API Factorial worked times
"""
import requests
import json
from datetime import datetime, timedelta

# API token
API_TOKEN = "eyJraWQiOiJmYWN0b3JpYWwtaWQiLCJhbGciOiJFUzI1NiJ9.eyJpYXQiOjE3NTU3NjMwOTksImV4cCI6MjA3MTMzMjYxOSwianRpIjoiNGJhZWM4NzgtZGQwMi00OWVkLTgwNTEtMDFhZDE1N2E5YTQ2IiwiY2VsbCI6ImF3cy1wcm9kLWV1Y2VudHJhbDEtZ2xvYjAxIiwiY29tcGFueV9pZCI6Mjk0MTY0fQ.WIl3UnCqkJIH0UbYpdVyaNaGeNWN7kO8_nzlo9IrHxfuSCMQ4iD64fFb1xkYyznzmmRo06yFbYRmw_XCzNlOkA"

# Prova l'endpoint /attendance/shifts dall'esempio della documentazione
urls = [
    "https://api.factorialhr.com/api/2025-10-01/resources/attendance/shifts?limit=1",
]

headers = {
    'accept': 'application/json',
    'x-api-key': API_TOKEN
}

for url in urls:
    print(f"\n{'=' * 80}")
    print(f"Provo: {url}")
    print('=' * 80)

    try:
        response = requests.get(url, headers=headers)
        print(f"Status code: {response.status_code}")

        if response.status_code == 200:
            data = response.json()

            print("\nRISPOSTA API COMPLETA:")
            print(json.dumps(data, indent=2, ensure_ascii=False))

            if 'data' in data and len(data['data']) > 0:
                print("\n" + "=" * 80)
                print("CAMPI DEL PRIMO RECORD:")
                print("=" * 80)
                first_record = data['data'][0]

                for key in sorted(first_record.keys()):
                    value = first_record[key]
                    value_type = type(value).__name__
                    # Mostra solo primi 100 caratteri se è una stringa lunga
                    display_value = str(value)[:100] + "..." if len(str(value)) > 100 else value
                    print(f"{key:30} | {value_type:15} | {display_value}")

                print("\n" + "=" * 80)
                print("LISTA CAMPI (per SQL):")
                print("=" * 80)
                for key in sorted(first_record.keys()):
                    print(f"- {key}")

                # Trovato, esci
                break
            else:
                print("\nNessun dato nel response")
        else:
            print(f"Errore HTTP: {response.text}")

    except requests.exceptions.RequestException as e:
        print(f"Errore nella richiesta: {e}")
        continue
