"""
Test per verificare se l'API Factorial rispetta il parametro limit
"""
import requests

API_TOKEN = "eyJraWQiOiJmYWN0b3JpYWwtaWQiLCJhbGciOiJFUzI1NiJ9.eyJpYXQiOjE3NTU3NjMwOTksImV4cCI6MjA3MTMzMjYxOSwianRpIjoiNGJhZWM4NzgtZGQwMi00OWVkLTgwNTEtMDFhZDE1N2E5YTQ2IiwiY2VsbCI6ImF3cy1wcm9kLWV1Y2VudHJhbDEtZ2xvYjAxIiwiY29tcGFueV9pZCI6Mjk0MTY0fQ.WIl3UnCqkJIH0UbYpdVyaNaGeNWN7kO8_nzlo9IrHxfuSCMQ4iD64fFb1xkYyznzmmRo06yFbYRmw_XCzNlOkA"

headers = {
    'x-api-key': API_TOKEN,
    'accept': 'application/json',
    'accept-encoding': 'gzip'
}

# Test con diversi limiti
test_limits = [10, 50, 100, 200]

for limit in test_limits:
    url = f"https://api.factorialhr.com/api/2025-10-01/resources/attendance/shifts?limit={limit}&page=1"
    print(f"\n{'='*80}")
    print(f"Test con limit={limit}")
    print(f"URL: {url}")
    print('='*80)

    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        data = response.json()

        if 'data' in data:
            actual_count = len(data['data'])
            print(f"✓ Richiesto limit={limit}, ricevuti {actual_count} record")

            if actual_count != limit and actual_count > 0:
                print(f"⚠️  ATTENZIONE: L'API non rispetta il parametro limit!")
        else:
            print("Nessun dato ricevuto")

    except requests.exceptions.RequestException as e:
        print(f"Errore: {e}")

print(f"\n{'='*80}")
print("Test completato")
print('='*80)
