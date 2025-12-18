# Connettore Factorial PostgreSQL

Connettore Python per sincronizzare dati HR da Factorial API a PostgreSQL con gestione automatica di paginazione, retry e UPSERT.

## Funzionalità

- **Sincronizzazione completa**: Dipendenti, luoghi di lavoro, team, aree di lavoro e turni
- **Gestione automatica paginazione**: Recupera tutti i dati con limite di sicurezza
- **Retry automatici**: Resilienza per errori di rete temporanei
- **UPSERT intelligente**: Aggiorna record esistenti ed elimina quelli obsoleti
- **Ottimizzazione turni**: Sincronizza solo gli ultimi 15 giorni per performance

## Variabili d'Ambiente Richieste

### Database PostgreSQL
```bash
DB_HOST=host
DB_PORT=5432
DB_NAME=postgres
DB_USER=postgres
DB_PASSWORD=your_password
```

### Factorial API
```bash
FACTORIAL_API_TOKEN=your_jwt_token
```

## Utilizzo

### Google Cloud Functions
Il codice è configurato per essere deployato come Cloud Function HTTP:

```bash
gcloud functions deploy factorial-sync \
  --runtime python39 \
  --trigger-http \
  --entry-point main \
  --set-env-vars DB_HOST=...,DB_PORT=5432,... \
  --allow-unauthenticated
```

### Esecuzione locale
```python
python factorial_sync.py
```

## Schema Database

Il programma crea automaticamente lo schema `personale` con le seguenti tabelle:
- `dipendenti`: Informazioni sui dipendenti
- `luoghi`: Luoghi di lavoro
- `team`: Team aziendali
- `aree_lavoro`: Aree di lavoro per location
- `turni`: Turni di lavoro (ultimi 15 giorni)

## Note di Sicurezza

- ✅ Credenziali gestite tramite variabili d'ambiente
- ✅ Connessioni sicure al database
- ✅ Gestione errori e timeout